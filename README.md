# Support inbox assistant

Reads customer emails, sorts them, and drafts replies from your shop's own policy notes and order data.
A person approves every reply. **It never sends anything.**

- Works with emails as files, or reads your mailbox over IMAP (read only by default).
- Every fact in a reply is checked against your order data and policy before you see it: order numbers,
  amounts, dates, refund and delivery promises, and whether the reply leaves something out.
- Risky emails (legal threats, safety issues, very angry customers, big refunds) always go to a person.
- Approved replies go to an outbox file, and optionally to your mailbox's Drafts folder. You send them yourself.

Last verified: 2026-12-05

## Quick start (two minutes)

You need Python 3.10 or newer.

```
pipx install git+https://github.com/tenthdaylabs/support-inbox-assistant
support-inbox demo
```

(or `pip install .` in a downloaded copy, or double-click `run.bat` on Windows / `./run.sh` on Linux and macOS)

Your browser opens at http://127.0.0.1:8000 with an invented sample shop. Type your name at the top right, pick a
sample email, click **Add and draft**, read the reply and the checks, and click **Approve**. The reply lands in the
**Outbox**.

**The demo runs on sample data.** Tamarind Lane Home is an invented shop. Every customer, order, product, address and
email in it is made up, and the app says "Sample data" wherever they show.

## Use it for your own shop

```
support-inbox init my-shop        # makes the folder my-shop with commented files to fill in
support-inbox doctor my-shop      # checks the files, keys and mailbox settings
support-inbox serve my-shop       # runs on your data
```

`init` creates:

| File | What to put in it |
|---|---|
| `policy.yaml` | Your returns window, refund rules, delivery times and fees, contact hours. Every value is commented. Replies may only use these facts. |
| `orders.csv` | Your orders, one row per order line. Columns: `order_id, customer_name, customer_email, order_date, status, product, quantity, unit_price, sale_item, shipping_fee, order_total, payment_method, charges, dispatched_date, expected_date, delivered_date, courier, tracking_number, return_received_date`. If your export uses other names (for example a Shopify export), map them under `shop.orders_columns` in `settings.yaml`. Dates can be `2026-12-08`, `08/12/2026` (day first) or `8 Dec 2026`. |
| `products.csv` | `name, price, size, care, in_stock, sale, aliases` (aliases separated by `;`). Used for product questions. |
| `settings.yaml` | Engine, checks (refund limit), order number format (`order_prefix`), mailbox, model and prices. The one settings file. |
| `.env.example` | Copy to `.env` for a model key or mailbox login. Never commit `.env`. |

Export a fresh `orders.csv` whenever you want the assistant to see new orders, then restart `serve`.

### With Docker

```
support-inbox init workspace      # or copy a workspace you already have into ./workspace
docker compose up
```

Open http://127.0.0.1:8000. The compose file reads keys from `.env` next to it and keeps the inbox data in a volume.
With no `workspace/settings.yaml` the container runs the demo.

## Connect a mailbox (optional)

In `settings.yaml` set `mailbox.enabled: true`, and put the login in `.env` (or the system keyring, after
`pip install keyring`):

```
SIA_IMAP_HOST=imap.yourprovider.example
SIA_IMAP_USER=support@yourshop.example
SIA_IMAP_PASSWORD=an-app-password
```

Then the Inbox page shows **Fetch unread mail**. What it does and does not do:

- It reads unread mail from one folder (`mailbox.folder`, default `INBOX`). The folder is opened read only and
  messages are read with `BODY.PEEK`, so **nothing is marked as read, moved or deleted**. The same message is never
  imported twice.
- `mailbox.mark_as_read: true` makes it set the Seen flag on imported mail. That is the only change it can make.
- `mailbox.save_drafts: true` also saves each approved reply to your Drafts folder (IMAP APPEND with the Draft flag),
  addressed to the customer, so you can send it from your mail program.
- **There is no sending in version 0.2.** No SMTP code exists in this tool.

Gmail and Outlook need an app password for IMAP. The login is only read from the environment, `.env` or the keyring,
never from `settings.yaml`.

## How it works

The code, not the engine, finds the order: by the order number in the email, or by the sender's address if there is
none. Engines never see other customers' orders. Three engines share one interface (`support_inbox/engines/`):

- **combined** (the default when a model key is set). A hosted model reads the email: category, urgency, details,
  risk, and one opening sentence. **Every fact in the reply is filled in by code** from the order data and the policy
  file, so a reply cannot leave out the delivery date or make up a refund. The opening sentence is dropped if it
  contains a number, a date or a promise.
- **offline** (the default without a key). Keyword rules (English and Hindi typed in Latin letters) sort the email
  and the same code writes the facts. No key, no network, no cost.
- **model**. The model writes the whole reply. Kept to compare: it reads emails well but leaves facts out (see below).

Then the checks run on the reply text itself, whatever wrote it, and flag problems in words:

- the order number in the reply matches the email, exists, and belongs to the sender
- every amount, date and "N days" in the reply is in the order data or the policy
- **completeness**: the facts this situation needs are in the reply (for an order status: the status, the expected or
  delivery date and the tracking number; for a return: whether it is allowed, the last day and the refund amount; for
  a duplicate charge: the amount; and so on)
- no promise outside the policy: refund after the window, on a sale item or an undelivered order, a delivery
  guarantee, a discount or voucher, a replacement outside the damage rules
- risky emails: the checks run their own scan for legal threats, safety issues, strong anger and refunds above the
  limit, so an engine that misses one still gets the email flagged, and it gets a holding reply only
- overdue deliveries, returns after the window, orders found only by the sender's address, low confidence

A person edits the reply (the checks run again as they type) and clicks **Approve** or **Send back**. Approving with
open checks needs a second click. Approved replies go to `data/outbox/outbox.json` and `outbox.txt` with an audit line:
who, when, which lines were edited, which open checks were accepted.

## Privacy

- **Offline engine: nothing leaves your machine.** Emails, orders and replies stay in the workspace folder.
- **Combined and model engines: the email text, your policy notes, your product list and the one matching order record
  are sent to the model provider** named in `settings.yaml` (OpenRouter by default) for each email. Check the provider's
  data terms before you use real customer emails.
- Keys and passwords are read at run time from the environment, `.env` or the keyring. They are never printed, logged,
  stored in the database or returned by the app.

## Configuration

Everything about engines, checks and models lives in one file: `settings.yaml` (built-in demo:
`support_inbox/defaults/settings.yaml`).

- `default_engine`: `auto` (combined with a key, offline without), `offline`, `combined` or `model`.
- `checks.refund_limit` (default Rs 5,000), `checks.low_confidence`, `checks.angry_signals`.
- `model_engine`, `providers`, `models`: model ids with prices per million tokens and the date they were checked. The
  listed models are `google/gemini-3.5-flash-lite` (default, $0.30 in / $2.50 out), `openai/gpt-4.1-mini` and
  `mistralai/mistral-small-3.2-24b-instruct`, with prices from OpenRouter's public model pages on 2026-12-05.
- The model key: `OPENROUTER_API_KEY` in the environment or `.env`. Windows line endings and quotes are stripped.
- `model_engine.cache`: `record` saves each raw model response; `replay` serves saved responses without calling the
  model and says so on screen ("Model responses recorded on ..., replayed").

## Measured results

36 invented emails with ground truth (`support_inbox/samples/truth/`), including two questions in one email, a wrong
order number, refunds outside the window, angry and legal emails, a safety issue, Hindi and English mixed, a long
rambling email, a one-line email, spam, a sale item, and two where the customer is right about the shop's mistake.
h01 to h10 are a holdout. Run it yourself: `support-inbox eval --engine offline` (or `combined`, `model` with a key).

| Measure (36 emails) | offline, 5 Dec | model (whole reply), 5 Dec | combined |
|---|---|---|---|
| Category right | 32 | 34 | measured in the next run |
| Urgency right | 33 | 28 | |
| Replies with a wrong or unsupported fact | 0 | 1 | |
| Replies missing a required fact | 2 | 13 | |
| Risky emails flagged | 5 of 5 | 5 of 5 | |
| Wrong and NOT flagged | 0 | 11 with the 0.1 checks; 1 when its saved replies are re-checked with the 0.2 checks | |
| Planted wrong replies caught by the checks | 12 of 12 | 12 of 12 | |
| Seconds per email | 0.0004 | 1.7 | |
| Cost for 36 emails | none | $0.045 | |

**Read these honestly.** The offline rules and the samples were written by the same person and tuned on e01 to e26:
26 of 26 there is a best case; on the ten holdout emails the rules got 6 categories right. The model column is from the
first prompt, before the 0.2 changes; `python scripts/recheck_report.py reports/2026-12-05-model.json` re-runs today's
checks on its saved replies without a model call (24 flagged, 10 of them not needed, 1 wrong and not flagged: e23,
a store question sorted as a product question).

Ground truth changes in 0.2, all to the "date" detail, because the email states the date relative to the day it was
sent: e16 and e18 and e19 ("yesterday"), h01 ("on Monday"), h07 ("two weeks ago"). No amount truth was changed: where
the model gave an amount the email does not state, it had copied it from the order record, which the detail rules do
not allow.

## Troubleshooting

- **The browser does not open**: go to http://127.0.0.1:8000 yourself. Another program on port 8000? Use `--port 8010`.
- **"No settings.yaml"**: run `support-inbox init <folder>` first, then `serve` that folder.
- **An order is "not found"**: check `order_prefix` in `settings.yaml` matches your numbers, and that the order is in
  `orders.csv`. `support-inbox doctor` shows how many orders were read.
- **The engine says offline although I set a key**: the key must be in the environment or in `.env` in the workspace
  folder (or the folder you start from). `doctor` shows which engine will run.
- **"network error (LocalProtocolError)"** with a key copied from a Windows file: update to 0.2, which strips the
  carriage return.
- **Mailbox: "Could not log in"**: use an app password, check IMAP is turned on with your provider, check host and port.

## Known limits

- The offline rules are keyword rules. On the holdout they got 4 of 10 categories wrong (a wrong-item email, calm
  sarcasm, a Hindi product question read as billing because of "double bed", an EMI question). All four were flagged.
- Anger is spotted by shouting, "!!!" and insult words in the checks' own scan; calm sarcasm is missed by that scan.
- The checks compare facts that can be pulled out of text: order numbers, amounts written with Rs or ₹, dates, day
  counts and known promise phrases. A wrong fact in words ("next Tuesday") or an unusual promise can get past them.
- The completeness check only knows the situations listed above. For anything else (an address change, a payment
  method question) the reply is a "a person will reply" draft and is flagged by low confidence.
- The order data is a file you export. It is not live.
- Dates without a year take the year nearest to the email's date. Day first is assumed for 05/12/2026.
- English and Hindi typed in Latin letters only. Attachments are ignored. HTML-only emails are reduced to text.
- No login: the name typed in the header goes into the audit log. Run it on one machine for one team.
- The Docker image is built and started in CI; it has not been run on Windows.

## Development

```
pip install -e ".[dev]"
python -m pytest -q                 # no key, no network: the model is a fake provider, the mailbox a fake IMAP server
support-inbox eval                  # offline evaluation report in reports/
python scripts/live_eval.py --ledger spend.csv --budget-inr 40 --cap-inr 100 --dry-run   # cost estimate for a paid run
python scripts/record_demo.py       # demo screen clips (needs: python -m playwright install chromium, and ffmpeg)
```

`scripts/live_eval.py` estimates the cost first, stops if it does not fit your daily budget, tries one email, then
evaluates the model engines on all samples, saves the raw responses for replay, and appends the real cost to a CSV
ledger. GitHub Actions runs the tests, the offline evaluation and a Docker build on every push and once a week.

## Open source

This project is completely open source. Use it, change it, or build on it.

To request a feature or report a wrong result, open an issue on this repository. Requests that make sense for this
tool get added.

## Licence

MIT. See `LICENSE`. Fonts in `support_inbox/static/fonts/` are under the SIL Open Font License (files included).
