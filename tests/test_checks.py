from support_inbox.checks import run_checks
from support_inbox.engines.offline import OfflineEngine
from support_inbox.evaluate import PLANTED, planted_test


def result(eng, e):
    return eng.process(e).to_dict()


def status(ck, cid):
    return next((c["status"] for c in ck["checks"] if c["id"] == cid), None)


def test_clean_email_passes(shop, cfg, sample):
    e = sample("e01")
    r = result(OfflineEngine(shop, cfg), e)
    ck = run_checks(e, r, r["reply"], shop, cfg["checks"])
    assert not ck["needs_person"], ck


def test_every_planted_fault_is_caught(shop, cfg):
    rows = planted_test(shop, cfg["checks"])
    assert len(rows) == len(PLANTED)
    missed = [r["fault"] for r in rows if not r["caught"]]
    assert missed == []


def test_edited_reply_is_rechecked(shop, cfg, sample):
    e = sample("e02")
    r = result(OfflineEngine(shop, cfg), e)
    bad = r["reply"].replace("10 Dec 2026", "20 Dec 2026")
    ck = run_checks(e, r, bad, shop, cfg["checks"])
    assert status(ck, "dates") == "fail" and "20 Dec 2026" in next(c["message"] for c in ck["checks"] if c["id"] == "dates")


def test_risk_found_even_if_engine_missed_it(shop, cfg, sample):
    e = sample("e05")
    r = {**result(OfflineEngine(shop, cfg), e), "risk": [], "reply_kind": "draft"}
    ck = run_checks(e, r, "Thanks, we will look.", shop, cfg["checks"])
    assert "legal" in ck["risk"] and ck["needs_person"]


def test_order_of_another_customer(shop, cfg, sample):
    e = sample("e01")
    r = {**result(OfflineEngine(shop, cfg), e), "order_id": "TL-1043"}
    ck = run_checks(e, r, r["reply"], shop, cfg["checks"])
    assert status(ck, "owner") == "fail"


def test_refund_limit_from_config(shop, cfg, sample):
    e = sample("e17")
    high = {**cfg, "checks": {**cfg["checks"], "refund_limit": 10000}}
    r = result(OfflineEngine(shop, high), e)
    ck = run_checks(e, r, r["reply"], shop, high["checks"])
    assert "over_limit" not in ck["risk"] and r["reply_kind"] == "draft"
    assert not ck["needs_person"]


def test_spam_reply_needs_nothing(shop, cfg, sample):
    e = sample("e12")
    r = result(OfflineEngine(shop, cfg), e)
    ck = run_checks(e, r, "", shop, cfg["checks"])
    assert not ck["needs_person"]
