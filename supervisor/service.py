"""Core service. Webhook enters at handle_courier_event; messages/handoffs leave via approval_queue and handoffs."""
import json
from datetime import timedelta

from .agent import decide
from .clock import SimClock, parse


class Supervisor:
    def __init__(self, orders, team, start, trace_path=None):
        self.orders = {o["tracking_id"]: o for o in orders}   # join key: tracking_id
        self.team = team
        self.clock = SimClock(start)
        self.seen_events = set()          # idempotency: event_id
        self.state = {}                   # order_id -> dict(status, owner, draft_id, ...)
        self.approval_queue = []          # drafts waiting for the support lead. NOTHING is sent.
        self.handoffs = []                # messages to teammates (owner assigned, reminder, escalation)
        self.trace = []
        self.trace_path = trace_path
        self.load = {a: 0 for a in team["agents"]}

    # ---- trace ----
    def log(self, kind, order_id, detail):
        row = {"ts": self.clock.now.isoformat(timespec="minutes"), "kind": kind, "order_id": order_id, **detail}
        self.trace.append(row)
        if self.trace_path:
            with open(self.trace_path, "a") as f:
                f.write(json.dumps(row) + "\n")

    # ---- ENTRY POINT: courier webhook ----
    def handle_courier_event(self, ev):
        result = self._handle(ev)
        self.log("COUNTS", None, {"after_event": ev["event_id"], "drafts": len(self.approval_queue),
                                  "handoffs": len(self.handoffs), "pending_timers": len(self.clock.jobs)})
        return result

    def _handle(self, ev):
        self.log("INPUT", None, {"source": "courier_webhook", "event": ev})
        if ev["event_id"] in self.seen_events:
            self.log("DEDUPE", None, {"event_id": ev["event_id"], "result": "duplicate, ignored, no action taken"})
            return "duplicate"
        self.seen_events.add(ev["event_id"])
        order = self.orders.get(ev["tracking_id"])
        if not order:
            self.log("UNMATCHED", None, {"tracking_id": ev["tracking_id"], "result": "no order for this tracking id, parked for a human"})
            return "unmatched"
        oid = order["order_id"]
        st = self.state.setdefault(oid, {"status": "new", "owner": None, "draft": None, "last_eta": None})
        if st["status"] == "closed":
            self.log("IGNORED", oid, {"result": "order already closed, late event ignored"})
            return "ignored"
        st["last_eta"] = ev.get("revised_eta")
        facts = self.facts(order, st, ev["status"], ev.get("revised_eta"), "courier_event")
        self.apply(order, st, facts)
        return "processed"

    def facts(self, order, st, status, eta, trigger):
        draft = st["draft"]
        return {
            "order_id": order["order_id"], "tracking_id": order["tracking_id"],
            "customer_name": order["customer_name"], "payment_status": order["payment_status"],
            "courier_status": status, "revised_eta": eta, "trigger": trigger,
            "draft_state": draft["state"] if draft else "none",
            "owner": st["owner"],
            "next_update_by": (self.clock.now + timedelta(hours=self.team["next_update_within_hours"])).strftime("%H:%M"),
        }

    def apply(self, order, st, facts):
        oid = order["order_id"]
        prompt, decision, notes = decide(facts)
        self.log("DECISION", oid, {"prompt_facts": facts, "action": decision["action"],
                                   "reason": decision["reason"], "decided_by": decision.get("source"),
                                   "guardrail_notes": notes})
        act = decision["action"]
        if act == "DRAFT_CUSTOMER_UPDATE":
            self.ensure_owner(oid, st)
            self.replace_draft(oid, st, decision["message"], order)
            if not self.clock.has(f"remind:{oid}"):
                due = self.clock.now + timedelta(minutes=self.team["reminder_after_minutes"])
                self.clock.schedule(due, f"remind:{oid}", lambda o=order: self.on_timer(o))
                self.log("ACTION", oid, {"do": "schedule_reminder", "due": due.isoformat(timespec="minutes")})
        elif act == "REMIND_AND_ESCALATE":
            self.remind(order, st)
        elif act == "CLOSE_ORDER":
            self.close(order, st)

    def ensure_owner(self, oid, st):
        if st["owner"]:
            return
        owner = min(self.load, key=lambda a: (self.load[a], a))   # least loaded, ties by name
        self.load[owner] += 1
        st["owner"] = owner
        st["status"] = "delayed"
        self.handoffs.append({"to": owner, "order_id": oid, "type": "ASSIGNED",
                              "note": "You own the follow-up for this late parcel. Do not reply to the customer outside the approved draft."})
        self.log("ACTION", oid, {"do": "assign_owner", "owner": owner, "rule": "least open orders, then name"})

    def replace_draft(self, oid, st, message, order):
        if st["draft"] and st["draft"]["state"] == "pending_approval":
            if st["draft"]["message"] == message:
                self.log("ACTION", oid, {"do": "draft_unchanged", "draft_id": st["draft"]["id"]})
                return
            st["draft"]["state"] = "superseded"
        d = {"id": f"D-{len(self.approval_queue) + 1}", "order_id": oid, "to": order["customer_phone"],
             "channel": "whatsapp", "message": message, "state": "pending_approval",
             "approver": self.team["support_lead"], "owner": st["owner"]}
        self.approval_queue.append(d)
        st["draft"] = d
        self.log("ACTION", oid, {"do": "queue_draft_for_approval", "draft_id": d["id"],
                                 "approver": d["approver"], "message": message})

    # approval API (the support lead calls this in real life; the demo does not auto-approve)
    def approve(self, draft_id):
        d = next(x for x in self.approval_queue if x["id"] == draft_id)
        if d["state"] != "pending_approval":
            return False
        d["state"] = "approved_ready_to_send"   # a real build would hand this to the WhatsApp API here
        self.log("ACTION", d["order_id"], {"do": "draft_approved", "draft_id": draft_id})
        return True

    def on_timer(self, order):
        oid = order["order_id"]
        st = self.state[oid]
        self.log("TIMER", oid, {"job": "reminder", "fired_at": self.clock.now.isoformat(timespec="minutes")})
        facts = self.facts(order, st, "delayed", st["last_eta"], "timer")
        self.apply(order, st, facts)
        self.log("COUNTS", oid, {"after": "timer", "drafts": len(self.approval_queue),
                                 "handoffs": len(self.handoffs), "pending_timers": len(self.clock.jobs)})

    def remind(self, order, st):
        oid = order["order_id"]
        history = [f"{t['ts'][11:]} {t['kind']} {t.get('do') or t.get('action') or t.get('result') or t.get('job', '')}"
                   for t in self.trace if t["order_id"] == oid]
        for who, kind in ((st["owner"], "REMINDER"), (self.team["support_lead"], "ESCALATION")):
            self.handoffs.append({"to": who, "order_id": oid, "type": kind,
                                  "note": f"Draft {st['draft']['id']} still waiting for approval. Customer has heard nothing.",
                                  "history": history})
        st["status"] = "escalated"
        due = self.clock.now + timedelta(minutes=self.team["reminder_after_minutes"])
        self.clock.schedule(due, f"remind:{oid}", lambda o=order: self.on_timer(o))
        self.log("ACTION", oid, {"do": "schedule_next_reminder", "due": due.isoformat(timespec="minutes")})
        self.log("ACTION", oid, {"do": "remind_owner_and_escalate_to_lead",
                                 "owner": st["owner"], "lead": self.team["support_lead"]})

    def close(self, order, st):
        oid = order["order_id"]
        cancelled = self.clock.cancel(f"remind:{oid}")
        d = st["draft"]
        if d and d["state"] == "pending_approval":
            d["state"] = "cancelled_delivered"
        if st["owner"]:
            self.load[st["owner"]] -= 1
            self.handoffs.append({"to": st["owner"], "order_id": oid, "type": "RELEASED",
                                  "note": "Parcel delivered. Nothing more to do."})
        st["status"] = "closed"
        self.log("ACTION", oid, {"do": "close_order", "reminder_cancelled": cancelled,
                                 "draft": d["state"] if d else None})
