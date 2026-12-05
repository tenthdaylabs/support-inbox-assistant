"""Web app: add an email, sort it and draft a reply, check it, let a person approve it.
Approved replies go to the outbox files. Nothing is ever sent."""
from __future__ import annotations

import difflib
import json
import re
import time
from pathlib import Path

from fastapi import Body, FastAPI, File, HTTPException, UploadFile
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles

from support_inbox import emails as email_io
from support_inbox import mailbox
from support_inbox.checks import run_checks
from support_inbox.config import SAMPLES, data_dir, load_config
from support_inbox.engines.base import CATEGORIES, CATEGORY_LABELS, DETAIL_FIELDS, RISKS, URGENCIES, get_engine
from support_inbox.shop import make_shop
from support_inbox.store import STATUSES, Store

STATIC = Path(__file__).parent / "static"
MAX_BYTES = 2 * 1024 * 1024


def create_app(data: Path | None = None) -> FastAPI:
    cfg = load_config()
    shop = make_shop(cfg)
    store = Store(data or data_dir(cfg))
    settings = cfg.get("checks", {})
    app = FastAPI(title="Support inbox assistant", docs_url=None, redoc_url=None)
    app.state.store = store

    def must(eid: int) -> dict:
        r = store.get(eid)
        if not r:
            raise HTTPException(404, "No such email.")
        return r

    def as_email(r: dict) -> email_io.Email:
        return email_io.Email(**r["email"])

    def summary(r: dict) -> dict:
        res = r.get("final") or r.get("result") or {}
        ck = r.get("checks") or {}
        e = r["email"]
        return {"id": r["id"], "file_name": r["file_name"], "status": r["status"], "added_at": r["added_at"],
                "from_name": e["from_name"], "from_addr": e["from_addr"], "subject": e["subject"], "date": e["date"],
                "category": res.get("category"), "urgency": res.get("urgency"), "risk": list((ck.get("risk") or {})),
                "flag_count": ck.get("open", 0), "decided_by": r.get("decided_by")}

    def add(raw: bytes, name: str, who: str) -> dict:
        try:
            em = email_io.load_bytes(raw, name)
        except email_io.EmailError as exc:
            raise HTTPException(400, str(exc)) from None
        except Exception:
            raise HTTPException(400, "Could not read that file as an email.") from None
        eid = store.add(name, em.to_dict(), who)  # files may be added twice on purpose
        return summary(store.get(eid))

    def merged(r: dict, edits: dict) -> tuple[dict, dict]:
        """The engine result with a person's edits applied. Edited parts count as checked (confidence 1)."""
        res = dict(r.get("result") or {})
        conf = dict(res.get("confidence") or {})
        changed = {}
        for k in ("category", "urgency", "reply"):
            if k in edits and edits[k] is not None and edits[k] != res.get(k):
                changed[k] = {"from": res.get(k), "to": edits[k]}
                res[k] = edits[k]
                conf["category" if k == "category" else k] = 1.0
        if isinstance(edits.get("details"), dict):
            det = dict(res.get("details") or {})
            for f in DETAIL_FIELDS:
                if f in edits["details"]:
                    v = edits["details"][f]
                    v = None if v in ("", None) else v
                    if f == "amount" and v is not None:
                        try:
                            v = float(str(v).replace(",", "").replace("Rs", "").strip())
                        except ValueError:
                            raise HTTPException(400, "Amount must be a number.") from None
                    if v != det.get(f):
                        changed[f"details.{f}"] = {"from": det.get(f), "to": v}
                        det[f] = v
                        conf["details"] = 1.0
            res["details"] = det
        if res.get("category") == "spam" and not (res.get("reply") or "").strip():
            res["reply_kind"] = "none"
        elif res.get("reply_kind") == "none" and (res.get("reply") or "").strip():
            res["reply_kind"] = "draft"
        res["confidence"] = conf
        return res, changed

    # ------------------------------------------------------------------ API

    @app.get("/api/info")
    def info():
        from support_inbox.engines.base import resolve_engine_name
        return {"default_engine": cfg.get("default_engine", "auto"), "engine_now": resolve_engine_name(None, cfg),
                "demo": bool(cfg.get("_demo")), "shop": shop.name,
                "categories": CATEGORIES, "category_labels": CATEGORY_LABELS, "urgencies": URGENCIES,
                "risks": RISKS, "detail_fields": DETAIL_FIELDS, "model_name": cfg.get("model_engine", {}).get("model"),
                "statuses": STATUSES, "refund_limit": settings.get("refund_limit")}

    @app.get("/api/samples")
    def samples():
        if not cfg.get("_demo"):
            return []  # the sample emails belong to the invented sample shop
        out = []
        for p in sorted((SAMPLES / "truth").glob("*.json")):
            t = json.loads(p.read_text(encoding="utf-8"))
            out.append({"id": t["id"], "file": t["file"], "note": t["note"], "tags": t.get("tags", [])})
        return out

    @app.post("/api/samples/{sid}")
    def add_sample(sid: str, who: str = "Reviewer"):
        if not re.fullmatch(r"[a-z0-9_-]+", sid):
            raise HTTPException(400, "Bad sample id.")
        t = SAMPLES / "truth" / f"{sid}.json"
        if not t.exists():
            raise HTTPException(404, "No such sample.")
        f = json.loads(t.read_text(encoding="utf-8"))["file"]
        return add((SAMPLES / "emails" / f).read_bytes(), f, who)

    @app.post("/api/emails")
    async def upload(file: UploadFile = File(...), who: str = "Reviewer"):
        raw = await file.read()
        if len(raw) > MAX_BYTES:
            raise HTTPException(400, "File is larger than 2 MB.")
        return add(raw, Path(file.filename or "email.eml").name, who)

    @app.get("/api/emails")
    def list_emails():
        rows = store.list()
        counts = {s: 0 for s in STATUSES}
        for r in rows:
            counts[r["status"]] = counts.get(r["status"], 0) + 1
        return {"emails": [summary(r) for r in rows], "counts": counts, "outbox": len(store.outbox())}

    @app.get("/api/emails/{eid}")
    def get_email(eid: int):
        r = must(eid)
        res = r.get("final") or r.get("result") or {}
        r["order"] = shop.order(res.get("order_id"))
        r["audit"] = store.audit(eid)
        return r

    @app.post("/api/emails/{eid}/process")
    def process(eid: int, engine: str | None = None):
        r = must(eid)
        if r["status"] == "Approved":
            raise HTTPException(409, "Already approved.")
        em = as_email(r)
        try:
            eng = get_engine(engine, shop, cfg)
            t0 = time.perf_counter()
            res = eng.process(em)
            res.seconds = time.perf_counter() - t0
        except Exception as exc:
            raise HTTPException(502, f"Processing failed: {exc}") from None
        rd = res.to_dict()
        ck = run_checks(em, rd, rd["reply"], shop, settings)
        store.save_result(eid, res.engine, rd, ck)
        return get_email(eid)

    @app.post("/api/emails/{eid}/check")
    def check(eid: int, payload: dict = Body(...)):
        r = must(eid)
        if not r.get("result"):
            raise HTTPException(409, "Process the email first.")
        res, _ = merged(r, payload)
        return run_checks(as_email(r), res, res.get("reply", ""), shop, settings)

    @app.post("/api/emails/{eid}/approve")
    def approve(eid: int, payload: dict = Body(...)):
        r = must(eid)
        who = (payload.get("who") or "").strip()
        if not who:
            raise HTTPException(400, "Type your name before you approve.")
        if r["status"] == "Approved":
            raise HTTPException(409, "Already approved.")
        if not r.get("result"):
            raise HTTPException(409, "Process the email first.")
        res, changed = merged(r, payload)
        ck = run_checks(as_email(r), res, res.get("reply", ""), shop, settings)
        open_flags = [c for c in ck["checks"] if c["status"] in ("warn", "fail")]
        if open_flags and not payload.get("acknowledge_flags"):
            return JSONResponse({"needs_ack": True, "open_flags": open_flags}, status_code=409)
        before = (r["result"].get("reply") or "").splitlines()
        after = (res.get("reply") or "").splitlines()
        diff = [l for l in difflib.unified_diff(before, after, lineterm="", n=0)
                if l[:1] in "+-" and not l.startswith(("+++", "---"))]
        detail = {"reply_edited": "reply" in changed, "lines_changed": diff[:40],
                  "fields_changed": {k: v for k, v in changed.items() if k != "reply"},
                  "open_flags_acknowledged": [f"{c['label']}: {c['message']}" for c in open_flags],
                  "engine": r.get("engine")}
        mb = mailbox.settings(cfg)
        draft = None
        if mb["enabled"] and mb["save_drafts"] and res.get("reply_kind") != "none" and (res.get("reply") or "").strip():
            e = r["email"]
            try:
                folder = mailbox.save_draft(cfg, e["from_name"], e["from_addr"], "Re: " + (e["subject"] or "your message"),
                                            res["reply"], e.get("message_id") or None)
                draft = {"saved_to": folder}
            except mailbox.MailboxError as exc:
                draft = {"error": str(exc)}
            detail["draft"] = draft
        store.decide(eid, "Approved", who, res, ck, detail)
        ob = store.write_outbox()
        return {"status": "Approved", "outbox": ob, "audit": store.audit(eid)[-1], "draft": draft,
                "archived": res.get("reply_kind") == "none"}

    @app.get("/api/mailbox")
    def mailbox_info():
        mb = mailbox.settings(cfg)
        return {"enabled": bool(mb["enabled"]), "folder": mb["folder"], "read_only": not mb["mark_as_read"],
                "save_drafts": bool(mb["save_drafts"]), "drafts_folder": mb["drafts_folder"]}

    @app.post("/api/mailbox/fetch")
    def mailbox_fetch(who: str = "Reviewer"):
        mb = mailbox.settings(cfg)
        if not mb["enabled"]:
            raise HTTPException(400, "No mailbox is set up. See 'Connect a mailbox' in the README.")
        try:
            msgs = mailbox.fetch_unread(cfg)
        except mailbox.MailboxError as exc:
            raise HTTPException(502, str(exc)) from None
        imported = skipped = 0
        for uid, raw in msgs:
            try:
                em = email_io.parse_eml(raw)
            except Exception:
                skipped += 1
                continue
            if store.has_message(em.message_id):
                skipped += 1
                continue
            store.add(f"{mb['folder']} #{uid}", em.to_dict(), who, source="imap")
            imported += 1
        return {"imported": imported, "skipped": skipped, "folder": mb["folder"], "read_only": not mb["mark_as_read"]}

    @app.post("/api/emails/{eid}/send-back")
    def send_back(eid: int, payload: dict = Body(...)):
        r = must(eid)
        who = (payload.get("who") or "").strip()
        if not who:
            raise HTTPException(400, "Type your name first.")
        if r["status"] == "Approved":
            raise HTTPException(409, "Already approved.")
        note = (payload.get("note") or "").strip() or "Sent back without a note."
        store.decide(eid, "Sent back", who, None, None, {"note": note}, note)
        return {"status": "Sent back"}

    @app.get("/api/outbox")
    def outbox():
        return {"note": "Nothing here has been sent.", "replies": store.outbox()}

    @app.get("/api/outbox.txt")
    def outbox_txt():
        store.write_outbox()
        return PlainTextResponse((store.dir / "outbox" / "outbox.txt").read_text(encoding="utf-8"),
                                 headers={"Content-Disposition": "attachment; filename=outbox.txt"})

    @app.get("/api/audit")
    def audit():
        return store.audit()

    @app.post("/api/evaluate")
    def run_eval(engine: str = "offline"):
        from support_inbox.evaluate import evaluate
        try:
            return evaluate(engine)
        except Exception as exc:
            raise HTTPException(502, f"Evaluation failed: {exc}") from None

    app.mount("/static", StaticFiles(directory=STATIC), name="static")

    @app.get("/")
    def index():
        return FileResponse(STATIC / "index.html")

    return app
