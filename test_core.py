import json
import unittest

import core


class NormTests(unittest.TestCase):
    def test_yo(self):
        self.assertEqual(core.norm("  Навёрное  "), "наверное")

    def test_punct(self):
        self.assertEqual(core.norm("Подтверждаю!!!"), "подтверждаю")


class ClassifyTests(unittest.TestCase):
    def test_exact_yes(self):
        r = core.classify_reply("Подтверждаю")
        self.assertEqual(r["status"], "exact_yes")
        self.assertIsNone(r["flag"])

    def test_ok(self):
        self.assertEqual(core.classify_reply("ок")["status"], "exact_yes")

    def test_amber_probably(self):
        r = core.classify_reply("наверное буду, если успею с работы")
        self.assertEqual(r["status"], "amber_risk")
        self.assertEqual(r["flag"], "amber")

    def test_amber_try(self):
        self.assertEqual(core.classify_reply("постараюсь прийти")["flag"], "amber")

    def test_reschedule(self):
        self.assertEqual(core.classify_reply("Перенесите визит")["status"], "reschedule")

    def test_cancel(self):
        self.assertEqual(core.classify_reply("Не смогу прийти")["status"], "cancel")

    def test_empty(self):
        self.assertEqual(core.classify_reply("  ")["status"], "unknown")

    def test_model_cannot_override_amber(self):
        draft, err = core.parse_intent_draft(
            {"intent": "confirm", "confidence": 0.99, "text": "наверное буду"}
        )
        self.assertEqual(err, [])
        r = core.classify_reply("наверное буду, если успею с работы", draft)
        self.assertEqual(r["status"], "amber_risk")
        self.assertEqual(r["flag"], "amber")

    def test_model_high_conf_unknown_phrase(self):
        draft, _ = core.parse_intent_draft({"intent": "confirm", "confidence": 0.9, "text": "буду у вас"})
        r = core.classify_reply("буду у вас завтра", draft)
        self.assertEqual(r["status"], "exact_yes")

    def test_model_low_conf_stays_unknown(self):
        draft, _ = core.parse_intent_draft({"intent": "confirm", "confidence": 0.4, "text": "мм"})
        r = core.classify_reply("мм хм", draft)
        self.assertEqual(r["status"], "unknown")


class ParseIntentTests(unittest.TestCase):
    def test_ok(self):
        d, e = core.parse_intent_draft('{"intent":"amber","confidence":0.5}')
        self.assertEqual(e, [])
        self.assertEqual(d["intent"], "amber")

    def test_bad_json(self):
        self.assertIn("не JSON", core.parse_intent_draft("привет")[1][0])

    def test_bad_intent(self):
        self.assertTrue(core.parse_intent_draft({"intent": "yes", "confidence": 1})[1])

    def test_bad_conf(self):
        self.assertTrue(core.parse_intent_draft({"intent": "confirm", "confidence": 2})[1])


class BufferTests(unittest.TestCase):
    def test_gap_too_small(self):
        fills = [
            {"start": "10:00", "duration_min": 40},
            {"start": "10:40", "duration_min": 40},
        ]
        r = core.check_sterilization_buffer(fills, 30)
        self.assertFalse(r["ok"])
        self.assertTrue(r["admin_options"])

    def test_gap_ok(self):
        fills = [
            {"start": "10:00", "duration_min": 40},
            {"start": "11:10", "duration_min": 40},
        ]
        self.assertTrue(core.check_sterilization_buffer(fills, 30)["ok"])

    def test_order_independent(self):
        fills = [
            {"start": "11:10", "duration_min": 40},
            {"start": "10:00", "duration_min": 40},
        ]
        self.assertTrue(core.check_sterilization_buffer(fills, 30)["ok"])

    def test_bad_time(self):
        self.assertFalse(core.check_sterilization_buffer([{"start": "25:00", "duration_min": 10}], 30)["ok"])

    def test_negative_buffer(self):
        self.assertFalse(core.check_sterilization_buffer([], -1)["ok"])


class ChainFillTests(unittest.TestCase):
    def test_blind_triple_blocked(self):
        cancelled = {"start": "10:00", "duration_min": 120, "chair": "A"}
        proposed = [
            {"start": "10:00", "duration_min": 40},
            {"start": "10:40", "duration_min": 40},
            {"start": "11:20", "duration_min": 40},
        ]
        r = core.decide_chain_fill(cancelled, proposed, 30)
        self.assertEqual(r["action"], "ask_admin")
        self.assertEqual(r["flag"], "amber")

    def test_with_buffer_applies(self):
        cancelled = {"start": "10:00", "duration_min": 120, "chair": "A"}
        proposed = [
            {"start": "10:00", "duration_min": 40},
            {"start": "11:10", "duration_min": 40},
        ]
        r = core.decide_chain_fill(cancelled, proposed, 30)
        self.assertEqual(r["action"], "apply")
        self.assertIsNone(r["flag"])

    def test_overflow_duration(self):
        cancelled = {"start": "10:00", "duration_min": 60, "chair": "A"}
        proposed = [
            {"start": "10:00", "duration_min": 40},
            {"start": "11:10", "duration_min": 40},
        ]
        r = core.decide_chain_fill(cancelled, proposed, 30)
        self.assertEqual(r["action"], "ask_admin")


class WaitlistTests(unittest.TestCase):
    def test_fit(self):
        freed = {"start": "14:00", "duration_min": 60, "chair": "B"}
        wl = [
            {"id": 1, "need_min": 30, "chair": "B"},
            {"id": 2, "need_min": 90, "chair_any": True},
            {"id": 3, "need_min": 30, "chair": "A"},
        ]
        ids = [x["id"] for x in core.find_waitlist_fit(freed, wl, 30)]
        self.assertEqual(ids, [1])

    def test_chair_any(self):
        freed = {"start": "14:00", "duration_min": 45, "chair": "C"}
        wl = [{"id": 9, "need_min": 40, "chair_any": True}]
        self.assertEqual(core.find_waitlist_fit(freed, wl)[0]["id"], 9)


class SlotEndTests(unittest.TestCase):
    def test_end(self):
        self.assertEqual(core.slot_end("10:00", 90), "11:30")


if __name__ == "__main__":
    unittest.main()
