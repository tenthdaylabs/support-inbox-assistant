"""The one interface every engine implements, and the order lookup both engines share."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field

from app import facts
from app.emails import Email
from app.shop import Shop

CATEGORIES = ["order_status", "refund_return", "complaint", "billing", "product_question", "other", "spam"]
CATEGORY_LABELS = {"order_status": "Order status", "refund_return": "Refund or return", "complaint": "Complaint",
                   "billing": "Billing question", "product_question": "Product question", "other": "Other",
                   "spam": "Spam"}
URGENCIES = ["low", "normal", "high"]
DETAIL_FIELDS = ["customer_name", "order_number", "product", "amount", "date"]
RISKS = {"legal": "Legal threat", "safety": "Safety issue", "angry": "Very angry customer",
         "over_limit": "Refund above the limit"}


@dataclass
class Result:
    category: str
    urgency: str
    details: dict
    reply: str
    reply_kind: str                      # draft, holding (risky: a person writes the real answer) or none (spam)
    engine: str
    secondary: str | None = None         # a second question in the same email
    risk: list = field(default_factory=list)       # keys of RISKS
    confidence: dict = field(default_factory=dict)  # category, urgency, details, reply -> 0..1
    order_id: str | None = None          # the order the reply is about, as looked up by the code
    order_match: str = "none"            # number, sender (by the sender's address only), none
    notes: list = field(default_factory=list)
    seconds: float = 0.0
    usage: dict = field(default_factory=dict)  # tokens_in, tokens_out, cost_usd

    def to_dict(self) -> dict:
        d = asdict(self)
        d["seconds"] = round(self.seconds, 4)
        return d


class Engine:
    name = "base"

    def __init__(self, shop: Shop, config: dict):
        self.shop, self.config = shop, config

    def process(self, email: Email) -> Result:  # pragma: no cover - interface
        raise NotImplementedError


def match_order(email: Email, shop: Shop) -> tuple[dict | None, str, list[str]]:
    """Find the order an email is about. Done by code for both engines, so the model never invents one.

    Returns (order, how, numbers written in the email). how is "number", "sender" or "none".
    """
    nums = facts.order_numbers(email.text)
    for n in nums:
        o = shop.order(n)
        if o:
            return o, "number", nums
    mine = shop.orders_for(email.from_addr)
    if mine:
        return mine[0], "sender", nums
    return None, "none", nums


def get_engine(name: str | None, shop: Shop, config: dict, **kwargs) -> Engine:
    name = name or config.get("default_engine", "offline")
    if name == "offline":
        from app.engines.offline import OfflineEngine
        return OfflineEngine(shop, config)
    if name == "model" or name.startswith("model:"):
        from app.engines.llm import ModelEngine
        model_key = name.split(":", 1)[1] if ":" in name else None
        return ModelEngine(shop, config, model_key=model_key, **kwargs)
    raise ValueError(f"Unknown engine: {name}")
