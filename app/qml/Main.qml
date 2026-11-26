import QtQuick 2.15
import Lomiri.Components 1.3
import io.thp.pyotherside 1.5

MainView {
    id: root
    applicationName: "librebackup.juujbyg"
    width: units.gu(45)
    height: units.gu(80)

    // Shared state, read by the pages through their `app` property.
    property int lastRequest: 0
    property var waiting: ({})
    property bool ready: false
    property bool backupRunning: false
    property real progressDone: 0
    property real progressTotal: 0
    property var lastBackup: null
    property string backupError: ""
    property alias pageStack: stack

    function call(name, args, callback) {
        var request = ++lastRequest
        waiting[request] = callback
        bridge.call("bridge.run", [request, name, args])
    }

    function startBackup(parts) {
        backupRunning = true
        backupError = ""
        lastBackup = null
        progressDone = 0
        progressTotal = 0
        call("backup", [parts], function(reply) {
            root.backupRunning = false
            if (reply.ok) {
                root.lastBackup = reply.result
            } else {
                root.backupError = reply.error
            }
        })
    }

    Rectangle {
        // Drawn explicitly so screenshots (grabToImage) show the theme's background too.
        anchors.fill: parent
        color: theme.palette.normal.background
    }

    PageStack {
        id: stack
    }

    Python {
        id: bridge
        Component.onCompleted: {
            addImportPath(Qt.resolvedUrl("../src/"))
            setHandler("reply", function(request, reply) {
                var callback = root.waiting[request]
                delete root.waiting[request]
                if (callback) {
                    callback(reply)
                }
            })
            setHandler("progress", function(done, total) {
                root.progressDone = done
                root.progressTotal = total
            })
            importModule("bridge", function() {
                root.ready = true
                stack.push(Qt.resolvedUrl("HomePage.qml"), {app: root, nav: stack})
            })
        }
        onError: console.warn("python error: " + traceback)
    }
}
