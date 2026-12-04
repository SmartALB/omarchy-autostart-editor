#!/usr/bin/env python3
"""Native Quickshell content-tree load and genuine outer FailedToStart tests.

No live config or desktop window: isolated XDG paths, offscreen platform,
KeyboardPanel replaced by an Item, and all outer executables deliberately absent.
"""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import json

ROOT = Path(__file__).resolve().parents[1]
SHELL = Path(os.environ.get("OMARCHY_SHELL", "/usr/share/omarchy/shell"))
WINDOW_STUB = """import QtQuick
Item {
 property var anchorItem: null
 property var owner: null
 property var bar: null
 property bool open: false
 property Item focusTarget: null
 property real contentWidth: 0
 property real contentHeight: 0
 visible: open
 function fittedContentWidth(value) { return value }
 function fittedContentHeight(value) { return value }
}
"""


def main():
    with tempfile.TemporaryDirectory(
        prefix="autostart-native-", dir="/tmp/opencode" if Path("/tmp/opencode").is_dir() else None,
    ) as name:
        sandbox = Path(name)
        config = sandbox / "shell"
        config.mkdir()
        for folder in ("Commons", "services", "plugins"):
            (config / folder).symlink_to(SHELL / folder, target_is_directory=True)
        shutil.copytree(SHELL / "Ui", config / "Ui")
        (config / "Ui/KeyboardPanel.qml").write_text(WINDOW_STUB)
        plugin = sandbox / "plugin"
        plugin.mkdir()
        for source in [*ROOT.glob("*.qml"), ROOT / "Model.js"]:
            shutil.copy2(source, plugin / source.name)
        runners = plugin / "Runners.qml"
        text = runners.read_text()
        if 'binTimeout: "/usr/bin/timeout"' not in text:
            sys.exit("native FailedToStart fixture could not locate the outer executable")
        runners.write_text(text.replace('binTimeout: "/usr/bin/timeout"',
                                       'binTimeout: "/nonexistent-autostart-test-executable"'))
        fixture = (ROOT / "test/native-panel.qml").read_text().replace(
            '"plugin/Panel.qml"', json.dumps((plugin / "Panel.qml").as_uri()))
        (config / "shell.qml").write_text(fixture)
        env = {"PATH": "/usr/bin:/bin", "LC_ALL": "C.UTF-8",
               "QT_QPA_PLATFORM": "offscreen", "QT_QUICK_BACKEND": "software",
               "QML_DISABLE_DISK_CACHE": "1", "QT_FORCE_STDERR_LOGGING": "1"}
        for key in ("HOME", "XDG_CONFIG_HOME", "XDG_STATE_HOME", "XDG_DATA_HOME",
                    "XDG_CACHE_HOME", "XDG_RUNTIME_DIR", "TMPDIR"):
            path = sandbox / key.lower()
            path.mkdir(mode=0o700)
            env[key] = str(path)
        result = subprocess.run(
            ["/usr/bin/qs", "--no-color", "--no-duplicate", "-p", str(config / "shell.qml")],
            env=env, text=True, capture_output=True, timeout=15)
        output = result.stdout + result.stderr
        if result.returncode or "NATIVE_PANEL_OK:" not in output or "NATIVE_PANEL_FAILED:" in output \
                or any(error in output for error in ("TypeError:", "ReferenceError:", "SyntaxError:")):
            print(output)
            return 1
        print(next(line.strip() for line in output.splitlines() if "NATIVE_PANEL_OK:" in line))
        return 0


if __name__ == "__main__":
    sys.exit(main())
