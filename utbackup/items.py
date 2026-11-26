"""Contacts (vCard) and calendar (iCalendar) files: find what's new.

syncevolution --import adds every item it's given, so imports first drop the
items the phone already has: same UID, or for contacts without one, the same
name and phone numbers. Items are kept as their original text.
"""
import re

from utbackup.history import number_key


class ItemsError(Exception):
    pass


def _unfold(text):
    return re.sub(r"\r?\n[ \t]", "", text)


def _lines(item):
    return [l for l in _unfold(item).replace("\r\n", "\n").split("\n") if l]


def _props(item):
    """Yields (NAME, value) of top-level properties, parameters dropped."""
    for line in _lines(item):
        quoted, cut = False, -1
        for i, ch in enumerate(line):            # the first ':' outside "quoted" parameter values
            if ch == '"':
                quoted = not quoted
            elif ch == ":" and not quoted:
                cut = i
                break
        if cut < 0:
            continue
        head, value = line[:cut], line[cut + 1:]
        name = head.split(";", 1)[0].split(".")[-1].upper()   # "item1.TEL" -> TEL
        yield name, value.strip()


def _blocks(text, kind):
    """The BEGIN:kind ... END:kind blocks, as original text."""
    pattern = re.compile(r"^BEGIN:%s\r?$.*?^END:%s\r?(?:\n|$)" % (kind, kind), re.M | re.S | re.I)
    return [m.group(0) for m in pattern.finditer(text)]


def split_vcards(text):
    return _blocks(text, "VCARD")


def vcard_field(card, name):
    for n, v in _props(card):
        if n == name.upper():
            return v
    return None


def vcard_keys(card):
    keys = set()
    uid = vcard_field(card, "UID")
    if uid:
        keys.add("uid:" + uid)
    fn = " ".join((vcard_field(card, "FN") or "").lower().split())
    tels = sorted({number_key(v) for n, v in _props(card) if n == "TEL" and v})
    if fn or tels:
        keys.add("who:%s|%s" % (fn, ",".join(tels)))
    return keys


# PHOTO, LOGO, SOUND or KEY as one logical line (folded continuation lines included).
_MEDIA = re.compile(r"^(?:[\w-]+\.)?(?:PHOTO|LOGO|SOUND|KEY)[;:][^\r\n]*(?:\r?\n[ \t][^\r\n]*)*(?:\r?\n|$)", re.M | re.I)


def _is_remote(line):
    for _name, value in _props(line):
        v = value.lower()
        return "://" in v and not v.startswith("data:")
    return False


def strip_remote(card):
    """Drops photos, logos, sounds and keys given as web addresses: the address book could fetch
    them when the contact is shown, telling whoever made the file that it was opened. Photos
    stored inside the card are kept."""
    return _MEDIA.sub(lambda m: "" if _is_remote(m.group(0)) else m.group(0), card)


def new_vcards(incoming, existing):
    cards = split_vcards(incoming)
    if not cards:
        raise ItemsError("no contacts (vCard) found in the file")
    seen = set()
    for card in split_vcards(existing):
        seen |= vcard_keys(card)
    new = []
    for card in cards:
        keys = vcard_keys(card)
        if keys & seen:
            continue
        seen |= keys
        new.append(strip_remote(card))
    return new


def _event_key(event):
    props = dict(_props(event))
    uid = props.get("UID")
    if uid:
        return "uid:%s|%s" % (uid, props.get("RECURRENCE-ID", ""))
    return "what:%s|%s" % (props.get("SUMMARY", ""), props.get("DTSTART", ""))


def _calendar(zones, events):
    return "BEGIN:VCALENDAR\r\nVERSION:2.0\r\nPRODID:-//utbackup//import//EN\r\n" + \
        "".join(b if b.endswith("\n") else b + "\r\n" for b in zones + events) + "END:VCALENDAR\r\n"


def _zones(text):
    zones = []
    for z in _blocks(text, "VTIMEZONE"):
        if z not in zones:
            zones.append(z)
    return zones


def new_events(incoming, existing):
    """Returns (calendar text with only the new events, how many)."""
    if not _blocks(incoming, "VCALENDAR"):
        raise ItemsError("no calendar (iCalendar) found in the file")
    seen = {_event_key(e) for e in _blocks(existing, "VEVENT")}
    keep = []
    for event in _blocks(incoming, "VEVENT"):
        key = _event_key(event)
        if key not in seen:
            seen.add(key)
            keep.append(event)
    return _calendar(_zones(incoming), keep), len(keep)


def split_calendar(text):
    """One calendar text per event, each with all the time zones (syncevolution imports one item per file)."""
    zones = _zones(text)
    return [_calendar(zones, [e]) for e in _blocks(text, "VEVENT")]
