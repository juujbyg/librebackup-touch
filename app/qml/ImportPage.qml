import QtQuick 2.15
import Lomiri.Components 1.3
import "format.js" as Format

Page {
    id: page
    property var app
    property var nav
    property var files: []
    property bool loading: true
    property string loadError: ""

    header: PageHeader {
        title: qsTr("From another phone")
        trailingActionBar.actions: [
            Action {
                iconName: "reload"
                text: qsTr("Look again")
                onTriggered: page.reload()
            }
        ]
    }

    function reload() {
        var self = page
        loading = true
        loadError = ""
        app.call("find_imports", [], function(reply) {
            if (!self)
                return
            self.loading = false
            if (reply.ok)
                self.files = reply.result
            else
                self.loadError = reply.error
        })
    }

    Component.onCompleted: reload()

    Flickable {
        anchors.fill: parent
        anchors.topMargin: page.header.height
        contentHeight: column.height + units.gu(4)

        Column {
            id: column
            width: parent.width
            spacing: units.gu(1.5)
            topPadding: units.gu(1)

            Label {
                textFormat: Text.PlainText
                x: units.gu(2)
                width: parent.width - units.gu(4)
                wrapMode: Text.WordWrap
                text: qsTr("1. Export from the old phone:")
                font.bold: true
            }
            Label {
                textFormat: Text.PlainText
                x: units.gu(2)
                width: parent.width - units.gu(4)
                wrapMode: Text.WordWrap
                color: theme.palette.normal.backgroundSecondaryText
                text: qsTr("• Android messages and calls: install \"SMS Backup & Restore\", make a local backup of messages and call logs.\n• Contacts: export a .vcf file (Contacts app, contacts.google.com or icloud.com).\n• Calendar: export an .ics file (calendar.google.com or icloud.com).")
            }
            Label {
                textFormat: Text.PlainText
                x: units.gu(2)
                width: parent.width - units.gu(4)
                wrapMode: Text.WordWrap
                font.bold: true
                text: qsTr("2. Copy the files to this phone's Downloads or Documents folder (USB cable), then tap one below.")
            }

            ActivityIndicator {
                anchors.horizontalCenter: parent.horizontalCenter
                running: page.loading
                visible: running
            }

            Label {
                textFormat: Text.PlainText
                x: units.gu(2)
                width: parent.width - units.gu(4)
                wrapMode: Text.WordWrap
                visible: !page.loading && (page.files.length === 0 || page.loadError !== "")
                color: page.loadError !== "" ? theme.palette.normal.negative : theme.palette.normal.backgroundSecondaryText
                text: page.loadError !== "" ? page.loadError : qsTr("No files found yet in Downloads or Documents.")
            }

            Repeater {
                model: page.files
                delegate: ListItem {
                    height: layout.height
                    onClicked: page.nav.push(Qt.resolvedUrl("PreviewPage.qml"),
                                               {app: page.app, mode: "import", path: modelData.path,
                                                name: modelData.name, kind: modelData.kind})
                    ListItemLayout {
                        id: layout
                        title.text: modelData.name
                        title.textFormat: Text.PlainText
                        subtitle.text: Format.kindName(modelData.kind) + " · " + Format.size(modelData.bytes)
                        subtitle.textFormat: Text.PlainText
                        ProgressionSlot {}
                    }
                }
            }
        }
    }
}
