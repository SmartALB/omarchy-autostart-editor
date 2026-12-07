#!/usr/bin/env python3
"""Full mutation gate in isolated copies, with disjoint aggregate coverage.

Never mutates the working tree. Each shard is deliberately a filtered run;
only the aggregate succeeds when every active registered probe ran and passed.
"""
import concurrent.futures
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import secrets

ROOT = Path(__file__).resolve().parents[1]
OMIT = {".git", "node_modules", "__pycache__"}

class PrivateOutput:
    """Held-directory operations: never truncate or follow an output name.

    MUTATION_LOG_DIR is a pre-existing parent, not a reusable run directory.
    No parent component may be a symlink or writable by unrelated users
    (root-owned sticky shared directories are permitted).
    """
    def __init__(self, parent):
        path = Path(parent).absolute()
        flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
        fd = os.open("/", flags)
        try:
            for part in path.parts[1:]:
                new = os.open(part, flags, dir_fd=fd)
                os.close(fd)
                fd = new
                info = os.fstat(fd)
                shared = info.st_mode & 0o022
                sticky_root = info.st_uid == 0 and info.st_mode & stat.S_ISVTX
                if info.st_uid not in (0, os.geteuid()) or (shared and not sticky_root):
                    raise PermissionError("unsafe mutation output parent: " + str(path))
            for _ in range(100):
                name = "autostart-mutations-" + secrets.token_hex(16)
                try:
                    os.mkdir(name, 0o700, dir_fd=fd)
                    break
                except FileExistsError:
                    continue
            else:
                raise FileExistsError("could not allocate unique mutation output")
            self.fd = os.open(name, flags, dir_fd=fd)
            info = os.fstat(self.fd)
            if info.st_uid != os.geteuid() or stat.S_IMODE(info.st_mode) != 0o700:
                os.close(self.fd)
                raise PermissionError("mutation output directory is not private")
            self.path = path / name
        finally:
            os.close(fd)

    def create(self, name):
        if "/" in name or name in ("", ".", ".."):
            raise ValueError("invalid output name")
        fd = os.open(name, os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_RDWR,
                     0o600, dir_fd=self.fd)
        return os.fdopen(fd, "w+", encoding="utf-8")

    def close(self):
        os.close(self.fd)


def fingerprint(root):
    digest = hashlib.sha256()
    for folder, dirs, files in os.walk(root):
        dirs[:] = sorted(d for d in dirs if d not in OMIT)
        for name in sorted(files):
            path = Path(folder) / name
            if path.is_symlink():
                digest.update(str(path.relative_to(root)).encode() + b":" + os.readlink(path).encode())
            else:
                digest.update(str(path.relative_to(root)).encode())
                digest.update(str(stat.S_IMODE(path.stat().st_mode)).encode())
                digest.update(path.read_bytes())
    return digest.hexdigest()


def registered():
    lines = (ROOT / "test/mutations.sh").read_text().splitlines()
    names, i = [], 0
    while i < len(lines):
        text = lines[i].lstrip()
        i += 1
        if not text.startswith("probe "):
            continue
        while True:
            if text.rstrip().endswith("\\"):
                text = text.rstrip()[:-1] + " " + lines[i].lstrip()
                i += 1
                continue
            try:
                args = shlex.split(text)
                break
            except ValueError:
                text += "\n" + lines[i]
                i += 1
        if len(args) != 5:
            raise RuntimeError(f"unrecognized probe definition: {args}")
        name = args[1]
        preview = (ROOT / "preview.png").is_file()
        if preview and (name.startswith("checklist: the preview obligation")
                        or name.startswith("readme: no image reference")):
            continue
        if not preview and (name.startswith("preview: a file")
                            or name.startswith("readme: the existing screenshot")):
            continue
        names.append(name)
    if not names or len(set(names)) != len(names):
        raise RuntimeError("empty or duplicate probe catalog")
    return names


def main():
    names = registered()
    jobs = min(4, len(names))
    expected_source = fingerprint(ROOT)
    parent = os.environ.get("MUTATION_LOG_DIR", "/tmp/opencode")
    directory = PrivateOutput(parent)
    print("Private mutation output: " + str(directory.path), flush=True)

    def run(index):
        subset = names[index::jobs]
        escape = lambda value: re.sub(r"([\\.^$*+?{}\[\]()|])", r"\\\1", value)
        pattern = "^(" + "|".join(escape(name) for name in subset) + ")$"
        with tempfile.TemporaryDirectory(
            prefix=f"autostart-mut-{index}-",
            dir=directory.path,
        ) as temporary:
            tree = Path(temporary) / "source"
            shutil.copytree(ROOT, tree, symlinks=True, ignore=shutil.ignore_patterns(*OMIT))
            if fingerprint(tree) != expected_source:
                raise RuntimeError("working tree changed while creating mutation copies; rerun")
            with directory.create(f"shard-{index}.log") as log:
                process = subprocess.Popen(
                    ["/bin/bash", "test/mutations.sh"], cwd=tree,
                    env={**os.environ, "PROBE_ONLY": pattern},
                    stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
                try:
                    code = process.wait(timeout=7200)
                except BaseException:
                    os.killpg(process.pid, signal.SIGTERM)
                    try:
                        process.wait(timeout=10)
                    except subprocess.TimeoutExpired:
                        os.killpg(process.pid, signal.SIGKILL)
                        process.wait()
                    raise
                log.flush()
                log.seek(0)
                text = log.read()
            match = re.search(r"mutation probes: total=(\d+) failed=(\d+)", text)
            report = {"shard": index, "expected": len(subset), "returncode": code,
                      "total": int(match[1]) if match else -1,
                      "failed": int(match[2]) if match else -1,
                      "failures": re.findall(r"^FAIL (.+)$", text, re.M)}
            print(json.dumps(report), flush=True)
            return report

    with concurrent.futures.ThreadPoolExecutor(max_workers=jobs) as pool:
        reports = list(pool.map(run, range(jobs)))
    unchanged = fingerprint(ROOT) == expected_source
    summary = {"source_sha256": expected_source, "working_tree_unchanged": unchanged,
               "expected": len(names), "total": sum(r["total"] for r in reports),
               "failed": sum(r["failed"] for r in reports), "shards": reports}
    with directory.create("summary.json") as output:
        output.write(json.dumps(summary, indent=2))
    directory.close()
    print("Aggregate mutation gate: " + json.dumps(summary), flush=True)
    good = unchanged and summary["total"] == len(names) and all(
        r["returncode"] == 0 and r["total"] == r["expected"] and r["failed"] == 0
        for r in reports)
    return 0 if good else 1


if __name__ == "__main__":
    sys.exit(main())
