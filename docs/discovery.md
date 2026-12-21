# Discovery note: Dellivery NDR rescue pilot

## Users
| User | What they need |
|---|---|
| **COD customer** (Hinglish, Hindi, Tamil, English) | Fix a failed delivery in one short chat, in their own language, without being spammed. |
| **NDR desk** (Fatima's 40-person team, Gurugram) | One screen with every conversation, the ability to jump into any of them, and only the hard cases routed to them. |
| **Ops head** (Ritu) | RTO rate down, re-attempt success up, a cost per rescued shipment she can defend to finance. |
| **TMS team** (Karan) | Nobody breaks the sandbox, and no re-attempt is ever booked twice (couriers get penalised). |
| **Brands and legal** | No promises of refunds, discounts or free delivery. No phones or addresses in third-party AI logs. STOP is final. |

## Today's process
Courier marks an NDR → it lands in a spreadsheet → the desk calls customers by hand. They reach about **35%**, often after the shipment is already marked for return. About **18%** of COD orders fail on the first attempt, **31%** of pilot-brand orders end in RTO, and each RTO costs the brand **₹150–200**.

What the 2,000-event feed shows:
- **Reasons:** not reachable 38%, address issue 23% (176 of 462 are pincode mismatches), future delivery requested 14%, refused 13%, COD not ready 12%.
- **Languages:** Hindi 34%, English 23%, Tamil 13%, unknown 31%. Every event is COD.
- About 60% of NDRs can be rescued by chat alone (not reachable, future date, COD not ready). Address fixes need a pincode check. Refusals mostly end in a confirmed RTO, which is still a win, because it stops a second wasted attempt.

## What we built (in scope)
1. **Intake:** the TMS webhook (`ndr.created`) starts a conversation within seconds; polling the paginated NDR feed (50 per page, 30 requests/min per key) is the safety net, because the webhook drops events.
2. **Agent:** opens with a message tailored to the failure reason, replies in the customer's language (Hindi and Tamil in their own script), and collects one structured outcome: a new slot (today to +3 days, no Sundays, morning/afternoon/evening), a corrected address (house number, landmark, pincode checked against the TMS), a switch to prepaid (the TMS sends the link), or a confirmed RTO. It reads the outcome back and writes only after the customer says yes. It sends one reminder, then hands the case to the desk. It closes politely on abuse and opts the customer out on STOP.
3. **Write-back:** retries with backoff, a rate limiter, an Idempotency-Key on every write, and a read-before-retry check, so a write whose response is lost is never sent twice.
4. **Ops console:** live list with filters, conversation and timeline view, human takeover, and metrics.
5. **Eval harness:** all 300 sample conversations replayed against a deliberately flaky TMS.

**Design choice:** rules plus templates first, LLM second. Rules understand the common phrasings in all four languages at ₹0. The LLM only classifies messages the rules miss, sees masked text only, and never writes a reply. This is how we guarantee no false promises and no PII sent to third parties.

## Out of scope for the pilot
Outbound voice, real WhatsApp Business API onboarding (we built a WhatsApp-style web chat), payments themselves (the TMS sends the link), courier route optimisation, and arguing with "not ordered" customers (per Ritu: if they insist, mark RTO).

## Success metrics
| Metric | Baseline | Pilot target (4 weeks) | Where we measure it |
|---|---|---|---|
| RTO rate, pilot brands | 31% | < 24% | TMS status after the final attempt |
| Re-attempt success | not tracked | > 70% | delivered on the rescheduled attempt |
| Contact rate within 30 min | ~35% reached, often late | > 90% messaged within 30 min | `ndr_received` → first message in the timeline |
| Median time to resolve | hours to days | < 2 h | console metric |
| Cost per rescued shipment | desk salary per call | < ₹10 | messages × template price + LLM calls (eval: ₹0.55) |
| Wrong or double write-backs | 1 incident last quarter | 0 | duplicate writes per AWB in the timeline |

**Week-1 measurement plan:** contact rate, reply rate by language, outcome mix per reason, desk handoff rate, a 50-conversation manual audit of outcome accuracy, double-write count (must be 0), and the TMS 5xx/429 rate we see.

## Risks and mitigations
| Risk | Mitigation |
|---|---|
| TMS loses the response to a write that succeeded → double re-attempt | Idempotency-Key + read the shipment before any retry; tested at a 100% lost-response rate |
| Wrong outcome written (e.g. wrong day) | Explicit read-back and yes before any write; full timeline; desk can correct it |
| Customer gives a wrong or unserviced pincode | 6-digit format check + TMS pincode check before the write; ask again |
| Agent promises a discount or refund | All replies come from fixed templates; discount and refund requests get a fixed "can't offer" reply |
| PII reaching the LLM provider | Masking before any prompt; address fields extracted by rules only; logs masked too |
| Spam, or messaging after STOP | One reminder only; opt-out stored by phone hash and sent to the TMS; checked before every new conversation |
| Phrasings the rules miss | LLM fallback for classification; unknown messages get a redirect, not a guess; desk takeover |
| TMS rate limit (30/min) under load | Token bucket per key; polling and writes share one budget |
