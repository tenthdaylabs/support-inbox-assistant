import json

import pytest
from fastapi.testclient import TestClient

from support_inbox.main import create_app


@pytest.fixture
def client(tmp_path):
    return TestClient(create_app(tmp_path)), tmp_path


def add(c, sid):
    r = c.post(f"/api/samples/{sid}?who=Tester")
    assert r.status_code == 200
    eid = r.json()["id"]
    r = c.post(f"/api/emails/{eid}/process?engine=offline")
    assert r.status_code == 200
    return eid, r.json()


def test_clean_flow_to_outbox(client):
    c, data = client
    eid, d = add(c, "e01")
    assert d["status"] == "Drafted" and d["result"]["category"] == "order_status" and d["order"]["id"] == "TL-1042"
    res = d["result"]
    body = {"category": res["category"], "urgency": res["urgency"], "details": res["details"], "reply": res["reply"]}
    assert c.post(f"/api/emails/{eid}/approve", json=body).status_code == 400  # needs a name
    r = c.post(f"/api/emails/{eid}/approve", json={**body, "who": "Pradeep"})
    assert r.status_code == 200 and r.json()["outbox"]["count"] == 1
    ob = json.loads((data / "outbox" / "outbox.json").read_text())
    assert ob["replies"][0]["to"] == "ananya.rao@example.com" and ob["replies"][0]["sent"] is False
    assert "Nothing here has been sent" in (data / "outbox" / "outbox.txt").read_text()
    assert c.post(f"/api/emails/{eid}/approve", json={**body, "who": "Pradeep"}).status_code == 409


def test_risky_needs_ack_and_logs_edit(client):
    c, data = client
    eid, d = add(c, "e04")
    assert d["status"] == "Needs a person" and "angry" in d["checks"]["risk"]
    res = d["result"]
    edited = res["reply"].replace("A person from our team", "I have looked at your order myself. Our manager")
    body = {"category": "refund_return", "urgency": "high", "details": res["details"], "reply": edited, "who": "Pradeep"}
    r = c.post(f"/api/emails/{eid}/approve", json=body)
    assert r.status_code == 409 and r.json()["needs_ack"]
    r = c.post(f"/api/emails/{eid}/approve", json={**body, "acknowledge_flags": True})
    assert r.status_code == 200
    a = r.json()["audit"]
    assert a["who"] == "Pradeep" and a["detail"]["reply_edited"] and a["detail"]["fields_changed"]["category"]["to"] == "refund_return"
    assert a["detail"]["open_flags_acknowledged"]
    item = c.get("/api/outbox").json()["replies"][0]
    assert "Our manager" in item["body"] and item["audit"]["reply_edited"]


def test_check_endpoint_reruns_on_edit(client):
    c, _ = client
    eid, d = add(c, "e02")
    res = d["result"]
    r = c.post(f"/api/emails/{eid}/check", json={"reply": res["reply"] + "\nWe guarantee a full refund in 2 days."})
    ids = {x["id"]: x["status"] for x in r.json()["checks"]}
    assert ids["promises"] == "fail"


def test_spam_is_archived_not_outboxed(client):
    c, _ = client
    eid, d = add(c, "e12")
    r = c.post(f"/api/emails/{eid}/approve", json={"who": "Pradeep", "reply": ""})
    assert r.status_code == 200 and r.json()["archived"] and c.get("/api/outbox").json()["replies"] == []


def test_send_back(client):
    c, _ = client
    eid, _ = add(c, "e05")
    assert c.post(f"/api/emails/{eid}/send-back", json={"who": "Pradeep", "note": "Ask the owner"}).json()["status"] == "Sent back"
    assert c.get(f"/api/emails/{eid}").json()["status"] == "Sent back"


def test_upload_and_bad_upload(client):
    c, _ = client
    raw = b'{"from": "Test <t@example.com>", "subject": "Hi", "body": "Where is my order TL-1042?"}'
    r = c.post("/api/emails", files={"file": ("x.json", raw, "application/json")})
    assert r.status_code == 200
    r = c.post("/api/emails", files={"file": ("x.pdf", b"%PDF", "application/pdf")})
    assert r.status_code == 400


def test_bad_sample_id(client):
    c, _ = client
    assert c.post("/api/samples/..%2Fx").status_code in (400, 404)
    assert c.post("/api/samples/zz99").status_code == 404


def test_index_and_info(client):
    c, _ = client
    assert "Support inbox assistant" in c.get("/").text
    assert c.get("/api/info").json()["shop"] == "Tamarind Lane Home"
