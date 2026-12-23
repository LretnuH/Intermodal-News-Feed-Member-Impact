"""Member-impact scoring and noise filtering for the IANA Daily Brief.

Both are driven by feeds.yaml: `impact`, `impact_context` and `member_groups`
decide how much a story affects members, and `noise` and `overseas` decide
which stories are dropped before they reach the review page.
"""

from __future__ import annotations

import re
from typing import NamedTuple


def words_pattern(words: list[str] | None) -> re.Pattern | None:
    """Whole-word match for any of the words, with an optional s/es plural.
    Short all-caps words (US, FRA, LA) match in exact case only, so "US"
    doesn't match "tell us"."""
    exact, loose = [], []
    for w in sorted({str(w).strip() for w in words or [] if str(w).strip()}, key=len, reverse=True):
        (exact if w.isupper() and len(w) <= 6 else loose).append(re.escape(w))
    parts = [p for p in (
        "|".join(exact),
        f"(?i:{'|'.join(loose)})" if loose else "",
    ) if p]
    if not parts:
        return None
    return re.compile(rf"(?<!\w)(?:{'|'.join(parts)})(?:s|es)?(?!\w)")


def _found(pattern: re.Pattern | None, text: str) -> bool:
    return bool(pattern and text and pattern.search(text))


class Impact(NamedTuple):
    score: float
    categories: list[str]
    groups: list[str]


class ImpactScorer:
    """Adds up the weights of the impact categories a story matches: full
    weight for a match in a headline, half for one only in a summary. The
    total is multiplied by the highest weight among the member groups the
    story affects (1 when it names none)."""

    def __init__(self, config: dict):
        shared = config.get("impact_context")
        self.categories = [
            {
                "name": c["name"],
                "weight": float(c.get("weight", 1)),
                "pattern": words_pattern(c.get("keywords")),
                "needs": words_pattern(c.get("needs") or shared),
                "unless": words_pattern(c.get("unless")),
            }
            for c in config.get("impact") or []
        ]
        self.groups = [
            {
                "name": g["name"],
                "weight": float(g.get("weight", 1)),
                "pattern": words_pattern(g.get("keywords")),
            }
            for g in config.get("member_groups") or []
        ]

    def score(self, headlines: str, summaries: str) -> Impact:
        text = f"{headlines} {summaries}"
        total, names = 0.0, []
        for c in self.categories:
            if c["needs"] and not _found(c["needs"], text):
                continue
            if _found(c["unless"], text):
                continue
            if _found(c["pattern"], headlines):
                share = 1.0
            elif _found(c["pattern"], summaries):
                share = 0.5
            else:
                continue
            total += c["weight"] * share
            names.append(c["name"])
        groups = [g for g in self.groups if _found(g["pattern"], text)]
        multiplier = max((g["weight"] for g in groups), default=1.0)
        return Impact(total * multiplier, names, [g["name"] for g in groups])


class NoiseFilter:
    """Says why a story should be dropped, or None to keep it."""

    def __init__(self, config: dict):
        self.rules = [
            {
                "name": r["name"],
                "pattern": words_pattern(r.get("keywords")),
                "unless": words_pattern(r.get("unless")),
            }
            for r in config.get("noise") or []
        ]
        overseas = config.get("overseas") or {}
        self.places = words_pattern(overseas.get("places"))
        self.outlets = {o.lower() for o in overseas.get("outlets") or []}
        self.keep_if = words_pattern(overseas.get("keep_if"))

    def reason(self, title: str, summary: str, outlet: str = "") -> str | None:
        # Headline only: a summary can mention a crash or a stock price in passing.
        for r in self.rules:
            if _found(r["pattern"], title) and not _found(r["unless"], title):
                return r["name"]
        text = f"{title} {summary}"
        overseas = _found(self.places, text) or outlet.lower() in self.outlets
        if overseas and not _found(self.keep_if, text):
            return "Overseas"
        return None
