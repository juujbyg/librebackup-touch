import QtQuick 2.15
import Lomiri.Components 1.3
import Lomiri.Components.Popups 1.3
import "format.js" as Format

Page {
    id: page
    property var app
    property var imports: []
    property bool loading: true
    property string message: ""

    header: PageHeader {
        title: qsTr("Undo")
    }

    function reload() {
        var self = page
        loading = true
        app.call("list_imports", [], function(reply) {
            if (!self)
                return
            self.loading = false
            if (reply.ok)
                self.imports = reply.result
            else
                self.message = reply.error
        })
    }

    function undo(importId) {
        var self = page
        loading = true
        app.call("undo", [importId], function(reply) {
            if (!self)
                return
            self.message = reply.ok ? qsTr("Removed %1.").arg(Format.items(reply.result.removed))
                                    : qsTr("It didn't work: %1").arg(reply.error)
            self.reload()
        })
    }

    function when(importId) {
        // ids are UTC times: 20261126-194910
        var d = new Date(Date.UTC(importId.substr(0, 4), importId.substr(4, 2) - 1, importId.substr(6, 2),
                                  importId.substr(9, 2), importId.substr(11, 2), importId.substr(13, 2)))
        return Qt.formatDateTime(d, Qt.locale().dateTimeFormat(Locale.ShortFormat))
    }

    Component.onCompleted: reload()

    Component {
        id: confirmDialog
        Dialog {
            id: dialog
            property string importId
            property int added
            title: qsTr("Undo this?")
            text: qsTr("What it added (%1) will be removed. Everything else stays.").arg(Format.items(dialog.added))
            Button {
                text: qsTr("Remove them")
                color: theme.palette.normal.negative
                onClicked: {
                    page.undo(dialog.importId)
                    PopupUtils.close(dialog)
                }
            }
            Button {
                text: qsTr("Cancel")
                onClicked: PopupUtils.close(dialog)
            }
        }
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
                visible: page.message !== ""
                text: page.message
            }

            Label {
                textFormat: Text.PlainText
                x: units.gu(2)
                width: parent.width - units.gu(4)
                wrapMode: Text.WordWrap
                visible: !page.loading && page.imports.length === 0
                color: theme.palette.normal.backgroundSecondaryText
                text: qsTr("Nothing to undo. Imports and restores that added messages or calls show up here.")
            }

            Repeater {
                model: page.imports
                delegate: ListItem {
                    height: layout.height
                    onClicked: PopupUtils.open(confirmDialog, page, {importId: modelData.id, added: modelData.added})
                    ListItemLayout {
                        id: layout
                        title.text: modelData.kind === "restore" ? qsTr("Restore") : qsTr("Import from Android")
                        title.textFormat: Text.PlainText
                        subtitle.text: page.when(modelData.id) + " · " + Format.items(modelData.added)
                        subtitle.textFormat: Text.PlainText
                        Icon {
                            name: "undo"
                            width: units.gu(3)
                            height: width
                            SlotsLayout.position: SlotsLayout.Trailing
                        }
                    }
                }
            }
        }
    }
}
