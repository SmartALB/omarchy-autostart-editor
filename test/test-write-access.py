#!/usr/bin/env python3
"""Group/ACL regressions, including permissions BEFORE bytes reach scratch."""
import hashlib
import json
import os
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

WRAPPER = r'''
import json, os, pathlib, subprocess, sys
tool = pathlib.Path(sys.argv[0]).name
args = sys.argv[1:]
mode = os.environ.get("TEST_FAULT", "")
dest = pathlib.Path(args[-1])
if tool == "head":
    with open(os.environ["TEST_AUDIT"], "a") as out:
        out.write(json.dumps({"tool": tool, "args": args,
                              "size": os.fstat(1).st_size}) + "\n")
if tool in ("cp", "chgrp", "setfacl"):
    record = {"tool": tool, "args": args, "size": dest.stat().st_size}
    with open(os.environ["TEST_AUDIT"], "a") as out:
        out.write(json.dumps(record) + "\n")
if tool == "chgrp":
    if mode == "chgrp-fail": sys.exit(1)
    if mode == "chgrp-skip": sys.exit(0)
    if mode == "backup-group-fail" and ".bak." in dest.name: sys.exit(1)
if tool == "setfacl" and mode == "acl-clear-fail":
    sys.exit(1)
if tool == "cp" and "--attributes-only" in args:
    if mode == "acl-fail": sys.exit(1)
    if mode == "acl-skip": sys.exit(0)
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
        self.writer = self.base / "writer"
        source = WRITER.read_text()
        for tool in ("cp", "chgrp", "getfacl", "setfacl", "head"):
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

    def write(self, fault=""):
        result = subprocess.run(
            [str(self.writer), "write", "--expect-mtime", str(int(self.target.stat().st_mtime)),
             "--expect-sha256", hashlib.sha256(self.target.read_bytes()).hexdigest()],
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
        self.assertEqual(self.metadata(self.target), before)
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
            self.assertFalse(any(r["tool"] == "head" for r in records),
                             "candidate bytes were read before permissions were verified")

    def test_base_permissions_and_timestamp_preserved(self):
        before = self.metadata(self.target)
        mtime = self.target.stat().st_mtime_ns
        backup = self.assert_success(before)
        self.assertEqual(backup.stat().st_mtime_ns, mtime)

    def test_custom_group_preserved_in_replacement_and_backup(self):
        self.custom_group()
        self.assert_success(self.metadata(self.target))

    def test_named_user_denial_and_group_acl_preserved(self):
        self.acl(self.target, "-m", "u:65534:---,g:65534:r--,m::r--")
        self.assert_success(self.metadata(self.target))

    def test_inherited_acl_is_removed_when_source_has_base_acl(self):
        self.inherited_acl()
        self.assert_success(self.metadata(self.target))

    def test_source_acl_replaces_different_inherited_acl(self):
        self.inherited_acl()
        self.acl(self.target, "-m", "u:65534:---,g:65534:r--,m::r--")
        self.assert_success(self.metadata(self.target))

    def test_setgid_directory_does_not_change_source_group(self):
        groups = [gid for gid in os.getgroups() if gid != os.getgid()]
        if not groups:
            self.skipTest("supplementary group required for setgid-directory coverage")
        os.chown(self.hypr, -1, groups[0])
        self.hypr.chmod(0o2750)
        self.inherited_acl()
        self.assert_success(self.metadata(self.target))

    def test_access_setup_only_runs_on_empty_files(self):
        self.inherited_acl()
        self.acl(self.target, "-m", "u:65534:---,m::r--")
        self.assert_success(self.metadata(self.target))
        records = [json.loads(line) for line in self.audit.read_text().splitlines()]
        preparations = [r for r in records if r["tool"] in ("chgrp", "setfacl")
                        or "--attributes-only" in r["args"]]
        self.assertEqual(len(preparations), 6, records)
        self.assertTrue(all(r["size"] == 0 for r in preparations), records)

    def test_group_failure_refuses_before_copying_bytes(self):
        self.assert_refused("chgrp-fail")
        records = [json.loads(line) for line in self.audit.read_text().splitlines()]
        self.assertEqual(len(records), 2)
        self.assertTrue(all(r["size"] == 0 for r in records))

    def test_silent_group_skip_is_detected(self):
        self.custom_group()
        self.assert_refused("chgrp-skip", before_content=True)

    def test_acl_copy_failure_refuses(self):
        self.inherited_acl()
        self.assert_refused("acl-fail")

    def test_inherited_acl_clear_failure_refuses_before_copying_bytes(self):
        self.inherited_acl()
        self.assert_refused("acl-clear-fail")
        records = [json.loads(line) for line in self.audit.read_text().splitlines()]
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0]["size"], 0)

    def test_silent_acl_skip_is_detected(self):
        self.inherited_acl()
        self.assert_refused("acl-skip", before_content=True)

    def test_acl_inspection_failure_refuses(self):
        self.assert_refused("acl-inspection-fail")

    def test_backup_group_failure_never_publishes(self):
        self.assert_refused("backup-group-fail")
        records = [json.loads(line) for line in self.audit.read_text().splitlines()]
        self.assertEqual(records[-1]["size"], 0)
        self.assertIn(".bak.", records[-1]["args"][-1])


if __name__ == "__main__":
    unittest.main(verbosity=2)
