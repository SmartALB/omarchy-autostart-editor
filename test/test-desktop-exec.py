#!/usr/bin/env python3
"""Exec -> Model -> Lua -> real shell argv, with only private fake launchers."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from PySide6.QtCore import QCoreApplication
from PySide6.QtQml import QJSEngine

ROOT = Path(__file__).resolve().parents[1]
APP = QCoreApplication.instance() or QCoreApplication([])


def desktop_literal(value):
    quoted = "".join("\\" + c if c in '\\"`$' else c for c in value)
    return '"' + quoted.replace("\\", "\\\\") + '"'


class ExecTests(unittest.TestCase):
    def test_literal_argv_survives_all_login_wrappers_without_expansion(self):
        engine = QJSEngine()
        loaded = engine.evaluate((ROOT / "Model.js").read_text())
        self.assertFalse(loaded.isError(), loaded.toString())
        with tempfile.TemporaryDirectory(dir="/tmp/opencode", prefix="autostart-exec-") as name:
            base = Path(name)
            executable = base / "argument recorder"
            executable.write_text(f"#!{sys.executable}\nimport json,sys\nprint(json.dumps(sys.argv[1:]))\n")
            executable.chmod(0o700)
            launcher = base / "uwsm-app"
            launcher.write_text('#!/bin/bash\n[[ "$1" == "--" ]] && shift\nexec "$@"\n')
            launcher.chmod(0o700)
            sentinel = base / "must-not-exist"
            expected = ["$HOME", f"$(touch {sentinel})", f"`touch {sentinel}`",
                        "x; y", "O'Reilly", 'double"quote', "a\\b", "", "two  spaces", "%f"]
            raw = " ".join(desktop_literal(x.replace("%", "%%")) for x in [str(executable), *expected])
            command = engine.evaluate("stripFieldCodes(" + json.dumps(raw) + ")").toString()
            self.assertTrue(command)
            for mode in ("shell", "uwsm-app"):
                for delay in (0, 1):
                    with self.subTest(mode=mode, delay=delay):
                        source = engine.evaluate(
                            "autostartLine(" + json.dumps(command) + f", {delay}, " + json.dumps(mode) + ")").toString()
                        # The controlled fixture uses only Lua's JSON-compatible
                        # backslash/double-quote escapes, no decimal escapes.
                        inner = json.loads(source[source.index("(") + 1:-1])
                        if source.startswith("o.launch_on_start"):
                            inner = "uwsm-app -- " + inner
                        result = subprocess.run(
                            ["/bin/sh", "-c", inner], capture_output=True, text=True, timeout=4,
                            env={"PATH":str(base) + ":/usr/bin:/bin", "HOME":"EXPANSION-MUST-NOT-HAPPEN"})
                        self.assertEqual(result.returncode, 0, result.stderr)
                        self.assertEqual(json.loads(result.stdout), expected)
                        self.assertFalse(sentinel.exists())


if __name__ == "__main__":
    unittest.main(verbosity=2)
