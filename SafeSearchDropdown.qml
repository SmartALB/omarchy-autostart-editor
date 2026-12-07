import QtQuick
import QtQuick.Controls as QQC
import qs.Commons as Commons
import qs.Ui as Ui

// Local picker surface: the shared kit's search field uses native clipboard
// paste. Keep the same public picker API but instantiate only SafeTextField.
Item {
    id: root
    property bool showLabel: false
    property string triggerLabel: ""
    property string placeholderText: ""
    property string emptyText: ""
    property var options: []
    property string value: ""
    property bool hasCursor: false
    readonly property bool popupOpen: popup.opened
    property var filtered: []
    signal changed(string value)
    implicitHeight: trigger.implicitHeight
    implicitWidth: Commons.Style.space(180)
    function open() { popup.open() }
    function close() { popup.close() }
    function toggle() { popup.opened ? popup.close() : popup.open() }
    function filterOptions() {
        var query = search.text.toLowerCase(), out = []
        for (var i = 0; i < options.length; i++) {
            var option = options[i]
            if ((String(option.label) + " " + String(option.description || "")).toLowerCase().indexOf(query) !== -1)
                out.push(option)
        }
        filtered = out
    }
    function pick(index) {
        if (index < 0 || index >= filtered.length) return
        var selected = String(filtered[index].value)
        popup.close()
        value = selected
        changed(selected)
    }
    onOptionsChanged: filterOptions()
    Ui.Button {
        id: trigger
        anchors.fill: parent
        text: root.triggerLabel
        hasCursor: root.hasCursor
        bordered: true
        onClicked: root.toggle()
        Keys.onDownPressed: root.open()
    }
    QQC.Popup {
        id: popup
        y: root.height + Commons.Style.spacing.xxs
        width: Math.max(root.width, Commons.Style.space(320))
        height: Commons.Style.space(260)
        focus: true
        padding: Commons.Style.spacing.md
        closePolicy: QQC.Popup.CloseOnEscape | QQC.Popup.CloseOnPressOutsideParent
        background: Rectangle {
            color: Commons.Color.popups.background
            border.color: Commons.Color.popups.text
            radius: Commons.Style.cornerRadius
        }
        onOpened: {
            search.text = ""
            root.filterOptions()
            search.forceActiveFocus()
        }
        contentItem: Column {
            spacing: Commons.Style.spacing.xs
            SafeTextField {
                id: search
                objectName: "boundedPickerSearch"
                width: parent.width
                placeholderText: root.placeholderText
                maximumLength: 8192
                onTextChanged: root.filterOptions()
                onAccepted: root.pick(0)
                Keys.onDownPressed: {
                    if (list.count) { list.currentIndex = 0; list.forceActiveFocus() }
                }
            }
            ListView {
                id: list
                width: parent.width
                height: parent.height - search.height - parent.spacing
                clip: true
                model: root.filtered
                currentIndex: -1
                keyNavigationEnabled: true
                Keys.onReturnPressed: root.pick(currentIndex)
                Keys.onEnterPressed: root.pick(currentIndex)
                delegate: Ui.Button {
                    id: optionButton
                    required property var modelData
                    required property int index
                    width: list.width
                    text: String(modelData.label)
                    hasCursor: list.currentIndex === index
                    onClicked: root.pick(index)
                    QQC.ToolTip {
                        id: optionTip
                        parent: optionButton
                        visible: optionButton.hovered
                        text: String(optionButton.modelData.description || "")
                        contentItem: Text {
                            text: optionTip.text
                            textFormat: Text.PlainText
                            color: Commons.Color.popups.text
                            font.family: Commons.Style.font.family
                        }
                    }
                }
                Text {
                    anchors.centerIn: parent
                    visible: list.count === 0
                    text: root.emptyText
                    color: Commons.Color.popups.text
                    textFormat: Text.PlainText
                }
            }
        }
    }
}
