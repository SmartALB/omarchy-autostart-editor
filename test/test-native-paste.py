#!/usr/bin/env python3
"""Real Qt key/middle-button input and Quickshell Process; no live clipboard."""
import os
import json
from pathlib import Path
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]


def main():
    with tempfile.TemporaryDirectory(prefix="autostart-paste-", dir="/tmp/opencode") as name:
        base = Path(name)
        config, plugin = base / "shell", base / "plugin"
        config.mkdir()
        plugin.mkdir()
        (plugin / "bin").mkdir()
        for folder in ("Ui", "Commons", "services", "plugins"):
            (config / folder).symlink_to(Path("/usr/share/omarchy/shell") / folder, target_is_directory=True)
        for file in ("SafeTextField.qml", "SafeSearchDropdown.qml", "ApplicationPicker.qml", "Runners.qml", "Model.js"):
            shutil.copy2(ROOT / file, plugin / file)
        fake = plugin / "bin/omarchy-autostart-clipboard"
        fake.write_text('''#!/bin/bash
/usr/bin/sleep .15
if [[ "${1:-}" == "--primary" ]]; then
    printf '{"ok":true,"text":"primary"}\\n'
else
    printf '{"ok":true,"text":"pasted $HOME"}\\n'
fi
''')
        shutil.copy2(ROOT / "test/native-paste.qml", plugin / "native-paste.qml")
        (config / "shell.qml").write_text('''import QtQuick
import Quickshell
ShellRoot {
 id: loader
 Component.onCompleted: Qt.callLater(function() {
  var c=Qt.createComponent(%s)
  if(c.status!==Component.Ready || !c.createObject(loader)) {
   console.warn("NATIVE_PASTE_FAILED: "+c.errorString()); Qt.quit()
  }
 })
}
''' % json.dumps((plugin / "native-paste.qml").as_uri()))
        env = {"PATH":"/usr/bin:/bin", "LC_ALL":"C.UTF-8", "QT_QPA_PLATFORM":"offscreen",
               "QT_QUICK_BACKEND":"software", "QML_DISABLE_DISK_CACHE":"1"}
        for key in ("HOME", "XDG_CONFIG_HOME", "XDG_STATE_HOME", "XDG_DATA_HOME",
                    "XDG_CACHE_HOME", "XDG_RUNTIME_DIR", "TMPDIR"):
            folder = base / key.lower()
            folder.mkdir(mode=0o700)
            env[key] = str(folder)
        result = subprocess.run(
            ["/usr/bin/qs", "--no-color", "-p", str(config / "shell.qml")],
            env=env, capture_output=True, text=True, timeout=20)
        output = result.stdout + result.stderr
        print(output)
        return int(result.returncode != 0 or "NATIVE_PASTE_FINISHED" not in output
                   or any(error in output for error in ("NATIVE_PASTE_FAILED", "FAIL!", "TypeError:", "ReferenceError:", "SyntaxError:")))


if __name__ == "__main__":
    raise SystemExit(main())
