import QtQuick

// Forward Enter/Space here BEFORE PanelKeyCatcher discards KeyEvent metadata.
// One fresh press/release pair authorizes one action on one unchanged target.
Item {
    id: guard
    property bool blocked: false
    property string context: ""
    property int armedKey: -1
    property string armedContext: ""
    signal activated()

    function cancel() {
        guard.armedKey = -1
        guard.armedContext = ""
    }

    onBlockedChanged: cancel()
    onContextChanged: cancel()

    function isActivationKey(key) {
        return key === Qt.Key_Return || key === Qt.Key_Enter || key === Qt.Key_Space
    }

    function press(event) {
        event.accepted = false
        if (!guard.isActivationKey(event.key) || guard.blocked) return
        // Consume even repeats, so the platform's semantic signal cannot
        // bypass this guard. Never re-arm from an auto-repeat event.
        event.accepted = true
        if (event.isAutoRepeat || guard.armedKey !== -1) return
        guard.armedKey = event.key
        guard.armedContext = guard.context
    }

    function release(event) {
        event.accepted = false
        if (!guard.isActivationKey(event.key) || guard.blocked) return
        event.accepted = true
        // Qt can synthesize repeat releases while the physical key is held.
        if (event.isAutoRepeat || event.key !== guard.armedKey) return
        var activate = guard.armedContext === guard.context
        guard.cancel() // consume BEFORE the action can change the model
        if (activate) guard.activated()
    }

    Keys.onPressed: function(event) { guard.press(event) }
    Keys.onReleased: function(event) { guard.release(event) }
}
