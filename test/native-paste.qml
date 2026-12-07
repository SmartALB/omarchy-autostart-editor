import QtQuick
import QtTest
import Quickshell

ShellRoot {
    Window {
        id: window
        width: 400
        height: 200
        visible: true
        property string draft: ""
        Component.onCompleted: Qt.callLater(function() {
            try {
                tests.test_keyboard_and_primary_paste()
                tests.test_new_input_invalidates_old_transfer()
                tests.test_focus_loss_invalidates_transfer()
                tests.test_picker_search_is_guarded()
                tests.test_bound_text_and_selection()
                tests.test_invalid_numeric_paste_keeps_selection_text()
                tests.cleanupTestCase()
            } catch (error) {
                console.warn("NATIVE_PASTE_FAILED: " + error)
                Qt.quit()
            }
        })
        SafeTextField { id: field; width: 300 }
        SafeTextField {
            id: bound
            y: 120
            width: 300
            text: window.draft
            onTextEdited: window.draft = text
        }
        ApplicationPicker {
            id: picker
            y: 60
            width: 200
            applications: [{name:"Fixture",exec:"fixture %U"}]
        }
        TestCase {
            id: tests
            name: "BoundedPaste"
            when: false
            function test_keyboard_and_primary_paste() {
                field.forceActiveFocus()
                field.text = ""
                keyClick(Qt.Key_V, Qt.ControlModifier)
                tryCompare(field, "pastePending", false, 3000)
                tryCompare(field, "text", "pasted $HOME", 3000)
                field.text = ""
                keyClick(Qt.Key_Insert, Qt.ShiftModifier)
                tryCompare(field, "text", "pasted $HOME", 3000)
                field.text = ""
                mouseClick(field, 10, 10, Qt.MiddleButton)
                tryCompare(field, "text", "primary", 3000)
            }
            function test_new_input_invalidates_old_transfer() {
                field.forceActiveFocus()
                field.text = ""
                keyClick(Qt.Key_V, Qt.ControlModifier)
                field.text = "newer input"
                tryCompare(field, "pastePending", false, 3000)
                wait(40)
                compare(field.text, "newer input")
            }
            function test_focus_loss_invalidates_transfer() {
                field.forceActiveFocus()
                field.text = ""
                keyClick(Qt.Key_V, Qt.ControlModifier)
                picker.forceActiveFocus()
                tryCompare(field, "pastePending", false, 3000)
                wait(40)
                compare(field.text, "")
            }
            function test_picker_search_is_guarded() {
                picker.open()
                wait(30)
                var search = findChild(picker, "boundedPickerSearch")
                verify(search !== null)
                search.forceActiveFocus()
                keyClick(Qt.Key_V, Qt.ControlModifier)
                tryCompare(search, "text", "pasted $HOME", 3000)
                picker.close()
            }
            function test_bound_text_and_selection() {
                window.draft = "before after"
                bound.forceActiveFocus()
                bound.select(0, 6)
                keyClick(Qt.Key_V, Qt.ControlModifier)
                tryCompare(bound, "text", "pasted $HOME after", 3000)
                compare(window.draft, "pasted $HOME after")
                window.draft = "binding survived"
                compare(bound.text, "binding survived")
            }
            function test_invalid_numeric_paste_keeps_selection_text() {
                bound.validator = Qt.createQmlObject(
                    'import QtQuick; IntValidator { bottom: 0; top: 3600 }', bound)
                window.draft = "5"
                bound.forceActiveFocus()
                bound.selectAll()
                keyClick(Qt.Key_V, Qt.ControlModifier)
                tryCompare(bound, "pastePending", false, 3000)
                wait(40)
                compare(bound.text, "5")
                verify(bound.pasteError !== "")
                bound.validator = null
            }
            function cleanupTestCase() {
                console.warn("NATIVE_PASTE_FINISHED")
                Qt.callLater(Qt.quit)
            }
        }
    }
}
