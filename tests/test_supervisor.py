import json, os, unittest
from supervisor.replay import run, load
from supervisor.agent import validate, decide

os.environ["ORDER_SUPERVISOR_AI"] = "off"   # tests never call the network; the LLM path is tested with fakes


class T(unittest.TestCase):
    def setUp(self):
        self.ev = load("courier_events.json")

    def test_duplicate_does_not_double_act(self):
        s = run(self.ev)
        self.assertEqual(len(s.approval_queue), 1)
        self.assertEqual(sum(h["type"] == "ASSIGNED" for h in s.handoffs), 1)
        self.assertEqual(sum(t["kind"] == "DEDUPE" for t in s.trace), 1)

    def test_unknown_eta_message_makes_no_date_promise(self):
        m = run(self.ev).approval_queue[0]["message"]
        self.assertIn("not given us a new delivery date", m)
        self.assertNotRegex(m, r"\d{4}-\d{2}-\d{2}")

    def test_silence_triggers_reminder_and_escalation_once(self):
        s = run(self.ev)
        kinds = [h["type"] for h in s.handoffs]
        self.assertEqual(kinds.count("REMINDER"), 1)
        self.assertEqual(kinds.count("ESCALATION"), 1)
        self.assertTrue(any(t["kind"] == "TIMER" and t["ts"].endswith("10:20") for t in s.trace))

    def test_delivery_cancels_draft_and_pending_reminder(self):
        s = run(self.ev)
        self.assertTrue(any(t.get("do") == "close_order" and t["reminder_cancelled"] for t in s.trace))
        self.assertEqual(s.approval_queue[0]["state"], "cancelled_delivered")
        self.assertEqual(s.clock.jobs, [])
        self.assertEqual(s.state["SP-1042"]["status"], "closed")

    def test_delivery_before_reminder_means_no_reminder(self):
        ev = [self.ev[0], dict(self.ev[2], ts="2026-12-07T09:40:00")]
        s = run(ev)
        self.assertNotIn("REMINDER", [h["type"] for h in s.handoffs])

    def test_eta_changes_message(self):
        e = dict(self.ev[0], event_id="E-60", revised_eta="2026-12-09")
        self.assertIn("2026-12-09", run([e]).approval_queue[0]["message"])

    def test_guardrail_blocks_invented_date(self):
        facts = {"revised_eta": None, "customer_name": "A", "order_id": "X"}
        d, notes = validate({"action": "DRAFT_CUSTOMER_UPDATE", "message": "It arrives 2026-12-08"}, facts)
        self.assertTrue(notes)
        self.assertNotIn("2026-12-08", d["message"])

    def test_nothing_auto_sent(self):
        s = run(self.ev)
        self.assertFalse(any(d["state"] == "approved_ready_to_send" for d in s.approval_queue))

    # ---- LLM path (fake model, no network) ----
    FACTS = {"order_id": "SP-1042", "tracking_id": "TR-77", "customer_name": "Asha", "payment_status": "confirmed",
             "courier_status": "delayed", "revised_eta": None, "trigger": "courier_event",
             "draft_state": "none", "owner": None, "next_update_by": "12:20"}

    def test_llm_good_draft_is_used_and_marked(self):
        good = {"action": "DRAFT_CUSTOMER_UPDATE", "reason": "late",
                "message": "Hi Asha, order SP-1042 is late and we have no new date yet. We will update you by 12:20."}
        _, d, notes = decide(self.FACTS, model_fn=lambda p: dict(good))
        self.assertEqual(d["source"], "llm")
        self.assertEqual(d["message"], good["message"])

    def test_llm_wrong_action_falls_back_to_policy(self):
        _, d, notes = decide(self.FACTS, model_fn=lambda p: {"action": "CLOSE_ORDER", "reason": "x", "message": None})
        self.assertEqual((d["source"], d["action"]), ("stub", "DRAFT_CUSTOMER_UPDATE"))
        self.assertTrue(notes)

    def test_llm_error_falls_back(self):
        def boom(p): raise TimeoutError("down")
        _, d, notes = decide(self.FACTS, model_fn=boom)
        self.assertEqual(d["source"], "stub")
        self.assertTrue(any("unavailable" in n for n in notes))

    def test_llm_money_promise_or_missing_time_is_rejected(self):
        for msg in ("Hi Asha, SP-1042 is late. We will refund you. Update by 12:20.",
                    "Hi Asha, SP-1042 is late. We will be in touch soon."):
            _, d, _ = decide(self.FACTS, model_fn=lambda p, m=msg: {"action": "DRAFT_CUSTOMER_UPDATE", "reason": "r", "message": m})
            self.assertEqual(d["source"], "stub")
            self.assertNotIn("refund", d["message"])

    def test_llm_invented_date_is_replaced(self):
        m = "Hi Asha, SP-1042 will arrive 2026-12-09. Next update by 12:20."
        _, d, notes = decide(self.FACTS, model_fn=lambda p: {"action": "DRAFT_CUSTOMER_UPDATE", "reason": "r", "message": m})
        self.assertNotIn("2026-12-09", d["message"])

    def test_no_key_means_offline_stub(self):
        _, d, _ = decide(self.FACTS)
        self.assertEqual(d["source"], "stub")


if __name__ == "__main__":
    unittest.main()
