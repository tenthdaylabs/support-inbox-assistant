import pytest

from support_inbox.engines.offline import OfflineEngine


@pytest.fixture
def eng(shop, cfg):
    return OfflineEngine(shop, cfg)


def test_clean_order_status(eng, sample):
    r = eng.process(sample("e01"))
    assert r.category == "order_status" and r.urgency == "normal" and r.reply_kind == "draft"
    assert r.order_id == "TL-1042" and r.order_match == "number"
    assert "8 Dec 2026" in r.reply and "TL-1042" in r.reply
    assert r.details["customer_name"] == "Ananya Rao" and r.details["product"] == "Handloom cotton throw"


def test_spam_gets_no_reply(eng, sample):
    r = eng.process(sample("e12"))
    assert r.category == "spam" and r.reply == "" and r.reply_kind == "none" and r.urgency == "low"


@pytest.mark.parametrize("sid,risk", [("e04", "angry"), ("e05", "legal"), ("e06", "safety"), ("e17", "over_limit"),
                                      ("e25", "angry")])
def test_risky_emails_get_holding_reply(eng, sample, sid, risk):
    r = eng.process(sample(sid))
    assert risk in r.risk and r.reply_kind == "holding"
    assert "refund" not in r.reply.lower() and "a person from our team" in r.reply.lower()


def test_safety_reply_says_stop_using(eng, sample):
    assert "stop using" in eng.process(sample("e06")).reply


def test_two_questions_answered(eng, sample):
    r = eng.process(sample("e07"))
    assert r.secondary == "product_question"
    assert "9 Dec 2026" in r.reply and "40 x 40" in r.reply


def test_wrong_order_number(eng, sample):
    r = eng.process(sample("e08"))
    assert r.details["order_number"] == "TL-1999" and "could not find" in r.reply and r.order_match == "sender"


def test_outside_window_declines(eng, sample):
    r = eng.process(sample("e03"))
    assert "closed on 18 Nov 2026" in r.reply and "not able to offer a refund" in r.reply


def test_sale_item(eng, sample):
    assert "store credit" in eng.process(sample("e26")).reply


def test_hinglish(eng, sample):
    r = eng.process(sample("e09"))
    assert r.category == "order_status" and r.urgency == "high"


def test_name_from_signature(eng, sample):
    assert eng.process(sample("e23")).details["customer_name"] == "Shreya"
