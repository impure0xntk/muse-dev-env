#!/usr/bin/env python3
"""Unit tests for muse_homelab (no network, no secrets)."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).parent))
import muse_homelab as mh


class ParseToolArgs(unittest.TestCase):
    def test_json_and_plain_values(self):
        self.assertEqual(
            mh.parse_tool_args(["--query", '["a","b"]', "--count", "5",
                                "--language", "ja"]),
            {"query": ["a", "b"], "count": 5, "language": "ja"})

    def test_json_blob_and_dash_keys(self):
        self.assertEqual(
            mh.parse_tool_args(["--json", '{"a": 1}', "--time-range", "day"]),
            {"a": 1, "time_range": "day"})


class SyncTree(unittest.TestCase):
    def test_materialises_tool_scripts(self):
        tools = [{"name": "search", "description": "d",
                  "inputSchema": {"type": "object"}}]
        with tempfile.TemporaryDirectory() as td:
            cfg = {"mcp": {"tree_root": td,
                           "servers": [{"name": "primary",
                                        "url": "http://192.0.2.1/mcp"}]}}
            cfg_path = Path(td) / "config.json"
            cfg_path.write_text(json.dumps(cfg))
            with mock.patch.object(mh, "list_tools", return_value=tools):
                self.assertTrue(mh.sync_tree(cfg, cfg_path))
            script = Path(td) / "primary/tools/search"
            self.assertTrue(script.exists())
            self.assertTrue(script.stat().st_mode & 0o111)
            self.assertIn("mcp-call primary search", script.read_text())
            meta = json.loads((Path(td) / "primary/server.json").read_text())
            self.assertEqual(meta["tools"], ["search"])

    def test_failed_server_does_not_block_others(self):
        cfg = {"mcp": {"tree_root": "/nonexistent-root",
                       "servers": [{"name": "bad", "url": "http://x/"}]}}
        with mock.patch.object(mh, "list_tools",
                               side_effect=RuntimeError("boom")):
            self.assertFalse(mh.sync_tree(cfg, Path("config.json")))


class ExampleConfig(unittest.TestCase):
    def test_example_has_no_real_values(self):
        text = (Path(__file__).parent / "config.example.json").read_text()
        cfg = json.loads(text)
        self.assertIn("example.invalid", cfg["vpn"]["wss_url"])
        self.assertIn("192.0.2.1", cfg["mcp"]["servers"][0]["url"])


if __name__ == "__main__":
    unittest.main()
