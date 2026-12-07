#!/usr/bin/env python3
"""Output-path attacks without executing any mutation probes."""
import importlib.util
import os
from pathlib import Path
import stat
import tempfile
import unittest

SPEC = importlib.util.spec_from_file_location("mutation_runner", Path(__file__).with_name("run-mutations-parallel.py"))
RUNNER = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(RUNNER)


class OutputTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(dir="/tmp/opencode")
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)

    def output(self, parent=None):
        output = RUNNER.PrivateOutput(parent or self.base)
        self.addCleanup(output.close)
        return output

    def test_runs_are_unique_and_private(self):
        a, b = self.output(), self.output()
        self.assertNotEqual(a.path, b.path)
        self.assertEqual(stat.S_IMODE(a.path.stat().st_mode), 0o700)
        with a.create("summary.json") as file:
            file.write("ok")
        self.assertEqual(stat.S_IMODE((a.path / "summary.json").stat().st_mode), 0o600)

    def test_parent_symlink_and_intermediate_symlink_refused(self):
        link = self.base / "alias"
        link.symlink_to(self.base, target_is_directory=True)
        for parent in (link, link / "sub"):
            with self.assertRaises(OSError):
                self.output(parent)

    def test_unsafe_writable_parent_refused(self):
        self.base.chmod(0o777)
        with self.assertRaises(PermissionError):
            self.output()

    def test_existing_logs_and_summary_never_overwritten(self):
        output = self.output()
        victim = self.base / "victim"
        victim.write_text("sentinel")
        for name in ("shard-0.log", "summary.json"):
            path = output.path / name
            path.symlink_to(victim)
            with self.assertRaises(FileExistsError):
                output.create(name)
            self.assertEqual(victim.read_text(), "sentinel")
            path.unlink()
            path.write_text("existing")
            with self.assertRaises(FileExistsError):
                output.create(name)
            self.assertEqual(path.read_text(), "existing")

    def test_run_path_replacement_does_not_redirect_writes(self):
        output = self.output()
        original = output.path
        parked = self.base / "parked"
        original.rename(parked)
        original.symlink_to(self.base, target_is_directory=True)
        with output.create("summary.json") as file:
            file.write("private")
        self.assertFalse((self.base / "summary.json").exists())
        self.assertEqual((parked / "summary.json").read_text(), "private")

    def test_same_handle_survives_log_path_replacement(self):
        output = self.output()
        victim = self.base / "victim"
        victim.write_text("sentinel")
        with output.create("shard-0.log") as file:
            file.write("actual")
            file.flush()
            (output.path / "shard-0.log").unlink()
            (output.path / "shard-0.log").symlink_to(victim)
            file.seek(0)
            self.assertEqual(file.read(), "actual")
        self.assertEqual(victim.read_text(), "sentinel")


if __name__ == "__main__":
    unittest.main(verbosity=2)
