# NDR Rescue: Dellivery pilot

An AI agent that reaches cash-on-delivery customers after a failed delivery (an NDR), fixes the problem in a chat in their language (12 Indian languages), and writes the outcome back to the transport system (TMS) exactly once.

Built for the India AI Open Round 2 (Forward Deployed Engineer track) by **Srajan Mishra**.

```
 TMS NDR feed ──poll (50/page, 30 req/min)──┐
 TMS webhook ───────────────────────────────┤
                                            ▼
                                 ┌──────────────────────┐   masked text only
                                 │  Agent orchestrator  │──────────────► LLM (optional,
                                 │  state machine + NLU │◄──── intent ── classification only)
                                 └─────────┬────────────┘
             customer chat (web or WhatsApp) │ confirmed outcome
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

## Test it in 2 minutes
1. Open the [desk console](https://ndr-rescue-qh5k.onrender.com/ops) and sign in with `rescue-desk-2026`. The first load can take up to a minute on free hosting.
2. Click **Open blank chat** and write as a customer: `kal shaam ko aa jao`, then `haan`. (On a Saturday write `parso shaam ko aa jao`: there is no Sunday delivery, and the agent will say so.)
3. Back in the console, open that conversation: the outcome, the timeline and the TMS record are all there, written once.
4. Click **Play** for harder customers: a wrong pincode, a discount request, abuse, STOP, or someone who wants a person.
5. **Is the live site this code?** [`/healthz`](https://ndr-rescue-qh5k.onrender.com/healthz) returns the GitHub commit it runs, linked at the bottom of the home page and in the console header. Compare it with the latest commit here.
6. The console shows **AI on / AI off**. [`/healthz`](https://ndr-rescue-qh5k.onrender.com/healthz) shows the same as `"llm": true / false`.

## Test logins
- **Ops console:** https://ndr-rescue-qh5k.onrender.com/ops. The headline recovery % is measured on customers who replied (on the sandbox nobody answers the poller's chats); reply rate and the share of all NDRs sit next to it, and the **source** filter separates the TMS feed, the test hooks and the demo simulator. Desk password: `rescue-desk-2026` (a demo credential; customer addresses stay masked until an agent clicks **Show full address** and gives a reason, which is logged). Click **Open blank chat** or **Play** to start a customer chat on the built-in test TMS.
- **Customer chat:** `/chat/<conversation_id>`, linked from the console.
- **TMS:** any key from `POST /v1/sandbox/tenants` on the sandbox works with the eval hooks. The key `demo` uses the built-in flaky copy of the TMS instead.

## Where is the AI?
In **understanding**, not in talking. Customers write messy Hinglish, Tanglish, typos and mixed scripts. Rules read the common phrasings in 12 languages at ₹0 and give the same answer every time (300/300 on the samples). An LLM (Gemini Flash-Lite, `GEMINI_API_KEY`) reads every message the rules can't, fills in the time of day when the rules only found the day ("kal lunch ke time"), and writes a two-line brief for every case handed to a person, so the desk doesn't read the whole chat. It only ever sees masked text, messages that look like an address are never sent to it at all, and it never writes a customer reply: replies are templates, so the agent cannot promise a refund or a discount. The console shows **AI on / AI off**, and each conversation's timeline shows when the AI read a message. Without a key the agent runs on rules alone, and the console says so.

## If the server restarts
Render's free plan wipes the local SQLite file on every restart. So, with `APP_SECRET` set, each conversation ID carries the AWB and the TMS key, encrypted and signed (AES-GCM). If an ID comes back after a restart, the agent rebuilds the conversation from the TMS (which already knows what was booked) and carries on: no 404, no second booking, opt-outs kept. The chat history from before the restart is lost and the timeline says so (`recovered_after_restart`). With `DATABASE_URL` (Postgres, e.g. Neon) nothing is lost at all. Render's own free Postgres expires after 30 days, so it isn't used.

`/healthz` shows which one is running: `"keeps_chats_after_restart": true` means Postgres.

**Setting up Postgres (5 minutes, free):** create a project on [Neon](https://neon.com) in AWS US West 2 (Oregon), next to the Render service; copy the connection string into `DATABASE_URL` on Render; deploy. Tables are created on start. Tested by killing the server and restarting the database in the middle of a chat: messages, booking and timeline all stay. Neon's free plan counts the hours the database is awake, so the reminder loop stops querying when no chat has a timer running.

## WhatsApp
The same agent, on real WhatsApp, through Meta's official Cloud API ([`app/whatsapp.py`](app/whatsapp.py)).

- **How it works:** someone writes to the WhatsApp number; that opens a pilot NDR for their phone (`demo` starts another). Every reply, reminder and desk message goes to that chat, Yes / No come as buttons, and the write to the TMS still needs the customer's yes. A photo or voice note gets a request to type.
- **Safety:** signed webhooks only; a message Meta delivers twice is handled once; the number is stored encrypted and never shown in the console; a failed send appears in the timeline.
- **Not built:** the *first* message to a customer. WhatsApp allows that only with a template Meta has approved, so today the customer writes first. We also never message the numbers in the sandbox NDRs, which look real.
- **Setup:** in a Meta developer app with WhatsApp added, set `WHATSAPP_TOKEN`, `WHATSAPP_PHONE_ID`, `WHATSAPP_APP_SECRET` and `WHATSAPP_VERIFY_TOKEN` (any text you choose) on Render, then save `https://<your-app>/api/whatsapp` as the callback URL with the same verify token and subscribe to `messages`. Meta's free test number talks to up to 5 phones you add; its temporary token lasts about a day, so use a System User token for longer.

## Phone calls, honestly
- **Without a telephony account** (the live demo today): the "call" rings inside the customer's open web chat and needs Chrome or Edge for speech recognition. That doesn't reach a customer who has closed the chat, who is exactly the one we want to call.
- **With Twilio** (`PHONE_MODE`, `TWILIO_*`): a real phone call. Twilio rings the customer; we speak the question in their language and listen (speech in 11 Indian locales); the transcript goes through the same agent, the same confirm-before-write and the same TMS write-back. Webhooks are signature-checked. Odia falls back to the chat call.
- **Test mode** dials only numbers in `PHONE_ALLOWED_TO`, because the sandbox NDRs carry real-looking mobile numbers and a demo must never ring a stranger. **Live mode** dials the number from the TMS at call time; we never store it.
- **What is missing:** a paid Twilio account. A trial account restricts who it can call and what the call can say, so we have not made a real call yet and don't claim one.

## Feature status

| Feature | Status |
|---|---|
| M1 Discovery note | ✅ `docs/discovery.md` |
| M2 TMS client: retries + backoff, 30/min rate limit, `next_page` pagination, idempotent writes | ✅ tested against the real sandbox and a flaky fake |
| M3 Agent: opening per reason, replies in the customer's language (English, Hinglish, Hindi script, Tamil script; Tanglish understood), slot / address + pincode check + landmark / prepaid / RTO, confirm, 1 reminder, polite close, change of mind after booking | ✅ |
| M4 Write-back to the TMS + per-shipment timeline | ✅ verified on the real sandbox: one TMS event per outcome |
| M5 Ops console | ✅ **Dashboard:** total failed deliveries, customers contacted, deliveries recovered, recovery %, waiting for a person (longest wait), median time to resolve, voice calls, cost per recovery; **live activity feed**; list with filters (status, reason, 12 languages, AWB). **Per shipment:** delivery-tracking stepper (failed → contacted → replied → outcome → TMS updated → next step), the **live TMS record** (status, next attempt, address, payment, opt-out, TMS event history) beside our own timeline, and the full conversation. **Human takeover:** why a case needs a person, take over, reply, fix it with forms (re-attempt, address, prepaid, RTO; written to the TMS and told to the customer in their language), close with a note, hand back to the agent |
| AI decision transparency panel | ✅ console, for every shipment: NDR reason, the customer's own message, language, intent, date and slot, **confidence with the reasons for doubt**, rules engine or Gemini fallback, whether the model is available, recommended action, the customer's yes, the TMS API response, why it escalated, whether a person was needed, final outcome, and every message step by step. Recorded at the moment the agent decides, never reconstructed later. Confidence is high / medium / low with reasons, not a percentage: a rule matches or it doesn't, and a model's own percentage isn't calibrated. Addresses stay masked |
| M6 PII masking (prompts + logs), no refunds/discounts, STOP opt-out | ✅ |
| G1 Eval harness + ₹ per rescue | ✅ 300/300, ₹0.55 per rescue |
| G2 Per-brand config | ✅ `config/brands.json`: tone (friendly / formal), allowed actions, languages, re-attempt window |
| Bonus: pincode serviceability check | ✅ `GET /v1/pincodes/{pin}` before every address write |
| "Where is my order?" | ✅ answered in 12 languages from the live TMS record (booked slot, payment link, return, or what went wrong and what we need); if the TMS is down, from our own record; an unknown status goes to a person. One-tap quick replies in the chat: Yes / No / Where is my order? |
| Bonus: replies in Hindi / Tamil script | ✅ default |
| NDR intake: TMS webhook (`ndr.created`) + poller as safety net | ✅ webhook registered on startup; poller picks up NDRs that failed in the last 24 h (`POLL_SINCE_HOURS`), 25 per minute; both verified live |
| CI | ✅ GitHub Actions: tests on SQLite and Postgres, eval gate on the 300 samples |
| Bonus: outbound voice call | ⚠️ Built two ways (see **Phone calls, honestly**). Real Twilio phone calls: code and tests done, switched on with a Twilio account. On the live demo today: the in-chat call (one reminder, then a call 15 min later or when the desk clicks **Call customer**; same agent, confirmation and write-back; missed calls go to the desk). |
| AI understanding + desk brief | ✅ with `GEMINI_API_KEY`; console shows AI on/off and per-message use |
| Survives restarts | ✅ signed conversation IDs rebuilt from the TMS (`APP_SECRET`); full history with Postgres |
| Desk sign-in, masked addresses, audited reveal | ✅ `OPS_TOKEN`; addresses masked in the console until an agent gives a reason |
| Reach a person | ✅ **Talk to a person** button in every chat; asking for a person in any language, or reporting a problem the bot can't fix (courier never came, damaged or wrong item, rude courier, money deducted), goes straight to an urgent desk queue with a sound/notification and wait time; 3 misunderstood messages in a row also escalate |
| Play customer (simulator) | ✅ console: pick a scenario (messy reschedule, wrong pincode, discount ask, never ordered, abusive, STOP, wants a person, silent) and a language (English, Hinglish, Hindi, Tamil); it plays the customer live through the real chat |
| More languages | ✅ Bengali, Telugu, Kannada, Malayalam, Gujarati, Marathi (told apart from Hindi by common words), Punjabi, Odia: script detection, keywords, native digits, every reply. Translations should get a native-speaker review before a real rollout. |
| 3D overview page | ✅ `/`: a night-time city where failed parcels get rescued, with live numbers from the console (three.js, bundled; static frame when the visitor prefers reduced motion) |
| Real WhatsApp channel | ⚠️ Built on Meta's Cloud API, switched on with four `WHATSAPP_*` settings (see **WhatsApp**). `/healthz` says whether it is on. Web chat works either way |
| Persistent database | ✅ Postgres when `DATABASE_URL` is set; SQLite fallback (rebuilt from the TMS after a restart) |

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

### Is it just tuned to the 300 samples? (`data/holdout_conversations.jsonl`)
A perfect score on the samples proves little on its own, so on 22 Dec I wrote 79 new chats the agent had never seen: texting shorthand ("tmrw evng", "2moro mrng"), changes of mind ("no wait, day after"), Tanglish, address intros ("Deliver to 7B…", "naya address … ke saamne"), insults it hadn't seen, and the 8 languages the samples barely cover.

- **First run, before any change: 69/79 (87.3%).** The harder sets below scored lower.
- What failed: shorthand slot words, Tanglish "yes" (aamaa), address intros leaking into line 1, "ke saamne" as a landmark, a correction with "no" plus a new day being read as a plain no, and two insults missing from the list.
- I fixed these as general rules (not per case): **79/79**, and still 300/300 on the samples, also on the flaky TMS, with 0 double writes. Both sets now gate CI.
- Since the fixes were made against this set, it is no longer unseen, so two more sets followed on 24 Dec, written with harder, more casual wording. The right answers were fixed before each first run. (Five `blind2` addresses first used pincodes the fake TMS doesn't serve, which made the raw score 27/64; with only those pincodes corrected, the same old code scores 31/64.)

| Unseen set (rules only, no AI) | First run | After general fixes |
|---|---|---|
| 22 Dec, 79 chats (`holdout`) | 69/79 (87%) | 79/79 |
| 24 Dec, 64 chats (`blind2`) | 31/64 (48%) | 64/64 |
| 24 Dec, 60 chats (`blind3`, code frozen first) | **39/60 (65%)** | 60/60 |
| 25 Dec, 36 chats (`blind4`, indirect wording, no address chats) | **12/36 (33%)** | 23/36, after the rules learned everyday words |

- **65% is the honest number for the rules on casual wording they have never seen.** The "after" column is not a prediction: those sets were used for the fixes. `blind2` and `blind3` were written by the AI coding assistant, which had already seen the code; real customers may do better or worse.
- **What a miss looks like:** in these runs the agent mostly asked again (and hands over to a person after three misses). One `blind3` address was saved with stray words in line 1. No double writes in any run.
- **This gap is why there is an AI step.** 16 of the 21 `blind3` misses contained a message the rules marked "not understood", which is what goes to the LLM when a key is set. The next section measures what that step adds.
- **A serious bug found this way:** "incorrect", "that's not right" and "ठीक नहीं है" contain a yes-word and were read as a yes, so the agent booked what the customer had just rejected. Negation now always wins, the LLM cannot override it, and tests cover it.

### 750 generated chats, nine measures (`python -m eval.suite`, 26 Dec)
A coverage and regression check, **not independent accuracy**: the chats are built from templates by the AI coding assistant, which has read the rules. The rules were frozen (commit `64dacb2`) before the chats were written. 100 of the 750 are ambiguous ("kal ya parso", "ok wait", "no don't cancel, come tomorrow").

| Measure (rules only) | First run | After the fixes it led to |
|---|---|---|
| Intent accuracy | 680/716 (95.0%) | 716/716 |
| Outcome accuracy | 700/750 (93.3%) | 750/750 |
| Wrong write-back rate | **8/750 (1.1%)** | 0/750 |
| Duplicate write rate | 0/750 | 0/750 |
| Language accuracy | 1326/1366 (97.1%) | 1328/1366 (97.2%) |
| Escalation precision / recall | 86/86 / 86/90 | 90/90 / 90/90 |
| AI fallback failure rate | not measured (no AI in this run) | not measured |
| Average latency, agent only | 7 ms | 7 ms |
| Cost per successful recovery | ₹0.64 | ₹0.61 |

- **The right column proves only that those bugs are gone**, because the set was used to find them. Four of the 36 intent misses were wrong labels in the test ("cancel it" labelled as a new time); those labels were corrected.
- **What it found:** "Hello, STOP" was not taken as an opt-out; "is that right?", "ok wait" and "sahi hai kya?" were taken as a yes and booked; "no don't cancel, come tomorrow" returned the parcel; "good morning" was read as a morning slot. All fixed as general rules, with tests for the opposite cases ("bus stop ke paas").
- Latency has no network in it (the test TMS runs in memory). Add `--ai` for rules + Gemini, `--flaky` for a TMS that fails.

### The independent number: a sealed, human-written set (not collected yet)
Nothing above is independent accuracy. `data/human/` holds 22 situation cards for people who haven't seen the code, and `eval/human.py`, which freezes their answers with a hash and scores them. **The tool decides what may be called independent:** only the first run, and only if the agent's code hasn't changed since the set was sealed. Every other run is logged as not independent. No human chats have been collected yet, so we don't quote a number.

### What does the AI add? (measured on the live app, 25 Dec)
`blind4` and `blind5` hold customers who say what they want indirectly: "office se chhut ke hi mil paunga kal", "my wallet is empty but my bank app works". We played them through the live app's eval hooks (Gemini Flash-Lite, the built-in flaky TMS) and compared the TMS record with the right answer.

| Chats never seen before | Rules only | Rules + AI | Double writes |
|---|---|---|---|
| `blind4`, 36 chats | 12/36 (33%) | **30/36 (83%)** | 0 |
| `blind5`, 24 chats, written before the fixes below | 6/24 (25%) | **21/24 (88%)** | 0 |

- **What the first run taught us:** four weak spots, all fixed: a time like "7 ke baad" was taken for part of an address, the AI could overrule a day the rules had right, it wasn't told what we had just asked, and "no cash" hid the second half of a message. `blind4` again after the fixes: 34/36, but that set was used for the fixes, so it is not a prediction.
- **What still went wrong:** in those two runs 2 of the 3 `blind5` misses had no AI answer because Gemini was busy (HTTP 503 in our logs). The agent asked again and wrote nothing. A busy model is now retried once on the next model; that was added after these runs.
- **When the AI is off or busy:** the misses then taught the rules everyday words (meal times, office hours, "7 ke baad", "phone se de dunga"). Rules only, `blind4` + `blind5` went from 18/60 to 38/60. A new set, `blind6`, went from 5/22 to 21/22, but it was written with those same kinds of words in mind, so it checks that the change works, not how often customers talk that way. The table above is from before this change.
- **Limits:** 60 chats is a small sample, one run each, written by the AI coding assistant. For the live run, weekday names in 4 `blind4` chats were moved so they fell inside the 3-day window.

To repeat it with your own key (`blind4`, on the harness's own calendar): `GEMINI_API_KEY=... python -m eval.ai_lift`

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

- **No double reschedules.** Every write carries a deterministic `Idempotency-Key` (hash of AWB + action + payload + which decision in the chat it is). Retries of one decision reuse the key; a new decision (morning → evening → morning again) gets a new one, so the TMS really applies it. Writes are never retried blindly: if the response is lost (5xx, timeout), the client reads the shipment first and only re-sends if the change is not there. Tested at a 100% lost-response rate.
- **Rules first, LLM second.** Rules understand the common phrasings in all 12 languages for free and predictably. The LLM is only asked to classify messages the rules don't understand, gets masked text, and never writes replies.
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
`pytest -q` runs 353 tests: TMS client under failures, agent flows, 54 phrasings that are **not** in the sample set (Tanglish, shortcuts, Tamil/Hindi addresses, change of mind, slots already over), and the HTTP contract of the eval hooks against a TMS that fails 20% of calls and loses half the write responses. CI runs them on SQLite and Postgres.

### Demo without the sandbox
The TMS key `demo` (and the **Start demo chat** button in the console) runs against a built-in flaky copy of the TMS seeded with the 2,000 pilot NDRs (10% random 500s, 20% lost write responses). Every other key goes to the real sandbox.

### AI usage log
- **Tools:** Claude (Anthropic) as a coding assistant, through the whole build.
- **Used for:** drafting the TMS client, the agent state machine, the NLU keyword tables, reply templates, tests, the eval harness, the console UI and these docs; reading the TMS sandbox docs and probing its real responses; deploying to Render.
- **Decided and checked by me:** the rules-first/LLM-fallback design, confirm-before-write, read-before-retry, replies in the customer's language, scope cuts (customers write first on WhatsApp, phone calls in test mode only), and the business rules from the brief.
- **In the running product:** Gemini Flash-Lite (optional, `GEMINI_API_KEY`) classifies messages the rules miss and writes desk briefs, from PII-masked text only. It never writes customer replies. With no key the product runs on rules alone (as on the 300 samples).

### Deploy
`render.yaml` and `Dockerfile` are included (Render free tier, Railway or Fly all work). Set `EVAL_HOOKS=1`, and `TMS_API_KEY` to turn on the poller. On Render the app pings its own `/healthz` every 10 minutes so the free instance doesn't sleep before the tests (`KEEPALIVE=0` turns this off).
