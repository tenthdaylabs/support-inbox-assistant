"""A person's own workspace: init, CSV orders with a column mapping, and the app running on it."""
import json

import pytest
import yaml
from fastapi.testclient import TestClient

from support_inbox import cli, facts
from support_inbox.config import load_config
from support_inbox.shop import make_shop


@pytest.fixture
def ws(tmp_path, monkeypatch):
    folder = tmp_path / "shop"
    assert cli.main(["init", str(folder)]) == 0
    monkeypatch.setenv("SIA_WORKSPACE", str(folder))
    monkeypatch.delenv("SIA_CONFIG", raising=False)
    yield folder
    facts.set_order_prefix("TL-")


def test_init_makes_a_working_workspace(ws):
    for f in ("settings.yaml", "policy.yaml", "orders.csv", "products.csv", ".env.example"):
        assert (ws / f).exists()
    assert "KEY=\n" in (ws / ".env.example").read_text() or "OPENROUTER_API_KEY=" in (ws / ".env.example").read_text()
    cfg = load_config()
    assert not cfg["_demo"]
    shop = make_shop(cfg)
    o = shop.order("EX-1002")
    assert o["total"] == 2049 and len(o["items"]) == 2 and o["items"][1]["sale"] and o["delivered"] == "2026-11-25"
    assert cli.main(["doctor", str(ws)]) == 0


def test_app_on_workspace(ws):
    from support_inbox.main import create_app
    c = TestClient(create_app())
    assert c.get("/api/samples").json() == []  # sample emails belong to the demo shop only
    raw = json.dumps({"from": "Example Customer <customer@example.com>", "subject": "Where is EX1001?",
                      "date": "2026-12-04T10:00:00+05:30", "body": "Hi, where is my order EX1001?"}).encode()
    eid = c.post("/api/emails", files={"file": ("m.json", raw, "application/json")}).json()["id"]
    d = c.post(f"/api/emails/{eid}/process?engine=offline").json()
    assert d["result"]["order_id"] == "EX-1001" and "8 Dec 2026" in d["result"]["reply"]
    assert "EX123456" in d["result"]["reply"] and not d["checks"]["needs_person"]
    assert (ws / "data" / "inbox.db").exists()


def test_column_mapping_and_hash_prefix(tmp_path):
    from support_inbox.shop import Shop
    (tmp_path / "p.yaml").write_text("shop: {name: X}\nreturns: {window_days: 7}\n")
    (tmp_path / "o.csv").write_text("Name,Email,Lineitem name,Lineitem quantity,Lineitem price,Total,Created at\n"
                                   "#1001,a@example.com,Mug,2,300,600,05/12/2026\n")
    cols = {"order_id": "Name", "customer_email": "Email", "product": "Lineitem name", "quantity": "Lineitem quantity",
            "unit_price": "Lineitem price", "order_total": "Total", "order_date": "Created at"}
    try:
        s = Shop(tmp_path / "p.yaml", tmp_path / "o.csv", None, cols, "#")
        o = s.order("#1001")
        assert o and o["placed"] == "2026-12-05" and o["items"][0]["qty"] == 2 and o["total"] == 600
        assert facts.order_numbers("my order #1001 please") == ["#1001"]
    finally:
        facts.set_order_prefix("TL-")


def test_settings_yaml_has_no_secrets(ws):
    text = (ws / "settings.yaml").read_text()
    assert "api_key_env" in text and not any(k in yaml.safe_load(text) for k in ("api_key", "password"))
