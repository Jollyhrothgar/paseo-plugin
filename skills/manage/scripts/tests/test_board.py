#!/usr/bin/env python3
"""Status classification for board.py. Run: python3 test_board.py"""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from board import classify  # noqa: E402


class Classify(unittest.TestCase):
    def test_pending_permission_beats_running(self):
        # Paseo reports a permission-blocked agent as `running`.
        a = {"status": "running"}
        d = {"PendingPermissions": [{"id": "p1", "tool": "Bash"}]}
        self.assertEqual(classify(a, d), "blocked: Bash")

    def test_running(self):
        self.assertEqual(classify({"status": "running"}, {"PendingPermissions": []}), "working")

    def test_idle_with_background_job(self):
        a = {"status": "idle", "backgroundWork": {"count": 1}}
        self.assertEqual(classify(a, {"PendingPermissions": []}), "idle: background")

    def test_idle(self):
        a = {"status": "idle", "backgroundWork": {"count": 0}}
        self.assertEqual(classify(a, None), "idle")

    def test_closed_passes_through(self):
        self.assertEqual(classify({"status": "closed"}, None), "closed")


if __name__ == "__main__":
    unittest.main()
