#!/usr/bin/env bash
# One entry point for every functional suite; --mutations adds the full gate.
set -euo pipefail
cd "$(dirname "$0")/.."
for suite in run-tests.sh run-qml-tests.sh qml-structure.sh runners-shape.sh write-argv.sh; do
    bash "test/$suite"
done
for suite in qml-bindings.py test-install-recovery.py test-write-access.py test-recovery-integrity.py \
             run-activation-tests.py run-draft-tests.py test-clipboard.py test-native-paste.py test-mutation-output.py \
             test-desktop-exec.py; do
    python3 -B "test/$suite"
done
bash test/run-ui-tests.sh
git diff --check
if [[ "${1:-}" == "--mutations" ]]; then
    bash test/mutations.sh
elif [[ $# -ne 0 ]]; then
    echo "usage: $0 [--mutations]" >&2
    exit 2
fi
