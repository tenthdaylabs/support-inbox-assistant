"""The shop's own facts: the policy notes and the order data. Replies may only use what is here."""
from __future__ import annotations

import json
import re
from datetime import date, timedelta
from pathlib import Path

import yaml

from app.facts import add_days


class Shop:
    def __init__(self, policy_path: Path, orders_path: Path):
        self.policy = yaml.safe_load(Path(policy_path).read_text(encoding="utf-8")) or {}
        data = json.loads(Path(orders_path).read_text(encoding="utf-8"))
        self.products = data.get("products", [])
        self.orders = {o["id"]: o for o in data.get("orders", [])}

    # ------------------------------------------------------------ lookups

    @property
    def name(self) -> str:
        return self.policy.get("shop", {}).get("name", "the shop")

    def order(self, oid: str | None) -> dict | None:
        return self.orders.get(oid) if oid else None

    def orders_for(self, addr: str) -> list[dict]:
        addr = (addr or "").lower()
        return sorted([o for o in self.orders.values() if o["email"].lower() == addr], key=lambda o: o["placed"],
                      reverse=True)

    def find_product(self, text: str) -> dict | None:
        """The product named in the text: the earliest mention wins, longer aliases before shorter ones."""
        t = (text or "").lower()
        best = None
        for p in self.products:
            for a in [p["name"].lower()] + [x.lower() for x in p.get("aliases", [])]:
                m = re.search(r"\b" + re.escape(a) + r"\b", t)
                if m and (best is None or (m.start(), -len(a)) < (best[0], -best[1])):
                    best = (m.start(), len(a), p)
        return best[2] if best else None

    def product(self, pid: str) -> dict | None:
        return next((p for p in self.products if p["id"] == pid), None)

    # ------------------------------------------------------------ policy maths

    def return_deadline(self, o: dict) -> date | None:
        if not o.get("delivered"):
            return None
        return add_days(o["delivered"], int(self.policy["returns"]["window_days"]))

    def within_return_window(self, o: dict, on: date) -> bool:
        dl = self.return_deadline(o)
        return bool(dl and on <= dl)

    def within_damage_window(self, o: dict, on: date) -> bool:
        if not o.get("delivered"):
            return False
        hours = int(self.policy["damaged"]["report_within_hours"])
        return on <= date.fromisoformat(o["delivered"]) + timedelta(hours=hours) - timedelta(days=0)

    def shipping_charged_in_error(self, o: dict) -> bool:
        free_above = float(self.policy["delivery"]["free_shipping_above"])
        return o.get("shipping_fee", 0) > 0 and o.get("items_total", 0) > free_above

    def duplicate_charge(self, o: dict) -> float | None:
        ch = o.get("charges") or []
        return float(ch[1]) if len(ch) > 1 else None

    # ------------------------------------------------------------ allowed facts for the checks

    def policy_numbers(self) -> set[int]:
        """Every whole number written in the policy file (day counts, hours, fees)."""
        nums: set[int] = set()

        def walk(v):
            if isinstance(v, dict):
                for x in v.values():
                    walk(x)
            elif isinstance(v, list):
                for x in v:
                    walk(x)
            elif isinstance(v, bool):
                return
            elif isinstance(v, (int, float)):
                nums.add(int(v))
            elif isinstance(v, str):
                nums.update(int(n) for n in re.findall(r"\d+", v))
        walk(self.policy)
        return nums

    def policy_amounts(self) -> set[float]:
        d = self.policy.get("delivery", {})
        return {float(d.get("standard_fee", 0)), float(d.get("express_fee", 0)), float(d.get("free_shipping_above", 0))}

    def order_amounts(self, o: dict) -> set[float]:
        a = {float(o["total"]), float(o["items_total"]), float(o.get("shipping_fee", 0))}
        for it in o["items"]:
            a.add(float(it["price"]))
            a.add(float(it["price"] * it["qty"]))
        a.update(float(c) for c in o.get("charges", []))
        return a

    def order_dates(self, o: dict) -> set[date]:
        ds = {date.fromisoformat(o[k]) for k in ("placed", "dispatched", "expected", "delivered", "return_received")
              if o.get(k)}
        dl = self.return_deadline(o)
        if dl:
            ds.add(dl)
        return ds

    def product_amounts(self) -> set[float]:
        return {float(p["price"]) for p in self.products}
