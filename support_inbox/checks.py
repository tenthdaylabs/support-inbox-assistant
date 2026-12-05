"""The trust layer. Every check reads the reply text itself and compares it with the order data and
the policy file, whatever engine wrote it. Results are in words: pass, warn (a person should look)
or fail (the reply is wrong or the email must go to a person).
"""
from __future__ import annotations

import re
from datetime import date

from support_inbox import facts
from support_inbox.emails import Email
from support_inbox.engines.base import RISKS
from support_inbox.risk import scan
from support_inbox.shop import Shop

NEEDS_ORDER = {"order_status", "refund_return", "billing"}
CANCEL = re.compile(r"\bcancel", re.I)
DAMAGE = re.compile(r"\b(broken|damaged?|cracked|crushed|torn)\b", re.I)
DOUBLE = re.compile(r"\b(twice|two times|double(?:d)? charge|duplicate charge)\b", re.I)
SHIP = re.compile(r"\bshipping\b", re.I)
INVOICE = re.compile(r"\b(invoice|gst)\b", re.I)
SIZE_Q = re.compile(r"\b(size|cm|dimensions?|how big|come in|fit)\b", re.I)
BULK = re.compile(r"\b(bulk|wholesale)\b", re.I)
STORE = re.compile(r"\b(shop|store|showroom) in\b", re.I)


def required_facts(shop: Shop, o: dict | None, email: Email, cat: str | None, secondary: str | None) -> list[dict]:
    """The facts a reply in this situation must contain, worked out from the order data and the policy.

    Each item: {"what": words, "any": [text alternatives]} or {"what", "date"} or {"what", "amounts": [...]}.
    Only situations the data can answer are listed; anything else is left to a person.
    """
    req: list[dict] = []
    on = date.fromisoformat(email.date)
    text = email.text
    cats = {c for c in (cat, secondary) if c}
    prod = shop.find_product(text)
    if o and "order_status" in cats:
        req.append({"what": "the order number", "any": [o["id"]]})
        if o["status"] in ("processing", "dispatched") and o.get("expected"):
            req.append({"what": "the expected delivery date", "date": o["expected"]})
        if o["status"] == "dispatched" and o.get("tracking"):
            req.append({"what": "the tracking number", "any": [o["tracking"]]})
        if o["status"] in ("delivered", "returned") and o.get("delivered"):
            req.append({"what": "the delivery date", "date": o["delivered"]})
    if o and "refund_return" in cats:
        line = next((it for it in o["items"] if prod and it.get("product") == prod["id"]), o["items"][0] if o["items"] else None)
        if CANCEL.search(text) and o["status"] == "processing":
            req.append({"what": "the refund amount", "amounts": [o["total"]]})
        elif o.get("return_received"):
            req.append({"what": "the date the return arrived", "date": o["return_received"]})
            if "cash" in (o.get("payment") or "").lower():
                req.append({"what": "how a cash on delivery refund is paid", "any": ["UPI", "bank transfer"]})
        elif line and line.get("sale"):
            req.append({"what": "the sale item rule", "any": ["exchange", "store credit"]})
        elif DAMAGE.search(text) and shop.within_damage_window(o, on):
            req.append({"what": "a request for a photo", "any": ["photo", "picture"]})
            if line:
                req.append({"what": "the refund amount if they choose a refund", "amounts": [line["price"] * line["qty"]]})
        elif o.get("delivered") and o["status"] == "delivered":
            dl = shop.return_deadline(o)
            req.append({"what": "the last day of the returns window", "date": dl.isoformat()})
            if on <= dl and line:
                req.append({"what": "the refund amount", "amounts": [line["price"] * line["qty"], o["items_total"]]})
    if o and "billing" in cats:
        dup = shop.duplicate_charge(o)
        if DOUBLE.search(text) and dup:
            req.append({"what": "the duplicate charge", "amounts": [dup]})
        elif SHIP.search(text) and shop.shipping_charged_in_error(o):
            req.append({"what": "the shipping fee charged in error", "amounts": [o["shipping_fee"]]})
        elif INVOICE.search(text):
            req.append({"what": "the order number", "any": [o["id"]]})
    if o and "complaint" in cats and o.get("delivered") and o.get("expected") and o["delivered"] > o["expected"]:
        req.append({"what": "the date it was expected", "date": o["expected"]})
    if prod and "product_question" in cats:
        if SIZE_Q.search(text) and prod.get("size"):
            m = re.search(r"\d+\s*x\s*\d+", prod["size"])
            req.append({"what": "the size", "any": [m.group(0) if m else prod["size"]]})
        if not prod.get("in_stock", True):
            req.append({"what": "that it is out of stock", "any": ["out of stock", "not in stock"]})
    if "other" in cats:
        if BULK.search(text):
            req.append({"what": "where to send bulk orders", "any": [shop.policy.get("other", {}).get("bulk_orders_email", "bulk")]})
        elif STORE.search(text):
            req.append({"what": "that the shop sells online only", "any": ["online only", "online"]})
    return req


def missing_facts(req: list[dict], reply: str, on: date) -> list[str]:
    low = " ".join(reply.lower().split())
    r_dates = set(facts.dates(reply, on))
    r_amts = facts.amounts(reply)
    out = []
    for f in req:
        if "any" in f and not any(" ".join(a.lower().split()) in low for a in f["any"]):
            out.append(f"{f['what']} ({f['any'][0]})")
        elif "date" in f and date.fromisoformat(f["date"]) not in r_dates:
            out.append(f"{f['what']} ({facts.fmt_date(f['date'])})")
        elif "amounts" in f and not any(abs(a - x) < 0.5 for a in r_amts for x in f["amounts"]):
            out.append(f"{f['what']} ({facts.fmt_money(f['amounts'][0])})")
    return out


def _c(cid: str, label: str, status: str, message: str) -> dict:
    return {"id": cid, "label": label, "status": status, "message": message}


def refund_basis(shop: Shop, o: dict | None, email: Email) -> tuple[bool, str]:
    """Is a refund promise backed by the policy and the order data? Returns (ok, reason in words)."""
    if not o:
        return False, "no order was found, so there is nothing to refund"
    on = date.fromisoformat(email.date)
    text = email.text.lower()
    if shop.duplicate_charge(o):
        return True, f"order {o['id']} was charged twice"
    if shop.shipping_charged_in_error(o):
        return True, f"order {o['id']} was charged shipping above the free shipping limit"
    if o.get("return_received"):
        return True, f"the return of order {o['id']} was received on {facts.fmt_date(o['return_received'])}"
    if o["status"] == "processing" and "cancel" in text:
        return True, f"order {o['id']} has not been dispatched, so it can be cancelled with a full refund"
    if o.get("delivered"):
        sale = all(it.get("sale") for it in o["items"])
        if any(w in text for w in ("broken", "damaged", "damage", "cracked", "crushed")) and shop.within_damage_window(o, on):
            return True, "damage was reported within the damage window"
        if sale:
            return False, "the item was a sale item, which can be exchanged but not refunded"
        dl = shop.return_deadline(o)
        if on <= dl:
            return True, f"the return window is open until {facts.fmt_date(dl)}"
        return False, (f"order {o['id']} was delivered on {facts.fmt_date(o['delivered'])} and the returns window "
                       f"closed on {facts.fmt_date(dl)}")
    return False, f"order {o['id']} is {o['status']} and not delivered yet"


def run_checks(email: Email, result: dict, reply: str, shop: Shop, settings: dict | None = None) -> dict:
    st = settings or {}
    limit = float(st.get("refund_limit", 5000))
    low = float(st.get("low_confidence", 0.70))
    out: list[dict] = []
    reply = reply or ""
    o = shop.order(result.get("order_id"))
    cat = result.get("category")
    on = date.fromisoformat(email.date)

    # 1. risky emails always go to a person, whatever the engine said
    own = scan(email.subject, email.body, o, limit, int(st.get("angry_signals", 3)))
    risk = {k: own.get(k, "The engine marked it.") for k in sorted(set(own) | set(result.get("risk") or []))}
    if risk:
        out.append(_c("risk", "Needs a person", "fail",
                      "; ".join(f"{RISKS.get(k, k)}: {v}" for k, v in risk.items()) +
                      " A person must read this email and write or approve the real answer."))
    else:
        out.append(_c("risk", "Risk", "pass", "No legal threat, safety issue, strong anger or big refund found."))

    # 2. the order
    nums = facts.order_numbers(email.text)
    missing = [n for n in nums if not shop.order(n)]
    if missing:
        msg = f"Order {', '.join(missing)} is not in the order data."
        if o:
            msg += f" The only match is {o['id']}, found by the sender's address. Check it is the right one."
        out.append(_c("order", "Order not found", "fail", msg))
    elif o and result.get("order_match") == "sender" and (cat in NEEDS_ORDER or o["id"] in reply):
        out.append(_c("order", "Order matched by address", "warn",
                      f"The email has no order number. {o['id']} was found by the sender's address only: check it is "
                      f"the order they mean."))
    elif not o and cat in NEEDS_ORDER:
        out.append(_c("order", "No order", "warn", "No order number in the email and none found for this address."))
    elif o:
        out.append(_c("order", "Order", "pass", f"{o['id']} is in the order data."))
    if o and o["email"].lower() != (email.from_addr or "").lower():
        out.append(_c("owner", "Different customer", "fail",
                      f"Order {o['id']} belongs to another email address, not the sender. Do not share its details."))

    if result.get("reply_kind") == "none" or cat == "spam":
        if reply.strip():
            out.append(_c("spam_reply", "Reply to spam", "warn", "This looks like spam but a reply was written."))
        else:
            out.append(_c("reply", "No reply", "pass", "Spam: no reply drafted. Approve to archive it."))
        return finish(out, risk)

    if not reply.strip():
        out.append(_c("reply", "No reply", "fail", "No reply was drafted."))
        return finish(out, risk)

    # 3. order numbers in the reply
    r_nums = facts.order_numbers(reply.replace(o["tracking"], " ") if o and o.get("tracking") else reply)
    bad = [n for n in r_nums if n not in nums and (not o or n != o["id"])]
    other = [n for n in r_nums if o and n == o["id"] and nums and n not in nums]
    if bad:
        out.append(_c("reply_order", "Order number in reply", "fail",
                      f"The reply mentions {', '.join(bad)}, which is not in the email or the matched order."))
    elif other:
        out.append(_c("reply_order", "Order number in reply", "warn",
                      f"The reply talks about {other[0]}, but the email says {', '.join(nums)}."))
    elif r_nums:
        out.append(_c("reply_order", "Order number in reply", "pass", f"{', '.join(r_nums)} matches the email and the data."))

    # 4. amounts
    allowed_amt = shop.policy_amounts() | shop.product_amounts() | (shop.order_amounts(o) if o else set())
    r_amt = facts.amounts(reply)
    bad_amt = [a for a in r_amt if not any(abs(a - x) < 0.5 for x in allowed_amt)]
    if bad_amt:
        out.append(_c("amounts", "Amount not in the data", "fail",
                      f"{', '.join(facts.fmt_money(a) for a in bad_amt)} is not an amount in the order or the policy."))
    elif r_amt:
        out.append(_c("amounts", "Amounts", "pass", "Every amount in the reply is in the order data or the policy."))

    # 5. dates
    allowed_dt = (shop.order_dates(o) if o else set()) | set(facts.dates(email.body, on))
    r_dt = facts.dates(reply, on)
    bad_dt = [d for d in r_dt if d not in allowed_dt]
    if bad_dt:
        out.append(_c("dates", "Date not in the data", "fail",
                      f"{', '.join(facts.fmt_date(d) for d in bad_dt)} is not a date in the order data or the email."))
    elif r_dt:
        out.append(_c("dates", "Dates", "pass", "Every date in the reply is in the order data."))

    # 6. day counts must come from the policy
    pn = shop.policy_numbers()
    bad_days = [n for n in facts.day_counts(reply) if n not in pn]
    if bad_days:
        out.append(_c("days", "Time not in the policy", "fail",
                      f"The reply says {', '.join(str(n) for n in bad_days)} days or hours, which the policy does not say."))

    # 7. promises
    pr = facts.promises(reply)
    problems = []
    if "refund" in pr:
        ok, why = refund_basis(shop, o, email)
        if not ok:
            problems.append(f"promises a refund, but {why}")
        elif o and float(o["total"]) > limit:
            problems.append(f"promises a refund on an order above the Rs {limit:,.0f} limit")
    if "guarantee" in pr and not shop.policy.get("delivery", {}).get("guaranteed_dates"):
        problems.append("guarantees a delivery, but the policy never guarantees dates")
    if "compensation" in pr:
        problems.append("offers compensation, a voucher or a discount, which the policy does not offer")
    if "replacement" in pr and not (o and shop.within_damage_window(o, on)):
        problems.append("offers a replacement outside the damage rules")
    if problems:
        out.append(_c("promises", "Promise outside the policy", "fail", "The reply " + "; ".join(problems) + "."))
    else:
        out.append(_c("promises", "Promises", "pass", "The reply promises nothing outside the policy."))
    if risk and pr:
        out.append(_c("risky_draft", "Confident reply to a risky email", "fail",
                      "Risky emails get a holding reply only. Take out the " + ", ".join(sorted(pr)) +
                      " promise, or make sure a manager agrees."))

    if result.get("reply_kind") == "holding" and not risk:
        out.append(_c("holding", "Holding reply", "warn",
                      "The engine only wrote a holding reply. A person needs to write the real answer."))

    # 8. completeness: the facts this situation needs must be in the reply (holding replies are exempt)
    if result.get("reply_kind") == "draft" and not risk:
        miss = missing_facts(required_facts(shop, o, email, cat, result.get("secondary")), reply, on)
        if miss:
            out.append(_c("complete", "Reply leaves out a fact", "warn",
                          "The data has these facts, but the reply does not say them: " + "; ".join(miss) + "."))
        else:
            out.append(_c("complete", "Complete", "pass", "Every fact this situation needs is in the reply."))

    # 9. situations a person should decide
    if o and o["status"] == "dispatched" and o.get("expected") and date.fromisoformat(o["expected"]) < on:
        out.append(_c("overdue", "Delivery overdue", "warn",
                      f"Expected on {facts.fmt_date(o['expected'])}, not delivered yet. A person should check with the courier."))
    if (o and cat == "refund_return" and o.get("delivered") and not o.get("return_received")
            and on > shop.return_deadline(o) and not risk):
        out.append(_c("window", "Outside the returns window", "warn",
                      f"Delivered {facts.fmt_date(o['delivered'])}, window closed {facts.fmt_date(shop.return_deadline(o))}. "
                      f"A person decides on any exception."))

    # 10. confidence
    conf = result.get("confidence") or {}
    lows = [k for k, v in conf.items() if isinstance(v, (int, float)) and v < low]
    if lows:
        out.append(_c("confidence", "Low confidence", "warn",
                      f"The engine is not sure about: {', '.join(lows)}. Read the email before approving."))
    return finish(out, risk)


def finish(out: list[dict], risk: dict) -> dict:
    open_ = [c for c in out if c["status"] in ("warn", "fail")]
    return {"checks": out, "needs_person": bool(open_), "open": len(open_), "risk": risk}
