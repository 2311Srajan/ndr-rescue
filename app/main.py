"""HTTP API: eval hooks, customer chat, ops console, NDR intake (poller + webhook)."""
from __future__ import annotations

import hmac
import logging
import os
import statistics
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional

from urllib.parse import parse_qsl

from fastapi import BackgroundTasks, Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse, Response
from pydantic import BaseModel

from . import explain
from .agent import Agent
from .llm import make_llm
from .phone import make_phone
from .whatsapp import Channel, make_whatsapp
from .pii import PIIFilter, mask_desk, mask_record
from . import templates as _tpl
from .store import open_store
from .tms_client import DelliveryTMS, TMSError

logging.basicConfig(level=os.environ.get("LOG_LEVEL", "INFO"))
logging.getLogger().addFilter(PIIFilter())
for h in logging.getLogger().handlers:
    h.addFilter(PIIFilter())
log = logging.getLogger("api")

TMS_BASE_URL = os.environ.get("TMS_BASE_URL", "https://d2fx6o52qv8n2b.cloudfront.net")
EVAL_HOOKS = os.environ.get("EVAL_HOOKS", "0") == "1"
OPS_TOKEN = os.environ.get("OPS_TOKEN", "")
REMINDER_MIN = float(os.environ.get("REMINDER_MINUTES", "30"))
HANDOFF_MIN = float(os.environ.get("HANDOFF_MINUTES", "120"))
CALL_MIN = float(os.environ.get("CALL_AFTER_MINUTES", "15"))  # after the reminder; 0 = never call
STATIC = Path(__file__).parent / "static"

store = open_store(os.environ.get("DB_PATH", "ndr.db"))
_clients: dict[str, DelliveryTMS] = {}
_clients_lock = threading.Lock()


import json as _json
import random as _random
import httpx as _httpx
from .fake_tms import FakeTMS

# Built-in flaky TMS (seeded with the 2,000 pilot NDRs). Used for every key when FAKE_TMS=1,
# and always for the key "demo", so the live app can be shown even if the sandbox is down.
_events = [_json.loads(l) for l in open(Path(__file__).parent.parent / "data" / "ndr_events.jsonl")]
_fake = FakeTMS(_events, error_rate=float(os.environ.get("FAKE_ERROR_RATE", "0.1")),
                lose_write_rate=float(os.environ.get("FAKE_LOSE_WRITE_RATE", "0.2")))
DEMO_KEY = "demo"
for _c in store.all_convs() if store.pg else []:
    if _c.get("tms_key") == DEMO_KEY or os.environ.get("FAKE_TMS") == "1":
        _fake.restore(_c["awb"], [e for e in store.timeline(_c["awb"]) if e["conv_id"] == _c["id"]])


def tms_for_key(key: str) -> DelliveryTMS:
    """One client (and one rate-limit bucket) per TMS key."""
    with _clients_lock:
        if key not in _clients:
            if os.environ.get("FAKE_TMS") == "1" or key == DEMO_KEY:
                _clients[key] = DelliveryTMS("https://fake.tms", key, transport=_httpx.MockTransport(_fake),
                                             rate_per_min=600)
            else:
                _clients[key] = DelliveryTMS(TMS_BASE_URL, key)
        return _clients[key]


import json as _j
_brands = _j.load(open(Path(__file__).parent.parent / "config" / "brands.json"))
phone = make_phone()
agent = Agent(store, tms_for_key, llm=make_llm(), phone=phone, brand_config=_brands,
              reply_language=os.environ.get("REPLY_LANGUAGE", "auto"),
              ops_contact=os.environ.get("OPS_CONTACT", "Dellivery support, 1800-000-000"))
app = FastAPI(title="Dellivery NDR Rescue")

# The GitHub commit this server runs. Render sets it on every deploy, so anyone can check what is live.
COMMIT = os.environ.get("RENDER_GIT_COMMIT", "")
REPO = "https://github.com/2311Srajan/ndr-rescue"


class HeadAsGet:
    """Answer HEAD like GET without the body. Link checkers and uptime tools ask with HEAD first,
    and FastAPI's GET routes refuse it (405), which makes a healthy site look down."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["method"] != "HEAD":
            return await self.app(scope, receive, send)

        async def without_body(message):
            if message["type"] == "http.response.body":
                message = {**message, "body": b""}
            await send(message)
        await self.app({**scope, "method": "GET"}, receive, without_body)


app.add_middleware(HeadAsGet)


def _version() -> dict:
    return {"commit": COMMIT[:7] or None, "source": f"{REPO}/commit/{COMMIT}" if COMMIT else REPO}
from fastapi.staticfiles import StaticFiles  # noqa: E402
app.mount("/static", StaticFiles(directory=STATIC), name="static")


# ------------------------------------------------------------------ eval hooks
class StartBody(BaseModel):
    awb: str
    tms_api_key: str


class MsgBody(BaseModel):
    text: str


def require_eval():
    if not EVAL_HOOKS:
        raise HTTPException(404, "eval hooks disabled (set EVAL_HOOKS=1)")


@app.post("/api/eval/conversations", dependencies=[Depends(require_eval)])
def eval_start(body: StartBody):
    try:
        out = agent.start(body.awb, body.tms_api_key, source="eval")
    except TMSError as e:
        raise HTTPException(502, f"TMS error: {e}")
    return {"conversation_id": out["conversation_id"], "messages": out["messages"]}


@app.post("/api/eval/conversations/{conv_id}/messages", dependencies=[Depends(require_eval)])
def eval_message(conv_id: str, body: MsgBody):
    try:
        return agent.receive(conv_id, body.text)
    except KeyError:
        raise HTTPException(404, "conversation not found")


# --------------------------------------------------------------- customer chat
@app.get("/", response_class=HTMLResponse, include_in_schema=False)
def root():
    return FileResponse(STATIC / "landing.html")


@app.get("/chat/{conv_id}", response_class=HTMLResponse, include_in_schema=False)
def chat_page(conv_id: str):
    return FileResponse(STATIC / "chat.html")


@app.get("/api/chat/{conv_id}")
def chat_get(conv_id: str):
    try:
        c = agent.recover(conv_id, reopen_chat=True)
    except TMSError:
        c = None
    if not c:
        raise HTTPException(404)
    agent.chat_seen(conv_id, c)
    return {"brand": c["brand"], "state": c["state"], "call_state": c.get("call_state"),
            "language": c["language"], "lang_locked": bool(c.get("lang_locked")),
            "messages": [m for m in store.messages(conv_id)],
            "quick": _quick_replies(c)}


def _quick_replies(c: dict) -> list[str]:
    """Buttons under the chat. Each sends its own text, so a tap and a typed reply work the same."""
    lang = c["language"] if c["language"] in _tpl.TRACK_ASK else "en"
    if c["state"] == "awaiting_confirm":
        return [*_tpl.QUICK_YES_NO[lang], _tpl.TRACK_ASK[lang]]
    return [_tpl.TRACK_ASK[lang]] if c["state"] in ("awaiting_details", "resolved", "handed_to_ops") else []


@app.post("/api/chat/{conv_id}/messages")
def chat_send(conv_id: str, body: MsgBody):
    try:
        return agent.receive(conv_id, body.text)
    except KeyError:
        raise HTTPException(404)


class LangBody(BaseModel):
    language: str


@app.post("/api/chat/{conv_id}/language")
def chat_language(conv_id: str, body: LangBody):
    try:
        return agent.set_language(conv_id, body.language)
    except KeyError:
        raise HTTPException(404)
    except ValueError:
        raise HTTPException(400, "unknown language")


@app.post("/api/chat/{conv_id}/escalate")
def chat_escalate(conv_id: str):
    """'Talk to a person' button in the customer chat."""
    try:
        return agent.customer_escalate(conv_id)
    except KeyError:
        raise HTTPException(404)


# ------------------------------------------------------------------ voice call
class VoiceBody(BaseModel):
    text: Optional[str] = None
    how: Optional[str] = None


def _voice(fn, *a):
    try:
        return fn(*a)
    except KeyError:
        raise HTTPException(404)
    except PermissionError as e:
        raise HTTPException(409, str(e))


# ----------------------------------------------------- real phone call (Twilio)
async def _twilio(request: Request) -> dict:
    """Read a Twilio webhook and refuse it unless the signature is ours."""
    if phone is None:
        raise HTTPException(404, "phone calls are off")
    params = dict(parse_qsl((await request.body()).decode()))
    url = phone.public_url + request.url.path + (("?" + request.url.query) if request.url.query else "")
    if not phone.valid_signature(url, params, request.headers.get("X-Twilio-Signature", "")):
        raise HTTPException(403, "bad signature")
    return params


def _xml(body: str) -> Response:
    return Response(body, media_type="application/xml")


@app.post("/api/phone/{conv_id}/twiml", include_in_schema=False)
async def phone_answered(conv_id: str, request: Request):
    params = await _twilio(request)
    if params.get("AnsweredBy", "").startswith("machine"):
        agent.end_call(conv_id, "voicemail")
        return _xml(phone.say_and_hang_up([], "en"))
    try:
        out = agent.answer_call(conv_id)
    except (PermissionError, KeyError, TypeError):
        return _xml(phone.say_and_hang_up([], "en"))
    return _xml(phone.say_and_listen(conv_id, out["say"], out["lang"]))


@app.post("/api/phone/{conv_id}/heard", include_in_schema=False)
async def phone_heard(conv_id: str, request: Request, silent: int = 0):
    params = await _twilio(request)
    c = store.get_conv(conv_id)
    lang = agent._lang(c) if c else "en"
    text = (params.get("SpeechResult") or "").strip()
    if not text:
        if silent:      # second silence: say goodbye, keep the chat open
            agent.end_call(conv_id, "no_speech")
            return _xml(phone.say_and_hang_up([agent._render("call_bye", c)] if c else [], lang))
        return _xml(phone.say_and_listen(conv_id, [], lang, reprompt=True))
    try:
        out = agent.voice_turn(conv_id, text)
    except (PermissionError, KeyError):
        return _xml(phone.say_and_hang_up([], lang))
    if out["done"]:
        return _xml(phone.say_and_hang_up(out["say"], out["lang"]))
    return _xml(phone.say_and_listen(conv_id, out["say"], out["lang"]))


@app.post("/api/phone/{conv_id}/status", include_in_schema=False)
async def phone_status(conv_id: str, request: Request):
    params = await _twilio(request)
    how = {"no-answer": "missed", "busy": "missed", "failed": "failed", "canceled": "missed"}.get(
        params.get("CallStatus", ""), "completed")
    c = store.get_conv(conv_id)
    if c and how == "missed" and c.get("call_state") == "phone_ringing":
        store.update_conv(conv_id, call_state="missed")
        store.event(c["awb"], conv_id, "voice_call_missed", {"channel": "phone"})
    elif c:
        agent.end_call(conv_id, how)
    return {"ok": True}


@app.post("/api/voice/{conv_id}/answer")
def voice_answer(conv_id: str):
    return _voice(agent.answer_call, conv_id)


@app.post("/api/voice/{conv_id}/turn")
def voice_turn(conv_id: str, body: VoiceBody):
    if not (body.text or "").strip():
        raise HTTPException(400, "empty")
    return _voice(agent.voice_turn, conv_id, body.text.strip())


@app.post("/api/voice/{conv_id}/end")
def voice_end(conv_id: str, body: VoiceBody):
    _voice(agent.end_call, conv_id, body.how or "hangup")
    return {"ok": True}


# ------------------------------------------------------------------ WhatsApp
def _whatsapp_on() -> Channel:
    if whatsapp is None:
        raise HTTPException(404, "WhatsApp is off")
    return whatsapp


@app.get("/api/whatsapp", include_in_schema=False)
def whatsapp_handshake(request: Request):
    """Meta calls this once, when the webhook address is saved."""
    q = request.query_params
    if not _whatsapp_on().wa.handshake(q.get("hub.mode", ""), q.get("hub.verify_token", "")):
        raise HTTPException(403, "wrong verify token")
    return Response(q.get("hub.challenge", ""), media_type="text/plain")


@app.post("/api/whatsapp", include_in_schema=False)
async def whatsapp_message(request: Request, later: BackgroundTasks):
    ch, body = _whatsapp_on(), await request.body()
    if not ch.wa.valid_signature(body, request.headers.get("X-Hub-Signature-256", "")):
        raise HTTPException(403, "bad signature")
    for m in ch.wa.incoming(_json.loads(body)):
        later.add_task(ch.handle, m["from"], m["text"])  # answer Meta at once, or it sends the message again
    return {"ok": True}


# ------------------------------------------------------------------ ops console
def require_ops(x_ops_token: Optional[str] = Header(None), token: Optional[str] = Query(None)):
    """The desk console and its API need the desk password (OPS_TOKEN) when one is set."""
    if not OPS_TOKEN:
        return
    given = x_ops_token or token or ""
    if not hmac.compare_digest(given.encode(), OPS_TOKEN.encode()):
        raise HTTPException(401, "desk sign-in required")


@app.post("/api/demo/start")
def demo_start():
    """Starts a conversation for a random pilot NDR on the built-in TMS (key "demo")."""
    for _ in range(20):
        ev = _random.choice(_events)
        if not store.open_conv_for_awb(ev["awb"]):
            out = agent.start(ev["awb"], DEMO_KEY, ndr=ev, source="demo")
            return {"conversation_id": out["conversation_id"], "chat_url": f"/chat/{out['conversation_id']}",
                    "reason": ev["reason_code"]}
    raise HTTPException(409, "no fresh demo NDR found")


_wa = make_whatsapp()
whatsapp = Channel(_wa, agent, lambda: demo_start()["conversation_id"], _quick_replies) if _wa else None

_SIM = _j.load(open(Path(__file__).parent.parent / "config" / "sim_scripts.json"))
_SIM_LANG = {"en": "en", "hinglish": None, "hi": "hi", "ta": "ta"}


# On a Saturday "tomorrow" is a Sunday, which has no delivery: the scripted customer asks for Monday.
_AFTER_SUNDAY = {"en": ("tmrw", "day after tmrw"), "hinglish": ("kal ", "parso "),
                 "hi": ("कल ", "परसों "), "ta": ("நாளை ", "நாளை மறுநாள் ")}


def _sim_turns(turns: list[str], language: str) -> list[str]:
    if agent.today().weekday() != 5:
        return turns
    old, new = _AFTER_SUNDAY[language]
    return [t.replace(old, new) for t in turns]


class SimBody(BaseModel):
    scenario: str = "reschedule"
    language: str = "en"


@app.get("/api/demo/scenarios")
def demo_scenarios():
    return {"scenarios": [k for k in _SIM if not k.startswith("_")], "languages": list(_SIM_LANG)}


@app.post("/api/demo/simulate")
def demo_simulate(body: SimBody):
    """'Play customer': starts a demo NDR with the scenario's reason and returns the customer's
    script; the console then sends each line through the real chat endpoint."""
    sc = _SIM.get(body.scenario)
    if not sc or body.language not in _SIM_LANG:
        raise HTTPException(400, "unknown scenario or language")
    for _ in range(50):
        ev = _random.choice([e for e in _events if e["reason_code"] == sc["reason"]])
        if not store.open_conv_for_awb(ev["awb"]):
            ev = {**ev, "customer": {**ev["customer"], "preferred_language": _SIM_LANG[body.language]}}
            out = agent.start(ev["awb"], DEMO_KEY, ndr=ev, source="demo")
            return {"conversation_id": out["conversation_id"], "awb": ev["awb"],
                    "turns": _sim_turns(sc[body.language], body.language), "silent": not sc[body.language]}
    raise HTTPException(409, "no fresh demo NDR found")


@app.get("/ops", response_class=HTMLResponse, include_in_schema=False)
def ops_page():
    return FileResponse(STATIC / "ops.html")


@app.get("/api/ops/conversations", dependencies=[Depends(require_ops)])
def ops_list(state: Optional[str] = None, reason: Optional[str] = None,
             brand: Optional[str] = None, language: Optional[str] = None,
             q: Optional[str] = None, source: Optional[str] = None):
    rows = store.list_convs(state, reason, brand, language, q)
    if source:
        rows = [r for r in rows if (r.get("source") or "tms") == source]
    rows.sort(key=lambda r: (r["state"] != "needs_person", ))  # people waiting for a person first
    keep = ("id", "awb", "brand", "reason_code", "language", "state", "outcome", "updated_at",
            "created_at", "human_takeover", "phone_masked", "customer_name", "call_state",
            "escalated_at", "issue", "why_person", "source", "channel")
    return [{**{k: r.get(k) for k in keep}, "outcome": mask_record(r.get("outcome"))} for r in rows]


def _masked_events(events: list[dict]) -> list[dict]:
    return [{**e, "detail": mask_record(e.get("detail"))} for e in events]


def _revealed(awb: str) -> bool:
    return any(e["kind"] == "address_revealed" for e in store.timeline(awb))


@app.get("/api/ops/conversations/{conv_id}", dependencies=[Depends(require_ops)])
def ops_get(conv_id: str):
    c = store.get_conv(conv_id)
    if not c:
        raise HTTPException(404)
    c.pop("tms_key", None)
    for k in ("phone_hash", "wa_hash", "wa_to"):
        c.pop(k, None)
    show = _revealed(c["awb"])
    msgs = store.messages(conv_id)
    if not show:  # house numbers, pincodes and phone numbers hidden until a desk agent reveals them
        msgs = [{**m, "text": mask_desk(m["text"])} for m in msgs]
        c = {**c, "pending": mask_record(c.get("pending")), "outcome": mask_record(c.get("outcome"))}
    tl = store.timeline(c["awb"])
    return {"conversation": c, "messages": msgs, "timeline": tl if show else _masked_events(tl),
            "pii_revealed": show}


def _ai_now() -> dict:
    """Is the model usable right now, going by its last answer? Nothing is called to find out."""
    if agent.llm is None:
        return {"status": "off", "model": None}
    err = getattr(agent.llm, "last_error", None)
    return {"status": "failing" if err else "on", "model": agent.llm.describe(), "error": err}


@app.get("/api/ops/conversations/{conv_id}/decision", dependencies=[Depends(require_ops)])
def ops_decision(conv_id: str):
    """The AI Decision Transparency panel: what was read, how sure, who decided, what the TMS said."""
    c = store.get_conv(conv_id)
    if not c:
        raise HTTPException(404)
    v = explain.view(c, store.messages(conv_id), store.timeline(c["awb"]), _ai_now())
    if not _revealed(c["awb"]):
        v["message"] = mask_desk(v["message"]) if v["message"] else None
        v["courier_remark"] = mask_desk(v["courier_remark"]) if v["courier_remark"] else None
        v["steps"] = [{**s, "text": mask_desk(s["text"]) if s["text"] else None} for s in v["steps"]]
        v["tms"] = mask_record(v["tms"])
    return v


class RevealBody(BaseModel):
    agent: str = "desk"
    reason: str = ""


@app.post("/api/ops/shipments/{awb}/reveal", dependencies=[Depends(require_ops)])
def ops_reveal(awb: str, body: RevealBody):
    """Show the full address and chat for this shipment. Logged in the timeline (who and why)."""
    c = store.open_conv_for_awb(awb)
    if not c:
        raise HTTPException(404)
    if len(body.reason.strip()) < 3:
        raise HTTPException(400, "say why you need the full address")
    store.event(awb, c["id"], "address_revealed", {"by": body.agent, "reason": body.reason.strip()[:200]})
    return {"ok": True}


class HumanBody(BaseModel):
    agent: str = "desk"
    text: Optional[str] = None
    action: Optional[str] = None
    payload: dict = {}


@app.post("/api/ops/conversations/{conv_id}/takeover", dependencies=[Depends(require_ops)])
def ops_takeover(conv_id: str, body: HumanBody):
    agent.takeover(conv_id, body.agent)
    return {"ok": True}


@app.post("/api/ops/conversations/{conv_id}/send", dependencies=[Depends(require_ops)])
def ops_send(conv_id: str, body: HumanBody):
    try:
        agent.human_send(conv_id, body.agent, body.text or "")
    except PermissionError as e:
        raise HTTPException(409, str(e))
    return {"ok": True}


@app.post("/api/ops/conversations/{conv_id}/release", dependencies=[Depends(require_ops)])
def ops_release(conv_id: str, body: HumanBody):
    agent.release_to_ai(conv_id, body.agent)
    return {"ok": True}


@app.post("/api/ops/conversations/{conv_id}/close", dependencies=[Depends(require_ops)])
def ops_close(conv_id: str, body: HumanBody):
    if not (body.text or "").strip():
        raise HTTPException(400, "a note is required")
    return agent.desk_close(conv_id, body.agent, body.text.strip())


def _mask_tms(tms: dict) -> dict:
    t = dict(tms)
    t["address"] = mask_record(t.get("address") or {})
    t["timeline"] = [{**e, "detail": mask_desk(str(e.get("detail") or ""))} for e in t.get("timeline") or []]
    return t


@app.get("/api/ops/activity", dependencies=[Depends(require_ops)])
def ops_activity(limit: int = 25):
    """Live feed for the console: the latest events across all shipments."""
    n = min(limit, 100)
    events = [e for e in store.recent_events(3 * n) if e["kind"] != "decision"]  # shown in its own panel
    return _masked_events(events[:n])


STAGES = [("failed", "Delivery failed"), ("contacted", "Customer contacted"),
          ("replied", "Customer replied"), ("outcome", "Outcome agreed"),
          ("tms", "TMS updated"), ("next", "Next step")]


@app.get("/api/ops/shipments/{awb}", dependencies=[Depends(require_ops)])
def ops_shipment(awb: str):
    """Delivery tracking: our timeline + the live TMS record, merged into stages."""
    c = store.open_conv_for_awb(awb)
    if not c:
        raise HTTPException(404)
    tl = store.timeline(awb)
    kinds = [e["kind"] for e in tl]
    tms, tms_error = None, None
    try:
        tms = tms_for_key(c["tms_key"]).get_shipment(awb)
    except Exception as e:  # TMS down: show ours, say so
        tms_error = str(e)[:200]
    outcome = (c.get("outcome") or {}).get("action")
    status = (tms or {}).get("status")
    nxt = (tms or {}).get("next_attempt")
    done = {
        "failed": True,
        "contacted": (c["msgs_sent"] or 0) > 0,
        "replied": bool(c["last_customer_at"]),
        "outcome": c["state"] == "resolved" or bool(outcome),
        "tms": "tms_write_ok" in kinds,
        "next": bool(nxt) or status in ("RTO_CONFIRMED",) or str((tms or {}).get("payment_mode", "")).startswith("PREPAID")
        or (outcome == "address_update" and "tms_write_ok" in kinds),
    }
    detail = {
        "failed": f"{c['reason_code'].replace('_', ' ').lower()}",
        "contacted": f"{c['msgs_sent'] or 0} messages" + (f" · voice call {c['call_state']}" if c.get("call_state") else ""),
        "replied": "yes" if c["last_customer_at"] else "not yet",
        "outcome": (outcome or "").replace("_", " ") or c["state"].replace("_", " "),
        "tms": ("address updated" if outcome == "address_update" and status == "NDR" and "tms_write_ok" in kinds else
                "prepaid, payment pending" if (tms or {}).get("payment_mode") == "PREPAID_PENDING" else None)
               or status or ("TMS unreachable" if tms_error else "no change yet"),
        "next": (f"re-attempt {nxt['date']} {nxt['slot']}" if nxt else
                 "return to seller" if status == "RTO_CONFIRMED" else
                 "courier goes to the new address" if outcome == "address_update" and done["next"] else
                 "payment link sent" if done["next"] else
                 "no more messages" if c["state"] == "opted_out" else
                 "chat closed, support line shared" if c["state"] == "closed" else
                 "waiting for a person" if c["state"] in ("needs_person", "human", "handed_to_ops") else "waiting"),
    }
    if not _revealed(awb):
        tms = _mask_tms(tms) if tms else tms
        tl = _masked_events(tl)
    return {"awb": awb, "conversation_id": c["id"], "state": c["state"], "pii_revealed": _revealed(awb),
            "why_person": c.get("why_person"), "issue": c.get("issue"), "desk_note": c.get("desk_note"),
            "stages": [{"key": k, "label": l, "done": done[k], "detail": detail[k]} for k, l in STAGES],
            "tms": tms, "tms_error": tms_error, "timeline": tl}


@app.post("/api/ops/conversations/{conv_id}/call", dependencies=[Depends(require_ops)])
def ops_call(conv_id: str, body: HumanBody):
    return _voice(agent.place_call, conv_id, f"desk:{body.agent}")


@app.post("/api/ops/conversations/{conv_id}/resolve", dependencies=[Depends(require_ops)])
def ops_resolve(conv_id: str, body: HumanBody):
    if body.action not in ("reattempt", "address_update", "prepaid", "rto"):
        raise HTTPException(400, "action must be reattempt, address_update, prepaid or rto")
    return agent.human_resolve(conv_id, body.agent, body.action, body.payload)


@app.get("/api/public/metrics")
def public_metrics():
    """Totals only, no customer data: used by the public overview page."""
    m = metrics(store.all_convs())
    keep = ("ndrs", "contacted", "replied", "rescued", "rescued_pct", "reply_rate_pct",
            "cost_inr_per_rescue_replied")
    return {k: m[k] for k in keep}


@app.get("/api/ops/login", dependencies=[Depends(require_ops)])
def ops_login():
    return {"ok": True}


@app.get("/api/ops/metrics", dependencies=[Depends(require_ops)])
def ops_metrics(source: Optional[str] = None):
    convs = store.all_convs()
    if source:
        convs = [c for c in convs if (c.get("source") or "tms") == source]
    m = metrics(convs)
    m["ai"] = {"enabled": agent.llm is not None,
               "model": agent.llm.describe() if agent.llm else None,
               "used_on": "messages the rules can't read, and a brief for every case sent to a person",
               "calls": sum((c.get("llm_calls") or 0) for c in store.all_convs())}
    return m


SOURCES = {"tms": "TMS feed", "eval": "test hooks", "demo": "demo & simulator"}


def metrics(convs: list[dict]) -> dict:
    """Headline recovery is measured on customers who replied: on the sandbox nobody answers
    the poller's chats, and counting those would describe the sandbox, not the agent.
    Reply rate and the share of all NDRs are reported next to it, so nothing is hidden."""
    contacted = [c for c in convs if (c["msgs_sent"] or 0) > 0]
    replied = [c for c in contacted if c["last_customer_at"]]
    resolved = [c for c in convs if c["state"] == "resolved"]
    rescued = [c for c in resolved
               if (c["outcome"] or {}).get("action") in ("reattempt", "address_update", "prepaid")]
    ttr = [(datetime.fromisoformat(c["resolved_at"]) - datetime.fromisoformat(c["created_at"])).total_seconds() / 60
           for c in resolved if c["resolved_at"]]
    now = datetime.now(timezone.utc)
    waiting = [c for c in convs if c["state"] == "needs_person"]
    waits = [(now - datetime.fromisoformat(c["escalated_at"])).total_seconds() / 60
             for c in waiting if c.get("escalated_at")]
    by_state: dict[str, int] = {}
    for c in convs:
        by_state[c["state"]] = by_state.get(c["state"], 0) + 1
    msg_cost = float(os.environ.get("MSG_COST_INR", "0.12"))
    def spend(cs):
        return sum((c["msgs_sent"] or 0) * msg_cost + (c["llm_cost_inr"] or 0) for c in cs)
    cost = spend(convs)
    by_source: dict[str, int] = {}
    for c in convs:
        k = c.get("source") or "tms"
        by_source[k] = by_source.get(k, 0) + 1
    return {
        "ndrs": len(convs), "contacted": len(contacted), "replied": len(replied),
        "no_reply_yet": len(contacted) - len(replied),
        "reply_rate_pct": round(100 * len(replied) / max(1, len(contacted)), 1),
        "resolved": len(resolved), "rescued": len(rescued),
        "rescued_pct": round(100 * len(rescued) / max(1, len(replied)), 1),
        "rescued_of_all_pct": round(100 * len(rescued) / max(1, len(contacted)), 1),
        "by_source": by_source,
        "rto_confirmed": sum(1 for c in resolved if (c["outcome"] or {}).get("action") == "rto"),
        "median_minutes_to_resolve": round(statistics.median(ttr), 1) if ttr else None,
        "by_state": by_state,
        "waiting_for_person": len(waiting),
        "longest_wait_minutes": round(max(waits), 1) if waits else 0,
        "voice_calls": sum(1 for c in convs if c.get("call_state") not in (None, "", "skipped")),
        "voice_skipped": sum(1 for c in convs if c.get("call_state") == "skipped"),
        "voice_answered": sum(1 for c in convs if c.get("call_state") in ("active", "ended")),
        "cost_inr_total": round(cost, 2),
        "cost_inr_per_rescue": round(cost / len(rescued), 2) if rescued else None,
        "cost_inr_per_rescue_replied": round(spend(replied) / len(rescued), 2) if rescued else None,
    }


# ---------------------------------------------------------------- NDR intake
WEBHOOK_TOKEN = os.environ.get("WEBHOOK_TOKEN", "")


@app.post("/api/webhooks/ndr")
def webhook(body: dict, token: Optional[str] = Query(None)):
    """Receives the TMS's ndr.created events.

    The webhook drops events sometimes (per the TMS team), so the poller is the safety net.
    Accepts {"event": "ndr.created", "data": {...ndr}} and a few close variants.
    """
    if WEBHOOK_TOKEN and token != WEBHOOK_TOKEN:
        raise HTTPException(401, "bad webhook token")
    key = body.get("tms_api_key") or os.environ.get("TMS_API_KEY")
    if not key:
        raise HTTPException(400, "no TMS key configured")
    ndr = body.get("data") or body.get("ndr") or body.get("payload") or body
    if isinstance(ndr, list):
        ndr = ndr[0] if ndr else {}
    awb = ndr.get("awb") or body.get("awb")
    if not awb:
        raise HTTPException(400, "no awb in event")
    full = ndr if ndr.get("reason_code") and ndr.get("customer") else None
    out = agent.start(awb, key, ndr=full)
    store.event(awb, out["conversation_id"], "webhook_received", {"event": body.get("event")})
    return {"conversation_id": out["conversation_id"]}


def register_webhook():
    """Ask the TMS to push ndr.created events to us (POST /v1/webhooks)."""
    key, base = os.environ.get("TMS_API_KEY"), os.environ.get("RENDER_EXTERNAL_URL") or os.environ.get("PUBLIC_URL")
    if not (key and base) or os.environ.get("REGISTER_WEBHOOK", "1") != "1":
        return
    url = base.rstrip("/") + "/api/webhooks/ndr" + (f"?token={WEBHOOK_TOKEN}" if WEBHOOK_TOKEN else "")
    try:
        tms_for_key(key).request("POST", "/v1/webhooks", json={"url": url})
        log.info("webhook registered")
    except Exception as e:
        log.warning("webhook registration failed: %s", e)


def poll_loop():
    """Safety net for dropped webhooks: start a conversation for every open NDR we haven't seen."""
    key = os.environ.get("TMS_API_KEY")
    every = float(os.environ.get("POLL_SECONDS", "60"))
    max_new = int(os.environ.get("POLL_MAX_NEW", "25"))  # per cycle, to stay gentle on 30 req/min
    fresh_hours = float(os.environ.get("POLL_SINCE_HOURS", "24"))  # only NDRs that failed recently
    known: set[str] = set()  # asked once, so a quiet hour doesn't keep the database awake
    while key:
        try:
            started = 0
            for ev in tms_for_key(key).list_ndr_events():
                if started >= max_new:
                    break
                if ev["awb"] in known or not _fresh(ev, fresh_hours):
                    continue
                if store.open_conv_for_awb(ev["awb"]):
                    known.add(ev["awb"])
                    continue
                agent.start(ev["awb"], key, ndr=ev)
                store.event(ev["awb"], None, "picked_up_by_poller")
                started += 1
        except Exception as e:  # keep polling whatever happens
            log.warning("poll failed: %s", e)
        time.sleep(every)


def _fresh(ev: dict, hours: float) -> bool:
    try:
        at = datetime.fromisoformat(ev["attempted_at"].replace("Z", "+00:00"))
    except (KeyError, ValueError, AttributeError):
        return True
    return datetime.now(timezone.utc) - at <= timedelta(hours=hours)


def reminder_loop():
    quiet_at = None  # store.changes when we last saw that no timer is running
    while True:
        try:
            if store.changes != quiet_at:
                quiet_at = _run_timers()
        except Exception as e:
            log.warning("tick failed: %s", e)
        time.sleep(30)


def _run_timers() -> Optional[int]:
    """One round of reminders. Returns the change count to stay quiet at, or None to look again."""
    agent.tick(timedelta(minutes=REMINDER_MIN), timedelta(minutes=HANDOFF_MIN),
               call_after=timedelta(minutes=CALL_MIN) if CALL_MIN > 0 else None,
               desk_sla=timedelta(minutes=float(os.environ.get("DESK_SLA_MINUTES", "15"))))
    seen = store.changes
    return None if agent.timers_running() else seen


def keepalive_loop():
    """Free hosting sleeps after ~15 idle minutes; ping ourselves so tests don't hit a cold start."""
    url = os.environ.get("RENDER_EXTERNAL_URL") or os.environ.get("PUBLIC_URL")
    while url:
        time.sleep(float(os.environ.get("KEEPALIVE_SECONDS", "600")))
        try:
            _httpx.get(url.rstrip("/") + "/healthz", timeout=20)
        except Exception as e:
            log.warning("keepalive failed: %s", e)


@app.on_event("startup")
def _start_workers():
    if os.environ.get("KEEPALIVE", "1") == "1":
        threading.Thread(target=keepalive_loop, daemon=True).start()
    threading.Thread(target=register_webhook, daemon=True).start()
    if os.environ.get("TMS_API_KEY") and os.environ.get("POLLER", "1") == "1":
        threading.Thread(target=poll_loop, daemon=True).start()
    threading.Thread(target=reminder_loop, daemon=True).start()


@app.get("/robots.txt", include_in_schema=False)
def robots():
    """The public pages may be read by tools. Chats belong to customers."""
    return Response("User-agent: *\nDisallow: /chat/\nDisallow: /api/\nAllow: /\n", media_type="text/plain")


@app.get("/healthz")
def health():
    return {"ok": True, "eval_hooks": EVAL_HOOKS, "llm": agent.llm is not None,
            "db": "postgres" if store.pg else "sqlite", **_version(),
            "keeps_chats_after_restart": store.pg, "whatsapp": whatsapp is not None,
            "phone_calls": phone.mode if phone else "in-chat only",
            "time": datetime.now(timezone.utc).isoformat()}
