#!/usr/bin/env python3
"""Developer installer regressions; every write stays in a temporary sandbox."""
import fcntl
import os
from pathlib import Path
import select
import subprocess
import sys
import tempfile
import unittest
import shutil
import stat

ROOT = Path(__file__).resolve().parents[1]
ID = "smartalb.autostart"

MV_WRAPPER = r'''
import os
from pathlib import Path
import sys

src, dst = map(Path, sys.argv[-2:])
mode = os.environ.get("FAULT", "")
publish = src.name.startswith(".smartalb.autostart.new.")
restore = src.name == "previous"
if publish:
    if mode == "fail-publish":
        sys.exit(1)
    if mode == "fail-restore":
        sys.exit(1)
    if mode == "skip-publish":
        sys.exit(0)  # GNU mv -n can succeed without moving anything.
    if mode == "occupy-dir":
        dst.mkdir()
        (dst / "canary").write_text("do not touch")
    if mode in ("occupy-link", "occupy-dangling"):
        dst.symlink_to(os.environ["LINK_TARGET"])
    if mode == "barrier":
        os.write(int(os.environ["NOTIFY_FD"]), b"ready")
        os.read(int(os.environ["RELEASE_FD"]), 1)
if restore and mode == "fail-restore":
    sys.exit(1)
os.execv("/usr/bin/mv", ["mv", *sys.argv[1:]])
'''


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(
            prefix="autostart-recovery-",
            dir="/tmp/opencode" if Path("/tmp/opencode").is_dir() else None)
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        self.env = {
            "PATH": f"{self.base}/bin:/usr/bin:/bin",
            "HOME": str(self.base / "home"),
            "TMPDIR": str(self.base / "tmp"),
            "LC_ALL": "C.UTF-8",
        }
        for key, name in (
            ("XDG_CONFIG_HOME", "config"), ("XDG_DATA_HOME", "data"),
            ("XDG_STATE_HOME", "state"), ("XDG_RUNTIME_DIR", "run"),
            ("XDG_DATA_DIRS", "data-dirs"),
        ):
            self.env[key] = str(self.base / name)
        for value in self.env.values():
            if value.startswith(str(self.base)) and ":" not in value:
                Path(value).mkdir(parents=True, exist_ok=True)
        self.plugins = Path(self.env["XDG_CONFIG_HOME"]) / "omarchy/plugins"
        self.target = self.plugins / ID
        self.target.mkdir(parents=True)
        (self.target / "previous-marker").write_text("known good")
        wrapper_dir = self.base / "bin"
        wrapper_dir.mkdir()
        wrapper = wrapper_dir / "mv"
        wrapper.write_text(f"#!{sys.executable}\n" + MV_WRAPPER)
        wrapper.chmod(0o755)
        if os.getuid() == 0:
            # Only the installer identity probe is stubbed for root CI;
            # all writes are still confined to the same sandbox.
            identity = wrapper_dir / "id"
            identity.write_text("#!/bin/sh\nprintf '1000\\n'\n")
            identity.chmod(0o755)

    def run_script(self, name="install", fault="", **extra):
        return subprocess.run(
            ["/bin/bash", str(ROOT / name)], env={**self.env, "FAULT": fault, **extra},
            text=True, capture_output=True, timeout=20)

    def recoveries(self):
        return list(self.plugins.glob(f".{ID}.old.*/previous"))

    def assert_previous(self, directory):
        self.assertEqual((directory / "previous-marker").read_text(), "known good")

    def test_publish_failure_restores_exact_target(self):
        result = self.run_script(fault="fail-publish")
        self.assertNotEqual(result.returncode, 0)
        self.assert_previous(self.target)
        self.assertEqual(self.recoveries(), [])
        self.assertIn("put back", result.stderr)

    def test_restore_failure_preserves_and_reports_previous(self):
        result = self.run_script(fault="fail-restore")
        self.assertNotEqual(result.returncode, 0)
        recovery, = self.recoveries()
        self.assert_previous(recovery)
        self.assertIn(str(recovery), result.stderr)
        self.assertFalse(self.target.exists())
        self.assertEqual(list(self.plugins.glob(f".{ID}.new.*")), [])
        # A later uninstall must not destroy the only recoverable copy.
        self.assertEqual(self.run_script("uninstall").returncode, 0)
        self.assert_previous(recovery)

    def test_target_occupied_during_publish_is_not_nested_or_deleted(self):
        result = self.run_script(fault="occupy-dir")
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual((self.target / "canary").read_text(), "do not touch")
        self.assertEqual([p.name for p in self.target.iterdir()], ["canary"])
        recovery, = self.recoveries()
        self.assert_previous(recovery)
        self.assertIn(str(recovery), result.stderr)

    def test_links_appearing_during_publish_are_not_followed(self):
        for mode in ("occupy-link", "occupy-dangling"):
            with self.subTest(mode=mode):
                victim = self.base / mode
                if mode == "occupy-link":
                    victim.mkdir()
                    (victim / "canary").write_text("safe")
                result = self.run_script(fault=mode, LINK_TARGET=str(victim))
                self.assertNotEqual(result.returncode, 0)
                self.assertTrue(self.target.is_symlink())
                self.assertEqual(self.target.readlink(), victim)
                if victim.exists():
                    self.assertEqual([p.name for p in victim.iterdir()], ["canary"])
                recovery, = self.recoveries()
                self.assert_previous(recovery)
                self.target.unlink()
                recovery.rename(self.target)
                recovery.parent.rmdir()

    def test_mv_success_without_rename_is_not_install_success(self):
        result = self.run_script(fault="skip-publish")
        self.assertNotEqual(result.returncode, 0)
        self.assert_previous(self.target)
        self.assertNotIn("Installed to", result.stdout)
        self.assertEqual(self.recoveries(), [])

    def test_uninstall_preserves_all_recovery_and_neighbour_data(self):
        for name in (f".{ID}.old.saved/previous", f".{ID}.new.active", "other.plugin"):
            directory = self.plugins / name
            directory.mkdir(parents=True)
            (directory / "canary").write_text("safe")
        hypr = Path(self.env["XDG_CONFIG_HOME"]) / "hypr"
        hypr.mkdir()
        (hypr / "autostart.lua").write_bytes(b"untouched\xff")
        result = self.run_script("uninstall")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse(self.target.exists())
        for path in self.plugins.rglob("canary"):
            self.assertEqual(path.read_text(), "safe")
        self.assertEqual(len(list(self.plugins.rglob("canary"))), 3)
        self.assertEqual((hypr / "autostart.lua").read_bytes(), b"untouched\xff")
        self.assertEqual(self.run_script("uninstall").returncode, 0)

    def test_preexisting_symlink_is_refused_by_both_scripts(self):
        (self.target / "previous-marker").unlink()
        self.target.rmdir()
        victim = self.base / "absent"
        self.target.symlink_to(victim)
        for script in ("install", "uninstall"):
            result = self.run_script(script)
            self.assertNotEqual(result.returncode, 0)
            self.assertTrue(self.target.is_symlink())
            self.assertFalse(victim.exists())

    def test_successful_upgrade_has_no_recovery_left(self):
        for _ in range(2):
            result = self.run_script()
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertTrue((self.target / "Panel.qml").is_file())
            self.assertFalse((self.target / "previous-marker").exists())
            self.assertEqual(self.recoveries(), [])
            self.assertEqual(list(self.plugins.glob(f".{ID}.new.*")), [])

    def test_relative_source_qml_symlink_is_refused_before_replacement(self):
        source = self.base / "source"
        shutil.copytree(ROOT, source, ignore=shutil.ignore_patterns(".git", "node_modules", "__pycache__"))
        shared = self.base / "shared"
        shared.mkdir()
        shutil.copy2(source / "Panel.qml", shared / "Panel.qml")
        (source / "Panel.qml").unlink()
        (source / "Panel.qml").symlink_to("../shared/Panel.qml")
        result = subprocess.run(["/bin/bash", str(source / "install")], env=self.env,
                                text=True, capture_output=True, timeout=20)
        self.assertNotEqual(result.returncode, 0)
        self.assert_previous(self.target)
        self.assertEqual(self.recoveries(), [])

    def test_helper_symlink_never_changes_external_permissions(self):
        source = self.base / "source"
        shutil.copytree(ROOT, source, ignore=shutil.ignore_patterns(".git", "node_modules", "__pycache__"))
        helper = self.base / "external-helper"
        helper.write_text("#!/bin/sh\nexit 0\n")
        helper.chmod(0o640)
        (source / "bin/omarchy-autostart-apps").unlink()
        (source / "bin/omarchy-autostart-apps").symlink_to(helper)
        result = subprocess.run(["/bin/bash", str(source / "install")], env=self.env,
                                text=True, capture_output=True, timeout=20)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(stat.S_IMODE(helper.stat().st_mode), 0o640)
        self.assert_previous(self.target)

    def test_source_bin_directory_symlink_is_refused(self):
        source = self.base / "source"
        shutil.copytree(ROOT, source, ignore=shutil.ignore_patterns(".git", "node_modules", "__pycache__"))
        external = self.base / "external-bin"
        (source / "bin").rename(external)
        (source / "bin").symlink_to(external)
        result = subprocess.run(["/bin/bash", str(source / "install")], env=self.env,
                                text=True, capture_output=True, timeout=20)
        self.assertNotEqual(result.returncode, 0)
        self.assert_previous(self.target)

    def test_running_installed_source_through_directory_alias_does_not_replace_itself(self):
        shutil.copytree(ROOT, self.target, dirs_exist_ok=True,
                        ignore=shutil.ignore_patterns(".git", "node_modules", "__pycache__"))
        alias = self.base / "installed-alias"
        alias.symlink_to(self.target, target_is_directory=True)
        result = subprocess.run(["/bin/bash", str(alias / "install")], env=self.env,
                                text=True, capture_output=True, timeout=20)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Already in place", result.stdout)
        self.assert_previous(self.target)

    def test_overlapping_operations_wait_for_install_cleanup(self):
        # Stop the first install AFTER parking the old version. The lock must
        # cover both the publish and rollback paths, not just staging.
        for second in ("install", "uninstall"):
            with self.subTest(second=second):
                nr, nw = os.pipe()
                rr, rw = os.pipe()
                processes = []
                try:
                    first = subprocess.Popen(
                        ["/bin/bash", str(ROOT / "install")],
                        env={**self.env, "FAULT": "barrier",
                             "NOTIFY_FD": str(nw), "RELEASE_FD": str(rr)},
                        pass_fds=(nw, rr), stdout=subprocess.PIPE, stderr=subprocess.PIPE)
                    processes.append(first)
                    self.assertTrue(select.select([nr], [], [], 10)[0], "no publish barrier")
                    self.assertEqual(os.read(nr, 5), b"ready")
                    self.assertFalse(self.target.exists())
                    waiting = subprocess.Popen(
                        ["/bin/bash", str(ROOT / second)], env=self.env,
                        stdout=subprocess.PIPE, stderr=subprocess.PIPE)
                    processes.append(waiting)
                    with self.assertRaises(subprocess.TimeoutExpired):
                        waiting.communicate(timeout=0.3)
                    # Check actual flock ownership while the installer pauses.
                    with (self.plugins / ".smartalb-autostart-install.lock").open("a") as lock:
                        with self.assertRaises(BlockingIOError):
                            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    os.write(rw, b"go")
                    for process in processes:
                        out, err = process.communicate(timeout=20)
                        self.assertEqual(process.returncode, 0, (out, err))
                    self.assertEqual(self.target.exists(), second == "install")
                    self.assertEqual(self.recoveries(), [])
                    if not self.target.exists():
                        self.target.mkdir()
                finally:
                    for process in processes:
                        if process.poll() is None:
                            process.kill()
                        process.communicate(timeout=5)
                    for fd in (nr, nw, rr, rw):
                        os.close(fd)


if __name__ == "__main__":
    unittest.main(verbosity=2)
