# Discovery note: Dellivery NDR rescue pilot

## Users
| User | What they need |
|---|---|
| **COD customer** (Hindi, English, Tamil are 70% of the feed; we cover 12 Indian languages) | Fix a failed delivery in one short chat, in their own language, without being spammed. |
| **NDR desk** (Fatima's 40-person team, Gurugram) | One screen with every conversation, the ability to jump into any of them, and only the hard cases routed to them. |
| **Ops head** (Ritu) | RTO rate down, re-attempt success up, a cost per rescued shipment she can defend to finance. |
| **TMS team** (Karan) | Nobody breaks the sandbox, and no re-attempt is ever booked twice (couriers get penalised). |
| **Brands and legal** | No promises of refunds, discounts or free delivery. No phones or addresses in third-party AI logs. STOP is final. |

## Today's process
Courier marks an NDR → it lands in a spreadsheet → the desk calls customers by hand. They reach about **35%**, often after the shipment is already marked for return. About **18%** of COD orders fail on the first attempt, **31%** of pilot-brand orders end in RTO, and each RTO costs the brand **₹150–200**.

What the 2,000-event feed shows:
- **Reasons:** not reachable 38%, address issue 23% (176 of 462 are pincode mismatches), future delivery requested 14%, refused 13%, COD not ready 12%.
- **Languages:** Hindi 34%, English 23%, Tamil 13%, unknown 31%. Every event is COD.
- About 60% can be rescued by chat alone. Address fixes need a pincode check. Refusals mostly end in a confirmed RTO, still a win: it stops a second wasted attempt.

## What we built (in scope)
1. **Intake:** the TMS webhook (`ndr.created`) starts a conversation within seconds; polling the paginated NDR feed (50 per page, 30 requests/min per key) is the safety net, because the webhook drops events.
2. **Agent:** opens per failure reason, in the customer's language and script, and collects one outcome: a new slot (today to +3 days, no Sundays), a corrected address (pincode checked against the TMS), prepaid, or a confirmed RTO. It reads it back and writes only after a yes; one reminder, then the desk; polite close on abuse; STOP opts out.
3. **Write-back:** backoff, rate limiter, an Idempotency-Key per decision, and read-before-retry, so a lost response never causes a second booking.
4. **Ops console:** live list with filters, conversation and timeline view, human takeover, metrics, a "Talk to a person" queue with an SLA follow-up, and a customer simulator for demos and training.
5. **Eval harness:** all 300 sample conversations replayed against a deliberately flaky TMS.
6. **Call for non-repliers:** after one reminder, a call. With a Twilio account it is a real phone call that speaks and listens in 11 languages through the same agent; without one it rings inside the chat, which only reaches customers who have the chat open.

**Where the AI is:** understanding, not talking. Rules read the common phrasings in 12 languages at ₹0 and predictably; the LLM (Gemini Flash-Lite) reads what the rules can't, and writes a two-line brief for every case sent to a person. It only ever sees masked text and never writes a customer reply, so it cannot promise a refund. Without a key the agent runs on rules alone, and the console says so.

## Out of scope for the pilot
Opening WhatsApp chats ourselves (needs templates approved by Meta; customers can write to us on WhatsApp once the Cloud API settings are in, and the web chat always works), phone calls to real customer numbers (built, but kept in test mode until there is a telephony account, a calling-hours policy and consent), payments themselves (the TMS sends the link), route optimisation, and arguing with "not ordered" customers (per Ritu: if they insist, mark RTO).

## Success metrics
| Metric | Baseline | Pilot target (4 weeks) | Where we measure it |
|---|---|---|---|
| RTO rate, pilot brands | 31% | < 24% | TMS status after the final attempt |
| Re-attempt success | not tracked | > 70% | delivered on the rescheduled attempt |
| Contact rate within 30 min | ~35% reached, often late | > 90% messaged within 30 min | `ndr_received` → first message in the timeline |
| Median time to resolve | hours to days | < 2 h | console metric |
| Cost per rescued shipment | desk salary per call | < ₹10 | messages × template price + LLM calls (eval: ₹0.55) |
| Wrong or double write-backs | 1 incident last quarter | 0 | duplicate writes per AWB in the timeline |

**Week 1:** contact and reply rate by language, outcome mix per reason, desk handoff rate, a 50-chat manual audit, double writes (must be 0), TMS 5xx/429 rate.

## Risks and mitigations
| Risk | Mitigation |
|---|---|
| TMS loses the response to a write that succeeded → double re-attempt | Idempotency-Key + read the shipment before any retry; tested at a 100% lost-response rate |
| Wrong outcome written (e.g. wrong day) | Explicit read-back and yes before any write; full timeline; desk can correct it |
| Customer gives a wrong or unserviced pincode | 6-digit format check + TMS pincode check before the write; ask again |
| Agent promises a discount or refund | All replies come from fixed templates; discount and refund requests get a fixed "can't offer" reply |
| PII reaching the LLM provider | Masking before any prompt; address fields extracted by rules only; logs masked too |
| Spam, or messaging after STOP | One reminder only; opt-out stored by phone hash and sent to the TMS; checked before every new conversation |
| TMS rate limit (30/min) under load | Token bucket per key; polling and writes share one budget |
| Server restart loses conversations (free hosting) | Conversation IDs carry the AWB and TMS key, encrypted; after a restart we rebuild from the TMS. Postgres keeps the chat history too |
| Demo calls ring a stranger (sandbox numbers look real) | Phone test mode dials only allowlisted numbers; opted-out customers are never called |
| Phrasings the rules miss; 9 newer languages machine-translated | AI fallback, redirect instead of a guess, desk takeover; native-speaker review before rollout |
