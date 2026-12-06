"""Small local web page. Run: python3 -m supervisor.ui  then open http://127.0.0.1:8766
Click a time to see the state at that moment of the replay. Read-only: nothing is sent or approved here.
Self-contained: inline CSS, no external files, fonts or scripts."""
import html
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlparse

from .replay import load, run

STEPS = [("09:20", "Delay"), ("09:21", "Duplicate"), ("10:20", "Silence"), ("11:00", "Delivered"), ("12:00", "End")]
E = html.escape

CSS = """
:root{--bg:#f4f6fb;--card:#fff;--ink:#1c2333;--mute:#6b7389;--line:#e4e8f1;--accent:#4f46e5;--accent2:#eef0ff;
--warn:#b45309;--warnbg:#fef3c7;--ok:#047857;--okbg:#d1fae5;--grey:#475569;--greybg:#e2e8f0;--bad:#b91c1c;--badbg:#fee2e2}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.5 -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Helvetica,Arial,sans-serif}
header{background:linear-gradient(135deg,#312e81,#4f46e5);color:#fff;padding:28px 0 64px}
.wrap{max-width:980px;margin:0 auto;padding:0 20px}
h1{margin:0;font-size:26px;letter-spacing:-.3px}
.sub{opacity:.85;margin-top:4px;font-size:14px}
main{margin-top:-44px;padding-bottom:48px}
.steps{display:flex;gap:6px;background:var(--card);padding:6px;border-radius:14px;box-shadow:0 4px 16px rgba(30,40,90,.12);flex-wrap:wrap}
.steps a{flex:1;min-width:110px;text-align:center;padding:10px 8px;border-radius:10px;text-decoration:none;color:var(--ink)}
.steps a b{display:block;font-size:16px}
.steps a span{font-size:12px;color:var(--mute)}
.steps a.on{background:var(--accent);color:#fff}.steps a.on span{color:#dcdcff}
.steps a:hover:not(.on){background:var(--accent2)}
.stats{display:grid;grid-template-columns:repeat(4,1fr);gap:12px;margin:16px 0}
.stat{background:var(--card);border-radius:12px;padding:14px 16px;box-shadow:0 1px 3px rgba(30,40,90,.08)}
.stat .n{font-size:26px;font-weight:700;letter-spacing:-.5px}.stat .l{color:var(--mute);font-size:12px;text-transform:uppercase;letter-spacing:.6px}
.grid{display:grid;grid-template-columns:1fr 1fr;gap:16px}
@media(max-width:760px){.grid{grid-template-columns:1fr}.stats{grid-template-columns:repeat(2,1fr)}}
section{background:var(--card);border-radius:14px;padding:18px 20px;box-shadow:0 1px 3px rgba(30,40,90,.08);margin-bottom:16px}
h2{margin:0 0 12px;font-size:13px;text-transform:uppercase;letter-spacing:.8px;color:var(--mute)}
.pill{display:inline-block;padding:2px 10px;border-radius:999px;font-size:12px;font-weight:600;background:var(--greybg);color:var(--grey)}
.pill.pending_approval{background:var(--warnbg);color:var(--warn)}.pill.cancelled_delivered{background:var(--greybg);color:var(--grey)}
.pill.approved_ready_to_send{background:var(--okbg);color:var(--ok)}.pill.closed{background:var(--okbg);color:var(--ok)}
.pill.escalated{background:var(--badbg);color:var(--bad)}.pill.delayed{background:var(--warnbg);color:var(--warn)}
.meta{color:var(--mute);font-size:13px;margin:8px 0}
.bubble{background:#f0fdf4;border:1px solid #bbf7d0;border-radius:14px 14px 14px 4px;padding:12px 14px;margin-top:8px}
.cancelled_delivered~.bubble,.bubble.dead{background:#f1f5f9;border-color:var(--line);color:var(--mute);text-decoration:line-through}
.row{display:flex;justify-content:space-between;align-items:center;gap:8px;padding:8px 0;border-bottom:1px solid var(--line)}
.row:last-child{border:0}
.h{padding:10px 12px;border:1px solid var(--line);border-radius:10px;margin-bottom:10px}
.h .t{font-size:11px;font-weight:700;letter-spacing:.6px;padding:2px 8px;border-radius:6px;background:var(--accent2);color:var(--accent)}
.h.ESCALATION .t{background:var(--badbg);color:var(--bad)}.h.REMINDER .t{background:var(--warnbg);color:var(--warn)}.h.RELEASED .t{background:var(--okbg);color:var(--ok)}
.h p{margin:6px 0 0;font-size:14px}
details{margin-top:6px;font-size:13px;color:var(--mute)}summary{cursor:pointer}
details ul{margin:6px 0 0;padding-left:18px}
.tl{list-style:none;margin:0;padding:0 0 0 8px;border-left:2px solid var(--line)}
.tl li{position:relative;padding:0 0 14px 20px}
.tl li:before{content:"";position:absolute;left:-7px;top:5px;width:12px;height:12px;border-radius:50%;background:#94a3b8;border:2px solid #fff}
.tl li.INPUT:before{background:#3b82f6}.tl li.DECISION:before{background:var(--accent)}.tl li.ACTION:before{background:#10b981}
.tl li.DEDUPE:before{background:#f59e0b}.tl li.TIMER:before{background:#ef4444}
.tl .time{font-variant-numeric:tabular-nums;font-weight:700}
.tl .k{font-size:11px;font-weight:700;letter-spacing:.6px;color:var(--mute);margin-left:6px}
.tl .d{color:var(--ink);font-size:14px}.tl .x{color:var(--mute);font-size:13px}
footer{color:var(--mute);font-size:12px;text-align:center;margin-top:8px}
html{-webkit-text-size-adjust:100%}
body{overflow-wrap:anywhere}
.steps a{min-height:48px;display:flex;flex-direction:column;justify-content:center}
.stat .n{line-height:1.2}
summary{padding:6px 0;min-height:32px}
@media(min-width:1100px){.wrap{max-width:1120px}h1{font-size:30px}.stat .n{font-size:30px}section{padding:22px 24px}}
@media(max-width:760px){.grid{grid-template-columns:1fr}.stats{grid-template-columns:repeat(2,1fr)}}
@media(max-width:600px){
 body{font-size:16px}
 .wrap{padding:0 12px}
 header{padding:20px 0 56px}h1{font-size:22px}.sub{font-size:13px}
 main{margin-top:-40px}
 .steps{display:grid;grid-template-columns:repeat(3,1fr);gap:6px;padding:6px}
 .steps a{min-width:0;padding:8px 4px;min-height:52px}
 .stats{gap:8px;margin:12px 0}.stat{padding:12px}.stat .n{font-size:24px}
 section{padding:14px;border-radius:12px;margin-bottom:12px}
 .row{flex-wrap:wrap}
 .h{padding:12px}.h p{font-size:15px}
 .tl{padding-left:6px}.tl li{padding-left:18px}.tl .d{font-size:15px}
}
@media(max-width:360px){.steps{grid-template-columns:repeat(2,1fr)}}
"""


def describe(t):
    """One readable line per trace row."""
    k = t["kind"]
    if k == "INPUT":
        ev = t["event"]
        return f"Courier event {ev['event_id']} for {ev['tracking_id']}: {ev['status']}", f"revised ETA: {ev['revised_eta'] or 'not given'}"
    if k == "DEDUPE":
        return f"Event {t['event_id']} already seen", "Ignored. No second draft, owner or reminder."
    if k == "DECISION":
        return f"Agent decided: {t['action']}", t["reason"] + (f" | guardrail: {', '.join(t['guardrail_notes'])}" if t["guardrail_notes"] else "")
    if k == "TIMER":
        return "Reminder timer fired", f"at {t['fired_at'][11:16]}"
    if k == "ACTION":
        do = t["do"]
        extra = {"assign_owner": f"owner {t.get('owner')} ({t.get('rule')})",
                 "queue_draft_for_approval": f"{t.get('draft_id')} for {t.get('approver')} to approve",
                 "schedule_reminder": f"due {str(t.get('due'))[11:16]}", "schedule_next_reminder": f"due {str(t.get('due'))[11:16]}",
                 "remind_owner_and_escalate_to_lead": f"{t.get('owner')} reminded, {t.get('lead')} told",
                 "close_order": f"reminder cancelled: {t.get('reminder_cancelled')}, draft: {t.get('draft')}"}.get(do, "")
        return do.replace("_", " ").capitalize(), extra
    return k, ""


def render(until):
    day = "2026-12-07T"
    events = [e for e in load("courier_events.json") if e["ts"] <= day + until + ":59"]
    sup = run(events, end=day + until + ":00")
    nav = "".join(f'<a class="{"on" if s == until else ""}" href="/?until={s}"><b>{s}</b><span>{lbl}</span></a>' for s, lbl in STEPS)
    status = ", ".join(sorted({st["status"] for st in sup.state.values()})) or "none yet"
    p = [f'<header><div class=wrap><h1>Order Supervisor</h1><div class=sub>Late-parcel pilot | order SP-1042, tracking TR-77 | '
         f'read-only replay viewer, nothing is ever sent to a customer</div></div></header><main class=wrap>',
         f'<nav class=steps>{nav}</nav>',
         f'<div class=stats><div class=stat><div class=n>{len(sup.approval_queue)}</div><div class=l>Drafts</div></div>'
         f'<div class=stat><div class=n>{len(sup.handoffs)}</div><div class=l>Handoffs</div></div>'
         f'<div class=stat><div class=n>{len(sup.clock.jobs)}</div><div class=l>Pending timers</div></div>'
         f'<div class=stat><div class=n style="font-size:18px;padding-top:6px"><span class="pill {E(status)}">{E(status)}</span></div><div class=l>Order status</div></div></div>',
         '<div class=grid><div>']
    p.append("<section><h2>Approval queue</h2>")
    if not sup.approval_queue:
        p.append('<p class=meta>Nothing waiting yet.</p>')
    for d in sup.approval_queue:
        dead = " dead" if d["state"].startswith("cancelled") else ""
        p.append(f'<div><b>{E(d["id"])}</b> &nbsp;<span class="pill {E(d["state"])}">{E(d["state"].replace("_", " "))}</span>'
                 f'<div class=meta>Order {E(d["order_id"])} | approver {E(d["approver"])} | owner {E(d["owner"])} | via WhatsApp</div>'
                 f'<div class="bubble{dead}">{E(d["message"])}</div></div>')
    p.append("</section><section><h2>Orders</h2>")
    if not sup.state:
        p.append('<p class=meta>No order touched yet.</p>')
    for oid, st in sup.state.items():
        p.append(f'<div class=row><span><b>{E(oid)}</b></span><span>owner <b>{E(str(st["owner"]))}</b> '
                 f'<span class="pill {E(st["status"])}">{E(st["status"])}</span></span></div>')
    p.append("</section></div><div><section><h2>Handoffs</h2>")
    if not sup.handoffs:
        p.append('<p class=meta>None yet.</p>')
    for h in sup.handoffs:
        hist = "".join(f"<li>{E(x)}</li>" for x in h.get("history", []))
        hist = f"<details><summary>History sent with it ({len(h['history'])} lines)</summary><ul>{hist}</ul></details>" if hist else ""
        p.append(f'<div class="h {E(h["type"])}"><span class=t>{E(h["type"])}</span> &nbsp;to <b>{E(h["to"])}</b>'
                 f'<p>{E(h["note"])}</p>{hist}</div>')
    p.append("</section></div></div><section><h2>Timeline</h2><ul class=tl>")
    for t in sup.trace:
        if t["kind"] == "COUNTS":
            continue
        title, extra = describe(t)
        p.append(f'<li class="{E(t["kind"])}"><span class=time>{E(t["ts"][11:])}</span><span class=k>{E(t["kind"])}</span>'
                 f'<div class=d>{E(title)}</div><div class=x>{E(extra)}</div></li>')
    p.append("</ul></section><footer>Stdlib only | no external files | state is rebuilt from the replay on every page load</footer></main>")
    return f"<!doctype html><html lang=en><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'><title>Order Supervisor</title><style>{CSS}</style>{''.join(p)}</html>"


class H(BaseHTTPRequestHandler):
    def do_GET(self):
        u = urlparse(self.path)
        if u.path != "/":
            self.send_response(404); self.end_headers(); return
        until = parse_qs(u.query).get("until", ["11:00"])[0]
        if until not in [s for s, _ in STEPS]:
            until = "11:00"
        body = render(until).encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):
        pass


if __name__ == "__main__":
    print("UI on http://127.0.0.1:8766  (Ctrl+C to stop)")
    HTTPServer(("127.0.0.1", 8766), H).serve_forever()
