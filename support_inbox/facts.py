"""Pull checkable facts out of free text: order numbers, money amounts, dates, day counts and promises.

Used on the customer's email (to fill the details) and on the drafted reply (so the checks can
compare every fact in the reply with the order data and the policy file).
"""
from __future__ import annotations

import re
from datetime import date, timedelta

ORDER_RE = re.compile(r"\bTL[\s-]?(\d{4})\b", re.I)
ORDER_FMT = "TL-{}"


def set_order_prefix(prefix: str = "TL-") -> None:
    """Order numbers look like <prefix><digits>, for example TL-1042 or #1042. The separator is optional in emails."""
    global ORDER_RE, ORDER_FMT
    prefix = prefix or ""
    letters = re.sub(r"[^A-Za-z]", "", prefix)
    sep = "-" if prefix.endswith("-") else ""
    if letters:
        ORDER_RE = re.compile(rf"\b{re.escape(letters)}[\s-]?(\d{{3,10}})\b", re.I)
        ORDER_FMT = letters.upper() + sep + "{}"
    else:
        ORDER_RE = re.compile(r"(?:#|\border (?:no\.?|number|id)?\s*#?)\s?(\d{3,10})\b", re.I)
        ORDER_FMT = prefix + "{}"
AMOUNT_RE = re.compile(r"(?:₹|\bRs\.?|\bINR)\s?(\d{1,3}(?:,\d{2,3})+|\d+)(?:\.(\d{1,2}))?", re.I)
MONTHS = {m: i for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}
_MON = r"(jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\.?"
DATE_PATTERNS = [
    (re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b"), "ymd"),
    (re.compile(r"\b(\d{1,2})(?:st|nd|rd|th)?\s+(?:of\s+)?" + _MON + r"(?:,?\s+(\d{4}))?", re.I), "dmy"),
    (re.compile(r"\b" + _MON + r"\s+(\d{1,2})(?:st|nd|rd|th)?(?:,?\s+(\d{4}))?\b", re.I), "mdy"),
    (re.compile(r"\b(\d{1,2})/(\d{1,2})/(\d{4})\b"), "dmy_num"),
]
DAYS_RE = re.compile(r"\b(\d{1,3})(?:\s*(?:to|-|–|or)\s*(\d{1,3}))?\s+(business\s+|working\s+)?(days?|hours?)\b", re.I)
WORD_NUM = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10}


def order_numbers(text: str) -> list[str]:
    seen = []
    for m in ORDER_RE.finditer(text or ""):
        n = ORDER_FMT.format(m.group(1))
        if n not in seen:
            seen.append(n)
    return seen


def amounts(text: str) -> list[float]:
    out = []
    for m in AMOUNT_RE.finditer(text or ""):
        v = float(m.group(1).replace(",", "") + ("." + m.group(2) if m.group(2) else ""))
        out.append(v)
    return out


def _mk(y: int, mo: int, d: int) -> date | None:
    try:
        return date(y, mo, d)
    except ValueError:
        return None


def dates(text: str, ref: date | None = None) -> list[date]:
    """Dates written in the text. A date without a year takes the year that puts it nearest to ref."""
    ref = ref or date.today()
    found: list[tuple[int, date]] = []
    taken: list[tuple[int, int]] = []
    for rx, kind in DATE_PATTERNS:
        for m in rx.finditer(text or ""):
            if any(a <= m.start() < b for a, b in taken):
                continue
            g = m.groups()
            if kind == "ymd":
                d = _mk(int(g[0]), int(g[1]), int(g[2]))
            elif kind == "dmy_num":
                d = _mk(int(g[2]), int(g[1]), int(g[0]))
            else:
                day, mon, yr = (g[0], g[1], g[2]) if kind == "dmy" else (g[1], g[0], g[2])
                mo = MONTHS[mon[:3].lower()]
                if yr:
                    d = _mk(int(yr), mo, int(day))
                else:
                    cands = [c for c in (_mk(ref.year - 1, mo, int(day)), _mk(ref.year, mo, int(day)),
                                         _mk(ref.year + 1, mo, int(day))) if c]
                    d = min(cands, key=lambda c: abs((c - ref).days)) if cands else None
            if d:
                found.append((m.start(), d))
                taken.append((m.start(), m.end()))
    return [d for _, d in sorted(found, key=lambda x: x[0])]


WEEKDAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
REL_RE = re.compile(r"\b(yesterday|(?:(\d+|one|two|three|four|five|six|seven|eight|nine|ten|a)\s+(days?|weeks?)\s+ago)|"
                    r"(?:(?:on|last)\s+(monday|tuesday|wednesday|thursday|friday|saturday|sunday)))\b", re.I)


def relative_dates(text: str, ref: date) -> list[date]:
    """Dates written relative to the day the email was sent: yesterday, 3 days ago, two weeks ago, on Monday."""
    out = []
    for m in REL_RE.finditer(text or ""):
        w = m.group(0).lower()
        if w == "yesterday":
            out.append(ref - timedelta(days=1))
        elif m.group(2):
            n = 1 if m.group(2).lower() == "a" else int(WORD_NUM.get(m.group(2).lower(), m.group(2)))
            out.append(ref - timedelta(days=n * (7 if m.group(3).lower().startswith("week") else 1)))
        elif m.group(4):
            back = (ref.weekday() - WEEKDAYS.index(m.group(4).lower())) % 7 or 7
            out.append(ref - timedelta(days=back))
    return out


def day_counts(text: str) -> list[int]:
    """Numbers used as 'N days' or 'N to M business days' or 'N hours'."""
    t = text or ""
    for w, n in WORD_NUM.items():
        t = re.sub(rf"\b{w}\b(?=\s+(?:business\s+|working\s+)?(?:days?|hours?)\b)", str(n), t, flags=re.I)
    out = []
    for m in DAYS_RE.finditer(t):
        out.append(int(m.group(1)))
        if m.group(2):
            out.append(int(m.group(2)))
    return out


def fmt_date(d: date | str | None) -> str:
    if d is None:
        return ""
    if isinstance(d, str):
        d = date.fromisoformat(d)
    return f"{d.day} {d.strftime('%b')} {d.year}"


def fmt_money(v: float) -> str:
    v = float(v)
    s = f"{v:,.2f}".rstrip("0").rstrip(".")
    # Indian grouping for amounts of a lakh or more
    if v >= 100000:
        whole = str(int(v))
        head, tail = whole[:-3], whole[-3:]
        head = re.sub(r"(\d)(?=(\d{2})+$)", r"\1,", head)
        s = f"{head},{tail}"
    return f"Rs {s}"


def add_days(d: str | date, n: int) -> date:
    if isinstance(d, str):
        d = date.fromisoformat(d)
    return d + timedelta(days=n)


# ------------------------------------------------------------------ promises
# Each promise kind has positive patterns. A sentence that negates it ("cannot guarantee",
# "not able to offer a refund") does not count as a promise.

NEGATION = re.compile(r"\b(not|cannot|can't|can not|unable|no longer|isn't|is not|won't|never|outside)\b", re.I)
PROMISES = {
    "refund": re.compile(r"\b(refund (?:of|will|is being|has been|goes|reaches)|(?:will|we'll|we will|I will|I'll|can|we can)"
                         r"\s+(?:\w+\s+)?(?:refund|process (?:a|the|your) refund|issue (?:a|the|your) refund|return your money)"
                         r"|full refund|money back|refunded)\b", re.I),
    "replacement": re.compile(r"\b(free replacement|(?:will|we'll|can) (?:send|ship) (?:you )?(?:a )?(?:new|replacement))\b", re.I),
    "guarantee": re.compile(r"\b(guarantee[ds]?|definitely (?:arrive|reach|deliver)|will (?:surely|certainly) "
                            r"(?:arrive|reach)|promise (?:it|that it) will)\b", re.I),
    "compensation": re.compile(r"\b(compensation|compensate|voucher|discount code|coupon|free gift|goodwill credit)\b", re.I),
}


def sentences(text: str) -> list[str]:
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n+", text or "") if s.strip()]


def promises(text: str) -> dict[str, list[str]]:
    """Promise kind -> sentences that make it. A match with a negation just before it
    ("cannot guarantee", "is not refunded", "not able to offer a refund") does not count."""
    out: dict[str, list[str]] = {}
    for s in sentences(text):
        for kind, rx in PROMISES.items():
            for m in rx.finditer(s):
                if not NEGATION.search(s[max(0, m.start() - 30):m.start()]):
                    out.setdefault(kind, []).append(s)
                    break
    return out
