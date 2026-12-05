from support_inbox.evaluate import evaluate, to_markdown


def test_offline_evaluation_runs_and_is_honest():
    rep = evaluate("offline")
    s = rep["summary"]
    assert s["emails"] == 36 and rep["holdout"]["emails"] == 10
    assert s["planted_caught"] == s["planted_faults"]
    assert s["risky_flagged"] == s["risky"]
    assert rep["tuned"]["wrong_not_flagged"] == 0
    assert s["wrong_not_flagged"] == 0
    md = to_markdown(rep)
    assert "Best case" in md and "Wrong and NOT flagged" in md
