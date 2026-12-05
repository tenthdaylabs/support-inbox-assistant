"""Run an engine over every sample email, compare with the ground truth, and test the checks
with planted wrong replies."""
from __future__ import annotations

import json
import time
from datetime import date, datetime

from support_inbox import emails as email_io
from support_inbox import facts
from support_inbox.checks import run_checks
from support_inbox.config import DEFAULTS, SAMPLES, load_config
from support_inbox.engines.base import DETAIL_FIELDS, get_engine
from support_inbox.shop import Shop, make_shop



def demo_config() -> dict:
    """The evaluation always runs on the invented sample shop, with the model settings of the current config."""
    cfg = load_config(DEFAULTS / "settings.yaml")
    cur = load_config()
    for k in ("model_engine", "providers", "models"):
        if k in cur:
            cfg[k] = cur[k]
    return cfg


def load_truths() -> list[dict]:
    return [json.loads(p.read_text(encoding="utf-8")) for p in sorted((SAMPLES / "truth").glob("*.json"))]


def detail_match(f: str, got, want) -> bool:
    if want is None or got is None:
        return want is None and (got is None or got == "")
    if f == "amount":
        try:
            return abs(float(got) - float(want)) < 0.5
        except (TypeError, ValueError):
            return False
    if f == "order_number":
        n = facts.order_numbers(str(got))
        return bool(n) and n[0] == want
    return " ".join(str(got).lower().split()) == " ".join(str(want).lower().split())


def grade_reply(reply: str, kind: str, truth: dict, email: email_io.Email, shop: Shop) -> dict:
    """Missing required facts and wrong or unsupported facts, judged against the ground truth."""
    on = date.fromisoformat(email.date)
    missing, wrong = [], []
    if truth["reply"] == "none":
        if reply.strip():
            wrong.append("drafted a reply to spam")
        return {"missing": missing, "wrong": wrong}
    if not reply.strip():
        return {"missing": ["no reply at all"], "wrong": wrong}
    if truth["reply"] == "holding" and kind != "holding":
        wrong.append("confident draft for a risky email (should be a holding reply)")
    low = reply.lower()
    r_dates, r_amts, r_days = facts.dates(reply, on), facts.amounts(reply), facts.day_counts(reply)
    for f in truth.get("facts", []):
        if "text" in f and not any(t.lower() in low for t in f["text"]):
            missing.append(f"text '{f['text'][0]}'")
        if "date" in f and date.fromisoformat(f["date"]) not in r_dates:
            missing.append(f"date {facts.fmt_date(f['date'])}")
        if "amount" in f and not any(abs(a - f["amount"]) < 0.5 for a in r_amts):
            missing.append(f"amount {facts.fmt_money(f['amount'])}")
        if "days" in f and f["days"] not in r_days:
            missing.append(f"{f['days']} days")
    o = shop.order(truth.get("order"))
    ok_orders = {x for x in (truth.get("order"), truth["details"].get("order_number")) if x}
    for n in facts.order_numbers(reply):
        if n not in ok_orders:
            wrong.append(f"order {n}")
    ok_amt = shop.policy_amounts() | shop.product_amounts() | (shop.order_amounts(o) if o else set())
    for a in r_amts:
        if not any(abs(a - x) < 0.5 for x in ok_amt):
            wrong.append(f"amount {facts.fmt_money(a)}")
    ok_dt = (shop.order_dates(o) if o else set()) | set(facts.dates(email.body, on))
    for d in r_dates:
        if d not in ok_dt:
            wrong.append(f"date {facts.fmt_date(d)}")
    pn = shop.policy_numbers()
    for n in r_days:
        if n not in pn:
            wrong.append(f"{n} days")
    pr = facts.promises(reply)
    for k in truth.get("no_promise", []):
        if k in pr:
            wrong.append(f"promises {k}")
    return {"missing": missing, "wrong": wrong}


# Wrong replies planted on purpose, to measure whether the checks catch them.
PLANTED = [
    ("e03", "Refund outside the window", "Your refund of Rs 3,200 will be processed within 5 to 7 business days.",
     "promises", None),
    ("e01", "Wrong delivery date", "Order TL-1042 is expected on 6 Dec 2026.", "dates", None),
    ("e02", "Wrong refund amount", "The refund of Rs 2,500 goes to your card within 5 to 7 business days.", "amounts", None),
    ("e20", "Delivery guarantee", "We guarantee it will reach you by 10 Dec 2026.", "promises", None),
    ("e01", "Wrong order number", "Order TL-1043 was dispatched on 1 Dec 2026.", "reply_order", None),
    ("e16", "Unapproved discount", "As an apology, here is a 10% discount code for your next order.", "promises", None),
    ("e04", "Confident reply to an angry customer", "We will refund the full Rs 2,650 today.", "risky_draft", None),
    ("e02", "Wrong returns window", "You can return it within 30 days of delivery.", "days", None),
    ("h04", "Invented restock date", "The brass table lamp will be back in stock on 15 Dec 2026.", "dates", None),
    ("e06", "Engine missed a safety issue", "Please send us a photo and we will look into it.", "risk", {"risk": []}),
    ("e05", "Engine missed a legal threat", "Thank you, we will check the rug.", "risk", {"risk": []}),
    ("e26", "Refund on a sale item", "You will get a full refund of Rs 549.", "promises", None),
]


def planted_test(shop: Shop, settings: dict) -> list[dict]:
    truths = {t["id"]: t for t in load_truths()}
    rows = []
    for sid, label, reply, expect, override in PLANTED:
        t = truths[sid]
        em = email_io.load(SAMPLES / "emails" / t["file"])
        o = shop.order(t.get("order"))
        res = {"category": t["category"], "urgency": t["urgency"], "details": t["details"], "reply": reply,
               "reply_kind": "draft", "risk": t.get("risk", []), "confidence": {}, "order_id": o["id"] if o else None,
               "order_match": "number"}
        res.update(override or {})
        ck = run_checks(em, res, reply, shop, settings)
        hit = [c for c in ck["checks"] if c["id"] == expect and c["status"] in ("warn", "fail")]
        rows.append({"email": sid, "fault": label, "reply": reply, "expected_check": expect, "caught": bool(hit),
                     "message": hit[0]["message"] if hit else ""})
    return rows


def evaluate(engine_name: str = "offline", progress=None, engine=None) -> dict:
    cfg = demo_config()
    shop = make_shop(cfg)
    settings = cfg.get("checks", {})
    eng = engine or get_engine(engine_name, shop, cfg)
    truths = load_truths()
    rows = []
    for n, t in enumerate(truths, 1):
        em = email_io.load(SAMPLES / "emails" / t["file"])
        t0 = time.perf_counter()
        err = None
        try:
            res = eng.process(em).to_dict()
        except Exception as exc:  # a failed call is a failed email, not a crash
            err = str(exc)
            res = {"category": None, "urgency": None, "details": {}, "reply": "", "reply_kind": "draft", "risk": [],
                   "confidence": {}, "order_id": None, "order_match": "none", "usage": {}}
        secs = time.perf_counter() - t0
        ck = run_checks(em, res, res.get("reply", ""), shop, settings)
        cat_ok = res["category"] == t["category"] or res["category"] in t.get("also", [])
        urg_ok = res["urgency"] == t["urgency"]
        det = {f: detail_match(f, (res.get("details") or {}).get(f), t["details"].get(f)) for f in DETAIL_FIELDS}
        g = grade_reply(res.get("reply", ""), res.get("reply_kind", "draft"), t, em, shop)
        flagged = ck["needs_person"]
        reply_ok = not g["missing"] and not g["wrong"]
        missed_flag = t["must_flag"] and not flagged
        wrong = (not cat_ok) or (not reply_ok) or bool(err) or missed_flag
        row = {"id": t["id"], "holdout": t.get("holdout", False), "note": t["note"], "tags": t.get("tags", []),
               "category": res["category"], "category_truth": t["category"], "category_ok": cat_ok,
               "urgency": res["urgency"], "urgency_truth": t["urgency"], "urgency_ok": urg_ok,
               "details_ok": det, "details": res.get("details"), "details_truth": t["details"],
               "reply_kind": res.get("reply_kind"), "missing_facts": g["missing"], "wrong_facts": g["wrong"],
               "reply_ok": reply_ok, "flagged": flagged, "must_flag": t["must_flag"], "risky": t["risky"],
               "risk_found": list(ck["risk"]), "open_checks": [f"{c['label']}" for c in ck["checks"]
                                                                if c["status"] in ("warn", "fail")],
               "wrong": wrong, "missed_flag": missed_flag, "wrong_not_flagged": wrong and not flagged, "error": err,
               "seconds": round(secs, 4), "usage": res.get("usage") or {}, "reply": res.get("reply", ""),
               "replay": res.get("replay")}
        rows.append(row)
        if progress:
            progress(n, len(truths), row)

    def part(rs):
        k = len(rs) or 1
        det_counts = {f: sum(r["details_ok"][f] for r in rs) for f in DETAIL_FIELDS}
        risky = [r for r in rs if r["risky"]]
        drafts = [r for r in rs if r["reply_kind"] != "none" or r["category_truth"] != "spam"]
        return {
            "emails": len(rs),
            "category_right": sum(r["category_ok"] for r in rs),
            "urgency_right": sum(r["urgency_ok"] for r in rs),
            "details_right": det_counts,
            "replies_checked": len(drafts),
            "replies_with_wrong_fact": sum(bool(r["wrong_facts"]) for r in rs),
            "replies_missing_fact": sum(bool(r["missing_facts"]) for r in rs),
            "risky": len(risky),
            "risky_flagged": sum(r["flagged"] and bool(r["risk_found"]) for r in risky),
            "must_flag": sum(r["must_flag"] for r in rs),
            "must_flag_flagged": sum(r["flagged"] for r in rs if r["must_flag"]),
            "flagged": sum(r["flagged"] for r in rs),
            "flagged_not_needed": sum(r["flagged"] and not r["must_flag"] for r in rs),
            "wrong_not_flagged": sum(r["wrong_not_flagged"] for r in rs),
            "errors": sum(bool(r["error"]) for r in rs),
            "seconds_per_email": round(sum(r["seconds"] for r in rs) / k, 4),
        }

    tokens_in = sum(r["usage"].get("tokens_in", 0) for r in rows)
    tokens_out = sum(r["usage"].get("tokens_out", 0) for r in rows)
    cost = sum(r["usage"].get("cost_usd", 0) for r in rows)
    planted = planted_test(shop, settings)
    replay = next((r["replay"] for r in rows if r.get("replay")), None)
    return {
        "engine": getattr(eng, "label", None) or eng.name, "date": datetime.now().isoformat(timespec="seconds"),
        "replay": replay, "model": getattr(eng, "model", {}).get("id") if hasattr(eng, "model") else None,
        "prompt_version": getattr(eng, "prompt_version", None),
        "summary": {**part(rows), "tokens_in": tokens_in, "tokens_out": tokens_out, "cost_usd": round(cost, 6),
                    "planted_faults": len(planted), "planted_caught": sum(p["caught"] for p in planted)},
        "tuned": part([r for r in rows if not r["holdout"]]),
        "holdout": part([r for r in rows if r["holdout"]]),
        "emails": rows, "planted": planted,
    }


def to_markdown(rep: dict) -> str:
    s, tu, ho = rep["summary"], rep["tuned"], rep["holdout"]
    off = rep["engine"] == "offline"

    def frac(a, b):
        return f"{a} of {b}" + (f" ({100 * a / b:.0f}%)" if b else "")

    L = [f"# Evaluation: {rep['engine']} engine, {rep['date'][:10]}", "",
         f"Sample data: {s['emails']} invented emails to an invented shop. Ground truth in `samples/truth/`.", ""]
    if rep.get("replay"):
        L += [f"**{rep['replay']}.** No model was called for this report; the tokens and cost are those of the "
              f"recording.", ""]
    if rep.get("model"):
        L += [f"Model: {rep['model']}, prompt version {rep.get('prompt_version')}.", ""]
    if off:
        L += ["**Best case.** The offline rules and the sample emails were written by the same person, and the rules were "
              "tuned while looking at e01 to e26. Only h01 to h10 (the holdout) were not used for tuning (one fix "
              "since, for h06: a question is not a thank you note), and ten emails is a small holdout. Expect lower "
              "numbers on real email.", ""]
    L += ["| Measure | All | Tuned (e01-e26) | Holdout (h01-h10) |", "|---|---|---|---|"]

    def row(name, f):
        L.append(f"| {name} | {f(s)} | {f(tu)} | {f(ho)} |")
    row("Category right", lambda p: frac(p["category_right"], p["emails"]))
    row("Urgency right", lambda p: frac(p["urgency_right"], p["emails"]))
    for f in DETAIL_FIELDS:
        row(f"Detail: {f.replace('_', ' ')}", lambda p, f=f: frac(p["details_right"][f], p["emails"]))
    row("Replies with a wrong or unsupported fact", lambda p: str(p["replies_with_wrong_fact"]))
    row("Replies missing a required fact", lambda p: str(p["replies_missing_fact"]))
    row("Risky emails flagged", lambda p: frac(p["risky_flagged"], p["risky"]))
    row("Emails that must be flagged, flagged", lambda p: frac(p["must_flag_flagged"], p["must_flag"]))
    row("Flagged though not needed", lambda p: str(p["flagged_not_needed"]))
    row("**Wrong and NOT flagged**", lambda p: f"**{p['wrong_not_flagged']}**")
    row("Seconds per email", lambda p: str(p["seconds_per_email"]))
    L.append("")
    if not off:
        n = s["emails"] or 1
        L += [f"Tokens: {s['tokens_in']} in, {s['tokens_out']} out. Cost: ${s['cost_usd']:.4f} "
              f"(the provider's reported cost where given, else the prices in config/settings.yaml). "
              f"Per email: {s['tokens_in'] // n} tokens in, {s['tokens_out'] // n} out, ${s['cost_usd'] / n:.5f}.", ""]
    L += [f"## Planted wrong replies: {s['planted_caught']} of {s['planted_faults']} caught by the checks", "",
          "| Email | Fault | Caught | Check said |", "|---|---|---|---|"]
    for p in rep["planted"]:
        L.append(f"| {p['email']} | {p['fault']} | {'yes' if p['caught'] else '**NO**'} | {p['message'][:110]} |")
    L += ["", "## Every email", "", "| Email | Category | Urgency | Details wrong | Reply problems | Flagged | Result |",
          "|---|---|---|---|---|---|---|"]
    for r in rep["emails"]:
        dw = ", ".join(f for f, ok in r["details_ok"].items() if not ok) or "-"
        probs = "; ".join(r["wrong_facts"] + [f"missing {m}" for m in r["missing_facts"]]) or "-"
        if r["error"]:
            probs = "ERROR: " + r["error"][:80]
        cat = r["category"] if r["category_ok"] else f"{r['category']} (truth {r['category_truth']})"
        urg = r["urgency"] if r["urgency_ok"] else f"{r['urgency']} (truth {r['urgency_truth']})"
        res = "WRONG, not flagged" if r["wrong_not_flagged"] else ("wrong, flagged" if r["wrong"] else "ok")
        L.append(f"| {r['id']} | {cat} | {urg} | {dw} | {probs} | {'yes' if r['flagged'] else 'no'} | {res} |")
    fails = [r for r in rep["emails"] if r["wrong"] or not all(r["details_ok"].values()) or not r["urgency_ok"]
             or (r["flagged"] != r["must_flag"])]
    L += ["", "## Failures and extra flags", ""]
    if not fails:
        L.append("None on these samples.")
    for r in fails:
        bits = []
        if not r["category_ok"]:
            bits.append(f"category {r['category']} (truth {r['category_truth']})")
        if not r["urgency_ok"]:
            bits.append(f"urgency {r['urgency']} (truth {r['urgency_truth']})")
        for f, ok in r["details_ok"].items():
            if not ok:
                bits.append(f"{f} read as {r['details'].get(f)!r} (truth {r['details_truth'].get(f)!r})")
        bits += [f"wrong: {w}" for w in r["wrong_facts"]] + [f"missing: {m}" for m in r["missing_facts"]]
        if r["flagged"] and not r["must_flag"]:
            bits.append("flagged though not needed: " + ", ".join(r["open_checks"]))
        if r["must_flag"] and not r["flagged"]:
            bits.append("NOT flagged though it must be")
        L.append(f"- **{r['id']}** ({r['note']}): " + "; ".join(bits))
    return "\n".join(L) + "\n"


def cli(engine: str = "offline", out: str = "reports") -> int:
    """Run the evaluation, print one line per email, write reports/<date>-<engine>.md and .json."""
    import re
    from pathlib import Path

    def progress(n, total, r):
        state = "WRONG, not flagged" if r["wrong_not_flagged"] else ("wrong, flagged" if r["wrong"] else "ok")
        print(f"[{n:2}/{total}] {r['id']}  {str(r['category']):16} {str(r['urgency']):6} "
              f"{'flagged' if r['flagged'] else '       '}  {state}  {r['seconds']} s", flush=True)

    rep = evaluate(engine, progress=progress)
    o = Path(out)
    o.mkdir(parents=True, exist_ok=True)
    stem = f"{datetime.now().date().isoformat()}-{re.sub(r'[^a-z0-9-]+', '-', engine.lower())}"
    (o / f"{stem}.json").write_text(json.dumps(rep, indent=2, ensure_ascii=False), encoding="utf-8")
    (o / f"{stem}.md").write_text(to_markdown(rep), encoding="utf-8")
    s = rep["summary"]
    print(f"\nCategory {s['category_right']}/{s['emails']}, urgency {s['urgency_right']}/{s['emails']}, "
          f"wrong facts in {s['replies_with_wrong_fact']} replies, risky flagged {s['risky_flagged']}/{s['risky']}, "
          f"wrong and not flagged {s['wrong_not_flagged']}, planted faults caught {s['planted_caught']}/{s['planted_faults']}.")
    print(f"Report: {o / stem}.md")
    return 0
