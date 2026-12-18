# Order Supervisor

A follow-up agent for late parcels. A courier event arrives, the agent decides what the customer should be told, drafts the message, and hands it to a person for approval. Exactly one teammate owns each order, timers chase it if the draft sits unapproved, and every input and decision is written to a trace.

Nothing is ever sent to a customer automatically. The approval queue is the only exit.

Python standard library only, no packages, no API key needed for the replay.

## The flow

```
courier event ──▶ log to trace ──▶ dedupe on event_id ──▶ join to order by tracking_id
                                                                   │
                                                                   ▼
                                                     facts sheet (order, customer,
                                                     payment, courier status, ETA,
                                                     draft state, owner, next update)
                                                                   │
                                                                   ▼
                                              model picks one action + writes the message
                                                                   │
                                                                   ▼
                                                    guardrails (dates, promises, ids)
                                                                   │
                                                    ┌──────────────┴──────────────┐
                                                    ▼                             ▼
                                          approval queue (human)          reminder / escalation
                                                    │
                                                    ▼
                                        approved draft leaves through the
                                        handoff point where a real WhatsApp
                                        send would sit
```

1. **Entry.** A courier event arrives from the replay file or `POST /webhooks/courier`. Replay, tests and server all call the same `handle_courier_event`.
2. **Trace first.** Every input is written to `out/trace.jsonl` before anything else, so the audit trail is complete even if a later step fails.
3. **Dedupe.** A repeated `event_id` is logged and ignored.
4. **Join.** The event is matched to an order by `tracking_id`. No match is parked for a human; an event for a closed order is ignored.
5. **Facts.** A small fact sheet is built and becomes the whole prompt: order id, customer, payment status, courier status, revised ETA, what triggered this run, draft state, owner, and the next update time (now + 3 hours).
6. **Decision.** The model returns JSON `{action, reason, message}` with one of four actions: `DRAFT_CUSTOMER_UPDATE`, `REMIND_AND_ESCALATE`, `CLOSE_ORDER`, `NO_ACTION`.
7. **Guardrails.** The action must match the fixed policy for these facts; the draft must contain the order id and the update time and must not promise a refund or discount; if the courier gave no date, the draft may not contain one; any model error, timeout or bad JSON falls back to the offline stub. The trace records `decided_by: llm` or `stub`.
8. **Act.** A draft is queued for the support lead and one owner is assigned (fewest open orders, then name). A 60 minute timer starts. A newer draft supersedes an older unapproved one. A timer that fires on an unapproved draft reminds the owner and escalates to the lead with the history. A delivered event closes the order, cancels the timer and any unsent draft, and releases the owner.

## Why the policy sits outside the model

The model writes the words; a fixed rule decides which action is allowed for the facts it was given. A free-roaming agent would look more impressive and is the wrong shape for customer messages, where one invented delivery date or refund promise costs more than a late reply. Temperature 0, one call per event, and a deterministic fallback keep the same facts producing the same answer.

## Run the case

```bash
python3 replay.py
```

Replays 09:20 delay E-51, 09:21 duplicate E-51, 10:20 silence, 11:00 delivered E-52, then a what-if where the courier does supply a date. It prints the trace, the approval queue, the handoffs and a summary, and writes `out/trace.jsonl`.

```bash
python3 -m unittest discover -s tests -t .   # 14 tests
export GROQ_API_KEY=... && python3 replay.py # same replay with the real LLM
python3 -m supervisor.ui                     # read-only page: queue, owner, timeline
python3 -m supervisor.server                 # real HTTP entry on :8765
```

`SAMPLE_OUTPUT.txt` is the offline run and `SAMPLE_OUTPUT_AI.txt` is a run with the LLM, so you can see both without a key.

## Layout

| Path | What it is |
|---|---|
| `supervisor/service.py` | The handler: webhook entry, dedupe, join, facts, owner, drafts, reminders, close |
| `supervisor/agent.py` | Prompt, Groq call, offline stub, policy check, guardrails |
| `supervisor/clock.py` | Simulated clock and timers, so a 60 minute reminder replays in about a second |
| `supervisor/replay.py` | The one replay command |
| `supervisor/server.py` | Optional HTTP webhook |
| `supervisor/ui.py` | Optional read-only state page |
| `data/*.json` | Orders, courier events, roster and timings |
| `tests/test_supervisor.py` | 14 tests, including a fake LLM that misbehaves |

## What the tests cover

The policy check per action, dedupe, join failures, owner assignment, draft supersession, approval, reminder and escalation timers, close and release, and the guardrails against a model that invents a date, drops the update time, or promises money.

## Limits

- State is in memory and is lost on restart; a real deployment needs a database and a job queue.
- `http.server` is enough to show the entry point; production would use FastAPI.
- The send step is a handoff point. WhatsApp delivery, the approval screen and multi-team routing are out of scope for this build.
- The courier feed is a replay file, not a live integration.
