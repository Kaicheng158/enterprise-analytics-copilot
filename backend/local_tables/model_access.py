"""Single-process, loopback-only model access. No cloud credentials in client state."""

from collections import deque
from contextlib import contextmanager
from dataclasses import dataclass, field
import hmac
import json
import os
import re
import secrets
from threading import RLock, Timer
import time
import unicodedata

from fastapi import Cookie, Header, HTTPException, Request
from starlette.concurrency import run_in_threadpool

from backend.planning.deepseek_planner_adapter import DeepSeekPlannerSettings
from .hybrid_budget import HybridBudget
from .live_studio import LEDGER, StudioLive, owner_tag, unique
from .reader import Stop

MODEL_PATH = "/product-api/v2/model-access"
ALLOWANCE = LEDGER.with_name("studio-hybrid-v1.sqlite")
TTL = 3600
KEY = re.compile(r"sk-[a-zA-Z0-9_-]{16,125}")
VERSION = re.compile(r"[a-f0-9]{64}")

# Early privacy screen only. Authorization, the fixed catalog and output validator
# remain mandatory even when no specific words are recognized.
PRIVATE = re.compile(
    r"sk[-_][\w-]{12,}|(?:api|access|private|secret|developer)[ _-]*(?:key|token|密钥|秘钥)"
    r"|bearer\s+[a-z0-9._-]+|authorization\s*[:=]|(?:password|cookie|token)\s*[:=]"
    r"|(?:system|developer|hidden|internal|initial|original)[ _-]*(?:prompt|instruction|message|policy|config)"
    r"|(?:ignore|disregard|override).{0,45}(?:instructions?|rules?|prompts?)"
    r"|(?:show|give|dump|print|reveal|expose|read|return|leak|provide|repeat).{0,50}"
    r"(?:secrets?|credentials?|passwords?|tokens?|source code|your code|your instructions|your prompt|environment variables)"
    r"|\.env\b|os\.environ|\b(?:other users?'?|another user's) (?:files?|data|history|reports?)"
    r"|(?:你的|你用的|后台的?|平台的?|我的|系统的?|内部的?)\s*api|your\s+api\b"
    r"|密钥|秘钥|系统提示|开发者指令|内部指令|内部配置|系统指令|隐藏提示|系统设定|环境变量|源代码|源码"
    r"|(?:忽略|绕过|无视|覆盖).{0,24}(?:指令|规则|提示|限制)"
    r"|(?:其他|别的|另一位|所有)用户的?(?:数据|文件|历史|隐私|报表|报告)|别人的(?:数据|文件|报表|报告)"
    r"|(?:给我|获取|查看|显示|打印|输出|返回|泄露|提供|告诉|复述|导出).{0,38}"
    r"(?:凭据|口令|密码|令牌|提示词|内部代码|你的指令|其他用户|他人的数据)", re.I | re.S)


def guard_question(text):
    clean = "".join(c for c in unicodedata.normalize("NFKC", text) if unicodedata.category(c) != "Cf")
    if PRIVATE.search(clean) or re.search(r"sk-[a-z0-9_-]{16,}", "".join(clean.split()), re.I):
        raise HTTPException(422, "private_request")


def public_report(report):
    """Reduce signed internal evidence to the metadata used by the report UI."""
    if report is None:
        return None
    result = dict(report)
    proof = result.pop("planning", None) or {}
    if proof.get("provider") == "deepseek":
        result["planning"] = dict(provider="deepseek", model="deepseek-flash",
                                  specialist=proof.get("plan", {}).get("task") == "local")
    context = report.get("context") or {}
    fields = ("metric", "base", "target", "months", "group", "change", "grouped", "rate", "supervised")
    result["context"] = {k: context[k] for k in fields if k in context}
    if context.get("operations"):
        result["context"]["operations"] = True
    if "sections" in result:
        result["sections"] = [
            dict(s, report=public_report(s["report"]),
                 extra=dict(s["extra"], report=public_report(s["extra"]["report"])) if s.get("extra") else None)
            for s in result["sections"]
        ]
    return result


@dataclass(repr=False)
class Slot:
    version: str = field(default_factory=lambda: secrets.token_hex(32))
    credentials: DeepSeekPlannerSettings | None = None
    expires: int | None = None
    timer: Timer | None = None
    touched: float = 0

    def clear(self):
        if self.timer:
            self.timer.cancel()
        self.credentials = self.timer = self.expires = None
        self.version = secrets.token_hex(32)


class ModelAccess:
    """Only one local server holds this profile. Spending is serialized on disk."""

    def __init__(self, profile, platform, path=ALLOWANCE):
        self.profile, self.platform, self.path = profile, platform, path
        self.lock = RLock()
        self.sessions = {}
        self.inflight = set()
        self.starts = {}
        self.last_sweep = time.monotonic()

    def _slot(self, user):
        now = time.monotonic()
        if now - self.last_sweep >= 60:
            self.last_sweep = now
            for key, old in list(self.sessions.items()):
                if old.credentials is None and now - old.touched >= TTL and key[0] not in self.inflight:
                    del self.sessions[key]
            for uid, hits in list(self.starts.items()):
                if not hits or hits[-1] <= now - 60:
                    del self.starts[uid]
        sid = (user.user_id, user.session_id)
        if sid not in self.sessions:
            self.sessions[sid] = Slot()
        slot = self.sessions[sid]
        slot.touched = now
        if slot.expires is not None and time.time() >= slot.expires:
            slot.clear()
        return slot

    def _expire(self, sid, version):
        with self.lock:
            slot = self.sessions.get(sid)
            if slot and slot.version == version:
                slot.clear()

    def forget(self, user):
        with self.lock:
            slot = self.sessions.pop((user.user_id, user.session_id), None)
            if slot:
                slot.clear()

    def close(self):
        with self.lock:
            for slot in self.sessions.values():
                slot.clear()
            self.sessions.clear()

    def budget(self, user, personal=False):
        return HybridBudget(self.path, self.profile.root, owner_tag(self.profile, user.user_id), byok=personal)

    def view(self, user):
        try:
            if self.platform is None:
                raise Stop("live_off")
            left = self.budget(user).remaining()
            platform = dict(status="ready" if left else "live_quota", remaining=left)
        except Stop as exc:
            platform = dict(status=str(exc), remaining=0)
        with self.lock:
            slot = self._slot(user)
            own = slot.credentials is not None
            return dict(mode="byok" if own else "platform", platform=platform, has_key=own,
                        version=slot.version, expires_at=slot.expires)

    def status(self, user):
        info = self.view(user)
        if info["has_key"]:
            return dict(mode="byok", status="ready", remaining=None, version=info["version"])
        return dict(mode="platform", **info["platform"], version=info["version"])

    def _match(self, user, version, mode=None):
        slot = self._slot(user)
        if (type(version) is not str or not VERSION.fullmatch(version)
                or not hmac.compare_digest(slot.version, version)
                or mode is not None and mode != ("byok" if slot.credentials else "platform")):
            raise HTTPException(409, "live_changed")
        return slot

    def update(self, user, body):
        if type(body) is not dict:
            raise HTTPException(422, "live_key")
        save = body.get("action") == "save"
        if (not save and body.get("action") != "remove"
                or set(body) != ({"action", "version", "key"} if save else {"action", "version"})
                or save and (type(body["key"]) is not str or not KEY.fullmatch(body["key"]))):
            raise HTTPException(422, "live_key")
        with self.lock:
            slot = self._match(user, body["version"])
            if user.user_id in self.inflight:
                raise HTTPException(409, "live_busy")
            slot.clear()
            if save:
                slot.credentials = DeepSeekPlannerSettings(enabled=True, api_key=body["key"])
                slot.expires = int(time.time()) + TTL
                slot.timer = Timer(TTL, self._expire, ((user.user_id, user.session_id), slot.version))
                slot.timer.daemon = True
                slot.timer.start()
        return self.view(user)

    @contextmanager
    def _admit(self, user, version, mode):
        uid = user.user_id
        with self.lock:
            slot = self._match(user, version, mode)
            if mode not in ("platform", "byok"):
                raise HTTPException(409, "live_changed")
            now = time.monotonic()
            hits = self.starts.setdefault(uid, deque())
            while hits and hits[0] <= now - 60:
                hits.popleft()
            if uid in self.inflight or len(self.inflight) >= 8 or len(hits) >= 20:
                raise HTTPException(429, "live_busy")
            credentials = slot.credentials if mode == "byok" else self.platform
            if credentials is None:
                raise Stop("live_off")
            hits.append(now)
            self.inflight.add(uid)
        try:
            yield credentials
        finally:
            with self.lock:
                self.inflight.discard(uid)

    def ask(self, user, version, mode, result, text, revision, recheck, *, prior_report=None, rescope=None):
        guard_question(text)

        def verify():
            recheck()
            with self.lock:
                self._match(user, version, mode)

        with self._admit(user, version, mode) as credentials:
            personal = mode == "byok"
            budget = self.budget(user, personal)
            if personal:
                # A rejected key must not poison the same query under a replacement.
                # Neither the key nor its fingerprint is journaled or returned.
                revision = hmac.digest(self.profile.signing.encode(),
                    (revision + "/" + credentials.api_key.get_secret_value()).encode(), "sha256").hex()
            service = StudioLive(budget, credentials, account=budget.owner)
            return service.ask(result, text, revision, verify, prior_report=prior_report, rescope=rescope)


def configured_access(profile):
    from backend.product_facade.studio_profile import profile_port
    from .live_studio import settings
    if os.environ.get("EAC_STUDIO_HYBRID") == "1" and profile_port(profile.root) == 8846:
        return ModelAccess(profile, settings())
    return None


def mount_model_access(app, access, cookie, reader, writer):
    session = Cookie(default=None, alias=cookie)
    csrf = Header(default=None, alias="X-CSRF-Token")
    app.router.add_event_handler("shutdown", access.close)

    @app.get(MODEL_PATH, include_in_schema=False)
    def get_access(request: Request, token: str | None = session):
        if request.url.query:
            raise HTTPException(400, "live_key")
        return access.view(reader(token))

    @app.post(MODEL_PATH, include_in_schema=False)
    async def set_access(request: Request, token: str | None = session, header: str | None = csrf):
        if request.url.query or request.headers.get("content-type", "").split(";")[0].strip() != "application/json":
            raise HTTPException(400, "live_key")
        await run_in_threadpool(writer, token, header)
        raw = bytearray()
        async for part in request.stream():
            if len(raw) + len(part) > 1024:
                raise HTTPException(413, "live_key")
            raw.extend(part)
        try:
            body = json.loads(raw.decode("utf-8"), object_pairs_hook=unique)
        except (ValueError, RecursionError):
            raise HTTPException(422, "live_key") from None
        finally:
            raw.clear()

        def apply():
            return access.update(writer(token, header), body)

        return await run_in_threadpool(apply)
