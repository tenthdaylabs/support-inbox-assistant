"""The spend check before a paid run. No key, no network."""
import csv
import sys

from support_inbox.config import ROOT

sys.path.insert(0, str(ROOT / "scripts"))
import live_eval  # noqa: E402


def test_spent_today_and_budget_stop(tmp_path, capsys):
    led = tmp_path / "spend.csv"
    today = live_eval.datetime.now(live_eval.IST).date().isoformat()
    with led.open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(live_eval.HEADER)
        w.writerow([today + "T10:00", "other-tool", "x", "m", 1, 1, "0.5", "44.00"])
        w.writerow([today + "T11:00", live_eval.TOOL, "x", "m", 1, 1, "0.1", "8.80"])
        w.writerow(["2026-01-01T10:00", live_eval.TOOL, "x", "m", 1, 1, "9", "792"])
    assert live_eval.spent_today(led, today) == (52.8, 8.8)
    # a cap that is already used up stops the run before any call
    assert live_eval.main(["--ledger", str(led), "--budget-inr", "36", "--cap-inr", "53", "--dry-run"]) == 2
    assert "STOP" in capsys.readouterr().out
    assert live_eval.main(["--ledger", str(led), "--budget-inr", "36", "--cap-inr", "100", "--dry-run"]) == 0
    assert led.read_text().count("\n") == 4  # a dry run never writes to the ledger
