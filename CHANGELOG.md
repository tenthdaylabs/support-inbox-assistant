# Changelog

## 0.1.0 - 2026-12-05

First version.

- Add a customer email (.eml or JSON) or a sample, sort it, draft a reply, review it next to the email, approve or send back.
- Offline engine: keyword rules (English and Hindi typed in Latin letters) and reply templates filled from the policy
  file and the order data.
- Language model engine for OpenAI compatible providers, configured in `config/settings.yaml`, tested against a fake provider.
- Checks on every reply: order number, owner of the order, amounts, dates, day counts, promises outside the policy,
  risky emails (legal, safety, very angry, refund above the limit), overdue delivery, returns window, low confidence.
- Outbox of approved replies only (JSON and text), nothing sent, and an audit log of who approved what and what was edited.
- `scripts/live_eval.py`: cost estimate, daily budget check and a spend ledger before a paid model run.
- 36 invented sample emails (10 of them a holdout) with ground truth, an evaluation command with dated reports,
  a planted-fault test for the checks, and a batch test page.
