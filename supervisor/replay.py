"""One command replay:  python replay.py"""
import json
import os
import sys

from .service import Supervisor

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def load(name):
    with open(os.path.join(ROOT, "data", name)) as f:
        return json.load(f)


def build(trace_path=None):
    return Supervisor(load("orders.json"), load("team.json"), "2026-12-07T09:00:00", trace_path)


def run(events, trace_path=None, end="2026-12-07T12:00:00"):
    sup = build(trace_path)
    for ev in events:
        sup.clock.advance_to(ev["ts"])      # fires the 10:20 reminder before the 11:00 event
        sup.handle_courier_event(ev)
    sup.clock.advance_to(end)               # prove no stray reminder fires after delivery
    return sup


def show(sup):
    print("\n=== TRACE ===")
    for t in sup.trace:
        extra = {k: v for k, v in t.items() if k not in ("ts", "kind", "order_id")}
        print(f"{t['ts'][11:]}  {t['kind']:<9} {t['order_id'] or '-':<8} {json.dumps(extra)}")
    print("\n=== APPROVAL QUEUE (nothing was sent to the customer) ===")
    for d in sup.approval_queue:
        print(f"{d['id']} [{d['state']}] approver={d['approver']} owner={d['owner']}\n   \"{d['message']}\"")
    print("\n=== HANDOFFS ===")
    for h in sup.handoffs:
        print(f"-> {h['to']}: {h['type']} {h['order_id']}: {h['note']}")
        for line in h.get("history", []):
            print(f"       history: {line}")
    for oid, st in sup.state.items():
        print(f"\nSUMMARY {oid}: status={st['status']} owner={st['owner']} drafts={len(sup.approval_queue)} "
              f"handoffs={len(sup.handoffs)} pending_timers={len(sup.clock.jobs)}")


def main():
    out = os.path.join(ROOT, "out")
    os.makedirs(out, exist_ok=True)
    tp = os.path.join(out, "trace.jsonl")
    if os.path.exists(tp):
        os.remove(tp)
    events = load("courier_events.json")
    print("##### SCENARIO: SP-1042 / TR-77 #####")
    show(run(events, tp))
    # What-if: same flow but the courier DOES give a date. Shows input changes output.
    what_if = [dict(events[0], event_id="E-60", revised_eta="2026-12-09")]
    print("\n\n##### WHAT-IF: courier supplies revised_eta=2026-12-09 #####")
    s2 = run(what_if)
    for d in s2.approval_queue:
        print(f"draft: \"{d['message']}\"")
    print("\nTrace written to out/trace.jsonl")


if __name__ == "__main__":
    sys.exit(main())
