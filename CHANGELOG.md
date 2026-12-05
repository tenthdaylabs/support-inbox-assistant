# Changelog

## 0.2.0 - 2026-12-05

Plug and play, and fixes from the first measured model run.

- Install with `pipx install` or `pip install`, then one command: `support-inbox demo | init | serve | doctor | eval`.
  Dockerfile and compose file. run.bat and run.sh still work.
- Your own data: `init` makes a workspace with a commented policy file, an orders CSV with a documented column
  mapping, a products CSV and settings. Order number format is a setting.
- Mailbox over IMAP, read only by default (EXAMINE and BODY.PEEK; nothing marked, moved or deleted unless
  `mark_as_read` is on), no duplicates. Approved replies can also be saved to the Drafts folder. No sending: no SMTP.
  Tested against a local fake IMAP server.
- New "combined" engine, the default when a key is set: the model sorts the email and writes one opening sentence;
  every fact in the reply is filled in by code from the order data and the policy.
- New check: completeness. A reply that leaves out a fact the situation needs (dates, amounts, tracking, the returns
  rule) is flagged. A holding reply with no risk found is flagged too.
- Model responses can be recorded and replayed (labelled on screen) for demos without new calls.
- Keys: Windows line endings and quotes are stripped; the system keyring is supported.
- Details: dates written relative to the email ("yesterday", "on Monday", "two weeks ago") are read; ground truth
  for five dates corrected to match (listed in the README).
- Offline: a question is no longer answered with the thank-you template (found on holdout email h06).
- The model engine prompt asks for every fact and for details from the email only (prompt model-2).
- Measured on 5 Dec 2026 with google/gemini-3.5-flash-lite: combined engine 35/36 categories, 2 replies missing a
  fact (both flagged), 2 wrong and not flagged (e16 label only, h06 unanswered request); model engine 15 replies
  missing a fact. Reports in `reports/`; the raw responses can be replayed for demos.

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
