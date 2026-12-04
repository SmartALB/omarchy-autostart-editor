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

ROOT = Path(__file__).resolve().parents[1]
OMIT = {".git", "node_modules", "__pycache__"}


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
    directory = Path(os.environ.get("MUTATION_LOG_DIR", "/tmp/opencode/autostart-release-mutations"))
    directory.mkdir(parents=True, exist_ok=True)

    def run(index):
        subset = names[index::jobs]
        escape = lambda value: re.sub(r"([\\.^$*+?{}\[\]()|])", r"\\\1", value)
        pattern = "^(" + "|".join(escape(name) for name in subset) + ")$"
        with tempfile.TemporaryDirectory(
            prefix=f"autostart-mut-{index}-",
            dir="/tmp/opencode" if Path("/tmp/opencode").is_dir() else None,
        ) as temporary:
            tree = Path(temporary) / "source"
            shutil.copytree(ROOT, tree, ignore=shutil.ignore_patterns(*OMIT))
            if fingerprint(tree) != expected_source:
                raise RuntimeError("working tree changed while creating mutation copies; rerun")
            with (directory / f"shard-{index}.log").open("w") as log:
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
            text = (directory / f"shard-{index}.log").read_text()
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
    (directory / "summary.json").write_text(json.dumps(summary, indent=2))
    print("Aggregate mutation gate: " + json.dumps(summary), flush=True)
    good = unchanged and summary["total"] == len(names) and all(
        r["returncode"] == 0 and r["total"] == r["expected"] and r["failed"] == 0
        for r in reports)
    return 0 if good else 1


if __name__ == "__main__":
    sys.exit(main())
