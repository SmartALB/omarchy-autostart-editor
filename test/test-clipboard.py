#!/usr/bin/env python3
"""Hostile clipboard producers: no live clipboard or compositor involved."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest

ROOT = Path(__file__).resolve().parents[1]
FAKE = r'''
import os, sys, time
mode = os.environ.get("PASTE_TEST_MODE", "normal")
if mode == "hang": time.sleep(20)
elif mode == "slow":
    while True:
        sys.stdout.write("x"); sys.stdout.flush(); time.sleep(.2)
elif mode == "flood":
    while True: os.write(1, b"x" * 65536)
elif mode == "invalid": os.write(1, b"\xff")
elif mode == "nul": os.write(1, b"a\0b")
elif mode == "large": os.write(1, b"x" * 8193)
elif mode == "limit": os.write(1, b"x" * 8192)
elif mode == "fail": sys.exit(1)
elif "--primary" in sys.argv: os.write(1, b"primary")
else: os.write(1, "literal $HOME `id`\nUTF-8 \u00e4".encode())
'''


class ClipboardTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(dir="/tmp/opencode")
        self.addCleanup(self.tmp.cleanup)
        base = Path(self.tmp.name)
        self.fake = base / "producer"
        self.fake.write_text(f"#!{sys.executable}\n" + FAKE)
        self.fake.chmod(0o700)
        self.script = base / "clipboard"
        text = (ROOT / "bin/omarchy-autostart-clipboard").read_text()
        self.assertIn("/usr/bin/wl-paste", text)
        self.script.write_text(text.replace("/usr/bin/wl-paste", str(self.fake)))

    def invoke(self, mode="normal", primary=False):
        start = time.monotonic()
        result = subprocess.run(
            ["/usr/bin/bash", str(self.script), *(["--primary"] if primary else [])],
            env={"PATH":"/usr/bin:/bin", "PASTE_TEST_MODE":mode},
            capture_output=True, timeout=4)
        self.assertLess(time.monotonic() - start, 3.5)
        self.assertLess(len(result.stdout), 50000)
        return result, json.loads(result.stdout)

    def test_literal_utf8(self):
        result, reply = self.invoke()
        self.assertEqual(result.returncode, 0)
        self.assertEqual(reply["text"], "literal $HOME `id`\nUTF-8 \u00e4")

    def test_primary(self):
        _, reply = self.invoke(primary=True)
        self.assertEqual(reply["text"], "primary")

    def test_exact_limit(self):
        result, reply = self.invoke("limit")
        self.assertEqual(result.returncode, 0)
        self.assertEqual(len(reply["text"].encode()), 8192)

    def test_over_limit(self):
        result, reply = self.invoke("large")
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(reply["ok"])

    def test_flood(self):
        result, reply = self.invoke("flood")
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(reply["ok"])

    def test_silent_producer(self):
        result, reply = self.invoke("hang")
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(reply["ok"])

    def test_slow_trickle_has_total_deadline(self):
        result, reply = self.invoke("slow")
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(reply["ok"])

    def test_invalid_utf8(self):
        result, reply = self.invoke("invalid")
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(reply["ok"])

    def test_nul(self):
        result, reply = self.invoke("nul")
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(reply["ok"])

    def test_producer_failure(self):
        result, reply = self.invoke("fail")
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(reply["ok"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
