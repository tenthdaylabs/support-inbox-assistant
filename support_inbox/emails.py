"""Load one customer email from a .eml file or a JSON file."""
from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass
from datetime import datetime
from email import policy
from email.parser import BytesParser
from email.utils import getaddresses, parsedate_to_datetime
from pathlib import Path

MAX_BODY = 20000


@dataclass
class Email:
    from_name: str
    from_addr: str
    subject: str
    date: str          # ISO date (YYYY-MM-DD) the email was received; policy windows count from here
    sent_at: str       # full timestamp as written in the email, or ""
    body: str
    to: str = ""
    message_id: str = ""

    def to_dict(self) -> dict:
        return asdict(self)

    @property
    def text(self) -> str:
        return f"{self.subject}\n{self.body}"


class EmailError(ValueError):
    pass


def _clean_body(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    # drop quoted earlier messages ("> ..." lines and "On ... wrote:" blocks)
    out = []
    for line in text.split("\n"):
        if re.match(r"^On .{5,80} wrote:\s*$", line):
            break
        if line.startswith(">"):
            continue
        out.append(line.rstrip())
    return "\n".join(out).strip()[:MAX_BODY]


def _date_parts(value: str) -> tuple[str, str]:
    if not value:
        return datetime.now().date().isoformat(), ""
    try:
        dt = parsedate_to_datetime(value)
    except (TypeError, ValueError):
        try:
            dt = datetime.fromisoformat(value)
        except ValueError:
            return datetime.now().date().isoformat(), value
    return dt.date().isoformat(), dt.isoformat()


def parse_eml(raw: bytes) -> Email:
    msg = BytesParser(policy=policy.default).parsebytes(raw)
    addrs = getaddresses([str(msg.get("From", ""))])
    name, addr = addrs[0] if addrs else ("", "")
    part = msg.get_body(preferencelist=("plain", "html"))
    if part is None:
        raise EmailError("The email has no text body.")
    body = part.get_content()
    if part.get_content_type() == "text/html":
        body = re.sub(r"<br\s*/?>|</p>", "\n", body, flags=re.I)
        body = re.sub(r"<[^>]+>", "", body)
    d, full = _date_parts(str(msg.get("Date", "")))
    return Email(from_name=name.strip(), from_addr=addr.strip().lower(), subject=str(msg.get("Subject", "")).strip(),
                 date=d, sent_at=full, body=_clean_body(body), to=str(msg.get("To", "")),
                 message_id=str(msg.get("Message-ID", "")).strip())


def parse_json(raw: bytes) -> Email:
    try:
        j = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise EmailError(f"Not valid JSON: {exc}") from None
    if not isinstance(j, dict) or not j.get("body"):
        raise EmailError("The JSON needs at least a \"body\" field (and ideally \"from\", \"subject\", \"date\").")
    frm = str(j.get("from") or "")
    name = str(j.get("from_name") or "")
    if "<" in frm:
        n2, frm = getaddresses([frm])[0]
        name = name or n2
    d, full = _date_parts(str(j.get("date") or ""))
    return Email(from_name=name.strip(), from_addr=frm.strip().lower(), subject=str(j.get("subject") or "").strip(),
                 date=d, sent_at=full, body=_clean_body(str(j["body"])), to=str(j.get("to") or ""),
                 message_id=str(j.get("message_id") or ""))


def load_bytes(raw: bytes, file_name: str) -> Email:
    ext = Path(file_name).suffix.lower()
    if ext == ".eml":
        return parse_eml(raw)
    if ext == ".json":
        return parse_json(raw)
    raise EmailError("Use a .eml or .json file.")


def load(path: str | Path) -> Email:
    p = Path(path)
    return load_bytes(p.read_bytes(), p.name)
