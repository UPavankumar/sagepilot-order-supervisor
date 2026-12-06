# Order Supervisor: pilot plan and merchant recap

Hi, this is for the support lead.

## 1. The pilot decision

**First problem:** when the courier says a parcel is delayed, the customer hears from us once, accurately, before they chase us, and one named teammate owns the follow-up.

**Why first:** it is the exact pain you described (two people reply, or nobody does). It needs only the two feeds you already have, and it is low risk because you approve every customer message.

**What I would ask you:**
- Who is on shift to approve messages, and how fast?
- What do you tell customers today when the courier gives no new date?
- Should every delay get a message, or only delays past a set number of hours?
- Can we message these customers on WhatsApp after approval (opt-in and template rules)?

**Assumption I used:** "late" means the courier reports status delayed, and the support lead is the only approver.

**Deferred:** sending without approval. We earn trust on drafts first.

**Metric:** the share of late parcels where the customer hears from us before they message us.
**Baseline:** take the last 4 weeks of late parcels from the order and courier feeds. For each, check WhatsApp history for the first customer message after the delay and whether we wrote first. That is today's number. Then run the supervisor for a week in shadow mode (drafts only) and compare with what the team did.

## 2. The demo, in short
Order SP-1042 (TR-77). 09:20: one draft queued, Ravi made owner. 09:21: the repeat is ignored. 10:20: draft still unapproved, so Ravi is reminded and you are told, with the history. 11:00: delivered, so the order closes and the reminder and unsent draft are cancelled.

## 3. The message I would submit for approval
> Hi Asha, your order SP-1042 is running late. The courier has not given us a new delivery date yet, and we do not want to guess one. We are following up with the courier and will message you again by 12:20.

If the courier gives a date, it says "The courier now expects it on <date>" instead.

## 4. Who owns the next update
Ravi, assigned at 09:20 because he has the fewest open late orders. You approve the wording. Nobody else replies to this customer about this order.

## 5. How we measure success
The metric above, plus fewer double replies and less time from delay to approved message.

## 6. When I would pause the pilot
- A draft goes out, or is about to, with a wrong fact.
- A customer gets two messages for one delay.
- Drafts often sit unapproved for over two hours.
- Complaints about these messages go up.

## 7. Unfinished, and the trade-off
- The agent uses a real LLM (Groq, openai/gpt-oss-120b) when GROQ_API_KEY is set, otherwise an offline rule stub. The LLM writes the customer wording and gives the reason. A fixed policy still decides which action is allowed, and a guardrail rejects drafts that invent a date, skip the order id or update time, or promise money. On any LLM failure it falls back to the stub. Trade-off: AI wording can vary between runs, so every draft still needs the lead's approval.
- State is in memory. There is no approval screen or real WhatsApp send. I spent the time on the flow and edge cases.
- "Message you again by 12:20" is set when the draft is written, so it goes stale if approval is late. A fix: set it at approval.
- One courier, one timezone. The owner rule ignores shifts.

For the architecture, module table, imports, speed vs accuracy and design choices, see README.md.
