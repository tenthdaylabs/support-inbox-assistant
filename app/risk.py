"""Spot emails a person must handle: legal threats, safety issues, very angry customers, big refunds.

The checks run this on every email whatever the engine said, so a model that misses a legal
threat still gets the email flagged.
"""
from __future__ import annotations

import re

LEGAL = re.compile(r"\b(lawyer|advocate|legal (?:action|notice)|consumer (?:court|forum|commission|protection)|"
                   r"\bsue\b|sue you|court case|police complaint|file a case|fir\b|cyber ?cell)", re.I)
SAFETY = re.compile(r"\b(spark(?:ed|s|ing)?|electric(?:al)? shock|gave .{0,20}shock|caught fire|on fire|fire hazard|"
                    r"smok(?:e|ing)|burn(?:t|ed|s)?|injur(?:y|ed|ies)|hurt|bleeding|hospital|choking|toxic|"
                    r"poison|allergic reaction|unsafe|dangerous|melt(?:ed|ing))\b", re.I)
ANGRY_WORDS = re.compile(r"\b(ridiculous|pathetic|worst|useless|disgusting|fraud|scam|cheat(?:ed|ers)?|shame(?:ful)?|"
                         r"never (?:buying|buy|again|order)|horrible|terrible|rubbish|nonsense|liars?|bakwas|"
                         r"chor|thieves)\b", re.I)
REFUND_ASK = re.compile(r"\b(refund|money back|paise wapas|return (?:it|them|this)|send (?:it|them) back|wapas)\b", re.I)


def anger_signals(text: str) -> list[str]:
    sig = []
    words = re.findall(r"[A-Za-z]{3,}", text)
    caps = [w for w in words if w.isupper() and w not in {"GST", "COD", "UPI", "SEO", "IST", "INR", "YES"}]
    if len(caps) >= 3:
        sig.append(f"shouting ({len(caps)} words in capitals)")
    bangs = len(re.findall(r"[!?]{3,}", text))
    if bangs:
        sig.append(f"{bangs} run(s) of !!! or ???")
    for m in ANGRY_WORDS.findall(text):
        sig.append(f'"{m.lower()}"')
    return sig


def scan(subject: str, body: str, order: dict | None, refund_limit: float, angry_threshold: int = 3) -> dict:
    """Return {risk key: reason in words}."""
    text = f"{subject}\n{body}"
    out = {}
    m = LEGAL.search(text)
    if m:
        out["legal"] = f'Mentions "{m.group(0)}".'
    m = SAFETY.search(text)
    if m:
        out["safety"] = f'Mentions "{m.group(0)}".'
    sig = anger_signals(text)
    if len(sig) >= angry_threshold:
        out["angry"] = "Anger signals: " + ", ".join(sig[:5]) + "."
    if REFUND_ASK.search(text) and order and float(order.get("total", 0)) > refund_limit:
        out["over_limit"] = (f"Asks for a refund or return on order {order['id']} worth Rs {order['total']:,.0f}, "
                             f"above the limit of Rs {refund_limit:,.0f}.")
    return out
