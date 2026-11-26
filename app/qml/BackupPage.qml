import QtQuick 2.15
import Lomiri.Components 1.3
import "format.js" as Format

Page {
    id: page
    property var app
    property var sizes: null
    property string loadError: ""

    property var picked: ({messages: true, contacts: true, calendar: true, files: true, apps: true})
    readonly property var chosenParts: {
        var parts = []
        for (var key in picked) {
            if (picked[key])
                parts.push(key)
        }
        return parts
    }

    function setPart(part, on) {
        var next = {}
        for (var key in picked)
            next[key] = picked[key]
        next[part] = on
        picked = next
    }

    header: PageHeader {
        title: qsTr("Back up this phone")
    }

    function describe(part) {
        if (!sizes)
            return qsTr("Counting…")
        var s = sizes[part]
        if (part === "messages")
            return Format.messages(s.texts, s.calls) + " · " + Format.size(s.bytes)
        if (part === "files")
            return Format.files(s.files) + " · " + Format.size(s.bytes)
        if (part === "apps")
            return Format.apps(s.apps) + " · " + Format.size(s.bytes)
        return s.available ? qsTr("Everything in the phone's %1").arg(part === "contacts" ? qsTr("address book") : qsTr("calendar"))
                           : qsTr("Not available on this phone")
    }

    Component.onCompleted: {
        var self = page
        app.call("sizes", [], function(reply) {
            if (!self)
                return
            if (reply.ok)
                self.sizes = reply.result
            else
                self.loadError = reply.error
        })
    }

    ListModel {
        id: partsModel
        ListElement { part: "messages"; label: qsTr("Messages and calls") }
        ListElement { part: "contacts"; label: qsTr("Contacts") }
        ListElement { part: "calendar"; label: qsTr("Calendar") }
        ListElement { part: "files"; label: qsTr("Photos, music, videos and documents") }
        ListElement { part: "apps"; label: qsTr("App data and settings") }
    }

    Flickable {
        anchors.fill: parent
        anchors.topMargin: page.header.height
        contentHeight: column.height + units.gu(4)

        Column {
            id: column
            width: parent.width
            spacing: units.gu(1)

            Repeater {
                model: partsModel
                delegate: ListItem {
                    id: row
                    height: rowLayout.height
                    enabled: !page.app.backupRunning
                    onClicked: toggle.checked = !toggle.checked

                    ListItemLayout {
                        id: rowLayout
                        title.text: model.label
                        title.textFormat: Text.PlainText
                        subtitle.text: page.describe(model.part)
                        subtitle.textFormat: Text.PlainText
                        Switch {
                            id: toggle
                            checked: true
                            onCheckedChanged: page.setPart(model.part, checked)
                            SlotsLayout.position: SlotsLayout.Trailing
                        }
                    }
                }
            }

            Label {
                textFormat: Text.PlainText
                x: units.gu(2)
                width: parent.width - units.gu(4)
                visible: page.loadError !== ""
                wrapMode: Text.WordWrap
                color: theme.palette.normal.negative
                text: page.loadError
            }

            Button {
                x: units.gu(2)
                width: parent.width - units.gu(4)
                color: theme.palette.normal.positive
                text: qsTr("Back up")
                visible: !page.app.backupRunning
                enabled: page.sizes !== null && page.chosenParts.length > 0
                onClicked: page.app.startBackup(page.chosenParts)
            }

            Column {
                x: units.gu(2)
                width: parent.width - units.gu(4)
                spacing: units.gu(1)
                visible: page.app.backupRunning

                ProgressBar {
                    width: parent.width
                    minimumValue: 0
                    maximumValue: Math.max(page.app.progressTotal, 1)
                    value: page.app.progressDone
                }
                Label {
                    textFormat: Text.PlainText
                    width: parent.width
                    wrapMode: Text.WordWrap
                    text: qsTr("Backing up… %1 of %2. You can leave this screen; keep the phone charging if it's a big backup.")
                          .arg(Format.size(page.app.progressDone)).arg(Format.size(page.app.progressTotal))
                }
            }

            Label {
                textFormat: Text.PlainText
                x: units.gu(2)
                width: parent.width - units.gu(4)
                visible: page.app.lastBackup !== null && !page.app.backupRunning
                wrapMode: Text.WordWrap
                text: page.app.lastBackup
                      ? qsTr("Done. Saved in Documents/Backups as %1 (%2).\n\nTo keep it safe if the phone is lost or broken, copy it to a computer: connect the phone with a USB cable and copy the file from Documents/Backups.")
                        .arg(page.app.lastBackup.out.split("/").pop()).arg(Format.size(page.app.lastBackup.bytes))
                      : ""
            }

            Label {
                textFormat: Text.PlainText
                x: units.gu(2)
                width: parent.width - units.gu(4)
                visible: page.app.backupError !== ""
                wrapMode: Text.WordWrap
                color: theme.palette.normal.negative
                text: qsTr("The backup failed: %1").arg(page.app.backupError)
            }
        }
    }
}
