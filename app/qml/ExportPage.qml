import QtQuick 2.15
import Lomiri.Components 1.3
import "format.js" as Format

Page {
    id: page
    property var app
    property var sizes: null
    property var result: null
    property bool running: false
    property string error: ""

    property var picked: ({messages: true, contacts: true, calendar: true})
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

    function describe(part) {
        if (!sizes)
            return qsTr("Counting…")
        if (part === "messages")
            return Format.messages(sizes.messages.texts, sizes.messages.calls)
        return sizes[part].available ? (part === "contacts" ? qsTr("Everything in the address book")
                                                            : qsTr("Everything in the calendar"))
                                     : qsTr("Not available on this phone")
    }

    function start() {
        var self = page
        running = true
        error = ""
        result = null
        app.call("export_android", [chosenParts], function(reply) {
            if (!self)
                return
            self.running = false
            if (reply.ok)
                self.result = reply.result
            else
                self.error = reply.error
        })
    }

    function doneText(r) {
        var lines = [qsTr("Done. The files are in %1:").arg(r.folder)]
        if (r.texts !== undefined)
            lines.push("• " + Format.messages(r.texts, r.calls))
        if (r.contacts !== undefined)
            lines.push("• " + (r.contacts === 1 ? qsTr("1 contact") : qsTr("%1 contacts").arg(r.contacts)))
        if (r.events !== undefined)
            lines.push("• " + (r.events === 1 ? qsTr("1 calendar event") : qsTr("%1 calendar events").arg(r.events)))
        if (r.group_skipped)
            lines.push("• " + qsTr("Group conversations left out: %1").arg(r.group_skipped))
        if (r.attachments_missing)
            lines.push("• " + qsTr("Pictures that couldn't be found: %1").arg(r.attachments_missing))
        lines.push("")
        lines.push(qsTr("On the Android phone:"))
        lines.push(qsTr("1. Copy the folder over with a USB cable, through a computer."))
        if (r.texts !== undefined)
            lines.push(qsTr("2. Messages and calls: install \"SMS Backup & Restore\", tap Restore and pick the sms and calls files."))
        if (r.contacts !== undefined)
            lines.push(qsTr("3. Contacts: open contacts.vcf with the Contacts app."))
        if (r.events !== undefined)
            lines.push(qsTr("4. Calendar: open calendar.ics with the Calendar app, or import it at calendar.google.com."))
        lines.push("")
        lines.push(qsTr("The files hold your messages and aren't encrypted. Delete them from any computer that isn't yours once you're done."))
        return lines.join("\n")
    }

    header: PageHeader {
        title: qsTr("Move to an Android phone")
    }

    Component.onCompleted: {
        var self = page
        app.call("sizes", [], function(reply) {
            if (!self)
                return
            if (reply.ok)
                self.sizes = reply.result
            else
                self.error = reply.error
        })
    }

    ListModel {
        id: partsModel
        ListElement { part: "messages"; label: qsTr("Messages and calls") }
        ListElement { part: "contacts"; label: qsTr("Contacts") }
        ListElement { part: "calendar"; label: qsTr("Calendar") }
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

            Label {
                textFormat: Text.PlainText
                x: units.gu(2)
                width: parent.width - units.gu(4)
                wrapMode: Text.WordWrap
                color: theme.palette.normal.backgroundSecondaryText
                text: qsTr("Makes files an Android phone can take in. Nothing on this phone changes.")
            }

            Repeater {
                model: partsModel
                delegate: ListItem {
                    height: rowLayout.height
                    enabled: !page.running
                    onClicked: toggle.checked = !toggle.checked

                    ListItemLayout {
                        id: rowLayout
                        title.text: model.label
                        title.textFormat: Text.PlainText
                        subtitle.text: page.describe(model.part)
                        subtitle.textFormat: Text.PlainText
                        Switch {
                            id: toggle
                            checked: model.part === "messages" || !page.sizes || page.sizes[model.part].available
                            onCheckedChanged: page.setPart(model.part, checked)
                            SlotsLayout.position: SlotsLayout.Trailing
                        }
                    }
                }
            }

            Button {
                x: units.gu(2)
                width: parent.width - units.gu(4)
                color: theme.palette.normal.positive
                text: qsTr("Make the files")
                visible: !page.running
                enabled: page.sizes !== null && page.chosenParts.length > 0
                onClicked: page.start()
            }

            ActivityIndicator {
                anchors.horizontalCenter: parent.horizontalCenter
                running: page.running
                visible: page.running
            }

            Label {
                textFormat: Text.PlainText
                x: units.gu(2)
                width: parent.width - units.gu(4)
                visible: page.result !== null
                wrapMode: Text.WordWrap
                text: page.result ? page.doneText(page.result) : ""
            }

            Label {
                textFormat: Text.PlainText
                x: units.gu(2)
                width: parent.width - units.gu(4)
                visible: page.error !== ""
                wrapMode: Text.WordWrap
                color: theme.palette.normal.negative
                text: qsTr("It didn't work: %1").arg(page.error)
            }
        }
    }
}
