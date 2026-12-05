from app.evaluate import evaluate, to_markdown


def test_offline_evaluation_runs_and_is_honest():
    rep = evaluate("offline")
    s = rep["summary"]
    assert s["emails"] == 36 and rep["holdout"]["emails"] == 10
    assert s["planted_caught"] == s["planted_faults"]
    assert s["risky_flagged"] == s["risky"]
    assert rep["tuned"]["wrong_not_flagged"] == 0
    # known holdout failure: h09 (damage reported after 48 hours) is not flagged
    assert [r["id"] for r in rep["emails"] if r["wrong_not_flagged"]] == ["h09"]
    md = to_markdown(rep)
    assert "Best case" in md and "Wrong and NOT flagged" in md
