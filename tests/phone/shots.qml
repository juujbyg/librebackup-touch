// Screen test: opens each LibreBackup screen on a fake home (UTBACKUP_HOME) and saves pictures to $SHOTS.
import QtQuick 2.15

Item {
    id: harness
    width: 540
    height: 1080
    property int step: 0
    property var page: null
    // Filled in by app-shots.sh in its copy of this file.
    property string out: "@OUT@"
    property string backupPath: "@BACKUP@"
    property string importPath: "@IMPORT@"
    property string appDir: "@APP@"

    Loader {
        id: loader
        anchors.fill: parent
        source: "file://" + harness.appDir + "/Main.qml"
    }

    function shot(name) {
        loader.item.grabToImage(function(r) {
            r.saveToFile(harness.out + "/" + name + ".png")
            console.log("SHOT " + name)
        })
    }
    function push(file, props) {
        props.app = loader.item
        if (file === "RestorePage.qml" || file === "ImportPage.qml") props.nav = loader.item.pageStack
        page = loader.item.pageStack.push("file://" + appDir + "/" + file, props)
    }

    Timer {
        interval: 3000
        repeat: true
        running: loader.status === Loader.Ready
        onTriggered: {
            var app = loader.item
            if (!app.ready) return
            switch (harness.step++) {
            case 0: shot("1-home"); break
            case 1: push("BackupPage.qml", {}); break
            case 2: shot("2-backup"); break
            case 3: app.pageStack.pop(); push("RestorePage.qml", {}); break
            case 4: shot("3-restore-list"); break
            case 5: push("PreviewPage.qml", {mode: "restore", path: harness.backupPath, name: "backup-test.tar"}); break
            case 6: shot("4-restore-preview"); break
            case 7: app.pageStack.pop(); app.pageStack.pop(); push("ImportPage.qml", {}); break
            case 8: shot("5-import-list"); break
            case 9: push("PreviewPage.qml", {mode: "import", path: harness.importPath, name: "sms-test.xml", kind: "android"}); break
            case 10: shot("6-import-preview"); console.log("PHASE " + harness.page.phase); break
            case 11: harness.page.go(); break
            case 12: shot("7-imported"); console.log("PHASE " + harness.page.phase); break
            case 13: app.pageStack.pop(); app.pageStack.pop(); push("UndoPage.qml", {}); break
            case 14: shot("8-undo-list"); console.log("IMPORTS " + harness.page.imports.length); break
            case 15: harness.page.undo(harness.page.imports[0].id); break
            case 16: shot("9-undone"); console.log("IMPORTS " + harness.page.imports.length + " " + harness.page.message); break
            default: Qt.quit()
            }
        }
    }
}
