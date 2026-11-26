.pragma library

function size(bytes) {
    if (bytes === undefined || bytes === null)
        return ""
    if (bytes < 1024)
        return qsTr("%1 bytes").arg(bytes)
    var units = [qsTr("KB"), qsTr("MB"), qsTr("GB")]
    var value = bytes / 1024
    var i = 0
    while (value >= 1024 && i < units.length - 1) {
        value /= 1024
        i++
    }
    return (value < 10 ? value.toFixed(1) : Math.round(value)) + " " + units[i]
}

function messages(texts, calls) {
    var t = texts === 1 ? qsTr("1 message") : qsTr("%1 messages").arg(texts)
    var c = calls === 1 ? qsTr("1 call") : qsTr("%1 calls").arg(calls)
    return qsTr("%1 and %2").arg(t).arg(c)
}

function files(n) {
    return n === 1 ? qsTr("1 file") : qsTr("%1 files").arg(n)
}

function apps(n) {
    return n === 1 ? qsTr("1 app") : qsTr("%1 apps").arg(n)
}

function items(n) {
    return n === 1 ? qsTr("1 message or call") : qsTr("%1 messages and calls").arg(n)
}

// Lines that say what a preview found or what was done. `restore` is the reply of
// preview_restore/restore; `imported` the reply of preview_import/run_import.
function restoreLines(r, done) {
    var lines = []
    if (r.messages) {
        lines.push((done ? qsTr("Added: %1") : qsTr("New: %1")).arg(messages(r.messages.texts, r.messages.calls)))
        if (r.messages.group_threads_skipped)
            lines.push((r.messages.group_threads_skipped === 1 ? qsTr("1 group conversation can't be restored yet") : qsTr("%1 group conversations can't be restored yet").arg(r.messages.group_threads_skipped)))
    }
    if (r.files) {
        lines.push((done ? qsTr("Photos and files copied back: %1") : qsTr("Photos and files to copy back: %1")).arg(r.files.files))
        if (r.files.refused)
            lines.push(qsTr("Left out for safety (outside Pictures, Music, Videos and Documents, or not a plain file): %1").arg(r.files.refused))
    }
    if (r.apps) {
        if (r.apps.apps.length)
            lines.push(qsTr("App data for %1").arg(apps(r.apps.apps.length)))
        if (r.apps.not_installed)
            lines.push(r.apps.not_installed === 1 ? qsTr("1 app isn't installed here, so its data is left out")
                                                  : qsTr("%1 apps aren't installed here, so their data is left out").arg(r.apps.not_installed))
        if (r.apps.kept.length)
            lines.push((r.apps.kept.length === 1 ? qsTr("1 app already has data and is left as it is") : qsTr("%1 apps already have data and are left as they are").arg(r.apps.kept.length)))
    }
    if (r.contacts)
        lines.push(r.contacts.skipped ? qsTr("Contacts: not available on this phone") : qsTr("New contacts: %1").arg(r.contacts.items))
    if (r.calendar)
        lines.push(r.calendar.skipped ? qsTr("Calendar: not available on this phone") : qsTr("New calendar events: %1").arg(r.calendar.items))
    return lines
}

function importLines(kind, r, done) {
    var lines = []
    if (kind === "android") {
        if (r.found)
            lines.push((r.found.threads === 1 ? qsTr("In the file: %1 in 1 conversation").arg(messages(r.found.texts, r.found.calls)) : qsTr("In the file: %1 in %2 conversations").arg(messages(r.found.texts, r.found.calls)).arg(r.found.threads)))
        lines.push((done ? qsTr("Added: %1") : qsTr("New: %1")).arg(messages(r.texts, r.calls)))
        if (r.skipped)
            lines.push(qsTr("Already on this phone: %1").arg(r.skipped))
        if (r.group_mms_skipped)
            lines.push(qsTr("Group messages left out: %1").arg(r.group_mms_skipped))
    } else {
        var what = kind === "contacts" ? qsTr("contacts") : qsTr("calendar events")
        lines.push((done ? qsTr("Added %1: %2") : qsTr("New %1: %2")).arg(what).arg(r.items))
        if (r.already_there)
            lines.push(qsTr("Already on this phone: %1").arg(r.already_there))
    }
    return lines
}

function kindName(kind) {
    if (kind === "android")
        return qsTr("Messages and calls (Android)")
    if (kind === "contacts")
        return qsTr("Contacts")
    return qsTr("Calendar")
}

function date(seconds) {
    return Qt.formatDateTime(new Date(seconds * 1000), Qt.locale().dateTimeFormat(1))   // 1: Locale.ShortFormat
}
