import QtQuick
import Quickshell

// Real Quickshell and the entire plugin object tree. Only KeyboardPanel's
// compositor window is substituted, so this never maps a desktop surface.
ShellRoot {
    id: harness
    property var plugin: null
    property int phase: 0
    property int ticks: 0
    property var fixture: [{name:"autostart.lua",present:true,truncated:false,mtime:1,
        sha256:"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
        content:'o.launch_on_start("fixture")\n',
        entries:[{line:1,raw:'o.launch_on_start("fixture")',command:"fixture",delay:0,
                  editable:true,kind:"autostart",launcher:"uwsm-app"}]}]
    Window { id: scene; width:600; height:600; visible:false }
    Component.onCompleted: Qt.callLater(function() {
        var component=Qt.createComponent("plugin/Panel.qml")
        if(component.status!==Component.Ready) {
            console.warn("NATIVE_PANEL_FAILED: "+component.errorString())
            Qt.quit()
            return
        }
        harness.plugin=component.createObject(scene.contentItem)
        if(!harness.plugin) {
            console.warn("NATIVE_PANEL_FAILED: "+component.errorString())
            Qt.quit()
            return
        }
        harness.plugin.hyprSections=harness.fixture
        Qt.callLater(function() {
            // Instantiate actual command and delay delegates, not just methods.
            harness.plugin.autostartEdit(harness.plugin.autostartSection.entries[0])
            harness.phase=1
            harness.plugin.readHypr()
            harness.plugin.startAppsRead()
            watchdog.start()
        })
    })
    Timer {
        id: watchdog
        interval:10
        repeat:true
        onTriggered: {
            harness.ticks++
            if(harness.ticks>500) {
                console.warn("NATIVE_PANEL_FAILED: terminal process state timed out")
                stop()
                Qt.quit()
                return
            }
            if(harness.phase===1 && harness.plugin.hyprError!=="" && !harness.plugin.appsPending) {
                if(!harness.plugin.appsUnparseable) {
                    console.warn("NATIVE_PANEL_FAILED: application start failure was hidden")
                    stop(); Qt.quit(); return
                }
                harness.phase=2
                harness.plugin.hyprSections=harness.fixture
                harness.plugin.autostartNewCommand="second-fixture"
                harness.plugin.autostartAdd()
            } else if(harness.phase===2 && !harness.plugin.autostartBusy
                      && harness.plugin.autostartError.indexOf("started")!==-1) {
                console.warn("NATIVE_PANEL_OK: full object tree, delegates, genuine reader/apps/writer FailedToStart")
                stop()
                harness.plugin.destroy()
                Qt.quit()
            }
        }
    }
}
