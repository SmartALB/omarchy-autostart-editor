import QtQml
import "Model.js" as Model

QtObject {
    Component.onCompleted: {
        var total = 0, failed = 0, reads = 0, appStarts = 0, writes = [], focusMoves = 0
        function check(name, condition) {
            total++
            if (!condition) failed++
            console.log((condition ? "ok " : "FAIL ") + name)
        }
        var root = {
            hyprSections: [], hyprReadGeneration:0, hyprNeedsRefresh:false, hyprError:"",
            writeEpoch:0, hyprRequestWriteEpoch:0,
            autostartEditLine:-1, autostartEditSnapshot:null, autostartEditCommand:"",
            autostartEditDelay:"0", autostartError:"", autostartMessage:"",
            autostartNewCommand:"", autostartNewDelay:"0", autostartBusy:false,
            addDraftRevision:0, uiSession:1, appsPending:false, apps:[],
            appsUnparseable:false, appsTruncated:false, appsProblemText:"", errorText:"",
            counted:function(n) {}, autostartWrite:function(op) { writes.push(op) },
            applicationPicker:null, addCommandField:null, keyboardAddDelayField:null,
            keyboardEditCommandField:null, keyboardEditDelayField:null
        }
        Object.defineProperty(root, "autostartSection", {
            get:function() { return Model.hyprSectionNamed(root.hyprSections, "autostart.lua") }
        })
        var keyCatcher = {forceActiveFocus:function() { focusMoves++ }}
        var run = {tool:function() { return ["isolated"] }}
        var hyprRunning = false, appsRunning = false
        var hyprProc = {inFlight:false, actualGeneration:-1}
        Object.defineProperty(hyprProc, "running", {
            get:function() { return hyprRunning },
            set:function(v) { hyprRunning=v; if(v) reads++ }
        })
        var appsProc = {inFlight:false}
        Object.defineProperty(appsProc, "running", {
            get:function() { return appsRunning },
            set:function(v) { appsRunning=v; if(v) appStarts++ }
        })
        var autostartWriteProc = {running:false, inFlight:false}
        // PANEL_FUNCTIONS
        function envelope(command) {
            return JSON.stringify({ok:true, files:[{name:"autostart.lua", present:true,
                mtime:1, sha256:"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
                truncated:false, content:'o.launch_on_start("' + command + '")\n'}]})
        }
        function finishRead(command, code) {
            hyprProc.startedSeen=true
            hyprProc.exitedSeen=true
            hyprProc.stdoutSeen=true
            hyprProc.completedStdout=envelope(command)
            hyprProc.completedExitCode=code
            hyprRunning=false
            root.settleHyprRead()
        }
        function writerSuccess() {
            autostartWriteProc.inFlight=true
            autostartWriteProc.startedSeen=true
            autostartWriteProc.exitedSeen=true
            autostartWriteProc.stdoutSeen=true
            autostartWriteProc.completedExitCode=0
            autostartWriteProc.completedStdout=JSON.stringify({ok:true,rescued:""})
            root.autostartBusy=true
        }
        try {
            root.readHypr()
            check("first request starts one process", reads===1 && hyprProc.actualGeneration===1)
            root.readHypr()
            root.readHypr()
            check("overlapping requests coalesce instead of rearming Process", reads===1)
            finishRead("obsolete", 0)
            check("superseded result never reaches visible rows", root.hyprSections.length===0)
            check("exactly the newest request is started next", reads===2 && hyprProc.actualGeneration===3)
            finishRead("latest", 0)
            check("latest result is published", root.autostartSection.entries[0].command==="latest")
            check("read completion clears inFlight", !hyprProc.inFlight)
            root.readHypr()
            hyprRunning=false // genuine FailedToStart: no started, exited or stdout
            root.settleHyprRead()
            check("FailedToStart reports an error", root.hyprError.indexOf("started")!==-1)
            check("FailedToStart releases the read slot", !hyprProc.inFlight)
            var beforeRetry=reads
            root.settleHyprRead()
            check("failed generation is not retried in a loop", reads===beforeRetry)
            root.readHypr()
            check("new explicit request retries after start failure", reads===beforeRetry+1)
            finishRead("latest", 0)

            var token=root.captureRemove(root.autostartSection.entries[0])
            root.hyprReadGeneration++
            root.hyprSections=Model.parseHyprFiles(JSON.parse(envelope("replacement")).files)
            root.autostartRemoveCaptured(token)
            check("press-time Remove token cannot cross a snapshot", writes.length===0)
            token=root.captureRemove(root.autostartSection.entries[0])
            root.autostartRemoveCaptured(token)
            check("unchanged Remove target is allowed exactly once per call", writes.length===1 && writes[0].line===1)
            writes=[]
            root.autostartRemoveCaptured(null)
            check("unarmed pointer click cannot remove", writes.length===0)

            root.startAppsRead()
            root.startAppsRead()
            check("application reads share one in-flight request", appStarts===1)
            appsRunning=false
            root.settleAppsRead()
            check("application FailedToStart clears Pending", !root.appsPending)
            check("application FailedToStart clears slot and stale apps", !appsProc.inFlight && root.apps.length===0)
            check("application FailedToStart is not silently empty", root.appsUnparseable)

            autostartWriteProc.inFlight=true
            autostartWriteProc.startedSeen=false
            autostartWriteProc.exitedSeen=false
            autostartWriteProc.pendingContent="sensitive-candidate"
            root.autostartBusy=true
            root.settleAutostartWrite()
            check("writer FailedToStart releases Busy", !root.autostartBusy)
            check("writer FailedToStart drops pending stdin", autostartWriteProc.pendingContent==="")
            check("writer FailedToStart reports failure", root.autostartError.indexOf("started")!==-1)
            root.autostartNewCommand="next-draft"
            root.autostartNewDelay="12"
            root.addDraftRevision=2
            autostartWriteProc.sentRevision=1
            autostartWriteProc.sentSession=1
            root.readHypr() // this reader captured before the write commits
            var beforeCompletion=reads
            writerSuccess()
            root.settleAutostartWrite()
            check("old success preserves a newer command", root.autostartNewCommand==="next-draft")
            check("old success preserves a newer delay", root.autostartNewDelay==="12")
            check("old success does not rebuild controls under new input", reads===beforeCompletion)
            check("old snapshot is disarmed until explicit refresh", root.hyprNeedsRefresh)
            check("old success does not steal focus", focusMoves===0)
            finishRead("pre-write-result",0)
            check("pre-write read cannot rearm the stale snapshot", root.hyprNeedsRefresh)
            check("pre-write read cannot silently restart after dirty success", reads===beforeCompletion)
            root.uiSession=2
            autostartWriteProc.sentSession=1
            autostartWriteProc.sentRevision=root.addDraftRevision
            writerSuccess()
            root.settleAutostartWrite()
            check("close/reopen protects the new UI session", root.autostartNewCommand==="next-draft" && reads===beforeCompletion)
            root.applicationPicker={popupOpen:true}
            autostartWriteProc.sentSession=root.uiSession
            writerSuccess()
            root.settleAutostartWrite()
            check("independently opened picker is not closed", root.applicationPicker.popupOpen && reads===beforeCompletion)
            root.applicationPicker=null
            autostartWriteProc.sentRevision=root.addDraftRevision
            writerSuccess()
            root.settleAutostartWrite()
            check("unchanged submitted draft is cleared on success", root.autostartNewCommand==="" && root.autostartNewDelay==="0")
            check("unchanged success requests a fresh snapshot", reads===beforeCompletion+1)
        } catch(e) {
            console.warn("FAIL unexpected transaction exception: "+e)
            failed++
        }
        console.log("transaction lifecycle: total="+total+" failed="+failed)
        Qt.exit(failed===0 && total>=28 ? 0 : 1)
    }
}
