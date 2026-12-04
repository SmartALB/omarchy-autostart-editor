import QtQuick
import QtTest

Item {
    width: 320
    height: 200
    property int removals: 0
    property int legacyActivations: 0
    property int moves: 0
    property bool busy: false
    property int action: 1
    property int rowIndex: 0
    property string command: "first"

    PanelKeyCatcher {
        id: catcher
        anchors.fill: parent
        Keys.forwardTo: [guard]
        onActivateRequested: legacyActivations++
        onMoveRequested: function(dx, dy) { moves++ }
        ActivationKeyGuard {
            id: guard
            blocked: catcher.blocked || busy || !catcher.activeFocus
            context: JSON.stringify([rowIndex, command, action])
            onActivated: {
                if (action !== 1) return
                removals++
                // Simulate the next entry taking exactly the same row number.
                command = "next-" + removals
                action = 0
            }
        }
    }

    TestCase {
        name: "FreshKeyboardActivation"
        when: windowShown

        function event(key, repeat) {
            return {key: key, isAutoRepeat: repeat, accepted: false}
        }
        function init() {
            guard.cancel()
            removals = 0
            legacyActivations = 0
            moves = 0
            busy = false
            catcher.blocked = false
            action = 1
            rowIndex = 0
            command = "first"
            catcher.forceActiveFocus()
            tryCompare(catcher, "activeFocus", true)
        }

        function test_native_press_release_data() {
            return [{tag: "Return", key: Qt.Key_Return},
                    {tag: "Enter", key: Qt.Key_Enter},
                    {tag: "Space", key: Qt.Key_Space}]
        }
        function test_native_press_release(data) {
            keyPress(data.key)
            compare(removals, 0, "key-down must not delete")
            for (var i = 0; i < 30; i++) {
                guard.press(event(data.key, true))
                guard.release(event(data.key, true))
            }
            compare(removals, 0, "repeat press/release pairs must not delete")
            keyRelease(data.key)
            compare(removals, 1)
            compare(legacyActivations, 0, "forwardTo must intercept the platform handler")
            action = 1
            for (var j = 0; j < 30; j++) guard.press(event(data.key, true))
            guard.release(event(data.key, false))
            compare(removals, 1, "repeats cannot arm the replacement row")
            keyClick(data.key)
            compare(removals, 2, "a fresh pair can explicitly remove another row")
        }

        function test_entry_replaced_at_same_index_disarms() {
            keyPress(Qt.Key_Return)
            command = "different command at same line"
            keyRelease(Qt.Key_Return)
            compare(removals, 0)
            keyClick(Qt.Key_Return)
            compare(removals, 1)
        }

        function test_selection_changed_and_back_disarms() {
            keyPress(Qt.Key_Space)
            rowIndex = 1
            rowIndex = 0
            keyRelease(Qt.Key_Space)
            compare(removals, 0)
            keyPress(Qt.Key_Return)
            action = 0
            action = 1
            keyRelease(Qt.Key_Return)
            compare(removals, 0)
        }

        function test_busy_or_refresh_disarms() {
            keyPress(Qt.Key_Return)
            busy = true
            busy = false
            keyRelease(Qt.Key_Return)
            compare(removals, 0)
            keyPress(Qt.Key_Return)
            guard.cancel() // panel calls this on every keyboardEntries change
            keyRelease(Qt.Key_Return)
            compare(removals, 0)
        }

        function test_blocked_editor_and_focus_loss_disarm() {
            keyPress(Qt.Key_Return)
            catcher.blocked = true
            catcher.blocked = false
            keyRelease(Qt.Key_Return)
            compare(removals, 0)
            keyPress(Qt.Key_Space)
            catcher.focus = false
            tryCompare(catcher, "activeFocus", false)
            catcher.forceActiveFocus()
            keyRelease(Qt.Key_Space)
            compare(removals, 0)
        }

        function test_release_without_press_and_wrong_key() {
            guard.release(event(Qt.Key_Return, false))
            compare(removals, 0)
            keyPress(Qt.Key_Return)
            guard.release(event(Qt.Key_Space, false))
            compare(removals, 0)
            keyRelease(Qt.Key_Return)
            compare(removals, 1)
            guard.release(event(Qt.Key_Return, false))
            compare(removals, 1)
        }

        function test_other_keys_and_blocked_activation_pass_through() {
            keyClick(Qt.Key_Down)
            compare(moves, 1)
            var other = event(Qt.Key_A, false)
            guard.press(other)
            compare(other.accepted, false)
            catcher.blocked = true
            var enter = event(Qt.Key_Return, false)
            guard.press(enter)
            compare(enter.accepted, false, "editors retain Enter/Space")
            compare(guard.armedKey, -1)
        }
    }
}
