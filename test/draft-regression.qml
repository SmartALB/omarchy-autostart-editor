import QtQml
import "Model.js" as Model

// The runner inserts the ACTUAL Panel.qml functions, not a duplicate model.
QtObject {
    Component.onCompleted: {
        var total = 0, failed = 0
        function check(name, condition) {
            total++
            if (!condition) failed++
            console.log((condition ? "ok " : "FAIL ") + name)
        }
        var hashA = "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
        var hashB = "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"
        var original = 'o.launch_on_start("first")\no.launch_on_start("second")\n'
        var shifted = 'o.launch_on_start("inserted")\n' + original
        var writes = [], focusLines = [], starts = 0
        var root = {
            hyprSections: [], hyprReadGeneration: 0, hyprError: "", writeEpoch:0, hyprRequestWriteEpoch:0,
            autostartEditLine: -1, autostartEditCommand: "", autostartEditDelay: "0",
            autostartEditSnapshot: null, autostartError: "", autostartMessage: "",
            errorText: "", counted: function(n) {},
            autostartWrite: function(op) { writes.push(op) }
        }
        Object.defineProperty(root, "autostartSection", {
            get: function() { return Model.hyprSectionNamed(root.hyprSections, "autostart.lua") }
        })
        var keyCatcher = {forceActiveFocus: function() {
            focusLines.push(root.autostartEditLine)
            if (root.keyboardEditCommandField) root.keyboardEditCommandField.activeFocus = false
        }}
        var run = {tool: function() { return ["isolated-reader-stub"] }}
        var hyprProc = {}
        Object.defineProperty(hyprProc, "running", {set: function(value) {
            if (!value) return
            starts++
            check("draft is closed before reader starts", root.autostartEditLine === -1)
            check("draft token is gone before reader starts", root.autostartEditSnapshot === null)
            check("draft text is gone before reader starts", root.autostartEditCommand === "")
        }})
        // PANEL_FUNCTIONS

        function section(content, hash) {
            return Model.parseHyprFiles([{name: "autostart.lua", present: true,
                mtime: 1, sha256: hash, truncated: false, content: content}])
        }
        function reset() {
            root.autostartCloseEditor()
            root.hyprReadGeneration = 10
            hyprProc.inFlight = false
            hyprProc.actualGeneration = -1
            root.hyprSections = section(original, hashA)
            root.autostartError = ""
            writes = []
            focusLines = []
        }
        function openDraft() {
            root.autostartEdit(root.autostartSection.entries[1])
            root.keyboardEditCommandField = {activeFocus:true}
            root.autostartEditCommand = "edited-second"
            root.autostartEditDelay = "5"
        }

        try {
            reset()
            openDraft()
            check("opening captures read generation", root.autostartEditSnapshot.generation === 10)
            check("opening captures fingerprint", root.autostartEditSnapshot.sha256 === hashA)
            check("opening captures original row bytes",
                  root.autostartEditSnapshot.raw === 'o.launch_on_start("second")')
            root.autostartChange()
            check("an unchanged snapshot permits Save", writes.length === 1)
            check("Save targets the original entry", writes[0].line === 2)
            check("Save carries edited command and delay",
                  writes[0].command === "edited-second" && writes[0].delay === "5")

            reset()
            openDraft()
            var oldDraft = root.autostartEditSnapshot
            root.readHypr() // direct read, not only the reload wrapper
            check("read increments generation immediately", root.hyprReadGeneration === 11)
            check("focus moves before hiding the editor", focusLines[0] === 2)
            check("read clears delay too", root.autostartEditDelay === "0")
            root.hyprSections = section(shifted, hashB)
            root.autostartChange()
            check("Save after refresh cannot write another command", writes.length === 0)
            check("stale Save has actionable feedback", root.autostartError.indexOf("Reopen") !== -1)

            // Even a queued callback retaining all draft fields must not be
            // able to authorize a write against a newer reader snapshot.
            root.autostartEditSnapshot = oldDraft
            root.autostartEditLine = 2
            root.autostartEditCommand = "stale-callback"
            root.autostartChange()
            check("retained callback draft cannot cross generations", writes.length === 0)

            reset()
            openDraft()
            root.hyprSections = section(shifted, hashB)
            root.autostartChange()
            check("changed fingerprint refuses Save without a read call", writes.length === 0)

            reset()
            openDraft()
            root.hyprSections = section(original + "-- unrelated external edit\n", hashB)
            root.autostartChange()
            check("fingerprint mismatch refuses even an unchanged target row", writes.length === 0)

            reset()
            openDraft()
            root.hyprReadGeneration++
            root.autostartChange()
            check("identical-content reread still invalidates Save", writes.length === 0)

            reset()
            openDraft()
            root.hyprSections = section(shifted, hashA)
            root.autostartChange()
            check("different raw entry at same line is refused", writes.length === 0)

            reset()
            openDraft()
            root.autostartEditLine = 1
            root.autostartChange()
            check("Save cannot target a line different from the captured draft", writes.length === 0)

            reset()
            var staleEntry = root.autostartSection.entries[1]
            root.hyprSections = section(shifted, hashB)
            root.autostartEdit(staleEntry)
            check("stale delegate cannot open an editor on a replacement row",
                  root.autostartEditLine === -1 && root.autostartEditSnapshot === null)

            reset()
            openDraft()
            root.reload()
            check("reload route discards draft", root.autostartEditSnapshot === null)
            root.hyprSections = section(original, hashA)
            openDraft()
            root.keyboardText("r")
            check("keyboard refresh route discards draft", root.autostartEditSnapshot === null)
            check("refresh while active coalesces instead of starting another reader",
                  starts === 2 && root.hyprReadGeneration === 12)

            reset()
            openDraft()
            root.readHypr()
            // Simulate a reader that fails before producing a fresh envelope.
            root.hyprError = "reader failed"
            root.autostartChange()
            check("failed read leaves no draft eligible for Save", writes.length === 0)
        } catch (e) {
            console.warn("FAIL unexpected draft test exception: " + e)
            failed++
        }
        console.log("draft lifecycle: total=" + total + " failed=" + failed)
        Qt.exit(failed === 0 && total >= 30 ? 0 : 1)
    }
}
