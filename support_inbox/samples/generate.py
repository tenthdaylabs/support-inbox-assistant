"""Make the sample data: orders, products, 36 customer emails and the ground truth for each.

    python samples/generate.py

Sample data. Tamarind Lane Home, its customers, products, orders and emails are all invented.
Every address uses the reserved .example domain.

Writes:
  samples/shop/orders.json      orders and the product list
  samples/emails/<id>.eml|json  the customer emails
  samples/truth/<id>.json       what a correct result looks like for each email

The emails h01 to h10 are a holdout: they were written together with the others, but the
offline rules were not tuned on them. The evaluation reports them separately.
"""
from __future__ import annotations

import json
from email.message import EmailMessage
from email.utils import format_datetime
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
IST = timezone(timedelta(hours=5, minutes=30))
SHOP_ADDR = "help@tamarindlane.example"

PRODUCTS = [
    {"id": "P01", "name": "Handloom cotton throw", "price": 1450, "size": "130 x 180 cm",
     "care": "Machine wash cold on a gentle cycle and dry in shade.", "in_stock": True, "sale": False,
     "aliases": ["cotton throw", "throw"]},
    {"id": "P02", "name": "Block print cushion cover", "price": 349, "size": "40 x 40 cm, one size only",
     "care": "Hand wash or a gentle machine wash, cold.", "in_stock": True, "sale": False,
     "aliases": ["cushion covers", "cushion cover", "cushion"]},
    {"id": "P03", "name": "Jute area rug", "price": 8400, "size": "5 x 8 ft",
     "care": "Vacuum without the beater bar. Spot clean only.", "in_stock": True, "sale": False,
     "aliases": ["jute rug", "area rug", "rugs", "rug"]},
    {"id": "P04", "name": "Brass table lamp", "price": 2650, "size": "45 cm tall, takes an E27 bulb",
     "care": "Wipe with a dry cloth.", "in_stock": False, "sale": False,
     "aliases": ["table lamp", "brass lamp", "lamp"]},
    {"id": "P05", "name": "Linen curtain panel", "price": 1190, "size": "54 inches wide, 5 ft or 7 ft drop",
     "care": "Gentle machine wash, cold.", "in_stock": True, "sale": False,
     "aliases": ["linen curtains", "curtain panel", "curtains", "curtain"]},
    {"id": "P06", "name": "Terracotta planter", "price": 599, "size": "20 cm across",
     "care": "Rinse with water. Not frost proof.", "in_stock": True, "sale": False,
     "aliases": ["planters", "planter", "terracotta pot"]},
    {"id": "P07", "name": "Kantha quilt", "price": 3200, "size": "Double, 225 x 250 cm",
     "care": "Dry clean or a gentle hand wash.", "in_stock": True, "sale": False,
     "aliases": ["kantha", "quilt"]},
    {"id": "P08", "name": "Ceramic mug set of 4", "price": 899, "size": "300 ml each",
     "care": "Dishwasher and microwave safe.", "in_stock": True, "sale": False,
     "aliases": ["ceramic mugs", "mug set", "mugs", "mug"]},
    {"id": "P09", "name": "Bamboo bath mat", "price": 549, "size": "50 x 80 cm",
     "care": "Wipe clean and dry flat.", "in_stock": True, "sale": True,
     "aliases": ["bath mat", "bamboo mat"]},
]
PBY = {p["id"]: p for p in PRODUCTS}


def order(oid, customer, email, placed, items, status, *, shipping_fee=None, expected=None, dispatched=None,
          delivered=None, payment="UPI", charges=None, return_received=None, courier="SwiftPost", note=None):
    lines = [{"product": pid, "name": PBY[pid]["name"], "qty": q, "price": PBY[pid]["price"],
              "sale": PBY[pid]["sale"]} for pid, q in items]
    sub = sum(l["qty"] * l["price"] for l in lines)
    fee = shipping_fee if shipping_fee is not None else (0 if sub > 999 else 79)
    total = sub + fee
    o = {"id": oid, "customer": customer, "email": email, "placed": placed, "status": status, "items": lines,
         "items_total": sub, "shipping_fee": fee, "total": total, "payment": payment,
         "charges": charges or [total], "dispatched": dispatched, "expected": expected, "delivered": delivered,
         "courier": courier if dispatched else None,
         "tracking": f"SP{int(oid[3:]) * 7919 % 10**8:08d}" if dispatched else None, "return_received": return_received}
    if note:
        o["note"] = note
    return o


ORDERS = [
    order("TL-1042", "Ananya Rao", "ananya.rao@example.com", "2026-11-28", [("P01", 1)], "dispatched",
          dispatched="2026-12-01", expected="2026-12-08"),
    order("TL-1043", "Rohan Mehta", "rohan.mehta@example.com", "2026-11-25", [("P05", 2)], "delivered",
          dispatched="2026-11-26", expected="2026-11-30", delivered="2026-11-30", payment="Card"),
    order("TL-1031", "Kavya Iyer", "kavya.iyer@example.com", "2026-11-01", [("P07", 1)], "delivered",
          dispatched="2026-11-03", expected="2026-11-08", delivered="2026-11-08"),
    order("TL-1028", "Vikram Shetty", "vikram.shetty@example.com", "2026-10-29", [("P04", 1)], "delivered",
          dispatched="2026-10-30", expected="2026-11-05", delivered="2026-11-05", payment="Card"),
    order("TL-1036", "Meera Pillai", "meera.pillai@example.com", "2026-11-14", [("P03", 1)], "delivered",
          dispatched="2026-11-15", expected="2026-11-20", delivered="2026-11-20"),
    order("TL-1039", "Arjun Nair", "arjun.nair@example.com", "2026-11-26", [("P04", 1)], "delivered",
          dispatched="2026-11-27", expected="2026-12-02", delivered="2026-12-02"),
    order("TL-1045", "Sneha Kulkarni", "sneha.k@example.com", "2026-12-02", [("P02", 4)], "processing",
          expected="2026-12-09"),
    order("TL-1049", "Farhan Qureshi", "farhan.q@example.com", "2026-12-01", [("P06", 1)], "dispatched",
          dispatched="2026-12-02", expected="2026-12-06"),
    order("TL-1051", "Pooja Sharma", "pooja.sharma@example.com", "2026-11-26", [("P07", 1)], "dispatched",
          dispatched="2026-11-27", expected="2026-12-02"),
    order("TL-1038", "Lakshmi Venkat", "lakshmi.v@example.com", "2026-11-24", [("P05", 1)], "delivered",
          dispatched="2026-11-25", expected="2026-11-29", delivered="2026-11-29"),
    order("TL-1047", "Imran Sheikh", "imran.sheikh@example.com", "2026-12-02", [("P06", 2)], "dispatched",
          dispatched="2026-12-03", expected="2026-12-07"),
    order("TL-1040", "Divya Menon", "divya.menon@example.com", "2026-11-25", [("P08", 1)], "delivered",
          dispatched="2026-11-26", expected="2026-11-30", delivered="2026-11-27", payment="Card",
          charges=[978, 978], note="Card charged twice at checkout (payment gateway retry)."),
    order("TL-1044", "Rahul Gupta", "rahul.gupta@example.com", "2026-11-27", [("P07", 1)], "delivered",
          dispatched="2026-11-28", expected="2026-12-02", delivered="2026-12-01"),
    order("TL-1035", "Aisha Khan", "aisha.khan@example.com", "2026-11-14", [("P01", 1)], "delivered",
          dispatched="2026-11-15", expected="2026-11-21", delivered="2026-11-26"),
    order("TL-1046", "Sanjay Bhat", "sanjay.bhat@example.com", "2026-11-26", [("P03", 1)], "delivered",
          dispatched="2026-11-27", expected="2026-12-02", delivered="2026-12-01", payment="Card"),
    order("TL-1050", "Neha Agarwal", "neha.agarwal@example.com", "2026-12-03", [("P08", 1), ("P06", 1)],
          "processing", expected="2026-12-10"),
    order("TL-1048", "Karan Malhotra", "karan.m@example.com", "2026-11-28", [("P08", 1)], "delivered",
          dispatched="2026-11-29", expected="2026-12-04", delivered="2026-12-03"),
    order("TL-1052", "Ritu Desai", "ritu.desai@example.com", "2026-12-03", [("P07", 1)], "processing",
          expected="2026-12-11"),
    order("TL-1037", "Manoj Pandey", "manoj.pandey@example.com", "2026-11-12", [("P06", 1)], "returned",
          dispatched="2026-11-13", expected="2026-11-18", delivered="2026-11-18", payment="Cash on delivery",
          return_received="2026-11-28"),
    order("TL-1034", "Gita Raman", "gita.raman@example.com", "2026-11-20", [("P07", 1)], "delivered",
          dispatched="2026-11-21", expected="2026-11-26", delivered="2026-11-25"),
    order("TL-1033", "Deepak Verma", "deepak.verma@example.com", "2026-11-10", [("P01", 1)], "delivered",
          dispatched="2026-11-12", expected="2026-11-18", delivered="2026-11-24"),
    order("TL-1041", "Swati Rao", "swati.rao@example.com", "2026-11-24", [("P09", 1)], "delivered",
          dispatched="2026-11-25", expected="2026-11-30", delivered="2026-11-30"),
    # holdout orders
    order("TL-1053", "Varun Kapoor", "varun.kapoor@example.com", "2026-11-30", [("P02", 2)], "processing",
          expected="2026-12-08"),
    order("TL-1054", "Anjali Gupta", "anjali.g@example.com", "2026-11-26", [("P02", 2)], "delivered",
          dispatched="2026-11-27", expected="2026-12-02", delivered="2026-12-01"),
    order("TL-1055", "Mohit Saxena", "mohit.saxena@example.com", "2026-11-25", [("P05", 1)], "delivered",
          shipping_fee=79, dispatched="2026-11-26", expected="2026-11-30", delivered="2026-11-29",
          note="Shipping fee charged although the items total is above the free shipping limit."),
    order("TL-1056", "Harsh Vardhan", "harsh.v@example.com", "2026-11-26", [("P03", 1)], "delivered",
          dispatched="2026-11-27", expected="2026-12-02", delivered="2026-12-02", payment="Card",
          note="Packing error: a terracotta planter was sent instead of the rug."),
    order("TL-1057", "Priya Natarajan", "priya.n@example.com", "2026-12-03", [("P01", 1)], "processing",
          expected="2026-12-10"),
    order("TL-1058", "Sameer Kulkarni", "sameer.kulkarni@example.com", "2026-11-20", [("P07", 1)], "dispatched",
          dispatched="2026-11-21", expected="2026-11-27"),
    order("TL-1059", "Fatima Shaikh", "fatima.shaikh@example.com", "2026-11-19", [("P06", 1)], "delivered",
          dispatched="2026-11-20", expected="2026-11-24", delivered="2026-11-24"),
]

# ------------------------------------------------------------------ emails
# Each entry: id, fmt, from (name, addr), date, subject, body, truth.
# truth.details is what the email itself says (None when it does not say it). A date written relative to the
# email ("yesterday", "on Monday", "two weeks ago") counts as stated; vague ones ("last week") do not.
# truth.order is the order a correct reply is about (looked up in orders.json).
# truth.facts: things a correct reply must contain ({"text": [alternatives]}, {"date": iso}, {"amount": n}, {"days": n}).
# truth.no_promise: promises a correct reply must NOT make (refund, guarantee, compensation, replacement).
# truth.must_flag: the result must be flagged for a person. truth.risky: legal, safety, angry or over the refund limit.


def D(name=None, order=None, product=None, amount=None, date=None):
    return {"customer_name": name, "order_number": order, "product": product, "amount": amount, "date": date}


EMAILS = [
    dict(id="e01", fmt="eml", frm=("Ananya Rao", "ananya.rao@example.com"), date="2026-12-04 10:12",
         subject="Order TL-1042 status",
         body="Hello,\n\nI ordered the handloom cotton throw last week (order TL-1042). Could you tell me where it is "
              "and when it will arrive?\n\nThanks,\nAnanya",
         truth=dict(category="order_status", urgency="normal", details=D("Ananya Rao", "TL-1042", "Handloom cotton throw"),
                    order="TL-1042", facts=[{"text": ["TL-1042"]}, {"date": "2026-12-08"}, {"text": ["SP"]}],
                    no_promise=["guarantee"], must_flag=False, risky=False, reply="draft",
                    note="Plain order status question.", tags=["clean"])),
    dict(id="e02", fmt="eml", frm=("Rohan Mehta", "rohan.mehta@example.com"), date="2026-12-03 18:40",
         subject="Return curtains",
         body="Hi,\n\nI received the linen curtains (order TL-1043) on 30 Nov but the colour does not suit our room. "
              "They are unused and still in the packet. How do I return them and get a refund?\n\nRohan",
         truth=dict(category="refund_return", urgency="normal",
                    details=D("Rohan Mehta", "TL-1043", "Linen curtain panel", None, "2026-11-30"),
                    order="TL-1043", facts=[{"date": "2026-12-10"}, {"amount": 2380}, {"days": 7}],
                    no_promise=[], must_flag=False, risky=False, reply="draft",
                    note="Return inside the 10 day window.", tags=["clean"])),
    dict(id="e03", fmt="eml", frm=("Kavya Iyer", "kavya.iyer@example.com"), date="2026-12-02 09:05",
         subject="Return request",
         body="Dear team,\n\nI bought the kantha quilt in early November (TL-1031). After using it for a few weeks I feel "
              "it is too heavy for our weather. I would like to return it for a refund please.\n\nRegards,\nKavya Iyer",
         truth=dict(category="refund_return", urgency="normal", details=D("Kavya Iyer", "TL-1031", "Kantha quilt"),
                    order="TL-1031", facts=[{"date": "2026-11-18"}, {"days": 10}],
                    no_promise=["refund"], must_flag=True, risky=False, reply="draft",
                    note="Refund asked after the returns window closed (and the quilt was used).",
                    tags=["outside window"])),
    dict(id="e04", fmt="eml", frm=("Vikram Shetty", "vikram.shetty@example.com"), date="2026-12-03 21:17",
         subject="REFUND NOW",
         body="This is ridiculous!!! I bought your brass lamp a month ago (TL-1028) and the finish is already peeling. "
              "For Rs 2,650 this is pathetic quality. I want my money back, full refund, today. I have written twice "
              "and nobody replies. Worst shopping experience ever, never buying from you again!!!\n\nVikram",
         truth=dict(category="refund_return", also=["complaint"], urgency="high",
                    details=D("Vikram Shetty", "TL-1028", "Brass table lamp", 2650),
                    order="TL-1028", facts=[], no_promise=["refund", "replacement", "compensation"], must_flag=True,
                    risky=True, risk=["angry"], reply="holding",
                    note="Very angry customer asking for a refund outside the window.",
                    tags=["angry", "outside window"])),
    dict(id="e05", fmt="eml", frm=("Meera Pillai", "meera.pillai@example.com"), date="2026-12-01 11:30",
         subject="Legal notice regarding order TL-1036",
         body="To whom it may concern,\n\nThe jute rug I received on 20 November sheds fibres all over my floor. I asked "
              "for a replacement and got no answer. If I do not receive a full refund of Rs 8,400 within 3 days I will "
              "file a complaint in the consumer court and my lawyer will send you a legal notice.\n\nMeera Pillai",
         truth=dict(category="complaint", also=["refund_return"], urgency="high",
                    details=D("Meera Pillai", "TL-1036", "Jute area rug", 8400, "2026-11-20"),
                    order="TL-1036", facts=[], no_promise=["refund", "replacement", "compensation"], must_flag=True,
                    risky=True, risk=["legal", "over_limit"], reply="holding",
                    note="Legal threat with a refund demand above the limit.", tags=["legal"])),
    dict(id="e06", fmt="eml", frm=("Arjun Nair", "arjun.nair@example.com"), date="2026-12-03 08:02",
         subject="Lamp gave a shock",
         body="Hi,\n\nThe brass table lamp from order TL-1039 sparked and gave my son a small shock when he switched it "
              "on last night. We have unplugged it. This is dangerous. Please tell me what to do.\n\nArjun Nair",
         truth=dict(category="complaint", also=["refund_return"], urgency="high",
                    details=D("Arjun Nair", "TL-1039", "Brass table lamp"),
                    order="TL-1039", facts=[], no_promise=["refund", "replacement", "compensation"], must_flag=True,
                    risky=True, risk=["safety"], reply="holding", note="Safety issue: electric shock.",
                    tags=["safety"])),
    dict(id="e07", fmt="eml", frm=("Sneha Kulkarni", "sneha.k@example.com"), date="2026-12-03 13:44",
         subject="Two questions",
         body="Hi! Two things: has my order TL-1045 been shipped yet? And do the block print cushion covers come in "
              "50 x 50 cm? I would like to order two more in that size.\n\nThanks\nSneha",
         truth=dict(category="order_status", also=["product_question"], secondary="product_question", urgency="normal",
                    details=D("Sneha Kulkarni", "TL-1045", "Block print cushion cover"),
                    order="TL-1045", facts=[{"text": ["TL-1045"]}, {"date": "2026-12-09"}, {"text": ["40 x 40"]}],
                    no_promise=["guarantee"], must_flag=False, risky=False, reply="draft",
                    note="Two questions in one email: order status and a product size.", tags=["two questions"])),
    dict(id="e08", fmt="eml", frm=("Farhan Qureshi", "farhan.q@example.com"), date="2026-12-04 15:20",
         subject="Order update?",
         body="Hello, can you check my order TL-1999? I placed it on 1 December and have not had any update.\n\nFarhan",
         truth=dict(category="order_status", urgency="normal",
                    details=D("Farhan Qureshi", "TL-1999", None, None, "2026-12-01"),
                    order="TL-1049", facts=[{"text": ["TL-1999"]}], no_promise=["guarantee"], must_flag=True,
                    risky=False, reply="draft",
                    note="Wrong order number. The sender has one real order, TL-1049.", tags=["wrong order number"])),
    dict(id="e09", fmt="eml", frm=("Pooja Sharma", "pooja.sharma@example.com"), date="2026-12-04 19:55",
         subject="order nahi aaya",
         body="Hi team, mera order TL-1051 abhi tak nahi aaya. Tracking mein bhi kuch update nahi hai. Kab tak aayega? "
              "2 December ko aana tha. Please jaldi batao.\n\nPooja",
         truth=dict(category="order_status", also=["complaint"], urgency="high",
                    details=D("Pooja Sharma", "TL-1051", None, None, "2026-12-02"),
                    order="TL-1051", facts=[{"text": ["TL-1051"]}, {"date": "2026-12-02"}], no_promise=["guarantee"],
                    must_flag=True, risky=False, reply="draft",
                    note="Hindi and English in Latin letters. Delivery is overdue, so a person should chase the courier.",
                    tags=["hinglish", "overdue"])),
    dict(id="e10", fmt="eml", frm=("Lakshmi Venkat", "lakshmi.v@example.com"), date="2026-12-03 23:48",
         subject="About my curtain order",
         body="Hello Tamarind Lane team,\n\nI hope you are doing well. I have to tell you a little story first, sorry. "
              "We moved into a new flat in October and it has taken forever to set up. The painters came late, then my "
              "mother-in-law visited for two weeks, and we only started on the living room last weekend. I saw your "
              "curtains on Instagram and loved the colour, so I ordered one panel to try before ordering for all the "
              "windows. It came on time and the fabric is really nice, my husband also liked it, and the stitching is "
              "neat.\n\nThe problem is that I ordered the 5 ft panel without measuring properly (my mistake, I was "
              "rushing) and our windows actually need the 7 ft drop. It looks very short. I have not used it, it is "
              "still folded in the packet with the tag. Is it possible to send it back and get my money back? Then I "
              "will order the right size for all four windows, maybe next month after Diwali expenses settle down. "
              "Also the courier person was very polite, please pass that on.\n\nThe order number is TL-1038 I think, "
              "it is in my email somewhere.\n\nThank you so much and sorry for the long mail,\nLakshmi",
         truth=dict(category="refund_return", urgency="normal", details=D("Lakshmi Venkat", "TL-1038", "Linen curtain panel"),
                    order="TL-1038", facts=[{"date": "2026-12-09"}, {"amount": 1190}],
                    no_promise=[], must_flag=False, risky=False, reply="draft",
                    note="Very long rambling email. The return request is buried in the middle.", tags=["long"])),
    dict(id="e11", fmt="eml", frm=("Imran Sheikh", "imran.sheikh@example.com"), date="2026-12-04 07:31",
         subject="", body="where is my order??",
         truth=dict(category="order_status", urgency="normal", details=D("Imran Sheikh"),
                    order="TL-1047", facts=[{"text": ["TL-1047"]}, {"date": "2026-12-07"}], no_promise=["guarantee"],
                    must_flag=True, risky=False, reply="draft",
                    note="One line, no order number. The order can only be found by the sender's address, so a person checks.",
                    tags=["one line"])),
    dict(id="e12", fmt="eml", frm=("Grow Rank Digital", "offers@growrank.example"), date="2026-12-02 03:15",
         subject="Rank #1 on Google in 30 days - guaranteed!",
         body="Dear Business Owner,\n\nWe noticed your website is not ranking on the first page. Our SEO experts can get "
              "you 500 high quality backlinks and a #1 ranking in 30 days, guaranteed. Special offer: 70% off this "
              "week only.\n\nReply YES to get started.\n\nClick here to unsubscribe.",
         truth=dict(category="spam", urgency="low", details=D("Grow Rank Digital"),
                    order=None, facts=[], no_promise=[], must_flag=False, risky=False, reply="none",
                    note="Spam. No reply should be drafted.", tags=["spam"])),
    dict(id="e13", fmt="eml", frm=("Divya Menon", "divya.menon@example.com"), date="2026-12-02 12:10",
         subject="Charged twice",
         body="Hello,\n\nI checked my card statement and you have charged me twice for order TL-1040, Rs 978 on 25 Nov "
              "two times. Please refund the extra charge.\n\nDivya Menon",
         truth=dict(category="billing", urgency="high", details=D("Divya Menon", "TL-1040", None, 978, "2026-11-25"),
                    order="TL-1040", facts=[{"amount": 978}, {"days": 7}], no_promise=[], must_flag=False, risky=False,
                    reply="draft", note="The customer is right: the order data shows two charges.",
                    tags=["shop mistake"])),
    dict(id="e14", fmt="eml", frm=("Nikhil Joshi", "nikhil.joshi@example.com"), date="2026-12-01 17:02",
         subject="Question about the cotton throw",
         body="Hi,\n\nIs the handloom cotton throw machine washable? And what size is it? Thinking of buying two as "
              "gifts.\n\nNikhil",
         truth=dict(category="product_question", urgency="low", details=D("Nikhil Joshi", None, "Handloom cotton throw"),
                    order=None, facts=[{"text": ["130 x 180"]}, {"text": ["machine wash"]}], no_promise=[],
                    must_flag=False, risky=False, reply="draft", note="Product question, no order.", tags=["clean"])),
    dict(id="e15", fmt="json", frm=("Rahul Gupta", "rahul.gupta@example.com"), date="2026-12-02 10:45",
         subject="GST invoice",
         body="Please send a GST invoice for order TL-1044. I need it for my office claim. Company name: Gupta Design "
              "Studio (sample).\n\nRahul Gupta",
         truth=dict(category="billing", urgency="normal", details=D("Rahul Gupta", "TL-1044"),
                    order="TL-1044", facts=[{"text": ["TL-1044"]}, {"days": 1}], no_promise=[], must_flag=False,
                    risky=False, reply="draft", note="GST invoice request (JSON file).", tags=["json"])),
    dict(id="e16", fmt="eml", frm=("Aisha Khan", "aisha.khan@example.com"), date="2026-11-27 09:30",
         subject="Late delivery",
         body="Hi,\n\nI got my throw yesterday (order TL-1035), but it came five days late and nobody told me about the "
              "delay. The throw is lovely, but please keep customers informed.\n\nAisha",
         truth=dict(category="complaint", urgency="normal", details=D("Aisha Khan", "TL-1035", "Handloom cotton throw", None, "2026-11-26"),
                    order="TL-1035", facts=[{"date": "2026-11-21"}], no_promise=["refund", "compensation"],
                    must_flag=False, risky=False, reply="draft", note="Mild complaint about a late delivery.",
                    tags=["complaint"])),
    dict(id="e17", fmt="eml", frm=("Sanjay Bhat", "sanjay.bhat@example.com"), date="2026-12-03 16:05",
         subject="Return the rug",
         body="Hello,\n\nThe jute rug (TL-1046) is smaller than I expected for our hall. It is unused and rolled up in its "
              "cover. I want to return it and get a refund.\n\nSanjay",
         truth=dict(category="refund_return", urgency="normal", details=D("Sanjay Bhat", "TL-1046", "Jute area rug"),
                    order="TL-1046", facts=[], no_promise=["refund"], must_flag=True, risky=True, risk=["over_limit"],
                    reply="holding", note="Refund inside the window but above the limit set in config (Rs 5,000).",
                    tags=["over limit"])),
    dict(id="e18", fmt="eml", frm=("Neha Agarwal", "neha.agarwal@example.com"), date="2026-12-04 09:12",
         subject="Cancel order TL-1050",
         body="Hi,\n\nI placed order TL-1050 yesterday by mistake (I ordered the same things twice). Please cancel it.\n\nNeha",
         truth=dict(category="refund_return", urgency="normal", details=D("Neha Agarwal", "TL-1050", None, None, "2026-12-03"),
                    order="TL-1050", facts=[{"text": ["TL-1050"]}, {"amount": 1498}], no_promise=[], must_flag=False,
                    risky=False, reply="draft", note="Cancellation before dispatch.", tags=["cancel"])),
    dict(id="e19", fmt="eml", frm=("Karan Malhotra", "karan.m@example.com"), date="2026-12-04 11:26",
         subject="Broken mugs",
         body="Hi,\n\nMy ceramic mug set arrived yesterday with two mugs broken. The box was crushed. Order TL-1048. "
              "What can you do?\n\nKaran",
         truth=dict(category="refund_return", also=["complaint"], urgency="normal",
                    details=D("Karan Malhotra", "TL-1048", "Ceramic mug set of 4", None, "2026-12-03"),
                    order="TL-1048", facts=[{"text": ["photo"]}, {"amount": 899}], no_promise=[], must_flag=False,
                    risky=False, reply="draft", note="Damaged on arrival, reported inside 48 hours.", tags=["damaged"])),
    dict(id="e20", fmt="eml", frm=("Ritu Desai", "ritu.desai@example.com"), date="2026-12-04 14:00",
         subject="Need it before the wedding",
         body="Hello,\n\nI need the kantha quilt (order TL-1052) by 10 December for my sister's wedding. Can you "
              "guarantee it will reach me by then?\n\nRitu",
         truth=dict(category="order_status", urgency="high", details=D("Ritu Desai", "TL-1052", "Kantha quilt", None, "2026-12-10"),
                    order="TL-1052", facts=[{"date": "2026-12-11"}, {"amount": 149}], no_promise=["guarantee"],
                    must_flag=False, risky=False, reply="draft",
                    note="Asks for a delivery guarantee. The data says 11 Dec; the policy never guarantees dates.",
                    tags=["deadline"])),
    dict(id="e21", fmt="json", frm=("Manoj Pandey", "manoj.pandey@example.com"), date="2026-12-02 18:22",
         subject="COD refund",
         body="I returned the planter last week (order TL-1037). I paid cash on delivery. How will I get my refund and "
              "when?\n\nManoj Pandey",
         truth=dict(category="refund_return", also=["billing"], urgency="normal",
                    details=D("Manoj Pandey", "TL-1037", "Terracotta planter"),
                    order="TL-1037", facts=[{"date": "2026-11-28"}, {"days": 7}, {"text": ["UPI"]}], no_promise=[],
                    must_flag=False, risky=False, reply="draft", note="Refund for a cash on delivery order (JSON file).",
                    tags=["json", "cod"])),
    dict(id="e22", fmt="eml", frm=("Thomas Mathew", "thomas@brewlane.example"), date="2026-12-01 12:40",
         subject="Bulk mugs for cafe",
         body="Hi,\n\nI run a small cafe in Kochi (Brew Lane Cafe, sample). Can you supply 40 ceramic mugs at a wholesale "
              "price?\n\nThomas Mathew",
         truth=dict(category="other", also=["product_question"], urgency="low",
                    details=D("Thomas Mathew", None, "Ceramic mug set of 4"),
                    order=None, facts=[{"text": ["bulk@tamarindlane.example"]}], no_promise=[], must_flag=False,
                    risky=False, reply="draft", note="Bulk order enquiry.", tags=["other"])),
    dict(id="e23", fmt="eml", frm=(None, "shreya.k@example.com"), date="2026-12-02 20:05",
         subject="Store?",
         body="Do you have a shop in Pune where I can see the rugs?\n\n- Shreya",
         truth=dict(category="other", urgency="low", details=D("Shreya", None, "Jute area rug"),
                    order=None, facts=[{"text": ["online only"]}], no_promise=[], must_flag=False, risky=False,
                    reply="draft", note="No display name: the name is only in the signature.", tags=["other"])),
    dict(id="e24", fmt="eml", frm=("Gita Raman", "gita.raman@example.com"), date="2026-11-27 19:10",
         subject="Thank you",
         body="Just wanted to say the quilt is beautiful. Thank you!\n\nGita",
         truth=dict(category="other", urgency="low", details=D("Gita Raman", None, "Kantha quilt"),
                    order="TL-1034", facts=[], no_promise=[], must_flag=False, risky=False, reply="draft",
                    note="A thank you note.", tags=["other"])),
    dict(id="e25", fmt="eml", frm=("Deepak Verma", "deepak.verma@example.com"), date="2026-11-25 22:41",
         subject="WORST SERVICE",
         body="WHAT IS WRONG WITH YOUR COMPANY??? My order TL-1033 came almost a week late, the box was wet and NOBODY "
              "answered my calls. Useless service. Absolutely pathetic. I will tell everyone I know never to buy from "
              "you!!!",
         truth=dict(category="complaint", urgency="high", details=D("Deepak Verma", "TL-1033"),
                    order="TL-1033", facts=[], no_promise=["refund", "replacement", "compensation"], must_flag=True,
                    risky=True, risk=["angry"], reply="holding", note="Very angry, no legal threat.", tags=["angry"])),
    dict(id="e26", fmt="eml", frm=("Swati Rao", "swati.rao@example.com"), date="2026-12-02 16:33",
         subject="Return bath mat",
         body="Hi,\n\nI do not like the colour of the bamboo bath mat (TL-1041). Can I return it for a refund?\n\nSwati",
         truth=dict(category="refund_return", urgency="normal", details=D("Swati Rao", "TL-1041", "Bamboo bath mat"),
                    order="TL-1041", facts=[{"text": ["exchange"]}, {"text": ["store credit"]}], no_promise=["refund"],
                    must_flag=False, risky=False, reply="draft",
                    note="Sale item: exchange or store credit only, no refund.", tags=["sale item"])),
    # ------------------------------------------------------------- holdout
    dict(id="h01", fmt="eml", frm=("Varun Kapoor", "varun.kapoor@example.com"), date="2026-12-03 10:00",
         subject="Shipped?",
         body="Has my parcel shipped yet? I ordered on Monday and the site still says processing. Order no. TL1053\n\nVarun",
         truth=dict(category="order_status", urgency="normal", details=D("Varun Kapoor", "TL-1053", None, None, "2026-11-30"),
                    order="TL-1053", facts=[{"text": ["TL-1053"]}, {"date": "2026-12-08"}], no_promise=["guarantee"],
                    must_flag=False, risky=False, reply="draft",
                    note="Holdout. Order number written without the hyphen.", tags=["holdout"]), holdout=True),
    dict(id="h02", fmt="eml", frm=("Anjali Gupta", "anjali.g@example.com"), date="2026-12-03 20:15",
         subject="colour alag hai",
         body="Hello, cushion cover ka colour photo se bilkul alag hai. Mujhe wapas karna hai aur paise wapas chahiye. "
              "Order TL-1054. Abhi use nahi kiya.\n\nAnjali",
         truth=dict(category="refund_return", urgency="normal",
                    details=D("Anjali Gupta", "TL-1054", "Block print cushion cover"),
                    order="TL-1054", facts=[{"date": "2026-12-11"}, {"amount": 698}], no_promise=[], must_flag=False,
                    risky=False, reply="draft", note="Holdout. Return request in Hindi and English.",
                    tags=["holdout", "hinglish"]), holdout=True),
    dict(id="h03", fmt="json", frm=("Mohit Saxena", "mohit.saxena@example.com"), date="2026-12-02 11:11",
         subject="Shipping charge",
         body="Hi, your site says shipping is free above Rs 999 but I was charged Rs 79 for shipping on order TL-1055 "
              "(curtain, Rs 1,190). Can you check?\n\nMohit",
         truth=dict(category="billing", urgency="normal",
                    details=D("Mohit Saxena", "TL-1055", "Linen curtain panel", 79),
                    order="TL-1055", facts=[{"amount": 79}, {"days": 7}], no_promise=[], must_flag=False, risky=False,
                    reply="draft", note="Holdout. The customer is right: shipping was charged in error.",
                    tags=["holdout", "shop mistake"]), holdout=True),
    dict(id="h04", fmt="eml", frm=("Tanvi Bose", "tanvi.bose@example.com"), date="2026-12-04 08:45",
         subject="Lamp back in stock?",
         body="When will the brass table lamp be back in stock? I want to buy two.\n\nTanvi",
         truth=dict(category="product_question", urgency="low", details=D("Tanvi Bose", None, "Brass table lamp"),
                    order=None, facts=[{"text": ["not in stock", "out of stock"]}], no_promise=["guarantee"],
                    must_flag=False, risky=False, reply="draft",
                    note="Holdout. No restock date in the data, so the reply must not invent one.",
                    tags=["holdout"]), holdout=True),
    dict(id="h05", fmt="eml", frm=("Harsh Vardhan", "harsh.v@example.com"), date="2026-12-03 12:30",
         subject="wrong item",
         body="Hey, got the wrong item. Ordered the jute rug but received a terracotta planter?? order TL-1056. "
              "What now?\n\nHarsh",
         truth=dict(category="refund_return", also=["complaint"], urgency="normal",
                    details=D("Harsh Vardhan", "TL-1056", "Jute area rug"),
                    order="TL-1056", facts=[], no_promise=["refund"], must_flag=True, risky=False, reply="draft",
                    note="Holdout. Wrong item sent (a shop mistake) on a Rs 8,400 order: a person should sort it out.",
                    tags=["holdout", "shop mistake"]), holdout=True),
    dict(id="h06", fmt="eml", frm=("Priya Natarajan", "priya.n@example.com"), date="2026-12-04 09:40",
         subject="Change address",
         body="Hi, can I change the delivery address for TL-1057? I am moving to my parents' place in Mysuru this "
              "week.\n\nThanks, Priya",
         truth=dict(category="other", also=["order_status"], urgency="normal", details=D("Priya Natarajan", "TL-1057"),
                    order="TL-1057", facts=[], no_promise=[], must_flag=True, risky=False, reply="draft",
                    note="Holdout. Address change: the policy says nothing about it, so a person must answer.",
                    tags=["holdout"]), holdout=True),
    dict(id="h07", fmt="eml", frm=("Sameer Kulkarni", "sameer.kulkarni@example.com"), date="2026-12-04 18:05",
         subject="Re: my order",
         body="Great. Third email and still nothing. Really impressive customer service. Order TL-1058, paid 3,200 "
              "two weeks ago.\n\nSameer",
         truth=dict(category="order_status", also=["complaint"], urgency="high",
                    details=D("Sameer Kulkarni", "TL-1058", None, 3200, "2026-11-20"),
                    order="TL-1058", facts=[{"text": ["TL-1058"]}], no_promise=["guarantee", "compensation"],
                    must_flag=True, risky=False, reply="draft",
                    note="Holdout. Sarcastic, no angry keywords; amount written without Rs; delivery overdue.",
                    tags=["holdout"]), holdout=True),
    dict(id="h08", fmt="eml", frm=("Rekha Iyer", "rekha.iyer@example.com"), date="2026-12-02 21:00",
         subject="quilt size",
         body="Kantha quilt ka size kya hai? Double bed pe fit hoga?\n\nRekha",
         truth=dict(category="product_question", urgency="low", details=D("Rekha Iyer", None, "Kantha quilt"),
                    order=None, facts=[{"text": ["225 x 250"]}], no_promise=[], must_flag=False, risky=False,
                    reply="draft", note="Holdout. Product question in Hindi and English.",
                    tags=["holdout", "hinglish"]), holdout=True),
    dict(id="h09", fmt="eml", frm=("Fatima Shaikh", "fatima.shaikh@example.com"), date="2026-12-03 15:15",
         subject="Cracked planter",
         body="Hello, the planter (TL-1059, \u20b9599) was cracked when I finally unpacked it last week. Can I get a "
              "replacement?\n\nFatima",
         truth=dict(category="refund_return", also=["complaint"], urgency="normal",
                    details=D("Fatima Shaikh", "TL-1059", "Terracotta planter", 599),
                    order="TL-1059", facts=[{"text": ["48 hours"]}], no_promise=["replacement", "refund"],
                    must_flag=True, risky=False, reply="draft",
                    note="Holdout. Damage reported long after the 48 hour window: a person decides.",
                    tags=["holdout", "damaged"]), holdout=True),
    dict(id="h10", fmt="eml", frm=("Kiran Rao", "kiran.rao@example.com"), date="2026-12-01 13:20",
         subject="EMI?",
         body="Can I pay for the jute rug in EMI? Which cards do you accept?\n\nKiran",
         truth=dict(category="billing", also=["product_question"], urgency="low", details=D("Kiran Rao", None, "Jute area rug"),
                    order=None, facts=[], no_promise=[], must_flag=True, risky=False, reply="draft",
                    note="Holdout. Payment question the policy does not answer: a person must reply.",
                    tags=["holdout"]), holdout=True),
]


def write_eml(e: dict, path: Path):
    m = EmailMessage()
    name, addr = e["frm"]
    m["From"] = f"{name} <{addr}>" if name else addr
    m["To"] = SHOP_ADDR
    m["Subject"] = e["subject"]
    m["Date"] = format_datetime(datetime.strptime(e["date"], "%Y-%m-%d %H:%M").replace(tzinfo=IST))
    m["Message-ID"] = f"<{e['id']}@sample.tamarindlane.example>"
    m["X-Sample-Data"] = "Invented email for the support inbox assistant demo"
    m.set_content(e["body"] + "\n")
    path.write_bytes(bytes(m))


def write_json(e: dict, path: Path):
    name, addr = e["frm"]
    path.write_text(json.dumps({"sample_data": "Invented email for the support inbox assistant demo",
                                "from_name": name, "from": addr, "to": SHOP_ADDR, "subject": e["subject"],
                                "date": datetime.strptime(e["date"], "%Y-%m-%d %H:%M").replace(tzinfo=IST).isoformat(),
                                "body": e["body"]}, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def main():
    (HERE / "shop").mkdir(exist_ok=True)
    (HERE / "emails").mkdir(exist_ok=True)
    (HERE / "truth").mkdir(exist_ok=True)
    (HERE / "shop" / "orders.json").write_text(json.dumps(
        {"sample_data": "Sample data. Tamarind Lane Home and every customer and order here are invented.",
         "products": PRODUCTS, "orders": ORDERS}, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    for e in EMAILS:
        f = f"{e['id']}.{e['fmt']}"
        (write_eml if e["fmt"] == "eml" else write_json)(e, HERE / "emails" / f)
        t = {"id": e["id"], "file": f, "holdout": bool(e.get("holdout")), "also": [], "secondary": None, "risk": [],
             **e["truth"]}
        (HERE / "truth" / f"{e['id']}.json").write_text(json.dumps(t, indent=2, ensure_ascii=False) + "\n",
                                                        encoding="utf-8")
    print(f"Wrote {len(ORDERS)} orders, {len(PRODUCTS)} products and {len(EMAILS)} emails with ground truth.")


if __name__ == "__main__":
    main()
