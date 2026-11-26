# LibreBackup

Back up an Ubuntu Touch phone to one file, restore it without duplicates, and
bring messages, calls, contacts and calendars over from another phone.
Everything stays on the phone: no account, no cloud, no network code at all.

- **Back up**: messages and calls, contacts, calendar, photos/music/videos/documents
  and app data, into one `.tar` file in `Documents/Backups`. Copy it to a
  computer over USB to keep it safe.
- **Restore**: adds what's missing from a backup. Nothing on the phone is
  deleted or replaced, and restoring twice adds nothing.
- **Bring data from another phone**: Android messages and call logs (from the
  free "SMS Backup & Restore" app), contacts (`.vcf` from any phone, Google or
  iCloud) and calendars (`.ics`).
- **Move to an Android phone**: messages and calls in the format "SMS Backup &
  Restore" reads on Android, plus `contacts.vcf` and `calendar.ics`, in a
  folder under `Documents/Backups`. Nothing on the phone changes.
- **Undo**: any import or restore that added messages or calls can be taken
  back out exactly.

Every restore and import first shows what it would add, and writes nothing
until you tap the button.

The app (`app/`, QML) runs on top of an engine (`utbackup/`, Python standard
library only) that also has a command line.

## Security and privacy

LibreBackup is an **unconfined** app: it runs without the usual app sandbox.
No sandbox permission lets an app read and write the messages database, the
address book and calendar, or other apps' data folders, and a backup app needs
all of them. Because of that, it was built to be easy to check:

- **No network.** There is no network code in the engine or the app (no
  sockets, HTTP or web content), and no remote images or links are loaded.
- **No shell, no plugins.** The only programs it runs are `syncevolution`
  (address book and calendar) and `click list` (installed apps), with fixed
  arguments. No `eval`, `pickle` or downloaded code.
- **Preview first.** Restores and imports run once without writing to report
  counts. Writing needs a tap.
- **Undo.** Before messages are changed, a copy of the messages database is
  kept (last 5, in `~/.local/share/utbackup/safety/`, owner-only), and what was
  added is recorded so it can be removed again.
- **Private files.** Backups (`Documents/Backups`, folder and files) and the
  app's own records are readable by the owner only. A backup holds all your
  messages and is **not encrypted**: keep the file somewhere private.
- **Hostile backup files.** A backup may come from someone else, so restoring
  one is limited:
  - files go only into Pictures, Music, Videos and Documents, never elsewhere
    in the home folder (no start-up files or settings);
  - app data goes only to apps installed on this phone, and only when that
    app has no data yet;
  - nothing is overwritten, links are never followed, every file must match
    the SHA-256 in the backup's manifest;
  - a message's picture is restored only if the picture is inside the backup,
    so a message can't point at another file on the phone;
  - the backup's messages database must have exactly the history service's
    layout (tables, not views), and SQLite runs it with `trusted_schema=OFF`.
- **Hostile import files.** Android XML is read with a streaming parser that
  refuses DTDs and entities (billion laughs, external entities) and caps
  message, attachment and file sizes. Contact photos given as web addresses
  are dropped (they could tell the sender when a contact was opened); photos
  stored inside the card are kept. Names of files are always shown as plain
  text.

Only restore backups you trust: a backup made by someone else can add
messages, contacts and files that look real.

Found a security problem? Open an issue without the details and ask for a
private contact, or describe it if it isn't sensitive.

## Command line

```
python3 -I bin/utbackup backup --out ~/Documents/Backups/phone.tar [--parts messages,contacts,calendar,files,apps]
python3 -I bin/utbackup inspect FILE
python3 -I bin/utbackup restore FILE [--parts ...] [--yes]
python3 -I bin/utbackup import-android sms-or-calls.xml [--yes]
python3 -I bin/utbackup import-contacts contacts.vcf [--yes]
python3 -I bin/utbackup import-calendar calendar.ics [--yes]
python3 -I bin/utbackup undo ID
python3 -I bin/utbackup export-android [--parts messages,contacts,calendar]
```

Without `--yes`, `restore` and the imports only report what they would add.
Output is one line of JSON with counts, never message text or numbers.

## What's in a backup

A plain `.tar`: `messages/` (the history database and attachments),
`contacts/contacts.vcf`, `calendar/calendar.ics`, `files/` (Pictures, Music,
Videos, Documents, without `Documents/Backups`), `apps/`
(`~/.local/share/<app>` and `~/.config/<app>` of installed apps), and
`manifest.json` last, with each file's size and SHA-256. A backup cut short
stays `<name>.part` and is never restored.

## Limits (version 0.1)

- No encryption (see above).
- Group conversations (group MMS) aren't restored, imported or exported; they are counted.
- The Android export was checked by reading it back with this app's importer,
  not yet by restoring it on a real Android phone.
- App data is restored only for installed apps whose folders are still empty.
- iPhone messages, WhatsApp, Signal, Waydroid and Libertine aren't covered.
- Messages must be closed while restoring or importing messages.

## Build and tests

- Click: `app/build.sh PHONE-IP` (root over SSH; `PHONE_KEY=<key file>` to pick a key) assembles the package and runs
  `click build` on the phone (arch `all`, framework `ubuntu-touch-24.04-1.x`).
- PC: `python3 -I -m unittest discover -s tests` (71 tests: hostile backups,
  hostile Android files, export to Android read back through the importer,
  contacts, calendar, archive, history database, app API and bridge).
- Phone (root, from a copy in `/home/phablet/...`): `tests/phone/eds-check.sh`
  and `tests/phone/history-check.sh` run throwaway address book, calendar and
  history services on a private D-Bus and check the real data is untouched;
  `tests/phone/app-shots.sh` opens every screen on a fake home folder.

## License

GPL-3.0 (see `LICENSE`).
