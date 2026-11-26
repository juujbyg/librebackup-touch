import QtQuick 2.15
import Lomiri.Components 1.3
import "format.js" as Format

// Shows what a restore or an import would add, and does it only after the button is tapped.
Page {
    id: page
    property var app
    property string mode: "restore"        // "restore" or "import"
    property string path
    property string name
    property string kind                   // for imports: android, contacts, calendar
    property string phase: "checking"      // checking, ready, working, done, failed
    property var lines: []
    property string error: ""
    property bool messagesOpen: false
    property string importId: ""

    readonly property bool touchesMessages: mode === "restore" || kind === "android"

    header: PageHeader {
        title: page.mode === "restore" ? qsTr("Restore") : qsTr("Import")
    }

    function describe(result, done) {
        return mode === "restore" ? Format.restoreLines(result, done) : Format.importLines(kind, result, done)
    }

    function check() {
        var self = page
        phase = "checking"
        var name = mode === "restore" ? "preview_restore" : "preview_import"
        var args = mode === "restore" ? [path] : [path, kind]
        app.call(name, args, function(reply) {
            if (!self)
                return
            if (!reply.ok) {
                self.error = reply.error
                self.phase = "failed"
                return
            }
            self.lines = self.describe(reply.result, false)
            self.phase = "ready"
            self.checkMessages()
        })
    }

    function checkMessages() {
        var self = page
        app.call("messages_open", [], function(reply) {
            if (self)
                self.messagesOpen = reply.ok && reply.result === true
        })
    }

    function go() {
        var self = page
        phase = "working"
        var name = mode === "restore" ? "restore" : "run_import"
        var args = mode === "restore" ? [path] : [path, kind]
        app.call(name, args, function(reply) {
            if (!self)
                return
            if (!reply.ok) {
                self.error = reply.error
                self.phase = "failed"
                return
            }
            self.lines = self.describe(reply.result, true)
            var id = reply.result.id || (reply.result.messages ? reply.result.messages.id : "")
            self.importId = id ? id : ""
            self.phase = "done"
        })
    }

    Component.onCompleted: check()

    Flickable {
        anchors.fill: parent
        anchors.topMargin: page.header.height
        contentHeight: column.height + units.gu(4)

        Column {
            id: column
            x: units.gu(2)
            width: parent.width - units.gu(4)
            spacing: units.gu(1.5)
            topPadding: units.gu(2)

            Label {
                textFormat: Text.PlainText
                width: parent.width
                wrapMode: Text.WrapAnywhere
                font.bold: true
                text: page.name
            }

            ActivityIndicator {
                anchors.horizontalCenter: parent.horizontalCenter
                running: page.phase === "checking" || page.phase === "working"
                visible: running
            }

            Label {
                textFormat: Text.PlainText
                width: parent.width
                visible: page.phase === "checking" || page.phase === "working"
                wrapMode: Text.WordWrap
                text: page.phase === "checking" ? qsTr("Reading the file…") : qsTr("Working… this can take a few minutes for a big file.")
            }

            Repeater {
                model: page.phase === "ready" || page.phase === "done" ? page.lines : []
                delegate: Label {
                    textFormat: Text.PlainText
                    width: column.width
                    wrapMode: Text.WordWrap
                    text: "• " + modelData
                }
            }

            Label {
                textFormat: Text.PlainText
                width: parent.width
                visible: page.phase === "failed"
                wrapMode: Text.WordWrap
                color: theme.palette.normal.negative
                text: qsTr("It didn't work: %1\n\nNothing was changed.").arg(page.error)
            }

            Label {
                textFormat: Text.PlainText
                width: parent.width
                visible: page.phase === "ready" && page.touchesMessages && page.messagesOpen
                wrapMode: Text.WordWrap
                color: theme.palette.normal.negative
                text: qsTr("Close the Messages app first (swipe it away in the app switcher), then tap Check again.")
            }

            Button {
                width: parent.width
                visible: page.phase === "ready" && page.touchesMessages && page.messagesOpen
                text: qsTr("Check again")
                onClicked: page.checkMessages()
            }

            Label {
                textFormat: Text.PlainText
                width: parent.width
                visible: page.phase === "ready" && !(page.touchesMessages && page.messagesOpen)
                wrapMode: Text.WordWrap
                color: theme.palette.normal.backgroundSecondaryText
                text: qsTr("Only new things are added; nothing on this phone is deleted or replaced.")
            }

            Button {
                width: parent.width
                visible: page.phase === "ready"
                enabled: !(page.touchesMessages && page.messagesOpen)
                color: theme.palette.normal.positive
                text: page.mode === "restore" ? qsTr("Restore") : qsTr("Import")
                onClicked: page.go()
            }

            Label {
                textFormat: Text.PlainText
                width: parent.width
                visible: page.phase === "done"
                wrapMode: Text.WordWrap
                text: page.importId !== ""
                      ? qsTr("Done. Changed your mind? Use \"Undo an import or restore\" on the first screen.")
                      : qsTr("Done.")
            }
        }
    }
}
