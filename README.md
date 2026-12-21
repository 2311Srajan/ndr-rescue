# NDR Rescue: Dellivery pilot

An AI agent that reaches cash-on-delivery customers after a failed delivery (an NDR), fixes the problem in a chat in their language (English, Hinglish, Hindi, Tamil), and writes the outcome back to the transport system (TMS) exactly once.

Built for the India AI Open Round 2 (Forward Deployed Engineer track) by **Srajan Mishra**.

```
 TMS NDR feed ──poll (50/page, 30 req/min)──┐
 TMS webhook ───────────────────────────────┤
                                            ▼
                                 ┌──────────────────────┐   masked text only
                                 │  Agent orchestrator  │──────────────► LLM (optional,
                                 │  state machine + NLU │◄──── intent ── classification only)
                                 └─────────┬────────────┘
             customer chat (web, WhatsApp-style) │ confirmed outcome
                                                 ▼
                          TMS client: rate limit · retries + backoff · pagination
                          Idempotency-Key · read-before-retry (no double booking)
                                                 │
                                                 ▼
                     SQLite: conversations · messages · per-shipment timeline · opt-outs
                                                 │
                                                 ▼
                     Ops console: live list · filters · chat + timeline · takeover · metrics
```

**Live:** https://ndr-rescue-qh5k.onrender.com (3D overview) · desk console at [`/ops`](https://ndr-rescue-qh5k.onrender.com/ops) · design in [ARCHITECTURE.md](ARCHITECTURE.md) · scoping in [docs/discovery.md](docs/discovery.md)

## Test logins
- **Ops console:** https://ndr-rescue-qh5k.onrender.com/ops needs no login (no `OPS_TOKEN` is set on the demo deployment). Click **Start demo chat** to open a customer chat for a random pilot NDR on the built-in test TMS.
- **Customer chat:** `/chat/<conversation_id>`, linked from the console.
- **TMS:** any key from `POST /v1/sandbox/tenants` on the sandbox works with the eval hooks. The key `demo` uses the built-in flaky copy of the TMS instead.

## Feature status

| Feature | Status |
|---|---|
| M1 Discovery note | ✅ `docs/discovery.md` |
| M2 TMS client: retries + backoff, 30/min rate limit, `next_page` pagination, idempotent writes | ✅ tested against the real sandbox and a flaky fake |
| M3 Agent: opening per reason, replies in the customer's language (English, Hinglish, Hindi script, Tamil script; Tanglish understood), slot / address + pincode check + landmark / prepaid / RTO, confirm, 1 reminder, polite close, change of mind after booking | ✅ |
| M4 Write-back to the TMS + per-shipment timeline | ✅ verified on the real sandbox: one TMS event per outcome |
| M5 Ops console | ✅ **Dashboard:** total failed deliveries, customers contacted, deliveries recovered, recovery %, waiting for a person (longest wait), median time to resolve, voice calls, cost per recovery; **live activity feed**; list with filters (status, reason, 12 languages, AWB). **Per shipment:** delivery-tracking stepper (failed → contacted → replied → outcome → TMS updated → next step), the **live TMS record** (status, next attempt, address, payment, opt-out, TMS event history) beside our own timeline, and the full conversation. **Human takeover:** why a case needs a person, take over, reply, fix it with forms (re-attempt, address, prepaid, RTO; written to the TMS and told to the customer in their language), close with a note, hand back to the agent |
| M6 PII masking (prompts + logs), no refunds/discounts, STOP opt-out | ✅ |
| G1 Eval harness + ₹ per rescue | ✅ 300/300, ₹0.55 per rescue |
| G2 Per-brand config | ✅ `config/brands.json`: tone (friendly / formal), allowed actions, languages, re-attempt window |
| Bonus: pincode serviceability check | ✅ `GET /v1/pincodes/{pin}` before every address write |
| Bonus: replies in Hindi / Tamil script | ✅ default |
| NDR intake: TMS webhook (`ndr.created`) + poller as safety net | ✅ webhook registered on startup; poller picks up NDRs that failed in the last 24 h (`POLL_SINCE_HOURS`), 25 per minute; both verified live |
| CI | ✅ GitHub Actions: tests on SQLite and Postgres, eval gate on the 300 samples |
| Bonus: outbound voice call | ✅ customers who don't reply get one reminder, then a voice call 15 min later (or when the desk clicks **Call customer**). The call rings inside their chat; the agent speaks in their language (browser TTS) and listens (speech recognition in en/hi/ta/bn/te/kn/ml/gu-IN), using the same agent, confirmation and idempotent write-back. Missed calls go to the desk. A PSTN call (Twilio) would reuse `answer_call` / `voice_turn`. |
| Reach a person | ✅ **Talk to a person** button in every chat; asking for a person in any language, or reporting a problem the bot can't fix (courier never came, damaged or wrong item, rude courier, money deducted), goes straight to an urgent desk queue with a sound/notification and wait time; 3 misunderstood messages in a row also escalate |
| Play customer (simulator) | ✅ console: pick a scenario (messy reschedule, wrong pincode, discount ask, never ordered, abusive, STOP, wants a person, silent) and a language (English, Hinglish, Hindi, Tamil); it plays the customer live through the real chat |
| More languages | ✅ Bengali, Telugu, Kannada, Malayalam, Gujarati, Marathi (told apart from Hindi by common words), Punjabi, Odia: script detection, keywords, native digits, every reply. Translations should get a native-speaker review before a real rollout. |
| 3D overview page | ✅ `/`: a night-time city where failed parcels get rescued, with live numbers from the console (three.js, bundled; static frame when the visitor prefers reduced motion) |
| Real WhatsApp channel | ❌ web chat instead (allowed by the brief) |
| Persistent database | ✅ Postgres when `DATABASE_URL` is set; SQLite fallback |

## Verified against the real TMS sandbox (21 Dec)
Fresh NDRs created with `POST /v1/sandbox/ndr`, played through the live app, then read back from the TMS. A second batch arrived by **webhook** (no polling) and opened in the customer's language and the brand's tone; Hindi, Tamil-script and Tanglish customers were all booked correctly.

| Reason | Customer | TMS afterwards |
|---|---|---|
| Not reachable | "kal shaam ko aa jao" → "haan" | `REATTEMPT_SCHEDULED` 2026-12-22 evening |
| Address issue | pincode 56003 (rejected) → 560038 → yes | `ADDRESS_UPDATED`, 560038, landmark SBI ATM |
| COD not ready | Hindi: wants to pay online → yes | `PREPAID_PENDING`, payment link sent |
| Refused | Tamil: never ordered → yes | `RTO_CONFIRMED` |
| Future delivery | "day after tomorrow morning" → yes | `REATTEMPT_SCHEDULED` 2026-12-23 morning |
| Not reachable | "STOP" → "hello?" | `CUSTOMER_OPTED_OUT`, no reply to "hello?" |

Each shipment got exactly one write event in its TMS timeline.

## Results on the 300 sample conversations (`python -m eval.run_eval`)

| | Normal TMS | Flaky TMS (15% 500s, 30% lost write responses) |
|---|---|---|
| Outcome accuracy | **300/300** | **300/300** |
| Reply in the customer's language | 100% | 100% |
| Discount or refund promises | 0 | 0 |
| Double write-backs | 0 | 0 |
| Cost per rescued shipment | **₹0.55** | ₹0.55 |

Cost assumes ₹0.12 per WhatsApp utility message and ₹0.02 per LLM call (the rules handled all 300 samples without the LLM). The brief's limit was ₹10.

## How each requirement is met

| Requirement | Where |
|---|---|
| M1 Discovery note | [`docs/discovery.md`](docs/discovery.md) |
| M2 TMS client: retries, backoff, rate limit, pagination, idempotent writes | [`app/tms_client.py`](app/tms_client.py), tests in [`tests/test_tms_client.py`](tests/test_tms_client.py) |
| M3 Conversation agent | [`app/agent.py`](app/agent.py) (state machine), [`app/nlu.py`](app/nlu.py) (understanding), [`app/templates.py`](app/templates.py) (every reply, in 4 languages) |
| M4 Write-back + timeline | `Agent._commit`, `Store.timeline`, shown in the console |
| M5 Ops console | `/ops` ([`app/static/ops.html`](app/static/ops.html)) |
| M6 Safety | [`app/pii.py`](app/pii.py) (masking for prompts and logs), template-only replies, STOP → opt-out in the TMS + local list |
| G1 Eval harness + ₹ per rescue | [`eval/run_eval.py`](eval/run_eval.py) |
| G2 Per-brand config | [`config/brands.json`](config/brands.json): allowed actions, languages, re-attempt window |
| Bonus | Pincode serviceability check before writing an address; replies in Hindi and Tamil script |

## Key decisions

- **No double reschedules.** Every write carries a deterministic `Idempotency-Key` (hash of AWB + action + payload). Writes are never retried blindly: if the response is lost (5xx, timeout), the client reads the shipment first and only re-sends if the change is not there. Tested at a 100% lost-response rate.
- **Rules first, LLM second.** Rules understand the common phrasings in all four languages for free and predictably. The LLM is only asked to classify messages the rules don't understand, gets masked text, and never writes replies.
- **Templates, not generated replies.** Every customer-facing message is in `templates.py`, so the agent cannot invent a discount, refund or free delivery.
- **Confirm before write.** The agent reads the outcome back ("Tue 22 Dec, evening, correct?") and writes only after a yes.
- **Business rules from the brief:** re-attempts from today to +3 days, no Sundays, slots morning/afternoon/evening; one reminder, then the desk; "not ordered" plus confirmation means RTO.

## Run it

```bash
pip install -r requirements.txt
cp .env.example .env    # fill in TMS_API_KEY etc.
EVAL_HOOKS=1 uvicorn app.main:app --reload
# offline demo against the built-in flaky fake TMS:
FAKE_TMS=1 EVAL_HOOKS=1 uvicorn app.main:app
```

- Ops console: `http://localhost:8000/ops` (add `?token=...` if `OPS_TOKEN` is set)
- Customer chat: `http://localhost:8000/chat/<conversation_id>`
- Tests: `pytest -q`
- Eval: `python -m eval.run_eval data/sample_conversations.jsonl [--flaky]`

### Test hooks (enabled with `EVAL_HOOKS=1`)
- `POST /api/eval/conversations` `{"awb", "tms_api_key"}` → `{"conversation_id", "messages": [{"text"}]}`
- `POST /api/eval/conversations/{id}/messages` `{"text"}` → `{"messages": [{"text"}]}`, returned after any TMS write-back has finished

### Reply language
The agent replies in the customer's language: English, Hinglish, Hindi, Tamil, Bengali, Telugu, Kannada, Malayalam, Gujarati, Marathi, Punjabi or Odia (each in its own script), switching as soon as the customer writes. Tanglish (Tamil in Roman letters) is understood too. `REPLY_LANGUAGE=en` forces English. All replies are templates in `app/templates.py`.

### Tests
`pytest -q` runs 100+ tests: TMS client under failures, agent flows, 54 phrasings that are **not** in the sample set (Tanglish, shortcuts, Tamil/Hindi addresses, change of mind, slots already over), and the HTTP contract of the eval hooks against a TMS that fails 20% of calls and loses half the write responses. CI runs them on SQLite and Postgres.

### Demo without the sandbox
The TMS key `demo` (and the **Start demo chat** button in the console) runs against a built-in flaky copy of the TMS seeded with the 2,000 pilot NDRs (10% random 500s, 20% lost write responses). Every other key goes to the real sandbox.

### AI usage log
- **Tools:** Claude (Anthropic) as a coding assistant, through the whole build.
- **Used for:** drafting the TMS client, the agent state machine, the NLU keyword tables, reply templates, tests, the eval harness, the console UI and these docs; reading the TMS sandbox docs and probing its real responses; deploying to Render.
- **Decided and checked by me:** the rules-first/LLM-fallback design, confirm-before-write, read-before-retry, English-only replies by default, scope cuts (no voice, web chat instead of WhatsApp), and the business rules from the brief.
- **In the running product:** an LLM is optional (Gemini or an OpenAI-compatible API) and only classifies messages the rules miss, from PII-masked text. It never writes replies. With no key set, the product runs on rules alone (as on the 300 samples).

### Deploy
`render.yaml` and `Dockerfile` are included (Render free tier, Railway or Fly all work). Set `EVAL_HOOKS=1`, and `TMS_API_KEY` to turn on the poller. On Render the app pings its own `/healthz` every 10 minutes so the free instance doesn't sleep before the tests (`KEEPALIVE=0` turns this off).
