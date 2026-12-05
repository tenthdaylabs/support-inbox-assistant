"""The shop's own facts: the policy notes and the order data. Replies may only use what is here."""
from __future__ import annotations

import csv
import json
import re
from datetime import date, timedelta
from pathlib import Path

import yaml

from support_inbox import facts
from support_inbox.facts import add_days

# Columns of an orders CSV: one row per order line (the order columns repeat on each line).
# Map your export's column names to these in settings.yaml under shop.orders_columns.
ORDER_COLUMNS = {
    "order_id": "order number, for example TL-1042 (required)",
    "customer_name": "customer's name",
    "customer_email": "customer's email address (required: used to match the sender)",
    "order_date": "date the order was placed",
    "status": "processing, dispatched, delivered, cancelled or returned",
    "product": "product name on this line (required)",
    "quantity": "quantity on this line (default 1)",
    "unit_price": "price of one item on this line",
    "sale_item": "yes if this line was a sale item (sale items are not refunded)",
    "shipping_fee": "shipping charged on the order (0 if free)",
    "order_total": "total charged for the order",
    "payment_method": "UPI, Card, Cash on delivery, ...",
    "charges": "every charge taken, separated by ; (two equal charges = charged twice)",
    "dispatched_date": "date it left the warehouse",
    "expected_date": "expected delivery date",
    "delivered_date": "date it was delivered",
    "courier": "courier name",
    "tracking_number": "tracking number",
    "return_received_date": "date a return reached you",
}
PRODUCT_COLUMNS = ["name", "price", "size", "care", "in_stock", "sale", "aliases"]
YES = {"yes", "y", "true", "1", "x"}


def _num(v, default=0.0) -> float:
    try:
        return float(str(v).replace(",", "").replace("Rs", "").replace("₹", "").strip())
    except (TypeError, ValueError):
        return default


def _date(v) -> str | None:
    v = (v or "").strip()
    if not v:
        return None
    m = re.match(r"^(\d{4})-(\d{2})-(\d{2})", v)
    if m:
        return f"{m.group(1)}-{m.group(2)}-{m.group(3)}"
    m = re.match(r"^(\d{1,2})[/.-](\d{1,2})[/.-](\d{4})", v)
    if m:  # day first
        try:
            return date(int(m.group(3)), int(m.group(2)), int(m.group(1))).isoformat()
        except ValueError:
            return None
    ds = facts.dates(v)
    return ds[0].isoformat() if ds else None


def load_orders_csv(path: Path, columns: dict | None = None) -> list[dict]:
    col = {k: (columns or {}).get(k) or k for k in ORDER_COLUMNS}
    orders: dict[str, dict] = {}
    with open(path, encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            g = lambda k: (row.get(col[k]) or "").strip()  # noqa: E731
            oid = g("order_id")
            if not oid:
                continue
            found = facts.order_numbers(oid)
            oid = found[0] if found else oid
            o = orders.get(oid)
            if not o:
                o = orders[oid] = {
                    "id": oid, "customer": g("customer_name"), "email": g("customer_email").lower(),
                    "placed": _date(g("order_date")), "status": (g("status") or "processing").lower(), "items": [],
                    "shipping_fee": _num(g("shipping_fee")), "payment": g("payment_method") or "",
                    "dispatched": _date(g("dispatched_date")), "expected": _date(g("expected_date")),
                    "delivered": _date(g("delivered_date")), "courier": g("courier") or None,
                    "tracking": g("tracking_number") or None, "return_received": _date(g("return_received_date")),
                    "_total": g("order_total"), "_charges": g("charges"),
                }
            if g("product"):
                o["items"].append({"product": g("product"), "name": g("product"), "qty": int(_num(g("quantity"), 1) or 1),
                                   "price": _num(g("unit_price")), "sale": g("sale_item").lower() in YES})
    for o in orders.values():
        o["items_total"] = sum(i["qty"] * i["price"] for i in o["items"])
        o["total"] = _num(o.pop("_total"), o["items_total"] + o["shipping_fee"]) or o["items_total"] + o["shipping_fee"]
        ch = [c for c in re.split(r"[;|]", o.pop("_charges")) if c.strip()]
        o["charges"] = [_num(c) for c in ch] or [o["total"]]
    return list(orders.values())


def load_products_csv(path: Path) -> list[dict]:
    out = []
    with open(path, encoding="utf-8-sig", newline="") as f:
        for i, row in enumerate(csv.DictReader(f), 1):
            name = (row.get("name") or "").strip()
            if not name:
                continue
            out.append({"id": f"P{i:03d}", "name": name, "price": _num(row.get("price")),
                        "size": (row.get("size") or "").strip(), "care": (row.get("care") or "").strip(),
                        "in_stock": (row.get("in_stock") or "yes").strip().lower() in YES,
                        "sale": (row.get("sale") or "").strip().lower() in YES,
                        "aliases": [a.strip() for a in (row.get("aliases") or "").split(";") if a.strip()]})
    return out


class Shop:
    def __init__(self, policy_path: Path, orders_path: Path, products_path: Path | None = None,
                 columns: dict | None = None, order_prefix: str = "TL-"):
        facts.set_order_prefix(order_prefix)
        self.policy = yaml.safe_load(Path(policy_path).read_text(encoding="utf-8")) or {}
        orders_path = Path(orders_path)
        if orders_path.suffix.lower() == ".csv":
            orders = load_orders_csv(orders_path, columns)
            products = load_products_csv(Path(products_path)) if products_path and Path(products_path).exists() else []
            by_name = {p["name"].lower(): p for p in products}
            for o in orders:  # link order lines to the product list by name
                for it in o["items"]:
                    p = by_name.get(it["name"].lower())
                    if p:
                        it["product"] = p["id"]
                        it["sale"] = it["sale"] or p["sale"]
        else:
            data = json.loads(orders_path.read_text(encoding="utf-8"))
            orders, products = data.get("orders", []), data.get("products", [])
            if products_path and Path(products_path).exists():
                products = load_products_csv(Path(products_path))
        self.products = products
        self.orders = {o["id"]: o for o in orders}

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


def make_shop(cfg: dict) -> Shop:
    from support_inbox.config import resolve, shop_paths
    s = cfg.get("shop", {})
    pol, orders = shop_paths(cfg)
    return Shop(pol, orders, resolve(cfg, s.get("products_file")), s.get("orders_columns"), s.get("order_prefix", "TL-"))
