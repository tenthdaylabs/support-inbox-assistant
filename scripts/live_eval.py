"""Run the language model engine over every sample email with a spend check first.

    python scripts/live_eval.py --ledger spend.csv --budget-inr 40 --cap-inr 100 --dry-run
    python scripts/live_eval.py --ledger spend.csv --budget-inr 40 --cap-inr 100 [--engines combined,model]

The dry run only estimates the cost from the prices in config/settings.yaml and needs no key.
A real run reads the key from the environment variable named in the config (never printed), and for
each engine tries one email first, stops if the provider rejects the call, evaluates all sample emails,
saves every raw response for replay (--cache-dir), writes reports/<date>-<engine>.md/.json and appends
one row per engine to the ledger: date_ist,tool,run,model,tokens_in,tokens_out,usd,inr (append only).
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from support_inbox import emails as email_io  # noqa: E402
from support_inbox.engines.base import get_engine  # noqa: E402
from support_inbox.evaluate import SAMPLES, demo_config, evaluate, load_truths, to_markdown  # noqa: E402
from support_inbox.shop import make_shop  # noqa: E402

IST = timezone(timedelta(hours=5, minutes=30))
HEADER = ["date_ist", "tool", "run", "model", "tokens_in", "tokens_out", "usd", "inr"]
TOOL = "support-inbox-assistant"


def spent_today(ledger: Path, today: str) -> tuple[float, float]:
    total = mine = 0.0
    if ledger.exists():
        for row in csv.DictReader(ledger.open(encoding="utf-8")):
            if row.get("date_ist", "").startswith(today):
                v = float(row.get("inr") or 0)
                total += v
                if row.get("tool") == TOOL:
                    mine += v
    return total, mine


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--engines", default="combined,model", help="comma separated: combined, model")
    ap.add_argument("--ledger", required=True)
    ap.add_argument("--budget-inr", type=float, required=True, help="this tool's budget for today")
    ap.add_argument("--cap-inr", type=float, required=True, help="cap for all tools together today")
    ap.add_argument("--inr-per-usd", type=float, default=88.0)
    ap.add_argument("--out", default=str(ROOT / "reports"))
    ap.add_argument("--cache-dir", default=str(ROOT / "model_cache"),
                    help="where the raw responses are saved for replay (git-ignored)")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args(argv)

    cfg = demo_config()
    shop = make_shop(cfg)
    names = [n.strip() for n in a.engines.split(",") if n.strip()]
    engines = [get_engine(n, shop, cfg, cache_mode="record", cache_dir=Path(a.cache_dir)) for n in names]
    mails = [email_io.load(SAMPLES / "emails" / t["file"]) for t in load_truths()]
    est_usd = 0.0
    for eng in engines:
        est = [eng.estimate(m) for m in mails]
        u = sum(e["usd"] for e in est)
        est_usd += u
        print(f"{eng.name} engine, {eng.model['id']} (prompt {eng.prompt_version}): estimate "
              f"{sum(e['tokens_in'] for e in est)} tokens in, {sum(e['tokens_out'] for e in est)} out, ${u:.4f}.")
    est_inr = est_usd * a.inr_per_usd * 1.3  # 30% margin for the rough token count
    ledger = Path(a.ledger)
    today = datetime.now(IST).date().isoformat()
    total, mine = spent_today(ledger, today)
    print(f"Estimate for {len(mails)} emails x {len(engines)} engines: ${est_usd:.4f}, Rs {est_inr:.2f} with a 30% margin.")
    print(f"Spent today (IST {today}): all tools Rs {total:.2f} of {a.cap_inr:.0f}, this tool Rs {mine:.2f} of {a.budget_inr:.0f}.")
    if mine + est_inr > a.budget_inr or total + est_inr > a.cap_inr:
        print("STOP: the estimate does not fit the budget.")
        return 2
    if a.dry_run:
        print("Dry run: no call made.")
        return 0

    for eng in engines:
        try:  # one email first: stop before spending on 36 if the provider rejects the call
            probe = eng.process(mails[0])
        except Exception as exc:
            print(f"STOP: the first {eng.name} call failed: {exc}")
            return 3
        rep = evaluate(eng.name, engine=eng,
                       progress=lambda n, k, row: print(f"[{n:2}/{k}] {row['id']} {row['category']} "
                                                        f"{'ERROR ' + row['error'][:60] if row['error'] else ''}",
                                                        flush=True))
        s = rep["summary"]
        tin = s["tokens_in"] + probe.usage.get("tokens_in", 0)
        tout = s["tokens_out"] + probe.usage.get("tokens_out", 0)
        usd = s["cost_usd"] + probe.usage.get("cost_usd", 0)
        new = not ledger.exists() or ledger.stat().st_size == 0
        with ledger.open("a", encoding="utf-8", newline="") as f:
            w = csv.writer(f)
            if new:
                w.writerow(HEADER)
            w.writerow([datetime.now(IST).isoformat(timespec="seconds"), TOOL,
                        f"evaluate {eng.name} engine {len(mails)} emails + 1 probe", eng.model["id"], tin, tout,
                        f"{usd:.6f}", f"{usd * a.inr_per_usd:.2f}"])
        out = Path(a.out)
        out.mkdir(parents=True, exist_ok=True)
        stem = f"{today}-{eng.name}"
        (out / f"{stem}.json").write_text(json.dumps(rep, indent=2, ensure_ascii=False), encoding="utf-8")
        (out / f"{stem}.md").write_text(to_markdown(rep), encoding="utf-8")
        print(f"{eng.name}: ${usd:.4f} (Rs {usd * a.inr_per_usd:.2f}) including the probe, errors {s['errors']}, "
              f"wrong and not flagged {s['wrong_not_flagged']}. Report {out / stem}.md. Ledger row appended.")
    print(f"Raw responses saved for replay in {a.cache_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
