"""Glue between the daily decision and the veto agent."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace

from quantara.agents.veto import Reviewer, TradeCandidate, review_candidates
from quantara.pipeline.decision import Decision

ContextFn = Callable[[str], dict]


def make_decision_reviewer(
    reviewer: Reviewer,
    context_fn: ContextFn | None = None,
    fail_open: bool = True,
) -> Callable[[Decision], tuple[Decision, dict[str, str]]]:
    """Wrap a reviewer so it can be passed to `run_daily(reviewer=...)`.

    Returns (decision with vetoed names removed, {symbol: reason}). Remaining weights are
    unchanged, so vetoed capital stays in cash. Nothing can be added or resized.
    """

    def review(decision: Decision) -> tuple[Decision, dict[str, str]]:
        candidates = [
            TradeCandidate(
                symbol=s,
                weight=w,
                model_score=decision.scores.get(s, 0.0),
                **(context_fn(s) if context_fn else {}),
            )
            for s, w in decision.targets.items()
        ]
        result = review_candidates(candidates, reviewer, fail_open=fail_open)
        kept = {s: w for s, w in decision.targets.items() if s in set(result.approved)}
        return replace(decision, targets=kept), result.vetoed

    return review
