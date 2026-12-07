import QtQuick
import QtQuick.Controls as QQC
import Quickshell.Io
import qs.Ui as Ui

// All explicit paste routes bypass Qt's synchronous clipboard transfer.
// Never access canPaste, selected clipboard text, or TextInput.paste().
Ui.TextField {
    id: root
    property string pasteError: ""
    maximumLength: 8192
    QQC.ContextMenu.menu: null
    QQC.ContextMenu.onRequested: function(position) {}
    readonly property bool pastePending: transfer.running
    property var pasteSnapshot: null
    property bool pasteExited: false
    property int pasteExitCode: -1
    property string pasteOutput: ""
    property bool pasteCollected: false
    property int pasteRevision: 0
    Runners { id: run }

    Keys.priority: Keys.BeforeItem
    Keys.onPressed: function(event) {
        if (event.matches(StandardKey.Paste)) {
            event.accepted = true
            root.requestPaste()
        } else if (event.key === Qt.Key_Menu
                   || (event.key === Qt.Key_F10 && (event.modifiers & Qt.ShiftModifier))) {
            event.accepted = true
        }
    }

    function requestPaste(primary) {
        if (!activeFocus || readOnly || transfer.running) return
        pasteError = ""
        pasteSnapshot = {text:text, revision:pasteRevision, cursor:cursorPosition,
                         start:selectionStart, end:selectionEnd}
        pasteExited = false
        pasteExitCode = -1
        pasteOutput = ""
        pasteCollected = false
        transfer.command = run.clipboardArgv(primary === true)
        transfer.running = true
    }
    function settlePaste() {
        if (transfer.running || !pasteSnapshot) return
        var saved = pasteSnapshot
        pasteSnapshot = null
        if (!pasteExited || pasteExitCode !== 0 || !pasteCollected) {
            pasteError = "Paste failed or timed out (maximum 8192 bytes)."
            return
        }
        if (!activeFocus || readOnly || !visible || pasteRevision !== saved.revision || text !== saved.text
            || cursorPosition !== saved.cursor || selectionStart !== saved.start
            || selectionEnd !== saved.end) return
        var reply
        try { reply = JSON.parse(pasteOutput) } catch (_) { reply = null }
        if (!reply || reply.ok !== true || typeof reply.text !== "string"
            || reply.text.length > 8192 || /[\r\n\u0000]/.test(reply.text)) {
            pasteError = "Clipboard text refused."
            return
        }
        var before = text
        var proposed = before.slice(0, saved.start) + reply.text + before.slice(saved.end)
        if (proposed.length > maximumLength) {
            pasteError = "Pasted text exceeds the field limit."
            return
        }
        // The only validators on this plugin's fields are IntValidator.
        // Refuse unknown constraints rather than remove a selection first.
        if (validator && (typeof validator.bottom !== "number" || typeof validator.top !== "number"
                          || !/^[0-9]+$/.test(proposed)
                          || Number(proposed) < validator.bottom || Number(proposed) > validator.top)) {
            pasteError = "Pasted text is not valid for this field."
            return
        }
        // Preserve the caller's text binding (a JS assignment would remove it).
        if (saved.start !== saved.end) remove(saved.start, saved.end)
        insert(saved.start, reply.text)
        cursorPosition = saved.start + reply.text.length
        if (text !== before) textEdited()
    }
    // Middle-button primary paste goes through exactly the same bounded path.
    // Right-click is swallowed: no native context menu may offer synchronous paste.
    MouseArea {
        anchors.fill: parent
        acceptedButtons: Qt.MiddleButton | Qt.RightButton
        onPressed: function(mouse) {
            mouse.accepted = true
            if (mouse.button === Qt.MiddleButton) {
                root.forceActiveFocus()
                root.cursorPosition = root.positionAt(mouse.x, mouse.y)
                root.requestPaste(true)
            }
        }
    }
    QQC.ToolTip {
        id: pasteTip
        parent: root
        x: 0
        visible: root.activeFocus && root.pasteError !== ""
        text: root.pasteError
        contentItem: Text {
            text: pasteTip.text
            textFormat: Text.PlainText
            font: root.font
            color: root.foreground
        }
    }
    Component.onDestruction: {
        transfer.running = false
    }
    Connections {
        target: root
        function onTextChanged() { root.pasteRevision++ }
        function onCursorPositionChanged() { root.pasteRevision++ }
        function onSelectionStartChanged() { root.pasteRevision++ }
        function onSelectionEndChanged() { root.pasteRevision++ }
        function onActiveFocusChanged() {
            if (!root.activeFocus) {
                root.pasteSnapshot = null
                transfer.running = false
            }
        }
        function onVisibleChanged() {
            if (!root.visible) {
                root.pasteSnapshot = null
                transfer.running = false
            }
        }
    }
    Process {
        id: transfer
        clearEnvironment: true
        environment: run.toolEnv
        stdout: StdioCollector {
            onStreamFinished: {
                root.pasteOutput = text
                root.pasteCollected = true
            }
        }
        onExited: function(code, status) {
            root.pasteExited = true
            root.pasteExitCode = code
        }
        onRunningChanged: {
            if (!running) Qt.callLater(root.settlePaste)
        }
    }
}
