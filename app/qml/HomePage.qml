import QtQuick 2.15
import Lomiri.Components 1.3

Page {
    id: page
    property var app
    property var nav

    header: PageHeader {
        title: qsTr("LibreBackup")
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
                width: parent.width - units.gu(4)
                x: units.gu(2)
                wrapMode: Text.WordWrap
                color: theme.palette.normal.backgroundSecondaryText
                text: qsTr("Everything stays on this phone. A backup is one file you can copy to a computer.")
            }

            HomeEntry {
                iconName: "save"
                title: qsTr("Back up this phone")
                subtitle: page.app.backupRunning ? qsTr("Backing up now…")
                                                 : qsTr("Messages, calls, contacts, calendar, photos and app data")
                onClicked: page.nav.push(Qt.resolvedUrl("BackupPage.qml"), {app: page.app})
            }
            HomeEntry {
                iconName: "history"
                title: qsTr("Restore a backup")
                subtitle: qsTr("Adds what's missing. Nothing is deleted or doubled.")
                onClicked: page.nav.push(Qt.resolvedUrl("RestorePage.qml"), {app: page.app, nav: page.nav})
            }
            HomeEntry {
                iconName: "import"
                title: qsTr("Bring data from another phone")
                subtitle: qsTr("Android messages and calls, contacts and calendars")
                onClicked: page.nav.push(Qt.resolvedUrl("ImportPage.qml"), {app: page.app, nav: page.nav})
            }
            HomeEntry {
                iconName: "share"
                title: qsTr("Move to an Android phone")
                subtitle: qsTr("Messages, calls, contacts and calendar in files Android can read")
                onClicked: page.nav.push(Qt.resolvedUrl("ExportPage.qml"), {app: page.app})
            }
            HomeEntry {
                iconName: "undo"
                title: qsTr("Undo an import or restore")
                subtitle: qsTr("Takes back out the messages and calls it added")
                onClicked: page.nav.push(Qt.resolvedUrl("UndoPage.qml"), {app: page.app})
            }
        }
    }
}
