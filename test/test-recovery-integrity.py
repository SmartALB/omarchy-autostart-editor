#!/usr/bin/env python3
"""Recovery data integrity, signal windows, no-clobber publication and history."""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import unittest

spec = importlib.util.spec_from_file_location("access_tests", Path(__file__).with_name("test-write-access.py"))
access = importlib.util.module_from_spec(spec)
spec.loader.exec_module(access)
INTERVENING = b'o.launch_on_start("unique-intervening-version")\n'
CANARY = b"other-writer-unique-recovery\n"

WRAPPER = r'''
import os, pathlib, signal, subprocess, sys
args=sys.argv[1:]
tool=pathlib.Path(sys.argv[0]).name.split("-")[0]
mode=os.environ.get("RECOVERY_FAULT","")
if tool=="sha256sum":
    phase=pathlib.Path(os.environ["RECOVERY_PHASE"])
    if mode=="late-open-fd" and phase.exists() and args[-1]==phase.read_text():
        digest=subprocess.check_output(["/usr/bin/sha256sum",*args],close_fds=False)
        with open(os.environ["RECOVERY_REQUEST"],"wb",buffering=0) as request: request.write(b"go")
        with open(os.environ["RECOVERY_ACK"],"rb",buffering=0) as ack: ack.read(1)
        sys.stdout.buffer.write(digest)
        sys.exit(0)
    os.execv(os.environ["RECOVERY_REAL_SHA"],["sha256sum",*args])
if tool=="mv" and "--exchange" in args and mode=="late-open-fd":
    target=pathlib.Path(args[-1])
    fd=os.open(target,os.O_WRONLY)
    subprocess.run(["/usr/bin/mv",*args],check=True,close_fds=False)
    pathlib.Path(os.environ["RECOVERY_PHASE"]).write_text(args[-2])
    pid=os.fork()
    if pid==0:
        signal.alarm(5)  # a mutation must not leave a blocked helper behind
        with open(os.environ["RECOVERY_REQUEST"],"rb",buffering=0) as request: request.read(1)
        content=b'o.launch_on_start("unique-intervening-version")\n'
        os.ftruncate(fd,0)
        os.write(fd,content)
        os.close(fd)
        with open(os.environ["RECOVERY_ACK"],"wb",buffering=0) as ack: ack.write(b"ok")
        os._exit(0)
    os.close(fd)
    sys.exit(0)
if tool=="mv" and "--exchange" in args and mode=="restrict-at-exchange":
    pathlib.Path(args[-1]).chmod(0o600)
if tool=="mv" and "--exchange" in args and mode in ("same-mtime","signal-after-exchange","rescue-collision"):
    target=pathlib.Path(args[-1])
    old=target.stat()
    content=b'o.launch_on_start("unique-intervening-version")\n'
    if mode=="signal-after-exchange":
        replacement=target.parent/"editor-replacement"
        replacement.write_bytes(content)
        replacement.chmod(0o600)
        replacement.replace(target)
    else:
        target.write_bytes(content)
        os.utime(target,ns=(old.st_atime_ns,old.st_mtime_ns))
    subprocess.run(["/usr/bin/mv",*args],check=True,close_fds=False)
    if mode=="signal-after-exchange":
        os.kill(os.getppid(),signal.SIGTERM)
    sys.exit(0)
if tool=="ln":
    if mode=="link-fail": sys.exit(1)
    destination=pathlib.Path(args[-1])
    collision=(mode=="backup-collision" and ".smartalb-autostart." in destination.name
               or mode=="rescue-collision" and ".smartalb-autostart-rescued." in destination.name)
    marker=pathlib.Path(os.environ["RECOVERY_MARKER"])
    if collision and not marker.exists():
        fd=os.open(destination,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
        os.write(fd,b"other-writer-unique-recovery\n")
        os.close(fd)
        marker.write_text(str(destination))
os.execv(os.environ["RECOVERY_REAL_MV"] if tool == "mv" else "/usr/bin/"+tool,[tool,*args])
'''


class RecoveryTests(access.AccessTests):
    def setUp(self):
        super().setUp()
        text = self.writer.read_text()
        for tool in ("mv", "ln", "sha256sum"):
            wrapper = self.base / (tool + "-recovery")
            wrapper.write_text(f"#!{sys.executable}\n" + WRAPPER)
            wrapper.chmod(0o700)
            old_path = self.base / tool if tool in ("sha256sum", "mv") else Path("/usr/bin") / tool
            text = text.replace(f"readonly {tool.upper()}={old_path}",
                                f"readonly {tool.upper()}={wrapper}")
        self.writer.write_text(text)
        self.env["RECOVERY_MARKER"] = str(self.base / "collision")
        self.env["RECOVERY_REAL_SHA"] = str(self.base / "sha256sum")
        self.env["RECOVERY_REAL_MV"] = str(self.base / "mv")
        self.env["RECOVERY_PHASE"] = str(self.base / "post-exchange")
        for kind in ("REQUEST", "ACK"):
            path = self.base / kind.lower()
            os.mkfifo(path, 0o600)
            self.env["RECOVERY_" + kind] = str(path)

    def test_same_inode_and_restored_mtime_still_rescues_changed_bytes(self):
        self.env["RECOVERY_FAULT"] = "same-mtime"
        result = self.write()
        self.assertTrue(result["ok"], result)
        self.assertTrue(result["rescued"])
        self.assertEqual(Path(result["rescued"]).read_bytes(), INTERVENING)
        self.assertEqual(self.target.read_bytes(), access.NEW)

    def test_signal_after_exchange_never_deletes_displaced_version(self):
        self.env["RECOVERY_FAULT"] = "signal-after-exchange"
        result = subprocess.run(
            [str(self.writer), "write", "--expect-mtime", str(int(self.target.stat().st_mtime)),
             "--expect-sha256", hashlib.sha256(self.target.read_bytes()).hexdigest()],
            input=access.NEW, env=self.env, capture_output=True, timeout=15)
        self.assertEqual(result.returncode, -signal.SIGTERM)
        self.assertEqual(self.target.read_bytes(), access.NEW)
        survivors = [p for p in self.hypr.rglob("*") if p.is_file() and p.read_bytes() == INTERVENING]
        self.assertEqual(len(survivors), 1)
        self.assertIn(str(survivors[0]).encode(), result.stderr)

    def test_write_through_preexisting_fd_after_hash_still_survives(self):
        self.env["RECOVERY_FAULT"] = "late-open-fd"
        result = self.write()
        self.assertTrue(result["ok"], result)
        self.assertTrue(result["displaced"])
        self.assertEqual(Path(result["displaced"]).read_bytes(), INTERVENING)
        self.assertEqual(self.target.read_bytes(), access.NEW)

    def test_concurrent_access_restriction_is_retained_and_candidate_narrowed(self):
        self.env["RECOVERY_FAULT"] = "restrict-at-exchange"
        result = self.write()
        self.assertTrue(result["ok"], result)
        self.assertTrue(result["rescued"])
        self.assertEqual(Path(result["rescued"]).stat().st_mode & 0o777, 0o600)
        self.assertEqual(self.target.stat().st_mode & 0o777, 0o600)
        self.assertEqual(self.target.read_bytes(), access.NEW)

    def test_colliding_backup_name_preserves_both_states(self):
        self.env["RECOVERY_FAULT"] = "backup-collision"
        result = self.write()
        self.assertTrue(result["ok"], result)
        collision = Path((self.base / "collision").read_text())
        self.assertEqual(collision.read_bytes(), CANARY)
        self.assertNotEqual(collision, Path(result["backup"]))
        self.assertEqual(Path(result["backup"]).read_bytes(), access.OLD)

    def test_final_backup_publication_never_writes_through_racing_link(self):
        victim = self.base / "copy-victim"
        victim.write_bytes(CANARY)
        self.env["TEST_FAULT"] = "final-copy-race"
        self.env["TEST_COPY_VICTIM"] = str(victim)
        # AccessTests.write normally sets TEST_FAULT itself.
        result = self.write("final-copy-race")
        self.assertTrue(result["ok"], result)
        self.assertEqual(victim.read_bytes(), CANARY)
        self.assertEqual(Path(result["backup"]).read_bytes(), access.OLD)

    def test_colliding_rescue_name_preserves_both_versions(self):
        self.env["RECOVERY_FAULT"] = "rescue-collision"
        result = self.write()
        self.assertTrue(result["ok"], result)
        collision = Path((self.base / "collision").read_text())
        self.assertEqual(collision.read_bytes(), CANARY)
        self.assertNotEqual(collision, Path(result["rescued"]))
        self.assertEqual(Path(result["rescued"]).read_bytes(), INTERVENING)

    def test_unavailable_atomic_recovery_publication_refuses_before_exchange(self):
        self.env["RECOVERY_FAULT"] = "link-fail"
        self.assert_refused("")

    def test_failed_saves_keep_distinct_history_without_duplicate_growth(self):
        history = []
        for i in range(1, 6):
            path = self.hypr / f"autostart.lua.smartalb-autostart.20261101-00000{i}.bak"
            path.write_bytes(f"distinct-history-{i}\n".encode())
            history.append(path)
        self.env["OMARCHY_AUTOSTART_NO_EXCHANGE"] = "1"
        for i in range(1, 7):
            self.env["OMARCHY_AUTOSTART_STAMP"] = f"20261201-00000{i}"
            result = self.write()
            self.assertFalse(result["ok"])
            self.assertEqual(result["error"], "no-atomic-exchange")
        self.assertTrue(all(path.exists() for path in history))
        self.assertEqual(len(list(self.hypr.glob("*.bak"))), 6)
        self.assertEqual(self.target.read_bytes(), access.OLD)

    def test_collision_suffix_sort_keeps_newer_snapshot(self):
        stamps = ["20261201-000001"] * 2 + [f"20261201-00000{i}" for i in range(2, 6)]
        for i, stamp in enumerate(stamps):
            self.env["OMARCHY_AUTOSTART_STAMP"] = stamp
            result = self.write()
            self.assertTrue(result["ok"], result)
            # Each next write backs up a unique current state.
            self.target.write_bytes(f'o.launch_on_start("state-{i}")\n'.encode())
        self.assertFalse((self.hypr / "autostart.lua.smartalb-autostart.20261201-000001.bak").exists())
        self.assertTrue((self.hypr / "autostart.lua.smartalb-autostart.20261201-000001-2.bak").exists())

    def test_numeric_suffixes_above_nine_and_pruned_names_are_monotonic(self):
        self.env["OMARCHY_AUTOSTART_STAMP"] = "20261201-000001"
        for i in range(12):
            result = self.write()
            self.assertTrue(result["ok"], result)
            self.target.write_bytes(f'o.launch_on_start("state-{i}")\n'.encode())
        names = {path.name for path in self.hypr.glob("autostart.lua.smartalb-autostart.*.bak")}
        expected = {f"autostart.lua.smartalb-autostart.20261201-000001-{i}.bak" for i in range(8, 13)}
        self.assertEqual(names, expected)


if __name__ == "__main__":
    unittest.main(verbosity=2)
