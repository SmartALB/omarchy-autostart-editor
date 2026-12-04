#!/usr/bin/env python3
"""Run real Panel.qml draft/read/save functions headless, with I/O stubbed."""
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

root = Path(__file__).resolve().parents[1]
source = subprocess.check_output(
    ["awk", "-f", str(root / "test/strip-comments.awk"), str(root / "Panel.qml")],
    text=True,
)


def extract(name):
    match = re.search(r"\bfunction\s+" + re.escape(name) + r"\s*\([^)]*\)\s*\{", source)
    if not match:
        raise RuntimeError(f"missing Panel.qml function {name}")
    depth, quote, escape = 1, "", False
    for i in range(match.end(), len(source)):
        char = source[i]
        if quote:
            if escape:
                escape = False
            elif char == "\\":
                escape = True
            elif char == quote:
                quote = ""
        elif char in "\"'`":
            quote = char
        elif char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if not depth:
                return f"root.{name} = " + source[match.start():i + 1]
    raise RuntimeError(f"unbalanced Panel.qml function {name}")


def main():
    transactions = "--transactions" in sys.argv
    names = ("readHypr", "pumpHyprRead", "reload", "autostartCloseEditor", "autostartEdit",
             "autostartChange", "autostartOperation", "keyboardText")
    if transactions:
        names += ("settleHyprRead", "captureRemove", "autostartRemoveCaptured",
                  "settleAutostartWrite", "startAppsRead", "settleAppsRead", "reportAppsProblem")
    functions = "\n".join(extract(name) for name in names)
    template = (root / ("test/transaction-regression.qml" if transactions
                       else "test/draft-regression.qml")).read_text()
    if template.count("// PANEL_FUNCTIONS") != 1:
        sys.exit("harness has no unique function insertion point")
    with tempfile.TemporaryDirectory(
        prefix="autostart-draft-",
        dir="/tmp/opencode" if Path("/tmp/opencode").is_dir() else None,
    ) as name:
        sandbox = Path(name)
        shutil.copy2(root / "Model.js", sandbox / "Model.js")
        harness = sandbox / "draft.qml"
        harness.write_text(template.replace("// PANEL_FUNCTIONS", functions))
        env = {**os.environ, "QT_QPA_PLATFORM": "offscreen", "QT_FORCE_STDERR_LOGGING": "1",
               "LC_ALL": "C.UTF-8"}
        for key in ("HOME", "XDG_CONFIG_HOME", "XDG_STATE_HOME", "XDG_DATA_HOME",
                    "XDG_CACHE_HOME", "XDG_RUNTIME_DIR", "TMPDIR"):
            directory = sandbox / key.lower()
            directory.mkdir(mode=0o700)
            env[key] = str(directory)
        result = subprocess.run(
            [os.environ.get("QT6_QML", "/usr/lib/qt6/bin/qml"), str(harness)],
            env=env, text=True, capture_output=True, timeout=30,
        )
        print(result.stdout, end="")
        print(result.stderr, end="", file=sys.stderr)
        if "lifecycle: total=" not in result.stdout + result.stderr:
            sys.exit("harness did not report executed tests")
        return result.returncode


if __name__ == "__main__":
    sys.exit(main())
