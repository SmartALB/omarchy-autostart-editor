#!/usr/bin/env python3
"""Exercise the shipped Omarchy dispatcher and plugin guard in real Qt Quick."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import importlib.util

root = Path(__file__).resolve().parents[1]
dispatcher = Path(os.environ.get(
    "OMARCHY_UI", "/usr/share/omarchy/shell/Ui")) / "PanelKeyCatcher.qml"
runner = Path(os.environ.get("QT6_TEST_RUNNER", "/usr/lib/qt6/bin/qmltestrunner"))
if not dispatcher.is_file() or not runner.is_file():
    sys.exit("Qt6 qmltestrunner and Omarchy PanelKeyCatcher.qml are required")

with tempfile.TemporaryDirectory(
    prefix="autostart-activation-",
    dir="/tmp/opencode" if Path("/tmp/opencode").is_dir() else None,
) as name:
    sandbox = Path(name)
    for source in (dispatcher, root / "ActivationKeyGuard.qml",
                   root / "Model.js", root / "test/tst_activation.qml"):
        shutil.copy2(source, sandbox / source.name)
    spec = importlib.util.spec_from_file_location("panel_extract", root / "test/run-draft-tests.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    functions = []
    for function in ("captureRemove", "autostartRemoveCaptured", "autostartOperation", "restorePickerFocus"):
        text = module.extract(function)
        functions.append(text.split(" = ", 1)[1])
    fixture = sandbox / "tst_activation.qml"
    fixture.write_text(fixture.read_text().replace("// PANEL_POINTER_FUNCTIONS", "\n".join(functions)))
    env = {**os.environ, "QT_QPA_PLATFORM": "offscreen", "QT_QUICK_BACKEND": "software"}
    for key in ("HOME", "XDG_CONFIG_HOME", "XDG_STATE_HOME", "XDG_DATA_HOME",
                "XDG_CACHE_HOME", "XDG_RUNTIME_DIR", "TMPDIR"):
        directory = sandbox / key.lower()
        directory.mkdir(mode=0o700)
        env[key] = str(directory)
    result = subprocess.run(
        [str(runner), "-input", str(sandbox), "-o", "-,txt"],
        env=env, capture_output=True, text=True, timeout=60,
    )
    print(result.stdout, end="")
    print(result.stderr, end="", file=sys.stderr)
    if "FreshKeyboardActivation" not in result.stdout or "Totals:" not in result.stdout:
        sys.exit("Qt activation test runner produced no test results")
    sys.exit(result.returncode)
