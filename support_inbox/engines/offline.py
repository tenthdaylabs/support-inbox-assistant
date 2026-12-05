"""Offline engine: keywords, patterns and reply templates. No key, no network, no cost.

Sorting: each category has weighted keyword patterns; the highest score wins and a second category
with a strong score is answered too. Details come from the From line, the signature and patterns.
Replies are templates filled only with facts from the policy file and the order the code looked up.
"""
from __future__ import annotations

import re
import time
from datetime import date

from support_inbox import facts
from support_inbox.emails import Email
from support_inbox.engines.base import Engine, Result, match_order
from support_inbox.risk import scan

# (pattern, weight). Hindi words are written the way people type them in Latin letters.
RULES: dict[str, list[tuple[str, float]]] = {
    "order_status": [
        (r"where is (?:my|the)", 3), (r"\bstatus\b", 2), (r"\btrack(?:ing)?\b", 1.5), (r"\bshipped\b", 2),
        (r"\bdispatch(?:ed)?\b", 1.5), (r"when will (?:it|they|my)", 2), (r"\barrive\b", 1), (r"\breach (?:me|us)\b", 1.5),
        (r"not (?:yet )?(?:received|arrived)", 2), (r"\bupdate\b", 1), (r"\bnahi aaya\b", 3), (r"\bkab tak\b", 2),
        (r"\baayega\b", 2), (r"\bparcel\b", 1), (r"\bby \d{1,2} (?:dec|jan|nov)", 1.5), (r"\bguarantee\b", 1),
        (r"\bkab aayega\b", 2), (r"\bdelivery date\b", 1.5),
    ],
    "refund_return": [
        (r"\brefund\b", 3), (r"\breturn(?:ed|ing)?\b", 2.5), (r"money back", 3), (r"\bcancel\b", 3),
        (r"\bexchange\b", 2), (r"\bsend (?:it|them) back\b", 3), (r"\bbroken\b", 2.5), (r"\bdamaged?\b", 2.5),
        (r"\bwrong size\b", 2), (r"\bwapas\b", 3), (r"\bpaise\b", 1), (r"\breplacement\b", 1.5),
    ],
    "complaint": [
        (r"\blate\b", 2), (r"\bdisappoint", 2), (r"\bunhappy\b", 2), (r"\bcomplain", 2), (r"\bpoor\b", 1.5),
        (r"\bworst\b", 2), (r"\bpathetic\b", 2), (r"\buseless\b", 2), (r"\bdelay(?:ed)?\b", 1.5),
        (r"nobody (?:told|answered|replies)", 2), (r"\bsheds?\b", 1.5), (r"\bdangerous\b", 2), (r"\bshock\b", 2),
        (r"\bspark", 2), (r"\bconsumer court\b", 2), (r"\blegal\b", 1.5), (r"keep customers informed", 1.5),
        (r"\bpeeling\b", 1),
    ],
    "billing": [
        (r"\binvoice\b", 3), (r"\bgst\b", 3), (r"\bcharged?\b", 2.5), (r"\btwice\b", 2), (r"\bstatement\b", 1.5),
        (r"\bbill(?:ed|ing)?\b", 2), (r"\bpayment\b", 1.5), (r"\bdouble\b", 1.5), (r"\bshipping charge", 2),
    ],
    "product_question": [
        (r"\bmachine washable\b", 3), (r"\bwashable\b", 2), (r"what size", 2.5), (r"\bdimensions?\b", 2),
        (r"\bcome in\b", 2), (r"\bavailable\b", 1.5), (r"\bin stock\b", 2.5), (r"\bback in stock\b", 3),
        (r"\bmaterial\b", 1.5), (r"\bcolou?rs? (?:options|available)\b", 2), (r"\bthinking of buying\b", 2),
        (r"\bis (?:the|it) \w+ (?:made|washable)\b", 1.5),
    ],
    "other": [
        (r"\bthank(?:s| you)\b.{0,20}!", 1.5), (r"\bbeautiful\b", 1.5), (r"\bwholesale\b", 3), (r"\bbulk\b", 3),
        (r"\b(?:shop|store) in\b", 3), (r"\bsee the\b", 1), (r"\bsupply\b", 1.5), (r"just wanted to say", 2),
    ],
    "spam": [
        (r"\bseo\b", 3), (r"\bbacklinks?\b", 3), (r"\bunsubscribe\b", 2.5), (r"\brank(?:ing)?\b", 1.5),
        (r"dear business owner", 3), (r"\b\d{2}% off\b", 1.5), (r"\breply yes\b", 2), (r"\bcrypto\b", 3),
        (r"\blottery\b", 3), (r"\bwinner\b", 2), (r"\bguest post\b", 3),
    ],
}
COMPILED = {k: [(re.compile(p, re.I), w) for p, w in v] for k, v in RULES.items()}
PRIORITY = ["spam", "refund_return", "billing", "order_status", "complaint", "product_question", "other"]

DEADLINE = re.compile(r"\b(urgent|asap|jaldi|wedding|function|by \d{1,2}(?:st|nd|rd|th)? (?:of )?[a-z]{3,9}|"
                      r"need it (?:by|before))\b", re.I)
CANCEL = re.compile(r"\bcancel", re.I)
DAMAGE = re.compile(r"\b(broken|damaged?|cracked|crushed|torn)\b", re.I)
INVOICE = re.compile(r"\b(invoice|gst)\b", re.I)
DOUBLE = re.compile(r"\b(charged (?:me )?(?:twice|two times|double)|(?:twice|two times) for (?:order|my order)|"
                    r"double(?:d)? charge|duplicate charge|two times)\b", re.I)
SHIP_CHARGE = re.compile(r"\bshipping\b.{0,40}\b(charge|charged|free)\b|\bcharged\b.{0,30}\bshipping\b", re.I)
BULK = re.compile(r"\b(bulk|wholesale)\b", re.I)
STORE = re.compile(r"\b(shop|store|showroom) in\b", re.I)
THANKS = re.compile(r"\b(thank you|thanks|beautiful|lovely|love it)\b", re.I)
SIGNOFF = re.compile(r"^(?:thanks|thank you|regards|best|cheers|warm regards|kind regards|sincerely)[,!.]*\s*$", re.I)


def score(text: str) -> dict[str, float]:
    return {k: sum(w for rx, w in pats if rx.search(text)) for k, pats in COMPILED.items()}


def customer_name(email: Email) -> str | None:
    if email.from_name:
        return email.from_name
    lines = [l.strip() for l in email.body.split("\n") if l.strip()]
    for i, l in enumerate(lines):
        if SIGNOFF.match(l) and i + 1 < len(lines):
            return lines[i + 1].strip("-– ").strip()
    if lines:
        last = lines[-1].strip("-– ").strip()
        if 1 <= len(last.split()) <= 3 and len(last) <= 30 and not last.endswith((".", "?", "!")):
            return last
    return None


class OfflineEngine(Engine):
    name = "offline"
    label = "offline"

    def process(self, email: Email) -> Result:
        t0 = time.perf_counter()
        text = email.text
        sc = score(text)
        ranked = sorted(sc.items(), key=lambda kv: (-kv[1], PRIORITY.index(kv[0])))
        cat, top = ranked[0]
        second, s2 = ranked[1]
        notes = []
        if top == 0:
            cat = "other"
            notes.append("No category keyword matched.")
        secondary = second if s2 >= 2 and cat != "spam" and second in ("order_status", "product_question") else None
        # When it is mostly anger about a late or broken delivery, the complaint is the main point.
        if cat == "order_status" and sc["complaint"] >= sc["order_status"]:
            cat, secondary = "complaint", None

        order, how, nums = match_order(email, self.shop)
        prod = self.shop.find_product(text)
        amts = facts.amounts(email.body)
        dts = facts.dates(email.body, date.fromisoformat(email.date)) or \
            facts.relative_dates(email.body, date.fromisoformat(email.date))
        details = {
            "customer_name": customer_name(email),
            "order_number": nums[0] if nums else None,
            "product": prod["name"] if prod else None,
            "amount": amts[0] if amts else None,
            "date": dts[0].isoformat() if dts else None,
        }
        ck = self.config.get("checks", {})
        risk = scan(email.subject, email.body, order, float(ck.get("refund_limit", 5000)), int(ck.get("angry_signals", 3)))

        if cat == "spam":
            urgency = "low"
        elif {"legal", "safety", "angry"} & set(risk):
            urgency = "high"
        elif DEADLINE.search(text) or DOUBLE.search(text):
            urgency = "high"
        elif order and order.get("status") == "dispatched" and order.get("expected") and \
                date.fromisoformat(order["expected"]) < date.fromisoformat(email.date):
            urgency = "high"
        elif cat in ("other", "product_question"):
            urgency = "low"
        else:
            urgency = "normal"

        margin = (top - s2) / top if top else 0
        conf_cat = 0.4 if top == 0 else min(0.95, 0.55 + 0.4 * margin + 0.05 * min(top, 4))
        if secondary:  # two questions: the close second score is expected, both get answered
            conf_cat = max(conf_cat, 0.75)
        reply_kind = "none" if cat == "spam" else ("holding" if risk else "draft")
        if reply_kind == "none":
            reply = ""
        elif reply_kind == "holding":
            reply = self.holding_reply(email, details, risk, prod)
        else:
            reply, rconf, rnotes = self.draft(email, cat, secondary, order, how, nums, prod, details)
            notes += rnotes
        conf_reply = 0.9 if reply_kind != "draft" else rconf
        oid = order["id"] if order else None
        return Result(category=cat, urgency=urgency, details=details, reply=reply, reply_kind=reply_kind,
                      engine="offline", secondary=secondary, risk=sorted(risk), order_id=oid, order_match=how,
                      confidence={"category": round(conf_cat, 2), "urgency": 0.8, "details": 0.8,
                                  "reply": round(conf_reply, 2)},
                      notes=notes, seconds=time.perf_counter() - t0)

    # ------------------------------------------------------------------ replies

    def _hours(self) -> str:
        return self.shop.policy["shop"]["contact_hours"]

    def _wrap(self, name: str | None, paras: list[str], holding: bool = False, opening: str | None = None) -> str:
        first = (name or "").split()[0] if name else ""
        hi = f"Hi {first}," if first else "Hello,"
        if opening:
            paras = [opening, *paras]
        sig = self.shop.policy["shop"]["signature"]
        end = (f"We answer {self._hours()}." if holding else
               f"If anything is unclear, just reply to this email. We answer {self._hours()}.")
        return "\n\n".join([hi, *paras, end, f"Warm regards,\n{sig}"])

    def holding_reply(self, email: Email, details: dict, risk: dict, prod: dict | None, opening: str | None = None) -> str:
        paras = [opening or "Thank you for writing to us, and I am sorry for the trouble this has caused."]
        if "safety" in risk:
            what = f"the {prod['name'].lower()}" if prod else "the product"
            paras.append(f"For your safety, please stop using {what} and keep it unplugged and away from children "
                         f"until we get back to you.")
        paras.append("A person from our team will read your message carefully and reply to you personally.")
        return self._wrap(details.get("customer_name"), paras, holding=True)

    def draft(self, email: Email, cat: str, secondary: str | None, order: dict | None, how: str, nums: list[str],
              prod: dict | None, details: dict, opening: str | None = None) -> tuple[str, float, list[str]]:
        paras, notes, conf = [], [], 0.85
        on = date.fromisoformat(email.date)
        missing = [n for n in nums if not self.shop.order(n)]
        if missing:
            paras.append(f"I could not find an order with the number {missing[0]}.")
            conf = 0.5
            if order:
                paras.append(f"I can see order {order['id']} under this email address, placed on "
                             f"{facts.fmt_date(order['placed'])}. If that is the one you mean, here is where it stands.")
            else:
                paras.append("Could you check the number on your order confirmation email and send it to me?")
        elif how == "sender" and order and ({cat, secondary} & {"order_status", "refund_return", "billing", "complaint"}):
            paras.append(f"I found order {order['id']} under this email address.")
            conf = 0.65
        for c in [cat] + ([secondary] if secondary else []):
            if c in ("order_status", "refund_return", "billing", "complaint") and not order:
                paras.append("Could you send me your order number? It is in your order confirmation email.")
                conf = min(conf, 0.5)
                continue
            fn = getattr(self, f"_p_{c}", None)
            if fn:
                p = fn(email, order, prod, on)
                if p:
                    paras.append(p)
        if len(paras) == 0 or (cat == "other" and not paras):
            paras.append("Thank you for writing to us. A person from our team will reply to you.")
            conf = 0.5
        return self._wrap(details.get("customer_name"), paras, opening=opening), conf, notes

    # one paragraph per category

    def _p_order_status(self, email, o, prod, on) -> str:
        oid = o["id"]
        pol = self.shop.policy["delivery"]
        if o["status"] == "processing":
            s = (f"Order {oid} is being packed and has not been dispatched yet. The expected delivery date is "
                 f"{facts.fmt_date(o['expected'])}.")
        elif o["status"] == "dispatched":
            s = (f"Order {oid} was dispatched on {facts.fmt_date(o['dispatched'])} with {o['courier']}, tracking number "
                 f"{o['tracking']}.")
            exp = date.fromisoformat(o["expected"])
            if exp < on:
                s += (f" It was expected on {facts.fmt_date(exp)} and has not reached you yet. I am sorry about the "
                      f"delay. A person from our team will check with the courier and write to you.")
            else:
                s += f" The expected delivery date is {facts.fmt_date(exp)}."
        elif o["status"] in ("delivered", "returned"):
            s = f"Order {oid} shows as delivered on {facts.fmt_date(o['delivered'])}."
        else:
            s = f"Order {oid} has the status: {o['status']}."
        if re.search(r"guarantee|by \d{1,2}|need it|wedding", email.text, re.I):
            s += (" I am sorry, but we cannot guarantee a delivery date.")
            if o["status"] == "processing":
                s += (f" If you would like it sooner, express delivery costs {facts.fmt_money(pol['express_fee'])} and "
                      f"arrives {pol['express_days_min']} to {pol['express_days_max']} business days after dispatch.")
        return s

    def _p_refund_return(self, email, o, prod, on) -> str:
        pol = self.shop.policy
        r = pol["returns"]
        oid = o["id"]
        if CANCEL.search(email.text):
            if o["status"] == "processing":
                return (f"Order {oid} has not been dispatched yet, so it can be cancelled with a full refund of "
                        f"{facts.fmt_money(o['total'])}. The refund reaches your original payment method within "
                        f"{r['refund_days_min']} to {r['refund_days_max']} business days after we cancel it.")
            return pol["cancellation"]["after_dispatch"]
        if o["status"] == "returned" or o.get("return_received"):
            if "cash" in o["payment"].lower():
                return (f"We received your return of order {oid} on {facts.fmt_date(o['return_received'])}. For cash on "
                        f"delivery orders we pay the refund by bank transfer or UPI within "
                        f"{pol['billing']['cod_refund_days']} business days after the return reaches us. Please reply "
                        f"with the UPI id or bank account where you would like it.")
            return (f"We received your return of order {oid} on {facts.fmt_date(o['return_received'])}. The refund "
                    f"reaches your original payment method within {r['refund_days_min']} to {r['refund_days_max']} "
                    f"business days.")
        item = next((it for it in o["items"] if prod and it["product"] == prod["id"]), o["items"][0])
        if item.get("sale"):
            return f"The {item['name'].lower()} was a sale item. {r['sale_items']}"
        if DAMAGE.search(email.text):
            if self.shop.within_damage_window(o, on):
                d = pol["damaged"]
                return (f"I am sorry it arrived damaged. Please reply with a photo of the damage and the box. You can "
                        f"then choose {d['remedy']}: a full refund would be {facts.fmt_money(item['price'] * item['qty'])}.")
            return ("I am sorry it arrived damaged. Damage has to be reported within "
                    f"{pol['damaged']['report_within_hours']} hours of delivery, so a person from our team will look at "
                    "this and reply.")
        if o["status"] != "delivered":
            return pol["cancellation"]["after_dispatch"]
        dl = self.shop.return_deadline(o)
        if on <= dl:
            amt = item["price"] * item["qty"]
            s = (f"Yes, you can return it. Order {oid} was delivered on {facts.fmt_date(o['delivered'])}, so you can "
                 f"send it back until {facts.fmt_date(dl)} ({r['window_days']} days from delivery). It needs to be "
                 f"{r['condition']}. Once it reaches us, the refund of {facts.fmt_money(amt)} goes to your original "
                 f"payment method within {r['refund_days_min']} to {r['refund_days_max']} business days.")
            if o.get("shipping_fee") and not r.get("shipping_fee_refunded"):
                s += " The shipping fee is not refunded."
            return s
        return (f"Order {oid} was delivered on {facts.fmt_date(o['delivered'])}. Our returns window is "
                f"{r['window_days']} days from delivery, so it closed on {facts.fmt_date(dl)}, and I am not able to "
                f"offer a refund under our policy. I have passed your message to a person on our team, who will reply.")

    def _p_billing(self, email, o, prod, on) -> str:
        pol = self.shop.policy
        r = pol["returns"]
        oid = o["id"]
        dup = self.shop.duplicate_charge(o)
        if DOUBLE.search(email.text):
            if dup:
                return (f"You are right, and I am sorry. I can see two charges of {facts.fmt_money(dup)} for order {oid}. "
                        f"The extra charge of {facts.fmt_money(dup)} will be refunded in full to your original payment "
                        f"method within {r['refund_days_min']} to {r['refund_days_max']} business days.")
            return (f"I can see only one charge of {facts.fmt_money(o['total'])} for order {oid}. A person from our team "
                    f"will check this with our payment provider and reply.")
        if SHIP_CHARGE.search(email.text):
            if self.shop.shipping_charged_in_error(o):
                return (f"You are right, and I am sorry. Orders above {facts.fmt_money(pol['delivery']['free_shipping_above'])} "
                        f"ship free, and order {oid} was charged {facts.fmt_money(o['shipping_fee'])} for shipping. That "
                        f"{facts.fmt_money(o['shipping_fee'])} will be refunded to your original payment method within "
                        f"{r['refund_days_min']} to {r['refund_days_max']} business days.")
            return (f"Order {oid} was charged {facts.fmt_money(o['shipping_fee'])} for shipping. Shipping is free above "
                    f"{facts.fmt_money(pol['delivery']['free_shipping_above'])}.")
        if INVOICE.search(email.text):
            return (f"We will email the GST invoice for order {oid} to this address within "
                    f"{pol['billing']['gst_invoice_days']} business day.")
        return (f"Order {oid} was charged {facts.fmt_money(o['total'])} ({o['payment']}). A person from our team will "
                f"look at your question and reply.")

    def _p_complaint(self, email, o, prod, on) -> str:
        if o.get("delivered") and o.get("expected") and o["delivered"] > o["expected"]:
            return (f"I am sorry that order {o['id']} reached you on {facts.fmt_date(o['delivered'])}, later than the "
                    f"expected date of {facts.fmt_date(o['expected'])}, and that nobody told you about the delay. That "
                    f"is not how we want to treat our customers, and I have shared your note with the team.")
        return ("I am sorry about this. I have shared your message with the team, and a person will look into it and "
                "reply.")

    def _p_product_question(self, email, o, prod, on) -> str:
        if not prod:
            return "Could you tell me which product you mean? Then I can answer properly."
        s = f"The {prod['name'].lower()} costs {facts.fmt_money(prod['price'])}."
        t = email.text.lower()
        if re.search(r"size|cm|come in|dimension|how big", t):
            s += f" Size: {prod['size']}."
        if re.search(r"wash|clean|care", t):
            s += f" Care: {prod['care']}"
        if re.search(r"stock|available", t) or not prod.get("in_stock", True):
            s += (" It is in stock." if prod.get("in_stock") else
                  " It is out of stock at the moment, and I do not have a date for when it will be back.")
        return s

    def _p_other(self, email, o, prod, on) -> str:
        pol = self.shop.policy
        if BULK.search(email.text):
            return (f"Thank you for thinking of us. For bulk orders please write to {pol['other']['bulk_orders_email']}. "
                    f"The team replies within {pol['other']['bulk_reply_days']} business days.")
        if STORE.search(email.text):
            return "We sell online only, so there is no physical store you can visit. " \
                   "Every product page has the size and care details."
        if THANKS.search(email.text) and "?" not in email.body:  # a question is not a thank you note
            return "Thank you so much for taking the time to write. It means a lot to our small team."
        return ""
