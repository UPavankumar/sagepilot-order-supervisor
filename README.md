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

## Run (quick)
Needs Python 3 only (tested on 3.10). There is no `requirements.txt` because nothing is installed: the code uses the standard library only.

    python3 replay.py                                  # the one replay command
    python3 -m unittest discover -s tests -t .         # 14 tests
    export GROQ_API_KEY=your_key && python3 replay.py  # optional: same replay with the real LLM

## Architecture and pipeline
One courier event goes through these steps. Replay, tests and the HTTP server all call the same function (`handle_courier_event`), so what is tested is what runs.

1. Entry: a courier event arrives (replay file or POST to `/webhooks/courier`).
2. Log: every input is written to the trace (`out/trace.jsonl`). This is the audit trail.
3. Dedupe: `event_id` is kept in a set. A repeat is logged and ignored.
4. Join: the event is matched to an order by `tracking_id`. No match: logged as unmatched and parked for a human. Order already closed: late event ignored.
5. Facts: a small fact sheet is built (order id, customer, payment status, courier status, revised ETA, trigger, draft state, owner, next update time = now + 3 hours).
6. Agent: the facts go into a fixed prompt. The model must reply with JSON `{action, reason, message}`. Allowed actions: `DRAFT_CUSTOMER_UPDATE`, `REMIND_AND_ESCALATE`, `CLOSE_ORDER`, `NO_ACTION`.
7. Model: Groq `openai/gpt-oss-120b` at temperature 0 if a key is set, otherwise the offline rule stub. Same prompt, same JSON contract.
8. Guardrails, in order: (a) the action must match the fixed policy for these facts, else use the stub; (b) the draft must contain the order id and the update time and must not mention refund, discount or similar, else use the stub; (c) if the courier gave no date, the draft may not contain a date or "tomorrow", else a safe template replaces it; (d) any LLM error (network, auth, bad JSON, 20 s timeout) falls back to the stub.
9. Act: a draft is queued for the support lead (one owner assigned, fewest open orders then name; a 60 minute reminder timer starts; a newer draft supersedes an older unapproved one). A timer that fires on an unapproved draft reminds the owner, escalates to the lead with the history, and sets the next timer. A delivered event closes the order, cancels the timer and any unsent draft, and releases the owner.

Nothing is ever sent to a customer. The approval queue is the only exit.

## Modules
| File | What it does | Why it is its own file |
|---|---|---|
| `supervisor/service.py` | `Supervisor` class. Webhook entry, dedupe, join, facts, owner, drafts, reminders, close. | One handler for replay, tests and server. |
| `supervisor/agent.py` | Prompt, Groq call, offline stub, policy check, guardrails. | The AI is boxed in one file, easy to swap or switch off. |
| `supervisor/clock.py` | Simulated clock and timers. | The 60 minute reminder replays in about a second, same result every time. |
| `supervisor/replay.py` | Loads data, plays the 09:20 to 11:00 case plus a what-if, prints trace, queue, handoffs. | The one command. |
| `supervisor/server.py` | Optional HTTP webhook. | Shows the same handler behind a real endpoint. |
| `supervisor/ui.py` | Optional read-only page: queue, owner, timeline. | Lets a non-technical reader see the state. |
| `data/*.json` | Orders, courier events, team roster and timings. | Nothing hidden in code. |
| `tests/test_supervisor.py` | 14 tests, including a fake LLM that misbehaves. | Proves the guardrails hold. |

## Imports used and why (all standard library)
| Import | Used for | Alternative not chosen, and why |
|---|---|---|
| `json` | Data files, prompt facts, parsing the model reply, trace. | YAML or a database: needs installs, heavy for 3 small files. |
| `os` | Read `GROQ_API_KEY` and `GROQ_MODEL` from the environment, build file paths. | A config file with the key: a key in a file can leak into the repo. |
| `re` | Guardrails: find dates and words like refund or discount. | Ask the AI to check itself: not predictable. A fixed rule is. |
| `urllib.request` | One HTTPS call to Groq. | Groq SDK or `requests`: needs pip install. Cost: error handling is ours. |
| `datetime` (`datetime`, `timedelta`) | Reminder due times and the "update by HH:MM" time. | APScheduler or Celery: too much for one timer type. |
| `http.server` | Optional webhook and UI page. | Flask or FastAPI: need installs. Fine for a demo, not for production. |
| `urllib.parse` | Read the time from the UI page URL. | None needed. |
| `html` | Escape text on the UI page so nothing injects into it. | None needed. |
| `sys` | Exit code of the replay command. | None needed. |
| `unittest` | The 14 tests. | pytest: needs install. |

Not used: any agent framework, database, queue or web framework (see below).

## Speed vs accuracy
Every choice below picks accuracy over speed, because a wrong message to a customer costs more than a late one.
- Human approval on every draft. The customer hears later, but never a wrong message.
- A large model (`gpt-oss-120b`), not a small fast one. Slower and costs more per call, follows the rules better.
- Temperature 0, so the same facts give the same answer. Less variety in wording.
- Guardrails run after the model. They take milliseconds and block wrong dates and money promises.
- Fallback to the stub on any error or 20 s timeout. The flow never blocks, wording is simpler.
- One model call per event, no second review call. Faster and cheaper. The fixed policy and guardrails do the checking.
- Duplicates are dropped immediately, so a repeated courier ping never makes a second message.
- Where speed is lost: no real-time send, since a person must approve. A pilot should earn trust on drafts first.

## Design choices vs alternatives
- Rule decides the action, AI writes the words. A free-roaming agent would look more impressive but is riskier for customer messages. Cost: less "agent-like".
- No agent framework (LangChain and similar). A plain prompt plus a JSON contract is shorter and every line can be explained.
- No database. State is in memory and is lost on restart. Fine for a replay, not for production (use SQLite or Postgres).
- No queue or scheduler (Redis, Celery). The simulated clock is enough to show the timer logic. A real build needs a job queue.
- No web framework. `http.server` is enough to show the entry point. Production would use FastAPI.
- Offline stub kept as the fallback. The replay works with no key and no internet, and the AI cannot block the flow.
- Production version: FastAPI, a database, a job queue, a real approval screen and a WhatsApp send step.

## Known gaps
See RECAP.md.
