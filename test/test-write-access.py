#!/usr/bin/env python3
"""Group/ACL regressions, including permissions BEFORE bytes reach scratch."""
import hashlib
import json
import os
import select
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
WRITER = ROOT / "bin/omarchy-autostart-hypr-write"
OLD = b'o.launch_on_start("old-private-command")\n'
NEW = b'o.launch_on_start("new-private-command")\n'
CONCURRENT = b'o.launch_on_start("concurrent-restricted-secret")\n'

WRAPPER = r'''
import json, os, pathlib, subprocess, sys
tool = pathlib.Path(sys.argv[0]).name
args = sys.argv[1:]
mode = os.environ.get("TEST_FAULT", "")
dest = pathlib.Path(args[-1])
def restrict_original():
    original = pathlib.Path(os.environ["TEST_ORIGINAL"])
    original.chmod(0o600)
    original.write_bytes(b'o.launch_on_start("concurrent-restricted-secret")\n')
def candidate_audit(path, phase):
    p = pathlib.Path(path)
    acl = subprocess.check_output(["/usr/bin/getfacl", "-acEnp", str(p)], text=True)
    parent_acl = subprocess.check_output(["/usr/bin/getfacl", "-acEnp", str(p.parent)], text=True)
    with open(os.environ["TEST_AUDIT"], "a") as out:
        out.write(json.dumps({"tool":"candidate-audit", "phase":phase, "path":str(p),
            "mode":p.stat().st_mode & 0o7777, "parent_mode":p.parent.stat().st_mode & 0o7777,
            "acl":acl, "parent_acl":parent_acl, "bytes":p.read_text()}) + "\n")
if tool == "sha256sum" and mode == "restrict-before-hash" and str(dest).startswith("/proc/"):
    restrict_original()
if tool == "head":
    if mode == "restrict-during-snapshot" and str(dest).startswith("/proc/"):
        restrict_original()
    with open(os.environ["TEST_AUDIT"], "a") as out:
        out.write(json.dumps({"tool": tool, "args": args,
                              "size": os.fstat(1).st_size,
                              "mode": os.fstat(1).st_mode & 0o777}) + "\n")
    if mode == "snapshot-copy-corrupt" and str(dest).startswith("/proc/"):
        sys.stdout.buffer.write(b'o.launch_on_start("concurrent-restricted-secret")\n')
        sys.exit(0)
    if str(dest) == "-":
        path = os.readlink("/proc/self/fd/1")
        candidate_audit(path, "before-input")
        if mode == "restrict-at-input":
            pathlib.Path(os.environ["TEST_ORIGINAL"]).chmod(0o600)
        code = subprocess.call(["/usr/bin/head", *args])
        candidate_audit(path, "after-input")
        if mode == "pause-after-input":
            with open(os.environ["TEST_READY"], "w") as ready:
                ready.write(path + "\n")
            with open(os.environ["TEST_RELEASE"]) as release:
                release.read(1)
        sys.exit(code)
if tool in ("cp", "chgrp", "setfacl"):
    record = {"tool": tool, "args": args, "size": dest.stat().st_size if dest.exists() else -1}
    with open(os.environ["TEST_AUDIT"], "a") as out:
        out.write(json.dumps(record) + "\n")
if tool == "chgrp":
    if mode == "chgrp-fail": sys.exit(1)
    if mode == "chgrp-skip": sys.exit(0)
    if mode == "backup-group-fail" and ".bak." in dest.name: sys.exit(1)
if tool == "setfacl" and mode == "acl-clear-fail":
    sys.exit(1)
if tool == "setfacl" and mode == "candidate-acl-fail" and dest.name.startswith("candidate."):
    sys.exit(1)
if tool == "mv" and "--exchange" in args and mode in ("audit-exchange", "restrict-at-exchange"):
    if mode == "restrict-at-exchange":
        pathlib.Path(os.environ["TEST_ORIGINAL"]).chmod(0o600)
    code = subprocess.call(["/usr/bin/mv", *args], close_fds=False)
    if code == 0:
        candidate_audit(dest, "immediate-after-exchange")
    sys.exit(code)
if tool == "cp" and "--attributes-only" in args:
    if mode == "backup-acl-skip" and ".bak." in dest.name:
        sys.exit(0)
    if dest.name.startswith("candidate."):
        candidate_audit(dest, "before-final-acl")
        if mode == "candidate-acl-fail": sys.exit(1)
        code = subprocess.call(["/usr/bin/cp", *args], close_fds=False)
        candidate_audit(dest, "after-final-acl")
        if mode == "restrict-during-candidate-acl":
            pathlib.Path(os.environ["TEST_ORIGINAL"]).chmod(0o600)
        sys.exit(code)
    if mode == "acl-fail": sys.exit(1)
    if mode == "acl-skip": sys.exit(0)
if tool == "cp" and "--preserve=timestamps" in args and ".bak." in dest.name:
    if mode == "restrict-during-backup":
        restrict_original()
if tool == "cp" and mode == "final-copy-race" and ".smartalb-autostart." in dest.name and dest.name.endswith(".bak"):
    dest.symlink_to(os.environ["TEST_COPY_VICTIM"])
if tool == "getfacl" and mode == "acl-inspection-fail":
    sys.exit(1)
os.execv("/usr/bin/" + tool, [tool, *args])
'''


@unittest.skipIf(os.geteuid() == 0, "writer deliberately refuses root; run as an ordinary user")
class AccessTests(unittest.TestCase):
    def setUp(self):
        for tool in ("getfacl", "setfacl", "chgrp"):
            self.assertTrue(shutil.which(tool), f"{tool} required")
        self.tmp = tempfile.TemporaryDirectory(
            prefix="autostart-access-",
            dir="/tmp/opencode" if Path("/tmp/opencode").is_dir() else None)
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        self.env = {"PATH": "/usr/bin:/bin", "LC_ALL": "C.UTF-8"}
        for key in ("HOME", "XDG_CONFIG_HOME", "XDG_STATE_HOME", "XDG_DATA_HOME",
                    "XDG_DATA_DIRS", "XDG_RUNTIME_DIR", "XDG_CACHE_HOME", "TMPDIR"):
            directory = self.base / key.lower()
            directory.mkdir(mode=0o700)
            self.env[key] = str(directory)
        self.hypr = Path(self.env["XDG_CONFIG_HOME"]) / "hypr"
        self.hypr.mkdir(mode=0o750)
        self.target = self.hypr / "autostart.lua"
        self.target.write_bytes(OLD)
        self.target.chmod(0o640)
        self.audit = self.base / "audit.jsonl"
        self.env["TEST_AUDIT"] = str(self.audit)
        self.env["TEST_ORIGINAL"] = str(self.target)
        self.writer = self.base / "writer"
        source = WRITER.read_text()
        for tool in ("cp", "chgrp", "getfacl", "setfacl", "head", "sha256sum", "mv"):
            wrapper = self.base / tool
            wrapper.write_text(f"#!{sys.executable}\n" + WRAPPER)
            wrapper.chmod(0o700)
            source = source.replace(
                f"readonly {tool.upper()}=/usr/bin/{tool}",
                f"readonly {tool.upper()}={wrapper}")
        self.writer.write_text(source)
        self.writer.chmod(0o700)

    def acl(self, path, *spec):
        subprocess.run(["/usr/bin/setfacl", *spec, "--", str(path)], check=True,
                       capture_output=True)

    def metadata(self, path):
        info = path.stat()
        acl = subprocess.check_output(
            ["/usr/bin/getfacl", "-acEnp", "--", str(path)], text=True)
        return (info.st_uid, info.st_gid, stat.S_IMODE(info.st_mode), acl)

    def write(self, fault="", fingerprint=True):
        argv = [str(self.writer), "write", "--expect-mtime", str(int(self.target.stat().st_mtime))]
        if fingerprint:
            argv += ["--expect-sha256", hashlib.sha256(self.target.read_bytes()).hexdigest()]
        result = subprocess.run(
            argv,
            input=NEW, env={**self.env, "TEST_FAULT": fault},
            capture_output=True, timeout=15)
        self.assertEqual(result.returncode, 0, result.stderr.decode())
        return json.loads(result.stdout)

    def custom_group(self):
        groups = [gid for gid in os.getgroups() if gid != os.getgid()]
        if not groups:
            self.skipTest("a supplementary group is required for custom-group coverage")
        os.chown(self.target, -1, groups[0])

    def inherited_acl(self):
        # A newly created file inherits a readable named entry, masked off by
        # mktemp's 0600. A mode-only chmod to 0640 would unmask that entry.
        self.acl(self.hypr, "-m",
                 "d:u::rwx,d:u:65534:r-x,d:g::r-x,d:m::r-x,d:o::---")

    def assert_success(self, before):
        result = self.write()
        self.assertTrue(result["ok"], result)
        self.assertEqual(self.target.read_bytes(), NEW)
        published = self.metadata(self.target)
        self.assertEqual(published[0], before[0])
        self.assertEqual(published[2], 0o600)
        self.assertEqual(published[3].strip(), "user::rw-\ngroup::---\nother::---")
        self.assertEqual(result["access"], "owner-only")
        backup = Path(result["backup"])
        self.assertEqual(backup.read_bytes(), OLD)
        self.assertEqual(self.metadata(backup), before)
        self.assertEqual(list(self.hypr.glob(".autostart.lua.*")), [])
        return backup

    def assert_refused(self, fault, before_content=False):
        before = self.metadata(self.target)
        result = self.write(fault)
        self.assertFalse(result["ok"], result)
        self.assertEqual(self.target.read_bytes(), OLD)
        self.assertEqual(self.metadata(self.target), before)
        self.assertEqual(list(self.hypr.glob(".autostart.lua.*")), [])
        self.assertEqual(list(self.hypr.glob("*.bak")), [])
        if before_content and self.audit.exists():
            records = [json.loads(line) for line in self.audit.read_text().splitlines()]
            self.assertFalse(any(r["tool"] == "head" and r["args"][-1] == "-"
                                 for r in records),
                             "candidate bytes were read before permissions were verified")

    def test_backup_permissions_and_timestamp_preserved(self):
        before = self.metadata(self.target)
        mtime = self.target.stat().st_mtime_ns
        backup = self.assert_success(before)
        self.assertEqual(backup.stat().st_mtime_ns, mtime)

    def test_custom_backup_group_preserved_and_replacement_private(self):
        self.custom_group()
        self.assert_success(self.metadata(self.target))

    def test_backup_named_user_denial_and_group_acl_preserved(self):
        self.acl(self.target, "-m", "u:65534:---,g:65534:r--,m::r--")
        self.assert_success(self.metadata(self.target))

    def test_inherited_acl_is_removed_when_source_has_base_acl(self):
        self.inherited_acl()
        self.assert_success(self.metadata(self.target))

    def test_source_acl_replaces_different_backup_inherited_acl(self):
        self.inherited_acl()
        self.acl(self.target, "-m", "u:65534:---,g:65534:r--,m::r--")
        self.assert_success(self.metadata(self.target))

    def test_setgid_directory_does_not_change_backup_source_group(self):
        groups = [gid for gid in os.getgroups() if gid != os.getgid()]
        if not groups:
            self.skipTest("supplementary group required for setgid-directory coverage")
        os.chown(self.hypr, -1, groups[0])
        self.hypr.chmod(0o2750)
        self.inherited_acl()
        self.assert_success(self.metadata(self.target))

    def test_backup_setup_is_empty_and_candidate_setup_is_confined(self):
        self.inherited_acl()
        self.acl(self.target, "-m", "u:65534:---,m::r--")
        self.assert_success(self.metadata(self.target))
        records = [json.loads(line) for line in self.audit.read_text().splitlines()]
        preparations = [r for r in records if r["tool"] in ("chgrp", "setfacl", "cp")
                        and ".bak." in r["args"][-1] and "--preserve=timestamps" not in r["args"]]
        self.assertEqual(len(preparations), 3, records)
        self.assertTrue(all(r["size"] == 0 for r in preparations), records)
        self.assert_candidate_audits(records)

    def test_group_failure_refuses_before_copying_bytes(self):
        self.assert_refused("chgrp-fail")
        records = [json.loads(line) for line in self.audit.read_text().splitlines()]
        preparations = [r for r in records if r["tool"] in ("chgrp", "setfacl", "cp")
                        and ".bak." in r["args"][-1]]
        self.assertEqual(len(preparations), 2)
        self.assertTrue(all(r["size"] == 0 for r in preparations))

    def test_silent_group_skip_is_detected(self):
        self.custom_group()
        self.assert_refused("chgrp-skip")

    def test_acl_copy_failure_refuses(self):
        self.inherited_acl()
        self.assert_refused("acl-fail")

    def test_backup_acl_verification_is_independent_of_candidate_verification(self):
        self.acl(self.target, "-m", "u:65534:---,g:65534:r--,m::r--")
        self.assert_refused("backup-acl-skip")
        records = [json.loads(line) for line in self.audit.read_text().splitlines()]
        self.assertFalse(any(r["tool"] == "cp" and "--preserve=timestamps" in r["args"]
                             for r in records),
                         "backup bytes reached a scratch file before its ACL was verified")

    def test_inherited_acl_clear_failure_refuses_before_copying_bytes(self):
        self.inherited_acl()
        self.assert_refused("acl-clear-fail")
        records = [json.loads(line) for line in self.audit.read_text().splitlines()]
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0]["size"], 0)

    def test_silent_acl_skip_is_detected(self):
        self.inherited_acl()
        self.assert_refused("acl-skip")

    def test_acl_inspection_failure_refuses(self):
        self.assert_refused("acl-inspection-fail")

    def test_backup_group_failure_never_publishes(self):
        self.assert_refused("backup-group-fail")
        records = [json.loads(line) for line in self.audit.read_text().splitlines()]
        self.assertEqual(records[-1]["size"], 0)
        self.assertIn(".bak.", records[-1]["args"][-1])

    def assert_no_restricted_bytes_exposed(self):
        for path in self.hypr.iterdir():
            if path.is_file() and CONCURRENT in path.read_bytes():
                self.assertEqual(stat.S_IMODE(path.stat().st_mode) & 0o077, 0,
                                 f"restricted concurrent bytes exposed in {path}")
        self.assertEqual(list(self.hypr.glob(".autostart.lua.*")), [])

    def test_concurrent_restriction_at_backup_copy_never_leaks_new_bytes(self):
        result = self.write("restrict-during-backup")
        self.assertFalse(result["ok"], result)
        self.assertEqual(result["error"], "stale")
        self.assertEqual(self.target.read_bytes(), CONCURRENT)
        backups = list(self.hypr.glob("*.bak"))
        self.assertEqual(len(backups), 1)
        self.assertEqual(backups[0].read_bytes(), OLD)
        self.assert_no_restricted_bytes_exposed()

    def test_concurrent_restriction_during_snapshot_stays_private_and_refuses(self):
        result = self.write("restrict-during-snapshot")
        self.assertFalse(result["ok"], result)
        self.assertEqual(result["error"], "stale")
        records = [json.loads(line) for line in self.audit.read_text().splitlines()]
        capture = [r for r in records if r["tool"] == "head" and r["args"][-1] != "-"]
        self.assertEqual(len(capture), 1)
        self.assertEqual(capture[0]["mode"], 0o600)
        self.assertEqual(list(self.hypr.glob("*.bak")), [])
        self.assert_no_restricted_bytes_exposed()

    def test_legacy_call_cannot_mix_old_access_with_new_initial_hash(self):
        result = self.write("restrict-before-hash", fingerprint=False)
        self.assertFalse(result["ok"], result)
        self.assertEqual(result["error"], "stale")
        self.assertEqual(list(self.hypr.glob("*.bak")), [])
        self.assert_no_restricted_bytes_exposed()

    def test_snapshot_copy_must_match_the_validated_content_hash(self):
        result = self.write("snapshot-copy-corrupt")
        self.assertFalse(result["ok"], result)
        self.assertEqual(result["error"], "stale")
        self.assertEqual(self.target.read_bytes(), OLD)
        self.assertEqual(list(self.hypr.glob("*.bak")), [])
        self.assert_no_restricted_bytes_exposed()

    def assert_candidate_audits(self, records):
        events = [r for r in records if r["tool"] == "candidate-audit"]
        self.assertTrue(events, records)
        for event in events:
            # Exact ACL, not merely a mode mask hiding inherited named grants.
            if event["phase"] in ("before-input", "after-input", "before-final-acl"):
                self.assertEqual(event["mode"], 0o600, event)
                self.assertEqual(event["acl"].strip(), "user::rw-\ngroup::---\nother::---", event)
            if event["phase"] != "immediate-after-exchange":
                self.assertEqual(event["parent_mode"], 0o700, event)
                self.assertEqual(event["parent_acl"].strip(), "user::rwx\ngroup::---\nother::---", event)
        return events

    def test_candidate_remains_private_when_original_restricted_at_input(self):
        self.inherited_acl()
        self.acl(self.target, "-m", "u:65534:r--,m::r--")
        result = self.write("restrict-at-input")
        self.assertFalse(result["ok"], result)
        self.assertEqual(result["error"], "stale")
        events = self.assert_candidate_audits(
            [json.loads(line) for line in self.audit.read_text().splitlines()])
        self.assertEqual(events[-1]["bytes"].encode(), NEW)
        self.assertFalse(any(r["phase"] == "after-final-acl" for r in events))
        self.assertEqual(self.target.read_bytes(), OLD)
        self.assertEqual(list(self.hypr.glob(".autostart.lua.*")), [])

    def test_paused_populated_candidate_is_private_before_concurrent_restriction(self):
        self.inherited_acl()
        self.acl(self.target, "-m", "u:65534:r--,m::r--")
        ready, release = self.base / "ready", self.base / "release"
        for path in (ready, release):
            os.mkfifo(path, 0o600)
        ready_fd = os.open(ready, os.O_RDWR | os.O_NONBLOCK)
        release_fd = os.open(release, os.O_RDWR | os.O_NONBLOCK)
        process = subprocess.Popen(
            [str(self.writer), "write", "--expect-mtime", str(int(self.target.stat().st_mtime)),
             "--expect-sha256", hashlib.sha256(OLD).hexdigest()],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            env={**self.env, "TEST_FAULT": "pause-after-input",
                 "TEST_READY": str(ready), "TEST_RELEASE": str(release)})
        try:
            process.stdin.write(NEW)
            process.stdin.close()
            process.stdin = None
            self.assertTrue(select.select([ready_fd], [], [], 10)[0], "candidate never reached pause")
            candidate = Path(os.read(ready_fd, 4096).decode().strip())
            self.assertEqual(candidate.read_bytes(), NEW)
            self.assertEqual(candidate.stat().st_mode & 0o7777, 0o600)
            self.assertEqual(candidate.parent.stat().st_mode & 0o7777, 0o700)
            self.assertEqual(self.metadata(candidate)[3].strip(), "user::rw-\ngroup::---\nother::---")
            self.target.chmod(0o600)
            os.write(release_fd, b"x")
            stdout, stderr = process.communicate(timeout=10)
            self.assertEqual(process.returncode, 0, stderr)
            result = json.loads(stdout)
            self.assertFalse(result["ok"], result)
            self.assertEqual(result["error"], "stale")
            self.assertEqual(self.target.read_bytes(), OLD)
            self.assertEqual(list(self.hypr.glob(".autostart.lua.*")), [])
        finally:
            os.write(release_fd, b"x")
            os.close(ready_fd)
            os.close(release_fd)
            if process.poll() is None:
                process.kill()
                process.communicate()

    def test_publication_is_private_before_recovery_after_last_instant_restriction(self):
        self.inherited_acl()
        self.acl(self.target, "-m", "u:65534:r--,m::r--")
        result = self.write("restrict-at-exchange")
        self.assertTrue(result["ok"], result)
        self.assertTrue(result["rescued"], result)
        events = self.assert_candidate_audits(
            [json.loads(line) for line in self.audit.read_text().splitlines()])
        final = next(r for r in events if r["phase"] == "immediate-after-exchange")
        self.assertEqual(final["mode"], 0o600)
        self.assertEqual(final["acl"].strip(), "user::rw-\ngroup::---\nother::---")
        self.assertEqual(final["bytes"].encode(), NEW)
        self.assertEqual(self.target.read_bytes(), NEW)
        self.assertEqual(list(self.hypr.glob(".autostart.lua.*")), [])

    def test_candidate_acl_setup_failure_removes_private_directory(self):
        result = self.write("candidate-acl-fail")
        self.assertFalse(result["ok"], result)
        self.assertEqual(self.target.read_bytes(), OLD)
        self.assertEqual(list(self.hypr.glob(".autostart.lua.*")), [])
        records = [json.loads(line) for line in self.audit.read_text().splitlines()]
        self.assertFalse(any(r["tool"] == "head" and r["args"][-1] == "-" for r in records))

    def test_ordinary_publication_never_restores_broad_acl(self):
        self.acl(self.target, "-m", "u:65534:r--,m::r--")
        result = self.write("audit-exchange")
        self.assertTrue(result["ok"], result)
        records = [json.loads(line) for line in self.audit.read_text().splitlines()]
        event = next(r for r in records if r["tool"] == "candidate-audit"
                     and r["phase"] == "immediate-after-exchange")
        self.assertEqual(event["mode"], 0o600)
        self.assertEqual(event["acl"].strip(), "user::rw-\ngroup::---\nother::---")
        self.assertEqual(self.metadata(self.target)[2], 0o600)


if __name__ == "__main__":
    unittest.main(verbosity=2)
