import QtQuick 2.15
import Lomiri.Components 1.3
import "format.js" as Format

Page {
    id: page
    property var app
    property var nav
    property var backups: []
    property bool loading: true
    property string loadError: ""

    header: PageHeader {
        title: qsTr("Restore a backup")
    }

    Component.onCompleted: {
        var self = page
        app.call("list_backups", [], function(reply) {
            if (!self)
                return
            self.loading = false
            if (reply.ok)
                self.backups = reply.result
            else
                self.loadError = reply.error
        })
    }

    Flickable {
        anchors.fill: parent
        anchors.topMargin: page.header.height
        contentHeight: column.height + units.gu(4)

        Column {
            id: column
            width: parent.width
            spacing: units.gu(1)
            topPadding: units.gu(1)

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
                visible: !page.loading
                color: page.loadError !== "" ? theme.palette.normal.negative : theme.palette.normal.backgroundText
                text: page.loadError !== "" ? page.loadError
                      : page.backups.length === 0
                        ? qsTr("No backups found in Documents/Backups.\n\nTo restore a backup made on this or another Ubuntu Touch phone, connect the phone to a computer with a USB cable and copy the backup file into Documents/Backups.")
                        : qsTr("Backups in Documents/Backups. Tap one to see what it would add.")
            }

            Repeater {
                model: page.backups
                delegate: ListItem {
                    height: layout.height
                    onClicked: page.nav.push(Qt.resolvedUrl("PreviewPage.qml"),
                                               {app: page.app, mode: "restore", path: modelData.path, name: modelData.name})
                    ListItemLayout {
                        id: layout
                        title.text: modelData.name
                        title.textFormat: Text.PlainText
                        subtitle.text: Format.date(modelData.created) + " · " + Format.size(modelData.bytes)
                        subtitle.textFormat: Text.PlainText
                        ProgressionSlot {}
                    }
                }
            }
        }
    }
}
