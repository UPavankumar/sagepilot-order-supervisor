# Order Supervisor (late parcel pilot)

A small service that watches courier events for late parcels, drafts a customer message for human approval,
makes sure exactly one teammate owns the follow-up, and keeps a full trace.

## Setup
Python 3 standard library only. No packages to install. Tested on Python 3.10.

## AI mode (optional)
Set a Groq key in the environment and the agent uses a real LLM (default model `openai/gpt-oss-120b`, override with `GROQ_MODEL`):

    export GROQ_API_KEY=your_key_here
    python3 replay.py

A real run with the LLM is saved in `SAMPLE_OUTPUT_AI.txt` (`SAMPLE_OUTPUT.txt` is the offline run).

Without a key, or with `ORDER_SUPERVISOR_AI=off`, it runs the offline rule stub, so the replay works anywhere.
The key is only read from the environment. It is never stored in this repo (see `.env.example`).
The LLM writes the customer message and the reason. A fixed policy still decides which action is allowed for the facts,
and the guardrail rejects any draft that invents a date, leaves out the order id or update time, or promises a refund or discount.
If the call fails or the guardrail rejects the output, it falls back to the stub. Each decision in the trace says `decided_by: llm` or `stub`.

## Replay the case (one command)
    python3 replay.py

It replays: 09:20 delay E-51, 09:21 duplicate E-51, 10:20 silence, 11:00 delivered E-52. It prints the trace,
the approval queue, the handoffs and a summary, then a what-if where the courier does supply a date.
The trace is also written to `out/trace.jsonl`.

Tests: `python3 -m unittest discover -s tests -t .`

Optional web page (read-only, shows the approval queue, owner, handoffs and timeline; click a time to see the state then):
`python3 -m supervisor.ui`, then open http://127.0.0.1:8766

Optional real HTTP entry: `python3 -m supervisor.server`, then POST an event to
`http://127.0.0.1:8765/webhooks/courier`. It uses the same handler as the replay.

## Where things are
- `data/orders.json`: the order feed (SP-1042 / TR-77). `data/courier_events.json`: the courier feed. `data/team.json`: roster and timings.
- `supervisor/service.py`: `handle_courier_event` is where the webhook enters. Drafts leave through `approval_queue`
  (the point where a real WhatsApp send would sit after approval). Owner/reminder/escalation leave through `handoffs`.
- `supervisor/agent.py`: the prompt template, the Groq LLM call, the offline model stub (fallback), and the guardrail. The stub reads only the FACTS block of the same prompt.
- `supervisor/clock.py`: simulated clock and timers.

## How it works
1. Courier event arrives, identified by `tracking_id`. Joined to the order on `tracking_id`.
2. Dedupe on `event_id`. A replayed event is logged and ignored.
3. The agent gets the facts and returns one action: draft an update, remind and escalate, close, or nothing.
4. A guardrail checks the output. If the courier gave no date and the draft contains one, the draft is replaced by a safe template.
5. A draft goes to the approval queue for the support lead. Nothing is ever sent automatically.
6. One owner is assigned (fewest open orders, then name). A 60 minute timer starts.
7. If the draft is still unapproved when the timer fires, the owner is reminded, the support lead is told with the history, and another timer starts.
8. A delivered event closes the order, cancels the pending timer, cancels any unsent draft and releases the owner.

## Known gaps
See RECAP.md.
