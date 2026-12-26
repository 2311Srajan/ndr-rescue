# Architecture

## Diagram

```mermaid
flowchart LR
    subgraph TMS["Dellivery TMS (sandbox)"]
        NDR["GET /v1/ndr<br/>paginated feed"]
        SHIP["GET /v1/shipments/{awb}"]
        W["POST reattempt · address ·<br/>payment-mode · rto · opt-out"]
        PIN["GET /v1/pincodes/{pin}"]
    end

    POLL["Poller<br/>(every 60 s)"] -->|new NDRs| ORCH
    HOOK["Webhook<br/>/api/webhooks/ndr"] --> ORCH
    EVAL["Test hooks<br/>/api/eval/*"] --> ORCH
    NDR --> POLL

    subgraph APP["ndr-rescue (FastAPI)"]
        ORCH["Agent<br/>state machine"]
        NLU["NLU rules<br/>en · hinglish · hi · ta"]
        LLM["LLM fallback<br/>(masked text,<br/>classify only)"]
        TPL["Reply templates"]
        CLIENT["TMS client<br/>rate limit · retries ·<br/>idempotent writes"]
        DB[("SQLite<br/>conversations ·<br/>messages · timeline ·<br/>opt-outs")]
        ORCH --> NLU
        NLU -. "nothing understood" .-> LLM
        ORCH --> TPL
        ORCH --> CLIENT
        ORCH --> DB
    end

    CHAT["Customer chat<br/>/chat/{id}"] <--> ORCH
    VOICE["Voice call in chat<br/>TTS + speech recognition<br/>/api/voice/*"] <--> ORCH
    OPS["Ops console<br/>/ops"] <--> DB
    OPS -->|takeover · resolve| ORCH
    CLIENT --> SHIP
    CLIENT --> W
    CLIENT --> PIN
```

## One NDR, end to end
1. **Intake.** The poller reads `GET /v1/ndr?status=open` page by page (`next_page` until null). The webhook and the test hook start one conversation directly. If an AWB already has an open conversation, no second one is started.
2. **Opening.** The agent sends the opening message for the NDR's `reason_code`, unless the phone has opted out before (checked by phone hash).
3. **Each customer message** goes through `nlu.parse` (rules). If the rules find nothing and an LLM key is set, the masked text is sent to the LLM for an intent label only.
4. **Decision** (`Agent._decide`), in priority order: STOP → abuse → discount/refund request → yes/no to a pending confirmation → build or extend an outcome (RTO, prepaid, address, re-attempt) → redirect.
5. **Confirm, then write.** The outcome is read back; only a "yes" triggers `TMS client.apply`.
6. **Write-back** (`TMSClient.write_action`):
   - read the shipment; if it already shows the outcome, stop (`already_applied`)
   - POST once with `Idempotency-Key = sha256(awb, action, payload)`
   - on 5xx/timeout: **read the shipment again**; if the write landed, stop (`applied_response_lost`); otherwise back off and send again with the *same* key
   - 4xx (e.g. `NOT_SERVICEABLE`) is not retried: the agent asks the customer again or hands the case to the desk
7. **No reply:** one reminder after 30 min; 15 min later a **voice call** rings in the customer's chat (or the desk places it). Spoken answers go through the same `receive()` path, so confirmation, guard rails and the idempotent write are identical. Unanswered → handed to the desk after 2 h.
8. Every step goes to the per-shipment **timeline**. The console shows it next to the chat.

## Data model (SQLite or Postgres)

| Table | Key columns | Notes |
|---|---|---|
| `conversations` | `id` (encrypted AWB + TMS key, so it can be rebuilt after a restart), `awb`, `reason_code`, `language`, `state`, `call_state` (ringing / phone_ringing / active / ended / declined / missed), `ai_summary`, `why_person`, `pending` (JSON draft outcome), `outcome` (JSON), `human_takeover`, `created_at`, `resolved_at`, `msgs_sent`, `llm_calls`, `llm_cost_inr` | Phone is stored only as a hash and a masked form (`XXXXXX1521`). A WhatsApp chat also keeps its number encrypted (`wa_to`, AES-GCM with `APP_SECRET`), to be able to answer |
| `messages` | `conv_id`, `ts`, `sender` (`agent` / `customer` / `human:<name>`), `text` | Full chat for the console |
| `timeline` | `awb`, `conv_id`, `ts`, `kind`, `detail` (JSON) | `ndr_received`, `customer_message`, `pincode_rejected`, `decision` (what was read, by which engine, how sure, what it led to; no message text), `customer_confirmed`, `tms_write_attempt`, `tms_write_ok`, `tms_write_failed`, `reminder_sent`, `handed_to_ops`, `human_takeover`, … |
| `optouts` | `phone_hash` | Checked before every new conversation |

Conversation states: `awaiting_details` → `awaiting_confirm` → `resolved`, or `closed` (abuse), `opted_out` (STOP), `handed_to_ops` (no reply after one reminder, a write that could not be confirmed, or a brand rule), `human` (desk took over).

## Trade-offs

| Decision | Why | Cost |
|---|---|---|
| **Rules first, LLM only as a fallback** | Free, fast, predictable and testable in all four languages; no PII leaves for the common cases; ₹0.55 per rescue | Unusual phrasings fall to the LLM or a redirect; rules need maintenance as new phrasings appear |
| **Template replies, never generated** | The agent cannot promise a refund, discount or free delivery, and every reply is reviewable by the brand | Less natural than free-form LLM replies |
| **Read-before-retry on writes** (on top of the Idempotency-Key) | The brief says the test TMS loses responses to writes that succeeded; the key alone covers retries, the read also covers a restart in the middle of a write | One extra GET per write, inside a 30/min budget |
| **Confirm before every write** | A wrong re-attempt costs a courier penalty; one extra message is cheap | One more turn per conversation |
| **SQLite by default, Postgres with `DATABASE_URL`** | Simple to run for a 5-day pilot; Postgres for anything real | On free hosting SQLite resets on restart, so conversation IDs are self-describing (encrypted AWB + key) and rebuilt from the TMS; the chat history before a restart is lost unless Postgres is on |
| **Phone call through Twilio, in-chat call as fallback** | A non-replier rarely has the chat open; a phone call reaches them. Same agent, same confirm and write-back | Needs a Twilio account and a real-number policy; test mode dials only allowlisted numbers; Odia has no tested voice and falls back to the chat call |
| **AI for understanding, templates for talking** | Rules are free and predictable for common phrasings; the AI covers the long tail and briefs the desk; templates make false promises impossible | Replies are less natural than free-form generation; the AI needs a key (the console shows when it's off) |
| **WhatsApp as a thin channel over the same agent** (`app/whatsapp.py`) | One outbound point (`Agent._deliver`), so confirm-before-write and STOP can't differ between web and WhatsApp | The customer writes first; opening the chat ourselves needs a Meta-approved template |
| **Reminder loop sleeps when no timer runs** | Free Postgres is billed by hours awake | One in-memory write counter; correct for one process, which is what the pilot runs |
| **Polling as the source of truth, webhook as a fast path** | Karan said the webhook drops events | Up to 60 s delay on a missed webhook |
| **One token bucket per TMS key** | Polling, reads and writes share the 30/min budget fairly | Under heavy load, conversations queue behind the limit |
