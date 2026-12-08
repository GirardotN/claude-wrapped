"""Run with: python -m unittest discover -s tests"""
import datetime as dt
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import wrapped  # noqa: E402

NOW = dt.datetime(2026, 12, 8, 14, 0)


def assistant(uid, ts, tools=(), msg="m1", out=100):
    return [0, uid, ts, "s1", "claude-opus-5-5", msg, 10, out, 1000, 50, 0, list(tools)]


class Period(unittest.TestCase):
    def test_forms(self):
        self.assertEqual(wrapped.resolve_period(None, NOW)[0], {"kind": "year", "value": "2026"})
        self.assertEqual(wrapped.resolve_period("2025-02", NOW)[2], dt.datetime(2025, 3, 1))
        self.assertEqual(wrapped.resolve_period("2025-12", NOW)[2], dt.datetime(2026, 1, 1))
        self.assertEqual(wrapped.resolve_period("30j", NOW)[0], {"kind": "days", "value": "30"})
        self.assertEqual(wrapped.resolve_period("tout", NOW)[1:], (None, None))

    def test_rejects_anything_else(self):
        for bad in ("; rm -rf", "2026-13", "0d", "$(x)"):
            with self.assertRaises(ValueError):
                wrapped.resolve_period(bad, NOW)


class Aggregate(unittest.TestCase):
    def test_duplicates_and_shared_responses_count_once(self):
        t = int(NOW.timestamp())
        a = [assistant("a1", t, ["Bash\t"]), assistant("a2", t + 10, ["Edit\tx.py"])]  # one response, two lines
        b = [assistant("a1", t, ["Bash\t"])]  # the same line again in a resumed session
        d = wrapped.aggregate([("p", a), ("p", b)], None, None)
        self.assertEqual(d["totals"]["toolCalls"], 2)
        self.assertEqual(d["totals"]["responses"], 1)
        self.assertEqual(d["totals"]["tokens"]["out"], 100)

    def test_period_filter_and_empty(self):
        t = int(NOW.timestamp())
        self.assertIsNone(wrapped.aggregate([("p", [assistant("a1", t)])], t + 1, None))

    def test_demo_is_complete(self):
        d = wrapped.aggregate(wrapped.demo_events(NOW), None, None)
        self.assertGreater(d["totals"]["prompts"], 100)
        self.assertEqual(len(d["badges"]), 16)
        self.assertTrue(d["traits"])
        names = json.dumps(wrapped.anonymise(d))
        self.assertNotIn("atlas-api", names)
        self.assertNotIn("routes.py", names)


class Cost(unittest.TestCase):
    def price(self, *a):
        return [round(x, 4) for x in wrapped.price_response(wrapped.PRICES, *a)]

    def test_each_token_type_has_its_rate(self):
        # 1M input, 1M output, 1M cache read, 2M cache written of which 1M for one hour
        self.assertEqual(self.price("claude-opus-5-5", 10**6, 10**6, 10**6, 2 * 10**6, 10**6, 0), [4, 20, 0.2, 13])
        self.assertEqual(self.price("claude-opus-5-5", 10**6, 0, 0, 0, 0, 1), [8, 0, 0, 0])  # fast mode

    def test_longest_model_prefix_and_haiku_tiers(self):
        self.assertEqual(self.price("claude-opus-5", 10**6, 0, 0, 0, 0, 0)[0], 5)
        self.assertEqual(self.price("claude-haiku-4-5-20251001", 10**6, 0, 0, 0, 0, 0)[0], 1)
        self.assertEqual(self.price("claude-haiku-5-5", 50_000, 0, 0, 0, 0, 0)[0], 0.005)
        self.assertEqual(self.price("claude-haiku-5-5", 50_000, 0, 60_000, 0, 0, 0)[0], 0.025)
        self.assertIsNone(wrapped.price_response(wrapped.PRICES, "some-future-model", 1, 1, 1, 1, 0, 0))

    def test_total_is_the_sum_of_its_parts(self):
        c = wrapped.aggregate(wrapped.demo_events(NOW), None, None)["cost"]
        self.assertAlmostEqual(c["total"], sum(c["byType"].values()), delta=0.05)
        self.assertAlmostEqual(c["total"], sum(m["usd"] for m in c["byModel"]), delta=0.05)


class Reading(unittest.TestCase):
    def test_only_typed_prompts_count(self):
        base = {"uuid": "u1", "timestamp": "2026-12-08T10:00:00.000Z", "sessionId": "s"}
        typed = dict(base, origin={"kind": "human"}, message={"content": "hello there"})
        self.assertEqual(wrapped.ev_user(typed)[4], 11)
        self.assertIsNone(wrapped.ev_user(dict(typed, origin={"kind": "task-notification"})))
        self.assertIsNone(wrapped.ev_user(dict(typed, isSidechain=True)))
        self.assertIsNone(wrapped.ev_user(dict(base, message={"content": "<system-reminder>x"})))
        cmd = dict(base, message={"content": "<command-name>/review</command-name>"})
        self.assertEqual(wrapped.ev_user(cmd)[5], "/review")

    def test_patch_lines(self):
        m = {"uuid": "u2", "timestamp": "2026-12-08T10:00:00.000Z",
             "toolUseResult": {"filePath": "C:\\work\\b.py", "structuredPatch": [{"lines": ["+a", "+b", "-c", " d"]}]}}
        self.assertEqual(wrapped.ev_user(m)[4:], [2, 1, "b.py"])


class Render(unittest.TestCase):
    def test_transcript_text_cannot_break_out_of_the_page(self):
        html = wrapped.render({"projects": [{"name": "</script><script>alert(1)</script>"}]})
        self.assertNotIn("</script><script>alert", html)
        self.assertEqual(html.count("</script>"), 2)
        self.assertIn("default-src 'none'", html)


if __name__ == "__main__":
    unittest.main()
