"""Restricted extractive planning contract. No URL, credentials or executable tool names."""
from dataclasses import dataclass
import json
from pathlib import Path
import subprocess
import sys
from typing import Literal, Protocol
from unicodedata import normalize

from pydantic import Field
from backend.tools.models import StrictModel
from . import span_mock
from .table_scope import Goal, unique
from .validation import canonical_plan_sha256


class GoalRef(Goal):
    source: int = Field(ge=0,lt=12)


class ScopeRef(StrictModel):
    source: int = Field(ge=0,lt=12)
    target: Literal["forecast","orders","all"]
    start: int = Field(ge=0,lt=1024)
    end: int = Field(gt=0,le=1024)
    polarity: Literal["only"]
    complement: bool
    replace: bool


class SpanPlan(StrictModel):
    version: Literal["scope-spans-v2"]
    request: str = Field(pattern="^[a-f0-9]{64}$")
    goals: tuple[GoalRef,...] = Field(min_length=1,max_length=12)
    scopes: tuple[ScopeRef,...] = Field(min_length=1,max_length=12)


def clause(text):
    return normalize("NFKC",text).casefold().strip(" .。?!？！")


def message(request):
    # Binding includes revision, parent and grants. Only its digest crosses
    # the transport boundary, never the grants, catalog or previous report.
    body = dict(request=canonical_plan_sha256(request),
                objectives=[clause(t) for t in request.objectives],
                instructions=[clause(t) for t in request.instructions])
    payload = json.dumps(body,ensure_ascii=False,separators=(",",":")).encode()
    if len(payload)>16384:
        raise ValueError("request limit")
    return payload


def decode(raw):
    if type(raw) is not str or len(raw.encode())>8192:
        raise ValueError("response limit")
    json.loads(raw,object_pairs_hook=unique)
    return SpanPlan.model_validate_json(raw)


class Transport(Protocol):
    def __call__(self, payload: bytes) -> str: ...


def isolated(payload, *, timeout=3):
    # A fixed, stdlib-only child. No CLI option or environment selects a provider.
    child = subprocess.run([sys.executable,"-I","-B","-S",str(Path(span_mock.__file__).resolve())],
                           input=payload,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,
                           timeout=timeout,env={},close_fds=True)
    if child.returncode==2:
        raise ValueError("abstain")
    child.check_returncode()
    return child.stdout.decode()


@dataclass(frozen=True)
class Planner:
    transport: Transport | None
    journal: object = None


RULES = Planner(None)
MOCK = Planner(span_mock.propose)
