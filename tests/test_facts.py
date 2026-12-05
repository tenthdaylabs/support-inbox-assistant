from datetime import date

from support_inbox import facts


def test_order_numbers_normalised():
    assert facts.order_numbers("order TL1053 and tl-1042, again TL 1053") == ["TL-1053", "TL-1042"]


def test_amounts():
    assert facts.amounts("Rs 2,650 and ₹599 and INR 1,00,000.50") == [2650, 599, 100000.5]
    assert facts.amounts("paid 3,200 two weeks ago") == []


def test_dates_with_and_without_year():
    ref = date(2026, 12, 4)
    assert facts.dates("expected on 8 Dec 2026", ref) == [date(2026, 12, 8)]
    assert facts.dates("it came on 30 Nov", ref) == [date(2026, 11, 30)]
    assert facts.dates("by December 10th", ref) == [date(2026, 12, 10)]
    assert facts.dates("2026-11-18 and 05/12/2026", ref) == [date(2026, 11, 18), date(2026, 12, 5)]


def test_day_counts():
    assert facts.day_counts("within 5 to 7 business days, or 48 hours, ten days") == [5, 7, 48, 10]


def test_promises_and_negation():
    assert "refund" in facts.promises("The refund of Rs 978 will reach you soon.")
    assert "refund" in facts.promises("It can be cancelled with a full refund of Rs 1,498.")
    assert facts.promises("I am not able to offer a refund under our policy.") == {}
    assert facts.promises("The shipping fee is not refunded.") == {}
    assert facts.promises("I am sorry, but we cannot guarantee a delivery date.") == {}
    assert "guarantee" in facts.promises("We guarantee it will reach you by 10 Dec.")
    assert "compensation" in facts.promises("Here is a discount code for you.")


def test_money_format():
    assert facts.fmt_money(2380) == "Rs 2,380"
    assert facts.fmt_money(150000) == "Rs 1,50,000"
