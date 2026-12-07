import QtQuick
import qs.Commons
import qs.Ui
import "Model.js" as Model

// Searchable, virtualized picker with an explicitly bounded paste surface.
// SafeSearchDropdown uses a ListView, not one delegate per installed app.
SafeSearchDropdown {
    id: root

    property var applications: []
    property bool pending: false

    signal opening()
    signal commandPicked(string command)

    showLabel: false
    triggerLabel: pending ? "Reading applications..." : "Applications"
    placeholderText: "Search applications..."
    emptyText: pending ? "Reading applications..." : "No matching applications"

    options: Model.applicationPickerOptions(root.applications)

    onPopupOpenChanged: {
        if (popupOpen) root.opening()
    }

    onChanged: function(command) {
        root.commandPicked(command)
        root.value = ""
    }
}
