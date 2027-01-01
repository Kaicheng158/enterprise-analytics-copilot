"""One local Studio authorization. No key, prompt, dataset or wire response here.

The side-effecting operation runs only after a durable, non-refundable reservation.
Hold one cross-process lock through the call. An interrupted pair halts both pools.
"""
from contextlib import contextmanager
import fcntl
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import stat
import time

from fastapi import HTTPException

from .reader import Stop


_POOLS = {"acceptance": 2, "studio": 8}
_PRICE = 10_000  # micro-USD reserved per attempt. The provider bounds actual cost before sending.
_CAP = 100_000
_KEY = re.compile("[a-f0-9]{64}")
_MAX_BYTES = 128 * 1024


def _require(ok, reason="live_review"):
    if not ok:
        raise Stop(reason)


def _encode(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def _private_dir(path):
    info = path.lstat()
    _require(stat.S_ISDIR(info.st_mode) and stat.S_IMODE(info.st_mode) == 0o700
             and info.st_uid == os.getuid(), "live_off")
    return info


def _binding(profile, ledger):
    root = _private_dir(profile)
    return sha256(_encode([str(profile.resolve(strict=True)), root.st_dev, root.st_ino,
                           ledger.st_dev, ledger.st_ino])).hexdigest()


@contextmanager
def _locked(path, *, new=False):
    try:
        if new:
            path.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
        _private_dir(path.parent)
        flags = os.O_RDWR | os.O_APPEND | os.O_NOFOLLOW | os.O_NONBLOCK
        if new:
            flags |= os.O_CREAT | os.O_EXCL
        with os.fdopen(os.open(path, flags, 0o600), "r+b", buffering=0) as fp:
            fcntl.flock(fp, fcntl.LOCK_EX)
            info = os.fstat(fp.fileno())
            _require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1
                     and stat.S_IMODE(info.st_mode) == 0o600 and info.st_uid == os.getuid()
                     and os.path.samestat(info, path.lstat()), "live_off")
            yield fp, info
    except (Stop, HTTPException):
        raise
    except (FileNotFoundError, FileExistsError, PermissionError):
        raise Stop("live_off") from None
    except Exception:
        raise Stop("live_review") from None


def _header(binding, expires, owner):
    return dict(policy="studio-local-10-v1", owner=owner, binding=binding, expires=expires,
                pools=_POOLS, cap_microusd=_CAP, per_call_microusd=_PRICE)


def _append(fp, previous, event):
    payload = _encode(event)
    digest = sha256(previous + payload).hexdigest().encode()
    line = digest + b" " + payload + b"\n"
    _require(fp.tell() + len(line) <= _MAX_BYTES and fp.write(line) == len(line))
    os.fsync(fp.fileno())
    return digest


def create(path: Path, profile: Path, expires: int, *, owner: str):
    """Explicit provisioning only. A restart must never call this function."""
    _require(type(owner) is str and _KEY.fullmatch(owner), "live_off")
    _require(type(expires) is int and expires > time.time(), "live_off")
    try:
        _private_dir(profile)
    except OSError:
        raise Stop("live_off") from None
    with _locked(path, new=True) as (fp, info):
        _append(fp, b"", _header(_binding(profile, info), expires, owner))
        directory = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)


def _validated(result):
    # The caller enforces the actual capability enum and token/cost limits.
    # Accept only the bounded plan shape here, even on replay.
    counts = {"input_tokens", "output_tokens", "latency_ms"}
    labels = {"task", "metric", "by", "order"}
    _require(type(result) is dict and set(result) == counts | {"plan"})
    _require(all(type(result[k]) is int and 0 <= result[k] < 2**31 for k in counts))
    plan = result["plan"]
    _require(type(plan) is dict and set(plan) - {"views"} == labels | {"drivers", "decision", "checks"})
    if "views" in plan:
        views = plan["views"]
        _require(type(views) is list and len(views) <= 2
                 and all(type(v) is str and v in ("item", "group", "category", "month", "quarter", "year")
                         for v in views) and len(set(views)) == len(views) and plan["by"] not in views
                 and (not views or plan["task"] in ("compare", "overview", "trend")))
    _require(type(plan["drivers"]) is bool and type(plan["decision"]) is bool)
    _require(type(plan["checks"]) is list and len(plan["checks"]) <= 32)
    for item in [plan[k] for k in labels] + plan["checks"]:
        _require(type(item) is str and re.fullmatch("[a-z_]{1,32}", item))
    return result


def _read(fp, binding):
    data = fp.read(_MAX_BYTES + 1)
    _require(len(data) <= _MAX_BYTES and data.endswith(b"\n"))
    lines = data[:-1].split(b"\n")
    # A reservation without its completion is an unknown outcome, never a retry.
    _require(len(lines) % 2 == 1 and len(lines) <= 1 + 2 * sum(_POOLS.values()))
    previous = b""
    events = []
    for line in lines:
        digest, payload = line.split(b" ", 1)
        _require(digest == sha256(previous + payload).hexdigest().encode())
        event = json.loads(payload)
        _require(type(event) is dict and payload == _encode(event))
        events.append(event)
        previous = digest
    header = events[0]
    expires = header["expires"]
    _require(type(expires) is int and expires > time.time() and header["binding"] == binding, "live_off")
    _require(_KEY.fullmatch(header["owner"]))
    _require(_encode(header) == _encode(_header(binding, expires, header["owner"])))
    cache = {pool: {} for pool in _POOLS}
    for i in range(1, len(events), 2):
        reserve, done = events[i:i + 2]
        pool, key = reserve["pool"], reserve["key"]
        _require(pool in _POOLS and _KEY.fullmatch(key) and key not in cache[pool])
        _require(len(cache[pool]) < _POOLS[pool])
        _require(reserve == {"pool": pool, "key": key} and set(done) == {"ready"})
        cache[pool][key] = _validated(done["ready"])
    return previous, cache, header["owner"]


class StudioBudget:
    def __init__(self, path: Path, profile: Path, *, synthetic=False):
        _require(type(synthetic) is bool, "live_off")
        self.path, self.profile = path, profile
        self.pool = "acceptance" if synthetic else "studio"

    def owner(self):
        with _locked(self.path) as (fp, info):
            return _read(fp, _binding(self.profile, info))[2]

    def remaining(self):
        with _locked(self.path) as (fp, info):
            _, cache, _ = _read(fp, _binding(self.profile, info))
            return _POOLS[self.pool] - len(cache[self.pool])

    def run(self, key, fn, *, before=None):
        """Use only a server-generated digest bound to the authorized request."""
        _require(type(key) is str and _KEY.fullmatch(key) and callable(fn), "live_off")
        with _locked(self.path) as (fp, info):
            previous, cache, _ = _read(fp, _binding(self.profile, info))
            if key in cache[self.pool]:
                return cache[self.pool][key]
            _require(len(cache[self.pool]) < _POOLS[self.pool]
                     and (1 + sum(map(len, cache.values()))) * _PRICE <= _CAP, "live_quota")
            if before is not None:
                before()
            previous = _append(fp, previous, {"pool": self.pool, "key": key})
            try:
                result = _validated(fn())
                _append(fp, previous, {"ready": result})
                return result
            except Exception:
                raise Stop("live_review") from None
