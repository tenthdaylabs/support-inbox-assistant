"""The language model engine, tested against a fake provider. No network, no key."""
import json

import httpx
import pytest

from app.engines.llm import ModelEngine, ModelEngineError

FAKE_KEY = "test-key-not-real-123"
GOOD = {
    "category": "order_status", "secondary": None, "urgency": "normal",
    "details": {"customer_name": "Ananya Rao", "order_number": "TL-1042", "product": "Handloom cotton throw",
                "amount": None, "date": None},
    "risk": [], "reply_kind": "draft",
    "reply": "Hi Ananya,\n\nOrder TL-1042 is on its way and should arrive on 8 Dec 2026.\n\nTamarind Lane Home support",
    "confidence": {"category": 0.95, "urgency": 0.8, "details": 0.9, "reply": 0.85},
}


def ok(content, usage=None):
    return httpx.Response(200, json={"choices": [{"message": {"content": content}}],
                                     "usage": usage or {"prompt_tokens": 2000, "completion_tokens": 300}})


def engine(shop, cfg, handler, **kw):
    return ModelEngine(shop, cfg, transport=httpx.MockTransport(handler), api_key=FAKE_KEY, **kw)


def test_request_and_result(shop, cfg, sample):
    seen = {}

    def handler(req):
        seen["url"], seen["auth"], seen["body"] = str(req.url), req.headers["authorization"], json.loads(req.content)
        return ok(json.dumps(GOOD))

    r = engine(shop, cfg, handler).process(sample("e01"))
    m = cfg["models"][cfg["model_engine"]["model"]]
    body = seen["body"]
    user = body["messages"][1]["content"]
    assert seen["url"].endswith("/chat/completions") and seen["auth"] == f"Bearer {FAKE_KEY}"
    assert body["model"] == m["id"] and body["response_format"]["type"] == "json_schema"
    assert "returns:" in user and '"TL-1042"' in user          # policy and the order the code found
    assert "TL-1043" not in user and "rohan" not in user.lower()  # never other customers' orders
    assert r.category == "order_status" and r.order_id == "TL-1042" and "8 Dec 2026" in r.reply
    expected = 2000 / 1e6 * m["usd_per_million_input"] + 300 / 1e6 * m["usd_per_million_output"]
    assert r.usage["cost_usd"] == pytest.approx(expected, abs=1e-6) and r.usage["tokens_in"] == 2000


def test_order_of_another_address_is_not_sent(shop, cfg, sample):
    import dataclasses
    seen = {}

    def handler(req):
        seen["user"] = json.loads(req.content)["messages"][1]["content"]
        return ok(json.dumps(GOOD))

    e = dataclasses.replace(sample("e01"), from_addr="someone.else@example.com")
    engine(shop, cfg, handler).process(e)
    assert "belongs to a different email address" in seen["user"] and "ananya.rao@example.com" not in seen["user"]


def test_bad_values_are_cleaned(shop, cfg, sample):
    bad = {**GOOD, "category": "shipping", "urgency": "extreme", "risk": ["legal", "made_up"],
           "details": {**GOOD["details"], "amount": "lots"}}
    r = engine(shop, cfg, lambda req: ok("```json\n" + json.dumps(bad) + "\n```")).process(sample("e01"))
    assert r.category == "other" and r.urgency == "normal" and r.risk == ["legal"] and r.details["amount"] is None
    assert r.notes


def test_bad_json_is_a_clear_error(shop, cfg, sample):
    with pytest.raises(ModelEngineError, match="valid JSON"):
        engine(shop, cfg, lambda req: ok("sorry, I cannot")).process(sample("e01"))


def test_retries_once_on_503(shop, cfg, sample):
    calls = []

    def handler(req):
        calls.append(1)
        return httpx.Response(503, json={"error": {"message": "busy"}}) if len(calls) == 1 else ok(json.dumps(GOOD))

    assert engine(shop, cfg, handler).process(sample("e01")).category == "order_status" and len(calls) == 2


def test_http_error_does_not_leak_key(shop, cfg, sample):
    with pytest.raises(ModelEngineError) as ei:
        engine(shop, cfg, lambda req: httpx.Response(401, json={"error": {"message": "invalid key"}})).process(sample("e01"))
    assert "401" in str(ei.value) and FAKE_KEY not in str(ei.value)


def test_timeout(shop, cfg, sample):
    def handler(req):
        raise httpx.ReadTimeout("slow", request=req)

    with pytest.raises(ModelEngineError, match="timed out"):
        engine(shop, cfg, handler).process(sample("e01"))


def test_missing_key_message(shop, cfg, sample, monkeypatch):
    env = cfg["providers"][cfg["model_engine"]["provider"]]["api_key_env"]
    monkeypatch.delenv(env, raising=False)
    monkeypatch.setattr("app.engines.llm.load_dotenv", lambda *a, **k: None)
    eng = ModelEngine(shop, cfg, transport=httpx.MockTransport(lambda r: ok("{}")))
    with pytest.raises(ModelEngineError, match=env):
        eng.process(sample("e01"))


def test_unknown_model_key(shop, cfg):
    with pytest.raises(ModelEngineError):
        ModelEngine(shop, cfg, model_key="no-such-model")


def test_checks_catch_a_model_that_promises_too_much(shop, cfg, sample):
    """A fake model that ignores the policy: the checks must flag it."""
    from app.checks import run_checks
    wild = {**GOOD, "category": "refund_return", "reply": "Hi Kavya, we will refund Rs 3,200 today and add a voucher."}
    e = sample("e03")
    r = engine(shop, cfg, lambda req: ok(json.dumps(wild))).process(e).to_dict()
    ck = run_checks(e, r, r["reply"], shop, cfg["checks"])
    msg = next(c["message"] for c in ck["checks"] if c["id"] == "promises")
    assert ck["needs_person"] and "returns window closed" in msg and "voucher" in msg


def test_full_evaluation_with_fake_model(shop, cfg):
    from app.evaluate import evaluate
    eng = engine(shop, cfg, lambda req: ok(json.dumps(GOOD), {"prompt_tokens": 1000, "completion_tokens": 100}))
    rep = evaluate("model", engine=eng)
    s = rep["summary"]
    assert s["tokens_in"] == 1000 * s["emails"] and s["cost_usd"] > 0
    assert s["risky_flagged"] == s["risky"]  # the checks' own risk scan still flags them


def test_provider_cost_wins_and_estimate(shop, cfg, sample):
    usage = {"prompt_tokens": 2000, "completion_tokens": 300, "cost": 0.00123}
    r = engine(shop, cfg, lambda req: ok(json.dumps(GOOD), usage)).process(sample("e01"))
    assert r.usage["cost_usd"] == 0.00123 and r.usage["cost_source"] == "provider"
    est = ModelEngine(shop, cfg, api_key=FAKE_KEY).estimate(sample("e01"))
    assert 500 < est["tokens_in"] < 6000 and est["usd"] > 0
