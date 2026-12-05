# Support inbox assistant

Reads a customer email, sorts it, drafts a reply from the shop's own policy notes, and waits for a person to approve it.

One task only. It does not connect to a mailbox, it has no login, and **it never sends anything**. Emails come in as
files (.eml or JSON). Approved replies go to an outbox file for a person to copy into their own mail program. That is
deliberate: nothing leaves the machine.

**This repository runs on sample data.** Tamarind Lane Home is an invented shop. Every customer, order, product,
address and email in `samples/` is made up, and the app says "Sample data" wherever they show. Do not commit real
customer emails to it.

Last verified: 2026-12-05

## What it does

1. You add an email (drop a .eml or .json file), or pick one of the 36 sample emails.
2. The assistant reads it and fills in:
   - **category**: order status, refund or return, complaint, billing question, product question, other, or spam
   - **urgency**: low, normal or high
   - **details**: customer name, order number, product, amount and date, as written in the email
   - **a drafted reply** that uses only facts from the policy file (`samples/shop/policy.yaml`: returns window, refund
     rules, delivery times, contact hours) and the order data (`samples/shop/orders.json`). Spam gets no reply.
3. The code, not the engine, finds the order: by the order number in the email, or by the sender's address if there
   is none. The engine never sees other customers' orders.
4. Checks run on the reply itself, whatever wrote it, and flag problems in words (and in colour):
   - the order number in the reply matches the email and exists in the order data, and the order belongs to the sender
   - every amount in the reply is in the order data or the policy
   - every date in the reply is in the order data (or quoted from the email)
   - every "N days" or "N hours" in the reply is in the policy
   - no promise outside the policy: a refund after the returns window, on a sale item or on an undelivered order;
     a delivery guarantee; a discount, voucher or compensation; a replacement outside the damage rules
   - risky emails always go to a person and get only a holding reply: a legal threat, a safety issue, a very angry
     customer, or a refund above the limit in the config. The checks run their own scan for these, so an engine that
     misses a legal threat still gets the email flagged.
   - overdue deliveries, returns asked after the window, an order found only by the sender's address, and low
     confidence are flagged for a person to decide
5. A person reviews the email next to the result, edits the reply or the category if needed (the checks run again as
   they type), and clicks **Approve** or **Send back**. If checks are still open, approving needs a second, explicit click.
6. Approved replies go to `data/outbox/outbox.json` and `data/outbox/outbox.txt`. The audit log records who approved,
   when, which lines of the reply were changed by hand, which fields were changed, and which open checks were accepted.

The **Batch test** page runs an engine on every sample email, compares it with the known right answer, and plants
wrong replies to see whether the checks catch them.

## Run it

You need Python 3.10 or newer.

1. Get the code (clone or download and unzip).
2. Start it:
   - Windows: double-click `run.bat` (or run it in a terminal)
   - Linux or macOS: `./run.sh`

Then open http://127.0.0.1:8000. The first start creates a `.venv` folder and installs the requirements.

## How reading and drafting work

There are two engines behind one interface (`app/engines/`). Both use the same order lookup, the same checks and the
same review screen.

- **Offline engine** (default). Weighted keyword patterns sort the email (including common Hindi words typed in Latin
  letters, such as "nahi aaya" or "wapas"); the top score wins and a strong second question is answered too. Details
  come from the From line, the signature and patterns. Replies are templates filled only with the policy file and the
  order record. No key, no network, no cost.
- **Language model engine**. Sends the email, the policy notes, the product list and the one order record the code
  found to a hosted model through an OpenAI compatible API, and asks for the result as JSON that must match a schema.
  It needs an API key and each email costs money. The evaluation report counts tokens and cost. The checks do not
  trust it any more than the offline engine.

## Configuration

Everything about engines, checks and models lives in one file: `config/settings.yaml`.

- `default_engine`: `offline` or `model`.
- `shop`: the policy file and the orders file. Point these at your own shop's notes and order export.
- `checks`: `refund_limit` (refunds above this always go to a person, default Rs 5,000), `low_confidence`, and how many
  anger signals make a customer "very angry".
- `model_engine`: which model to use, timeout, temperature.
- `providers`: base URL and the name of the environment variable that holds the key. The default provider is
  OpenRouter (OpenAI compatible), so one key reaches many models.
- `models`: model ids with input and output prices per million tokens, and the date they were checked.
  The listed models are `google/gemini-3.5-flash-lite` (default), `openai/gpt-4.1-mini` and
  `mistralai/mistral-small-3.2-24b-instruct`, with prices from OpenRouter's public model pages on 2026-12-05.
  Prices change; check them before you rely on them.

The key is read at run time from the environment, or from a `.env` file in the project folder, for example:

```
OPENROUTER_API_KEY=...
```

`.env` is git-ignored. The key is never printed, logged or returned by the app.

## Evaluate

```
python scripts/evaluate.py                    # offline engine
python scripts/evaluate.py --engine model     # language model engine: needs a key and costs money
```

For a paid run with a spend check first, `scripts/live_eval.py` estimates the cost from the config prices
(`--dry-run` makes no call and needs no key), stops if it does not fit your daily budget, tries one email, and appends
the real cost to a CSV ledger you name with `--ledger`.

Both write `reports/<date>-<engine>.md` and `.json`: category and urgency accuracy, accuracy per detail field, replies
with a wrong or unsupported fact, replies missing a required fact, risky emails flagged, wrong and NOT flagged,
seconds per email, the planted-fault test, and for the model engine tokens and cost. Failures are listed, not hidden.

Offline engine on 2026-12-05 (`reports/2026-12-05-offline.md`):

| Measure | Tuned (e01-e26) | Holdout (h01-h10) |
|---|---|---|
| Category right | 26 of 26 | 6 of 10 |
| Urgency right | 26 of 26 | 7 of 10 |
| Replies with a wrong or unsupported fact | 0 | 0 |
| Risky emails flagged | 5 of 5 | none in the holdout |
| Wrong and NOT flagged | 0 | 1 (h09) |
| Planted wrong replies caught by the checks | 12 of 12 | |

**This is a best case.** The offline rules and the sample emails were written by the same person, and the rules were
tuned while looking at e01 to e26. The ten holdout emails were not used for tuning, and the rules got 4 of their
categories wrong (all four were still flagged for a person). Expect lower numbers on real email.

## Sample data

`samples/generate.py` makes the order data, the 36 sample emails and the ground truth for each (`samples/truth/`):
category, urgency, details, the facts a correct reply must contain, the promises it must not make, and whether it must
be flagged. They include hard ones on purpose: two questions in one email, a wrong order number, a refund outside the
window, an angry email, a legal threat, a safety issue, Hindi and English mixed in Latin letters, a very long rambling
email, a one-line email, spam, a sale item, and two where the customer is right about a mistake the shop made.

To make them again: `python samples/generate.py`.

## Tests

```
pip install -r requirements-dev.txt
python -m pytest -q
```

The language model engine is tested against a fake provider, so the tests need no key and no network.
GitHub Actions runs the tests and the offline evaluation on every push and once a week.

`python scripts/record_demo.py` records the demo screen clips (needs `python -m playwright install chromium` and ffmpeg).

## Known limits

- The offline rules are keyword rules. On the holdout they got 4 of 10 categories wrong: a wrong-item email read as
  "other", a sarcastic email with no angry words, a Hindi product question read as billing (because of "double bed"),
  and an EMI question. They were flagged, but the drafts were weak.
- Missed flag: h09 reports damage long after the 48 hour window. The draft says a person will look, but no check flags
  the email. A person reading the inbox would see it; the checks would not stop an approval.
- Anger is spotted by shouting, "!!!" and insult words. Calm sarcasm ("Really impressive customer service") is missed.
- The checks compare facts that can be pulled out of text: order numbers, amounts written with Rs or ₹, dates, day
  counts and known promise phrases. A wrong fact written in words ("next Tuesday") or a promise in unusual wording
  can get past them.
- Only Tamarind Lane Home order numbers (TL-1234) are recognised. Change `app/facts.py` for your own format.
- Dates without a year take the year nearest to the day the email arrived. Day-first is assumed for 05/12/2026.
- Policy windows count from the email's date, not from today, so the samples give the same answers every day.
- The language model engine has only been tested against a fake provider so far. Its accuracy and cost on the
  samples have not been measured yet.
- No login: the name typed in the header is what goes into the audit log. Run it on one machine for one team.
- English and Hindi typed in Latin letters only. Attachments are ignored.

## Open source

This project is completely open source. Use it, change it, or build on it.

To request a feature or report a wrong result, open an issue on this repository. Requests that make sense for this
tool get added.

## Licence

MIT. See `LICENSE`. Fonts in `app/static/fonts/` are under the SIL Open Font License (files included).
