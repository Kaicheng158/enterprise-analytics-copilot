"""Offline selector proposals. No catalogs, tool handles, rows or expected plans."""
import json
import re
from typing import Literal, Protocol
import unicodedata

from pydantic import Field

from backend.tools.models import StrictModel
from .validation import canonical_plan_sha256


class ScopeRequest(StrictModel, frozen=True):
    policy: Literal["table-scope-v1"] = "table-scope-v1"
    revision: str = Field(pattern=r"^[a-f0-9]{64}$")
    objectives: tuple[str, ...] = Field(min_length=1, max_length=12)
    instructions: tuple[str, ...] = Field(min_length=1, max_length=12)
    follow: bool


class Selector(StrictModel):
    target: Literal["all", "forecast", "orders"]
    operation: Literal["include"]
    argument: str = Field(min_length=1, max_length=240)
    replace: bool


class Goal(StrictModel):
    metric: Literal["gmv_forecast", "average_order_value"]
    depends_on: tuple[int, ...] = Field(max_length=12)


class Proposal(StrictModel):
    policy: Literal["table-scope-v1"]
    revision: str
    request: str
    selectors: tuple[Selector, ...] = Field(min_length=1, max_length=12)
    goals: tuple[Goal, ...] = Field(min_length=1, max_length=12)


class ScopePlanner(Protocol):
    def propose(self, request: ScopeRequest) -> str: ...


def unique(pairs):
    if len(dict(pairs)) != len(pairs):
        raise ValueError("Duplicate key")
    return dict(pairs)


def decode(raw):
    if type(raw) is not str or len(raw.encode()) > 8192:
        raise ValueError("Invalid envelope")
    # Enforce unique keys at every depth before Pydantic decodes JSON arrays.
    json.loads(raw, object_pairs_hook=unique)
    return Proposal.model_validate_json(raw)


class OfflinePlanner:
    """Deterministic mock. Approximate language features; never a trust boundary."""

    def select(self, instruction):
        text = unicodedata.normalize("NFKC", instruction).casefold().strip(" .。?!？！")
        head, argument = re.split(
            r"\b(?:use|consider|keep|include|count|take)\s+|(?:只|仅)(?:核算|算|计入|计|纳入|统计)",
            text, maxsplit=1)
        argument = re.sub(r"\s+(?:and (?:no other.*|nothing else)|alone|exclusively)$", "", argument)
        if re.search(r"forecast|prediction|projection|预测", head):
            target = "forecast"
        elif re.search(r"order|客单|订单|每单", head):
            target = "orders"
        else:
            target = "all"
        return dict(target=target, operation="include", argument=argument.strip(),
                    replace=head.startswith(("instead", "change to", "改为", "改成", "更正为", "换成")))

    def propose(self, request):
        selectors = [self.select(text) for text in request.instructions]
        goals = []
        for title in request.objectives:
            forecast = bool(re.search("forecast|predict|project|预测", title, re.I))
            role = "forecast" if forecast else "orders"
            goals.append(dict(metric="gmv_forecast" if forecast else "average_order_value",
                              depends_on=[i for i, s in enumerate(selectors) if s["target"] in ("all",role)]))
        return json.dumps(dict(policy=request.policy, revision=request.revision,
                               request=canonical_plan_sha256(request), selectors=selectors, goals=goals),
                          ensure_ascii=False)


OFFLINE = OfflinePlanner()
