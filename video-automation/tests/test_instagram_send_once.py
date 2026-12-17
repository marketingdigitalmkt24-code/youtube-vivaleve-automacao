import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "cloud"))
import publish_instagram as ig


class SendOnceTest(unittest.TestCase):
    def test_rate_limit_after_publish_cannot_repeat(self):
        state = (None, {}, set())
        meta = {"date": "2026-12-16", "slot": 8, "recipe_id": "suc-032"}
        calls = []
        def graph(method, *args, **kwargs):
            calls.append(method)
            if method == "POST":
                raise RuntimeError("Application request limit reached (code=4, subcode=2207051)")
            return {"data": [{"id": "42", "timestamp": "2026-12-17T01:25:00+00:00", "caption": "Suco"}]}
        with patch.object(ig, "graph", graph), patch.object(ig, "record"), patch.object(ig.time, "sleep"):
            args = (state, "instagram-extra-uploaded-16", meta, "ig", "token", "container", "Suco")
            self.assertEqual(ig._send_once(*args), "42")
            with self.assertRaises(RuntimeError):
                ig._send_once(*args)
        self.assertEqual(calls, ["POST", "GET"])

    def test_ambiguous_response_blocks_replay_even_if_caption_changes(self):
        state = (None, {}, set())
        meta = {"date": "2026-12-16", "slot": 11, "recipe_id": "bowl"}
        with patch.object(ig,"graph",side_effect=TimeoutError()) as graph, patch.object(ig,"record"), patch.object(ig.time,"sleep"):
            for text in ["Bowl", "Bowl atualizado"]:
                with self.assertRaises(RuntimeError):
                    ig._send_once(state, "instagram-uploaded-16", meta, "ig", "token", "container", text)
            self.assertEqual(sum(call.args[0]=="POST" for call in graph.call_args_list), 1)
