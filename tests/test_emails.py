import json

import pytest

from support_inbox import emails


def test_eml(sample):
    e = sample("e01")
    assert e.from_name == "Ananya Rao" and e.from_addr == "ananya.rao@example.com"
    assert e.date == "2026-12-04" and "TL-1042" in e.body


def test_json(sample):
    e = sample("e15")
    assert e.from_name == "Rahul Gupta" and e.subject == "GST invoice" and e.date == "2026-12-02"


def test_quoted_text_dropped():
    raw = json.dumps({"from": "A <a@example.com>", "body": "New text\n\nOn Mon, 1 Dec 2026 someone wrote:\n> old"}).encode()
    e = emails.load_bytes(raw, "x.json")
    assert e.body == "New text" and e.from_name == "A"


def test_bad_files():
    with pytest.raises(emails.EmailError):
        emails.load_bytes(b"{}", "x.json")
    with pytest.raises(emails.EmailError):
        emails.load_bytes(b"hello", "x.txt")
    with pytest.raises(emails.EmailError):
        emails.load_bytes(b"not json", "x.json")
