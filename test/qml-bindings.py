#!/usr/bin/env python3
"""Full-file QML parse diagnostics and duplicate per-object binding gate.

Does not pretend to instantiate Quickshell in a plain Qt engine. Import/type
warnings require the shell runtime; syntax errors and duplicate handlers do not.
"""
import json
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]


def unquoted(source):
    # Keep newlines/offsets and structural braces outside quoted JS/QML text.
    pattern = r'//[^\n]*|/\*[\s\S]*?\*/|"(?:\\[\s\S]|[^"\\])*"|\'(?:\\[\s\S]|[^\'\\])*\'|`(?:\\[\s\S]|[^`\\])*`'
    return re.sub(pattern, lambda m: "".join("\n" if c == "\n" else " " for c in m[0]), source)


def duplicates(source):
    stack, failures = [], []
    for number, line in enumerate(unquoted(source).splitlines(), 1):
        if stack and stack[-1]["qml"]:
            match = re.match(r"\s*(?:(?:readonly|required)\s+)?property\s+\S+\s+(\w+)\s*:", line)
            if not match:
                match = re.match(r"\s*([A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*)\s*:", line)
            if match:
                key = match[1]
                if key in stack[-1]["bindings"]:
                    failures.append(f"line {number}: duplicate binding {key}")
                stack[-1]["bindings"].add(key)
        for index, char in enumerate(line):
            if char == "{":
                qml = re.search(r"\b[A-Z]\w*(?:\.[A-Z]\w*)*\s*$", line[:index]) is not None
                stack.append({"qml": qml, "bindings": set()})
            elif char == "}" and stack:
                stack.pop()
    return failures


def main():
    # This gate's own sensitivity must not depend on available shell imports.
    probe = "Item {\n Component.onDestruction: {}\n Component.onDestruction: {}\n}\n"
    if not duplicates(probe):
        sys.exit("duplicate-binding detector failed its own sensitivity probe")
    files = sorted(ROOT.glob("*.qml"))
    failures = []
    for file in files:
        failures += [f"{file.name}: {error}" for error in duplicates(file.read_text())]
    result = subprocess.run(
        ["/usr/lib/qt6/bin/qmllint", "--ignore-settings", "--json", "-", *map(str, files)],
        capture_output=True, text=True, timeout=30)
    try:
        report = json.loads(result.stdout)
    except ValueError:
        sys.exit("qmllint did not produce parse diagnostics: " + result.stderr)
    if len(report.get("files", [])) != len(files):
        sys.exit("qmllint did not inspect every root QML component")
    for file in report["files"]:
        for warning in file.get("warnings", []):
            if warning.get("type") == "error" or warning.get("id", "").startswith("syntax"):
                failures.append(f"{Path(file['filename']).name}:{warning.get('line')}: {warning['message']}")
    for failure in failures:
        print("FAIL " + failure)
    print(f"QML full-file gate: components={len(files)} failures={len(failures)}")
    if failures:
        return 1
    return subprocess.run([sys.executable, "-B", str(ROOT / "test/test-native-panel.py")],
                          timeout=30).returncode


if __name__ == "__main__":
    sys.exit(main())
