"""SQLite store for emails, results and the audit log, plus the outbox files.

Nothing here sends anything. Approved replies are written to data/outbox/outbox.json and
outbox.txt for a person to copy into their own mail program.
"""
from __future__ import annotations

import json
import sqlite3
import threading
from datetime import datetime
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS emails (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  file_name TEXT NOT NULL,
  email_json TEXT NOT NULL,
  added_at TEXT NOT NULL,
  status TEXT NOT NULL,
  engine TEXT,
  result_json TEXT,
  checks_json TEXT,
  final_json TEXT,
  decided_at TEXT,
  decided_by TEXT,
  note TEXT
);
CREATE TABLE IF NOT EXISTS audit (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  email_id INTEGER,
  at TEXT NOT NULL,
  who TEXT NOT NULL,
  action TEXT NOT NULL,
  detail TEXT
);
"""
STATUSES = ["New", "Drafted", "Needs a person", "Approved", "Sent back"]


def now() -> str:
    return datetime.now().isoformat(timespec="seconds")


class Store:
    def __init__(self, data_dir: Path):
        self.dir = Path(data_dir)
        (self.dir / "outbox").mkdir(parents=True, exist_ok=True)
        self.db_path = self.dir / "inbox.db"
        self._lock = threading.Lock()
        with self._conn() as c:
            c.executescript(SCHEMA)
            cols = [r[1] for r in c.execute("PRAGMA table_info(emails)")]
            if "message_id" not in cols:
                c.execute("ALTER TABLE emails ADD COLUMN message_id TEXT")
                c.execute("ALTER TABLE emails ADD COLUMN source TEXT")

    def _conn(self):
        c = sqlite3.connect(self.db_path, timeout=10)
        c.row_factory = sqlite3.Row
        return c

    def _log(self, c, eid, who, action, detail):
        c.execute("INSERT INTO audit (email_id, at, who, action, detail) VALUES (?,?,?,?,?)",
                  (eid, now(), who, action, json.dumps(detail, ensure_ascii=False)))

    def add(self, file_name: str, email: dict, who: str = "system", source: str = "file") -> int:
        with self._lock, self._conn() as c:
            cur = c.execute("INSERT INTO emails (file_name, email_json, added_at, status, message_id, source) "
                            "VALUES (?,?,?,?,?,?)", (file_name, json.dumps(email, ensure_ascii=False), now(), "New",
                                                     email.get("message_id") or None, source))
            eid = cur.lastrowid
            self._log(c, eid, who, "added", {"file": file_name, "source": source})
            return eid

    def has_message(self, message_id: str) -> bool:
        if not message_id:
            return False
        with self._conn() as c:
            return c.execute("SELECT 1 FROM emails WHERE message_id=?", (message_id,)).fetchone() is not None

    def get(self, eid: int) -> dict | None:
        with self._conn() as c:
            r = c.execute("SELECT * FROM emails WHERE id=?", (eid,)).fetchone()
        return self._row(r) if r else None

    def list(self) -> list[dict]:
        with self._conn() as c:
            rows = c.execute("SELECT * FROM emails ORDER BY id DESC").fetchall()
        return [self._row(r) for r in rows]

    @staticmethod
    def _row(r) -> dict:
        d = dict(r)
        for k in ("email_json", "result_json", "checks_json", "final_json"):
            d[k[:-5]] = json.loads(d.pop(k)) if d.get(k) else None
        return d

    def save_result(self, eid: int, engine: str, result: dict, checks: dict) -> str:
        status = "Needs a person" if checks["needs_person"] else "Drafted"
        with self._lock, self._conn() as c:
            c.execute("UPDATE emails SET engine=?, result_json=?, checks_json=?, status=? WHERE id=?",
                      (engine, json.dumps(result, ensure_ascii=False), json.dumps(checks, ensure_ascii=False),
                       status, eid))
            self._log(c, eid, "assistant", "drafted", {"engine": engine, "status": status,
                                                      "seconds": result.get("seconds")})
        return status

    def decide(self, eid: int, status: str, who: str, final: dict | None, checks: dict | None, detail: dict,
               note: str | None = None):
        with self._lock, self._conn() as c:
            c.execute("UPDATE emails SET status=?, final_json=?, checks_json=COALESCE(?, checks_json), decided_at=?, "
                      "decided_by=?, note=? WHERE id=?",
                      (status, json.dumps(final, ensure_ascii=False) if final else None,
                       json.dumps(checks, ensure_ascii=False) if checks else None, now(), who, note, eid))
            self._log(c, eid, who, status.lower(), detail)

    def audit(self, eid: int | None = None) -> list[dict]:
        with self._conn() as c:
            if eid is None:
                rows = c.execute("SELECT * FROM audit ORDER BY id DESC LIMIT 500").fetchall()
            else:
                rows = c.execute("SELECT * FROM audit WHERE email_id=? ORDER BY id", (eid,)).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            d["detail"] = json.loads(d["detail"]) if d.get("detail") else None
            out.append(d)
        return out

    # ------------------------------------------------------------ outbox

    def outbox(self) -> list[dict]:
        items = []
        for r in reversed(self.list()):
            if r["status"] != "Approved" or not r.get("final"):
                continue
            f = r["final"]
            if f.get("reply_kind") == "none" or not f.get("reply", "").strip():
                continue  # spam archived, nothing to send
            last = [a for a in self.audit(r["id"]) if a["action"] == "approved"]
            items.append({"email_id": r["id"], "to": r["email"]["from_addr"], "to_name": r["email"]["from_name"],
                          "subject": "Re: " + (r["email"]["subject"] or "your message"),
                          "body": f["reply"], "category": f.get("category"), "urgency": f.get("urgency"),
                          "approved_by": r["decided_by"], "approved_at": r["decided_at"],
                          "audit": last[-1]["detail"] if last else None, "sent": False})
        return items

    def write_outbox(self) -> dict:
        items = self.outbox()
        out = self.dir / "outbox"
        note = ("Nothing here has been sent. These replies were approved by a person. "
                "Copy each one into your own mail program to send it.")
        (out / "outbox.json").write_text(json.dumps({"note": note, "replies": items}, indent=2, ensure_ascii=False),
                                         encoding="utf-8")
        lines = ["SUPPORT INBOX ASSISTANT: OUTBOX", note, ""]
        for it in items:
            a = it.get("audit") or {}
            edited = "edited by hand" if a.get("reply_edited") else "not edited"
            lines += ["=" * 72, f"To:       {it['to_name'] or ''} <{it['to']}>".replace(" <", " <", 1),
                      f"Subject:  {it['subject']}",
                      f"Approved: {it['approved_by']} at {it['approved_at']} ({edited})", "-" * 72, it["body"], ""]
        (out / "outbox.txt").write_text("\n".join(lines), encoding="utf-8")
        return {"count": len(items), "json": str(out / "outbox.json"), "text": str(out / "outbox.txt")}
