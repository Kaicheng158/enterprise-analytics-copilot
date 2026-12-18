"""Provider-independent deterministic synthesizer used by PV2-04e tests."""

from __future__ import annotations

from itertools import batched, chain
import re

from .models import (
    ClaimValueReference,
    SynthesisDraftV1,
    SynthesisFailure,
    TrustedClaimV1,
)


class FakeResultSynthesizer:
    """Produce bounded prose from verified calculation references only."""

    def synthesize(self, request, calculations):
        available = [item for item in calculations if item.value is not None]
        limitations = tuple(
            dict.fromkeys(code for calculation in calculations for code in calculation.limitation_codes)
        )
        if not available:
            return SynthesisDraftV1(
                summary=(
                    "No verified numeric result is available for this request."
                    if request.language == "en"
                    else "当前请求没有可用的已验证数值结果。"
                ),
                claims=(
                    TrustedClaimV1(
                        claim_id="action_1",
                        kind="proposed_action",
                        text=(
                            "Review the reported data-quality limitations before continuing."
                            if request.language == "en"
                            else "继续前请先检查已报告的数据质量限制。"
                        ),
                    ),
                ),
                limitations=limitations + ("verified_numeric_result_unavailable",),
            )

        # Prioritize explicitly named ISO periods, then the newest observed dates.
        # Stable ties preserve the tool order, including rankings without dates.
        periods = set(re.findall(r"(?<!\d)\d{4}-\d{2}(?:-\d{2})?(?!\d)", request.question))

        def priority(item):
            day = item.period or ""
            return (day in periods or day[:7] in periods, day)

        available.sort(key=priority, reverse=True)
        claims = []
        zh = request.language == "zh"
        # Six individual findings plus 31 batches cover even the 500-cell policy limit.
        focus = batched(available[:6], 1)
        details = batched(available[6:], 16)
        for items in chain(focus, details):
            refs = tuple(
                ClaimValueReference(
                    calculation_id=c.calculation_id, value=c.value.value, unit=c.value.unit
                )
                for c in items
            )
            if len(items) == 1:
                c = items[0]
                prefix = f"[{c.period}] " if c.period else ""
                # Categories stay in the typed evidence, never interpolated as prose.
                tag = f" ({c.calculation_id})" if len(c.dimensions) > 1 else ""
                text = prefix + c.label + tag + (" 为 " if zh else " is ")
                text += f"{c.value.value} {c.value.unit}" + ("。" if zh else ".")
            else:
                text = "其他数值（按引用顺序）" if zh else "Additional values in reference order"
                text += " · " + ", ".join(f"{r.value} {r.unit}" for r in refs)
                if len(text) > 1000:
                    text = (
                        "其余精确值和单位见本组计算引用。"
                        if zh
                        else "See the linked calculations for exact values and units."
                    )
            if len(text) > 1000:
                raise SynthesisFailure("synthesis_claim_capacity_exceeded")
            claims.append(
                TrustedClaimV1(
                    claim_id=f"fact_{len(claims)+1}",
                    kind="fact",
                    text=text,
                    value_references=refs,
                )
            )
        if len(available) < len(calculations):
            limitations += ("null_values_excluded",)
        summary = (
            "Verified calculation results from the authorized dataset revision."
            if request.language == "en"
            else "已从授权数据修订中验证计算结果。"
        )
        return SynthesisDraftV1(
            summary=summary,
            claims=tuple(claims),
            limitations=limitations,
        )


__all__ = ["FakeResultSynthesizer"]
