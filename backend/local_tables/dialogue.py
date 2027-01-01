"""Local, typed memory for signed turns. No prompts or row values cross the model boundary."""
from dataclasses import dataclass
import re

from .reader import Stop, check


# Resolve demonstratives only within the appropriate tool domain. A
# method never has a product referent and vice versa. A bare noun or an
# identifier following the noun must still pass through the entity binder.
_REFERENTS = {
    "method": r"choice|selection|recommendation|approach|strategy|method|model",
    "item": r"product|item|sku",
}


def reference(kind):
    return (r"\b(?:this|that|your|the (?:above|previous|recommended|selected|chosen))\s+"
            rf"(?:{_REFERENTS[kind]})\b")


# One-valued scope references can be resolved across tools. They are not
# a request for a new breakdown or permission to choose the highest group.
_CONTEXT_AXIS = re.compile(
    r"(?:在|只看|仍看|沿用|针对|对于|就)?(?:该|这个|那个|同一|上个|刚才的)(?:市场|地区|区域|国家)(?:里|内|中)?|"
    r"\b(?:(?:in|for|within|across)\s+)?(?:this|that|the same|the previous)\s+"
    r"(?:market|region|country)\b", re.I)


def inherited_market(text, filters):
    hit = _CONTEXT_AXIS.search(text)
    if not hit:
        return text, False
    group = filters.get("group", ())
    check(len(group) == 2 and group[0] == "include" and not _CONTEXT_AXIS.search(text, hit.end()), "live_filter")
    before, after = text[:hit.start()], text[hit.end():]
    check(not re.search(r"(?:不|排除|去掉|除了|\b(?:outside|except|without|not|exclude))\s*$", before, re.I)
          and not re.match(r"^\s*(?:以外|之外|除外|和|与|或|\b(?:and|or)\b)", after, re.I), "live_filter")
    return before + " " + after, True


@dataclass(frozen=True)
class Dialogue:
    """A subject, an amount definition and a tool are independent dimensions.

    Construct only from the report whose signature the route checked. Never
    populate this object from model output, the last opened tab or client state.
    """
    source: str
    amount: str | None
    filters: tuple
    dimension: str | None

    @classmethod
    def recover(cls, report):
        from .forecast_guidance import is_guidance

        parent = report or {}
        ctx = parent.get("context", {})
        focus = parent.get("focus") or {}
        kind = "method" if is_guidance(parent) else parent.get("topic", "start")
        metric = ctx.get("metric") if kind == "method" else focus.get("metric")
        if metric not in ("net", "gross", "sales"):
            metric = ctx.get("amount_basis")
        check(metric in (None, "net", "gross", "sales"), "live_context")
        rules = tuple((k, tuple(v)) for k, v in ctx.get("filters", {}).items())
        return cls(kind, metric, rules, focus.get("by"))

    def scope(self):
        return {key: list(value) for key, value in self.filters}

    def binding_parent(self, prior):
        # A method leaderboard is not an entity list. Transfer only the
        # authorized predicates, never a surrogate leader or a model receipt.
        if self.source == "method":
            return dict(context=dict(filters=self.scope()), panels=[])
        return prior

    def reviews_choice(self, question):
        """Critique refers to a selection. A value request selects its rows."""
        from .decision import RISK, WHY, criteria
        from .product_inquiry import LOSS
        return (self.dimension == "item" and (RISK.search(question) or WHY.search(question))
                and not (criteria(question) or LOSS.search(question)))

    def validation_followup(self, text, prior):
        """Explain a verified evaluation without inventing a new score."""
        from .decision import DIMS, UNSUPPORTED, criteria
        from .forecast_guidance import _EXECUTE, _HORIZONS, _MODELS, _VALIDATE
        if self.source != "method" or not _VALIDATE.search(text):
            return None
        if (criteria(text) or UNSUPPORTED.search(text) or _EXECUTE.search(text)
                or any(re.search(pattern, text, re.I) for pattern in DIMS.values())
                or any(rx.search(text) for rx in _HORIZONS.values()) or _MODELS.search(text)):
            raise Stop("live_method")
        return dict(prior["context"]["forecast_guidance"], question="test", named=[])

    def sales(self, available):
        # Raw positive/negative transactions share one default throughout
        # Studio. A reported sales figure is never inferred to be net.
        if self.amount:
            return self.amount
        if "sales" in available:
            return "sales"
        if "net" in available:
            return "net"
        return "gross" if "gross" in available else "sales"

    def remember(self, report):
        metric = report["focus"]["metric"]
        basis = metric if metric in ("net", "gross", "sales") else self.amount
        if basis:
            report["context"]["amount_basis"] = basis
        if self.source == "method":
            report["focus"]["followup"] = True

    def advice(self, result, intent):
        from .forecast_guidance import build_guidance

        available = {p["metric"] for p in result["panels"]}
        basis = intent["metric"]
        if basis == "sales":
            basis = self.sales(available)
        return build_guidance(result, dict(intent, metric=basis))
