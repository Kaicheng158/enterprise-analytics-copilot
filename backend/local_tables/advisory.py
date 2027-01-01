"""Scope boundary shared by direct and provider-enabled Studio requests."""
import re

from .decision_scope import PERIOD, PREFIX, bind, describe
from .forecast_guidance import is_guidance, is_method_question, method_intent, validation_steps
from .reader import Stop, check
from .dialogue import Dialogue


def method_advice(result, text, prior, rescope):
    """Only use the same signed branch. Recalculate subsets before scoring."""
    previous = is_guidance(prior)
    frame = Dialogue.recover(prior)
    rules = frame.scope()
    intent = method_intent(text, prior)
    if intent is None:
        # Only consume known filters. A method table is never a ranked list
        # of products, even when a later question says "exclude the leader".
        method = is_method_question(text)
        if not method and not previous:
            return None
        parent = frame.binding_parent(prior)
        # In a forecast question a named year can be the target horizon.
        # Only bind it as input history when it is explicitly a selection.
        date = PERIOD.search(text)
        if date and method and not PREFIX.search(text[:date.start()]):
            raise Stop("live_method")
        bound, changed, question = bind(result, text, parent)
        if previous and changed and re.fullmatch(r"[\s,，.。?？!！]*(?:呢|怎么样)?[\s,，.。?？!！]*", question):
            intent = dict(prior["context"]["forecast_guidance"], question="choice", named=[])
        elif changed:
            intent = method_intent(question, prior)
        if intent is None and previous and len(question) <= 240 and "\n" not in question:
            follow = frame.validation_followup(question, prior)
            if follow:
                # Explain the verified parent, keeping exactly its evidence
                # and horizon. Never reuse it to measure a changed scope.
                check(not changed and follow["metric"] == prior["context"]["metric"], "live_method")
                fields = ("guidance", "topic", "currency", "sources", "rows", "links", "issues",
                          "guide_scope", "resume_items", "panels")
                reply = {key: prior[key] for key in fields if key in prior}
                reply["context"] = dict(prior["context"], forecast_guidance=follow)
                reply["insights"] = [validation_steps(), *prior["insights"][1:]]
                return reply
        if intent is None:
            if method:
                raise Stop("live_method")
            # The comparison executor rebinds the entire question against
            # the same signed frame. Do not dispatch it as a fresh request.
            return None
        rules = bound
    if prior and not previous:
        check(prior.get("topic") == "comparison" and not prior["context"].get("restricted")
              and not (prior.get("focus") or {}).get("pulse"), "live_method")
    if not rules:
        return frame.advice(result, intent)
    check(rescope is not None, "live_method")
    try:
        scoped = rescope(rules)
    except Stop as exc:
        if str(exc) == "selection":
            raise Stop("live_filter") from None
        raise
    check(0 < scoped.get("rows", 0) <= result["rows"], "live_filter")
    advice = frame.advice(scoped, intent)
    en, zh = describe(rules)
    advice["insights"].insert(1, [f"Filters · {en}", f"筛选条件 · {zh}"])
    advice["guide_scope"] = [en, zh]
    advice["context"]["filters"] = rules
    return advice
