"""Mailbox connection, tested only against a local fake IMAP server. Never a real mailbox."""
import json

import pytest
from fastapi.testclient import TestClient

from support_inbox import mailbox
from support_inbox.config import SAMPLES
from tests.fake_imap import FakeImap


@pytest.fixture
def imap(monkeypatch):
    raws = [(SAMPLES / "emails" / f).read_bytes() for f in ("e01.eml", "e02.eml")]
    srv = FakeImap(raws)
    monkeypatch.setenv("SIA_IMAP_HOST", "127.0.0.1")
    monkeypatch.setenv("SIA_IMAP_USER", "shop@example.com")
    monkeypatch.setenv("SIA_IMAP_PASSWORD", "secret")
    yield srv
    srv.close()


def cfg_for(srv, **kw):
    return {"mailbox": {"enabled": True, "port": srv.port, "ssl": False, **kw}}


def test_read_only_by_default(imap):
    got = mailbox.fetch_unread(cfg_for(imap))
    assert len(got) == 2 and b"TL-1042" in got[0][1]
    assert "EXAMINE" in imap.commands and "SELECT" not in imap.commands
    assert not any(c in imap.commands for c in ("UID STORE", "UID COPY", "UID MOVE", "EXPUNGE", "STORE", "APPEND"))
    assert all(not m["seen"] for m in imap.messages.values())


def test_mark_as_read_only_when_turned_on(imap):
    mailbox.fetch_unread(cfg_for(imap, mark_as_read=True))
    assert "SELECT" in imap.commands and "UID STORE" in imap.commands
    assert all(m["seen"] for m in imap.messages.values())


def test_save_draft_appends_with_draft_flag(imap):
    folder = mailbox.save_draft(cfg_for(imap), "Ananya Rao", "ananya.rao@example.com", "Re: test", "Hello")
    assert folder == "Drafts" and imap.appended[0][0] == "Drafts" and "\\Draft" in imap.appended[0][1]
    assert b"To: Ananya Rao <ananya.rao@example.com>" in imap.appended[0][2]


def test_missing_credentials(monkeypatch):
    for k in ("SIA_IMAP_HOST", "SIA_IMAP_USER", "SIA_IMAP_PASSWORD"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setattr("support_inbox.config.load_dotenv", lambda *a, **k: None)
    with pytest.raises(mailbox.MailboxError, match="SIA_IMAP_HOST"):
        mailbox.fetch_unread({"mailbox": {"enabled": True}})


def test_wrong_password(imap, monkeypatch):
    monkeypatch.setenv("SIA_IMAP_PASSWORD", "wrong")
    with pytest.raises(mailbox.MailboxError, match="Could not log in"):
        mailbox.fetch_unread(cfg_for(imap))


def test_app_fetch_dedupes_and_saves_draft(imap, tmp_path, monkeypatch):
    import yaml

    from support_inbox.config import DEFAULTS
    s = yaml.safe_load((DEFAULTS / "settings.yaml").read_text())
    s["shop"] = {k: (str((DEFAULTS / v).resolve()) if isinstance(v, str) and v.startswith("..") else v)
                 for k, v in s["shop"].items()}
    s["mailbox"].update({"enabled": True, "port": imap.port, "ssl": False, "save_drafts": True})
    s["default_engine"] = "offline"
    (tmp_path / "settings.yaml").write_text(yaml.safe_dump(s))
    monkeypatch.setenv("SIA_CONFIG", str(tmp_path / "settings.yaml"))
    from support_inbox.main import create_app
    c = TestClient(create_app(tmp_path / "data"))
    r = c.post("/api/mailbox/fetch").json()
    assert r["imported"] == 2 and r["skipped"] == 0
    assert c.post("/api/mailbox/fetch").json()["imported"] == 0  # same messages are not imported twice
    eid = c.get("/api/emails").json()["emails"][-1]["id"]
    d = c.post(f"/api/emails/{eid}/process").json()
    r = c.post(f"/api/emails/{eid}/approve", json={"who": "Pradeep", "reply": d["result"]["reply"]}).json()
    assert r["draft"]["saved_to"] == "Drafts" and len(imap.appended) == 1
    assert json.loads((tmp_path / "data" / "outbox" / "outbox.json").read_text())["replies"]
