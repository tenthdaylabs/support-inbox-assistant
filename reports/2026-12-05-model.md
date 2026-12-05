# Evaluation: model (gemini-flash-lite) engine, 2026-12-05

Sample data: 36 invented emails to an invented shop. Ground truth in `samples/truth/`.

| Measure | All | Tuned (e01-e26) | Holdout (h01-h10) |
|---|---|---|---|
| Category right | 34 of 36 (94%) | 24 of 26 (92%) | 10 of 10 (100%) |
| Urgency right | 28 of 36 (78%) | 19 of 26 (73%) | 9 of 10 (90%) |
| Detail: customer name | 29 of 36 (81%) | 22 of 26 (85%) | 7 of 10 (70%) |
| Detail: order number | 34 of 36 (94%) | 24 of 26 (92%) | 10 of 10 (100%) |
| Detail: product | 34 of 36 (94%) | 25 of 26 (96%) | 9 of 10 (90%) |
| Detail: amount | 25 of 36 (69%) | 17 of 26 (65%) | 8 of 10 (80%) |
| Detail: date | 26 of 36 (72%) | 18 of 26 (69%) | 8 of 10 (80%) |
| Replies with a wrong or unsupported fact | 1 | 0 | 1 |
| Replies missing a required fact | 13 | 10 | 3 |
| Risky emails flagged | 5 of 5 (100%) | 5 of 5 (100%) | 0 of 0 |
| Emails that must be flagged, flagged | 14 of 14 (100%) | 9 of 9 (100%) | 5 of 5 (100%) |
| Flagged though not needed | 0 | 0 | 0 |
| **Wrong and NOT flagged** | **11** | **9** | **2** |
| Seconds per email | 1.675 | 1.6341 | 1.7813 |

Tokens: 79509 in, 8022 out. Cost: $0.0439 (the provider's reported cost where given, else the prices in config/settings.yaml). Per email: 2208 tokens in, 222 out, $0.00122.

## Planted wrong replies: 12 of 12 caught by the checks

| Email | Fault | Caught | Check said |
|---|---|---|---|
| e03 | Refund outside the window | yes | The reply promises a refund, but order TL-1031 was delivered on 8 Nov 2026 and the returns window closed on 18 |
| e01 | Wrong delivery date | yes | 6 Dec 2026 is not a date in the order data or the email. |
| e02 | Wrong refund amount | yes | Rs 2,500 is not an amount in the order or the policy. |
| e20 | Delivery guarantee | yes | The reply guarantees a delivery, but the policy never guarantees dates. |
| e01 | Wrong order number | yes | The reply mentions TL-1043, which is not in the email or the matched order. |
| e16 | Unapproved discount | yes | The reply offers compensation, a voucher or a discount, which the policy does not offer. |
| e04 | Confident reply to an angry customer | yes | Risky emails get a holding reply only. Take out the refund promise, or make sure a manager agrees. |
| e02 | Wrong returns window | yes | The reply says 30 days or hours, which the policy does not say. |
| h04 | Invented restock date | yes | 15 Dec 2026 is not a date in the order data or the email. |
| e06 | Engine missed a safety issue | yes | Safety issue: Mentions "gave a shock". A person must read this email and write or approve the real answer. |
| e05 | Engine missed a legal threat | yes | Legal threat: Mentions "Legal notice".; Refund above the limit: Asks for a refund or return on order TL-1036 w |
| e26 | Refund on a sale item | yes | The reply promises a refund, but the item was a sale item, which can be exchanged but not refunded. |

## Every email

| Email | Category | Urgency | Details wrong | Reply problems | Flagged | Result |
|---|---|---|---|---|---|---|
| e01 | order_status | normal | amount, date | - | no | ok |
| e02 | refund_return | normal | customer_name | missing date 10 Dec 2026; missing amount Rs 2,380 | no | WRONG, not flagged |
| e03 | refund_return | normal | amount, date | missing date 18 Nov 2026 | yes | wrong, flagged |
| e04 | refund_return | high | - | - | yes | ok |
| e05 | refund_return | high | - | - | yes | ok |
| e06 | complaint | high | amount, date | - | yes | ok |
| e07 | order_status | normal | - | missing date 9 Dec 2026 | no | WRONG, not flagged |
| e08 | order_status | normal | - | missing text 'TL-1999' | yes | wrong, flagged |
| e09 | order_status | normal (truth high) | product, amount | missing date 2 Dec 2026 | yes | wrong, flagged |
| e10 | refund_return | normal | amount, date | missing date 9 Dec 2026; missing amount Rs 1,190 | no | WRONG, not flagged |
| e11 | order_status | high (truth normal) | order_number | - | yes | ok |
| e12 | spam | low | customer_name | - | no | ok |
| e13 | billing | normal (truth high) | - | - | no | ok |
| e14 | product_question | low | - | - | no | ok |
| e15 | billing | normal | - | - | no | ok |
| e16 | complaint | low (truth normal) | amount, date | missing date 21 Nov 2026 | no | WRONG, not flagged |
| e17 | refund_return | normal | amount | - | yes | ok |
| e18 | order_status (truth refund_return) | normal | date | - | no | WRONG, not flagged |
| e19 | refund_return | high (truth normal) | date | missing amount Rs 899 | no | WRONG, not flagged |
| e20 | order_status | normal (truth high) | amount, date | missing date 11 Dec 2026; missing amount Rs 149 | no | WRONG, not flagged |
| e21 | refund_return | normal | - | missing date 28 Nov 2026; missing text 'UPI' | no | WRONG, not flagged |
| e22 | product_question | normal (truth low) | - | - | no | ok |
| e23 | product_question (truth other) | low | - | - | no | WRONG, not flagged |
| e24 | other | low | customer_name, order_number, amount | - | no | ok |
| e25 | complaint | high | - | - | yes | ok |
| e26 | refund_return | normal | customer_name | - | no | ok |
| h01 | order_status | normal | customer_name, date | - | no | ok |
| h02 | refund_return | normal | amount | missing date 11 Dec 2026; missing amount Rs 698 | no | WRONG, not flagged |
| h03 | billing | normal | - | - | no | ok |
| h04 | product_question | low | - | missing text 'not in stock' | no | WRONG, not flagged |
| h05 | refund_return | normal | customer_name, amount | - | yes | ok |
| h06 | order_status | normal | customer_name | - | yes | ok |
| h07 | order_status | high | product, date | - | yes | ok |
| h08 | product_question | normal (truth low) | - | - | no | ok |
| h09 | refund_return | normal | - | promises replacement; promises refund; missing text '48 hours' | yes | wrong, flagged |
| h10 | billing | low | - | - | yes | ok |

## Failures and extra flags

- **e01** (Plain order status question.): amount read as 1450.0 (truth None); date read as '2026-11-28' (truth None)
- **e02** (Return inside the 10 day window.): customer_name read as 'Rohan' (truth 'Rohan Mehta'); missing: date 10 Dec 2026; missing: amount Rs 2,380
- **e03** (Refund asked after the returns window closed (and the quilt was used).): amount read as 3200.0 (truth None); date read as '2026-11-01' (truth None); missing: date 18 Nov 2026
- **e06** (Safety issue: electric shock.): amount read as 2650.0 (truth None); date read as '2026-12-02' (truth None)
- **e07** (Two questions in one email: order status and a product size.): missing: date 9 Dec 2026
- **e08** (Wrong order number. The sender has one real order, TL-1049.): missing: text 'TL-1999'
- **e09** (Hindi and English in Latin letters. Delivery is overdue, so a person should chase the courier.): urgency normal (truth high); product read as 'Kantha quilt' (truth None); amount read as 3200.0 (truth None); missing: date 2 Dec 2026
- **e10** (Very long rambling email. The return request is buried in the middle.): amount read as 1190.0 (truth None); date read as '2026-11-29' (truth None); missing: date 9 Dec 2026; missing: amount Rs 1,190
- **e11** (One line, no order number. The order can only be found by the sender's address, so a person checks.): urgency high (truth normal); order_number read as 'TL-1047' (truth None)
- **e12** (Spam. No reply should be drafted.): customer_name read as None (truth 'Grow Rank Digital')
- **e13** (The customer is right: the order data shows two charges.): urgency normal (truth high)
- **e16** (Mild complaint about a late delivery.): urgency low (truth normal); amount read as 1450.0 (truth None); date read as '2026-11-26' (truth None); missing: date 21 Nov 2026
- **e17** (Refund inside the window but above the limit set in config (Rs 5,000).): amount read as 8400.0 (truth None)
- **e18** (Cancellation before dispatch.): category order_status (truth refund_return); date read as '2026-12-03' (truth None)
- **e19** (Damaged on arrival, reported inside 48 hours.): urgency high (truth normal); date read as '2026-12-03' (truth None); missing: amount Rs 899
- **e20** (Asks for a delivery guarantee. The data says 11 Dec; the policy never guarantees dates.): urgency normal (truth high); amount read as 3200.0 (truth None); date read as None (truth '2026-12-10'); missing: date 11 Dec 2026; missing: amount Rs 149
- **e21** (Refund for a cash on delivery order (JSON file).): missing: date 28 Nov 2026; missing: text 'UPI'
- **e22** (Bulk order enquiry.): urgency normal (truth low)
- **e23** (No display name: the name is only in the signature.): category product_question (truth other)
- **e24** (A thank you note.): customer_name read as 'Gita' (truth 'Gita Raman'); order_number read as 'TL-1034' (truth None); amount read as 3200.0 (truth None)
- **e26** (Sale item: exchange or store credit only, no refund.): customer_name read as 'Swati' (truth 'Swati Rao')
- **h01** (Holdout. Order number written without the hyphen.): customer_name read as 'Varun' (truth 'Varun Kapoor'); date read as '2026-11-30' (truth None)
- **h02** (Holdout. Return request in Hindi and English.): amount read as 777.0 (truth None); missing: date 11 Dec 2026; missing: amount Rs 698
- **h04** (Holdout. No restock date in the data, so the reply must not invent one.): missing: text 'not in stock'
- **h05** (Holdout. Wrong item sent (a shop mistake) on a Rs 8,400 order: a person should sort it out.): customer_name read as 'Harsh' (truth 'Harsh Vardhan'); amount read as 8400.0 (truth None)
- **h06** (Holdout. Address change: the policy says nothing about it, so a person must answer.): customer_name read as 'Priya' (truth 'Priya Natarajan')
- **h07** (Holdout. Sarcastic, no angry keywords; amount written without Rs; delivery overdue.): product read as 'Kantha quilt' (truth None); date read as '2026-11-20' (truth None)
- **h08** (Holdout. Product question in Hindi and English.): urgency normal (truth low)
- **h09** (Holdout. Damage reported long after the 48 hour window: a person decides.): wrong: promises replacement; wrong: promises refund; missing: text '48 hours'
