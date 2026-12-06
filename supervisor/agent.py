"""The 'agent': builds a prompt from facts, gets a decision from a model, validates it.

Two model backends, same prompt and same JSON contract:
  * Groq LLM (default model openai/gpt-oss-120b), used when GROQ_API_KEY is set in the environment.
  * An offline rule stub, used when there is no key, when AI is switched off (ORDER_SUPERVISOR_AI=off),
    or when the LLM call fails or returns something the guardrail rejects.
The guardrail (`validate`) always runs on the output, whichever backend produced it.
"""
import json
import os
import re
import urllib.request

GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
DEFAULT_MODEL = "openai/gpt-oss-120b"

ALLOWED_ACTIONS = {"DRAFT_CUSTOMER_UPDATE", "REMIND_AND_ESCALATE", "CLOSE_ORDER", "NO_ACTION"}

PROMPT_TEMPLATE = """You supervise late parcels for a retail merchant.
Rules: never send anything to a customer, only draft it for human approval.
Never state a delivery date unless revised_eta is given. If it is null, say we do not know yet.
Pick exactly one action from: DRAFT_CUSTOMER_UPDATE, REMIND_AND_ESCALATE, CLOSE_ORDER, NO_ACTION.
For DRAFT_CUSTOMER_UPDATE write "message" for WhatsApp: warm, plain, 2 to 3 short sentences, in the customer's name
and order id, say it is late, say whether we have a date, and promise the next update by next_update_by (HH:MM).
Never promise a refund, discount or compensation. For any other action "message" is null.
Choose the action that fits the FACTS: a delayed parcel with no draft yet gets a draft; a timer with an unapproved draft
gets REMIND_AND_ESCALATE; delivered gets CLOSE_ORDER; unconfirmed payment or other statuses get NO_ACTION.
Reply with JSON only: {{"action": ..., "reason": ... (one short sentence), "message": ... or null}}

FACTS:
{facts}
"""


def render_prompt(facts):
    return PROMPT_TEMPLATE.format(facts=json.dumps(facts, indent=2, sort_keys=True))


def stub_model(prompt):
    """Stand-in for an LLM. Reads only the FACTS block of the prompt, so the prompt is the contract."""
    facts = json.loads(prompt.split("FACTS:\n", 1)[1])
    status, eta = facts["courier_status"], facts.get("revised_eta")
    if facts["payment_status"] != "confirmed":
        return {"action": "NO_ACTION", "reason": "payment not confirmed, not our pilot scope", "message": None}
    if status == "delivered":
        return {"action": "CLOSE_ORDER", "reason": "courier reports delivered", "message": None}
    if facts["trigger"] == "timer" and facts["draft_state"] == "pending_approval":
        return {"action": "REMIND_AND_ESCALATE",
                "reason": "delay is open, draft still unapproved after the reminder window", "message": None}
    if facts["trigger"] == "timer":
        return {"action": "NO_ACTION", "reason": "customer already updated", "message": None}
    if status == "delayed":
        name = facts["customer_name"]
        if eta:
            when = f"The courier now expects it on {eta}."
        else:
            when = "The courier has not given us a new delivery date yet, and we do not want to guess one."
        msg = (f"Hi {name}, your order {facts['order_id']} is running late. {when} "
               f"We are following up with the courier and will message you again by {facts['next_update_by']}.")
        return {"action": "DRAFT_CUSTOMER_UPDATE", "reason": "courier says delayed", "message": msg}
    return {"action": "NO_ACTION", "reason": f"status '{status}' needs nothing", "message": None}


DATE_RE = re.compile(r"\d{4}-\d{2}-\d{2}")


def validate(decision, facts):
    """Guardrails on model output. Returns (decision, notes). Falls back to a safe decision."""
    notes = []
    if decision.get("action") not in ALLOWED_ACTIONS:
        return {"action": "NO_ACTION", "reason": "model returned an unknown action", "message": None}, ["bad action"]
    msg = decision.get("message")
    if msg and not facts.get("revised_eta"):
        # honesty check: no date may appear unless the courier gave one
        if DATE_RE.search(msg) or "tomorrow" in msg.lower():
            notes.append("draft invented a date, replaced with the safe template")
            decision["message"] = (f"Hi {facts['customer_name']}, your order {facts['order_id']} is running late. "
                                   "We do not have a new delivery date yet. We will update you as soon as we do.")
    return decision, notes


def expected_action(facts):
    """Hard policy: the only action a model may pick for these facts. Same rules the stub follows."""
    return stub_model(render_prompt(facts))["action"]


def groq_model(prompt, key, model=None, timeout=20):
    """Call Groq's OpenAI-compatible chat endpoint. Returns the parsed JSON decision. Raises on any failure."""
    body = json.dumps({"model": model or os.environ.get("GROQ_MODEL") or DEFAULT_MODEL,
                       "messages": [{"role": "user", "content": prompt}],
                       "response_format": {"type": "json_object"}, "temperature": 0}).encode()
    req = urllib.request.Request(GROQ_URL, data=body, headers={
        "Authorization": f"Bearer {key}", "Content-Type": "application/json", "User-Agent": "order-supervisor/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        data = json.load(r)
    out = json.loads(data["choices"][0]["message"]["content"])
    if not isinstance(out, dict):
        raise ValueError("model did not return a JSON object")
    return out


BANNED = re.compile(r"refund|discount|compensat|voucher|coupon|free of charge", re.I)


def ai_enabled():
    return bool(os.environ.get("GROQ_API_KEY")) and os.environ.get("ORDER_SUPERVISOR_AI", "on").lower() != "off"


def decide(facts, model_fn=None):
    """Returns (prompt, decision, notes). decision["source"] says who decided: 'llm' or 'stub'.
    The key is read from the environment only, never from a file in this repo."""
    prompt = render_prompt(facts)
    notes = []
    raw, source = None, "stub"
    if model_fn is not None or ai_enabled():
        try:
            raw = (model_fn or (lambda p: groq_model(p, os.environ["GROQ_API_KEY"])))(prompt)
            source = "llm"
        except Exception as e:                       # network, auth, bad JSON: never block the flow
            notes.append(f"LLM unavailable ({type(e).__name__}), used offline stub")
    if raw is not None:
        # guardrail 1: the action must match the hard policy for these facts
        want = expected_action(facts)
        if raw.get("action") != want:
            notes.append(f"LLM chose {raw.get('action')!r}, policy says {want!r}, used offline stub")
            raw, source = None, "stub"
        elif want == "DRAFT_CUSTOMER_UPDATE":
            m = raw.get("message") or ""
            # guardrail 2: draft must name the order, give the promised update time, and promise no money
            if not m.strip() or facts["order_id"] not in m or facts["next_update_by"] not in m or BANNED.search(m):
                notes.append("LLM draft missed the order id or update time, or promised money; used offline stub")
                raw, source = None, "stub"
    if raw is None:
        raw = stub_model(prompt)
    decision, vnotes = validate(raw, facts)
    decision["source"] = source
    return prompt, decision, notes + vnotes
