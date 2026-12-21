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
The agent understands English, Hinglish, Hindi and Tamil. By default it **replies in English** (`REPLY_LANGUAGE=en`). Set `REPLY_LANGUAGE=auto` to reply in the customer's own language (Hindi and Tamil in their own script); all templates for that are in `app/templates.py`.

### Demo without the sandbox
The TMS key `demo` (and the **Start demo chat** button in the console) runs against a built-in flaky copy of the TMS seeded with the 2,000 pilot NDRs (10% random 500s, 20% lost write responses). Every other key goes to the real sandbox.

### Deploy
`render.yaml` and `Dockerfile` are included (Render free tier, Railway or Fly all work). Set `EVAL_HOOKS=1`, and `TMS_API_KEY` to turn on the poller. On Render the app pings its own `/healthz` every 10 minutes so the free instance doesn't sleep before the tests (`KEEPALIVE=0` turns this off).
