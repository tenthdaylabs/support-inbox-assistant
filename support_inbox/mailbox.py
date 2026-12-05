"""Optional mailbox connection over IMAP. Read only by default.

- Reading: the folder is opened read only (EXAMINE) and messages are fetched with BODY.PEEK, so nothing is
  marked as read, moved or deleted. Only if mailbox.mark_as_read is true is the folder opened for writing,
  and then the only change made is the Seen flag on imported messages.
- Drafts: if mailbox.save_drafts is true, an approved reply is appended to the Drafts folder with the
  Draft flag. It is not sent. There is no SMTP code in this tool.
- Credentials: only from environment variables (or a .env file) or the system keyring, never from settings.yaml.
"""
from __future__ import annotations

import imaplib
import re
import time
from email.message import EmailMessage
from email.utils import formataddr, make_msgid

from support_inbox.config import secret


class MailboxError(RuntimeError):
    pass


def settings(cfg: dict) -> dict:
    m = dict(cfg.get("mailbox") or {})
    m.setdefault("enabled", False)
    m.setdefault("port", 993)
    m.setdefault("ssl", True)
    m.setdefault("folder", "INBOX")
    m.setdefault("max_messages", 50)
    m.setdefault("mark_as_read", False)
    m.setdefault("save_drafts", False)
    m.setdefault("drafts_folder", "Drafts")
    for k, d in (("host_env", "SIA_IMAP_HOST"), ("user_env", "SIA_IMAP_USER"), ("password_env", "SIA_IMAP_PASSWORD")):
        m.setdefault(k, d)
    return m


def _connect(m: dict) -> imaplib.IMAP4:
    host, user, pw = secret(m["host_env"]), secret(m["user_env"]), secret(m["password_env"])
    if not (host and user and pw):
        raise MailboxError(f"Set {m['host_env']}, {m['user_env']} and {m['password_env']} in the environment, a .env "
                           f"file or the system keyring.")
    try:
        conn = imaplib.IMAP4_SSL(host, int(m["port"])) if m["ssl"] else imaplib.IMAP4(host, int(m["port"]))
        conn.login(user, pw)
    except (OSError, imaplib.IMAP4.error) as exc:
        raise MailboxError(f"Could not log in to {host}: {type(exc).__name__}") from None
    return conn


def fetch_unread(cfg: dict) -> list[tuple[str, bytes]]:
    """Unread messages in the chosen folder, as (uid, raw bytes). Read only unless mark_as_read is on."""
    m = settings(cfg)
    conn = _connect(m)
    try:
        typ, _ = conn.select(_q(m["folder"]), readonly=not m["mark_as_read"])
        if typ != "OK":
            raise MailboxError(f"No folder named {m['folder']}.")
        typ, data = conn.uid("SEARCH", None, "UNSEEN")
        uids = (data[0] or b"").split()[-int(m["max_messages"]):]
        out = []
        for uid in uids:
            typ, parts = conn.uid("FETCH", uid, "(BODY.PEEK[])")
            raw = next((p[1] for p in parts if isinstance(p, tuple) and len(p) > 1), None)
            if typ == "OK" and raw:
                out.append((uid.decode(), raw))
        if m["mark_as_read"] and out:
            conn.uid("STORE", b",".join(u.encode() for u, _ in out), "+FLAGS", r"(\Seen)")
        return out
    finally:
        try:
            conn.logout()
        except Exception:
            pass


def save_draft(cfg: dict, to_name: str, to_addr: str, subject: str, body: str, in_reply_to: str | None = None) -> str:
    """Append the approved reply to the Drafts folder with the Draft flag. Nothing is sent."""
    m = settings(cfg)
    msg = EmailMessage()
    sender = secret(m["user_env"])
    msg["From"] = sender
    msg["To"] = formataddr((to_name or "", to_addr))
    msg["Subject"] = subject
    msg["Message-ID"] = make_msgid()
    if in_reply_to:
        msg["In-Reply-To"] = in_reply_to
        msg["References"] = in_reply_to
    msg.set_content(body)
    conn = _connect(m)
    try:
        typ, data = conn.append(_q(m["drafts_folder"]), r"(\Draft)", imaplib.Time2Internaldate(time.time()),
                                bytes(msg))
        if typ != "OK":
            raise MailboxError(f"The server did not save the draft: {data!r}")
        return m["drafts_folder"]
    finally:
        try:
            conn.logout()
        except Exception:
            pass


def _q(name: str) -> str:
    return name if re.fullmatch(r"[A-Za-z0-9_./-]+", name) else '"' + name.replace('"', r'\"') + '"'
