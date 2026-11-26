import os
import unittest

from helpers import HERE
from utbackup import items


def fixture(name):
    with open(os.path.join(HERE, "fixtures", name), encoding="utf-8", newline="") as f:
        return f.read()


VCF = fixture("contacts.vcf")
ICS = fixture("calendar.ics")


class ItemsTest(unittest.TestCase):
    def test_split_vcards(self):
        cards = items.split_vcards(VCF)
        self.assertEqual(len(cards), 3)
        self.assertTrue(cards[2].endswith("END:VCARD\r\n"))

    def test_new_vcards_skips_existing(self):
        # The phone has Ana (same UID) and Bruno written another way (no UID, other number format).
        phone = ("BEGIN:VCARD\r\nVERSION:3.0\r\nUID:test-contact-ana\r\nFN:Ana T.\r\nEND:VCARD\r\n"
                 "BEGIN:VCARD\r\nVERSION:3.0\r\nUID:eds-123\r\nFN:bruno test\r\nTEL:+1555010002\r\nEND:VCARD\r\n")
        new = items.new_vcards(VCF, phone)
        self.assertEqual([items.vcard_field(c, "FN") for c in new], ["Carla Test"])

    def test_new_vcards_dedups_within_file(self):
        self.assertEqual(len(items.new_vcards(VCF + VCF, "")), 3)

    def test_folded_lines(self):
        card = items.split_vcards(VCF)[2]
        self.assertEqual(items.vcard_field(card, "NOTE"), "a long note that is folded over two lines")

    def test_new_events_keeps_timezones(self):
        phone = "BEGIN:VCALENDAR\r\nBEGIN:VEVENT\r\nUID:test-event-1@utbackup\r\nSUMMARY:x\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n"
        text, n = items.new_events(ICS, phone)
        self.assertEqual(n, 1)
        self.assertIn("BEGIN:VTIMEZONE", text)
        self.assertIn("UID:test-event-2@utbackup", text)
        self.assertNotIn("UID:test-event-1@utbackup", text)
        self.assertTrue(text.startswith("BEGIN:VCALENDAR") and text.rstrip().endswith("END:VCALENDAR"))

    def test_split_calendar_one_event_per_file(self):
        files = items.split_calendar(ICS)
        self.assertEqual(len(files), 2)
        for f in files:
            self.assertEqual(f.count("BEGIN:VEVENT"), 1)
            self.assertIn("BEGIN:VTIMEZONE", f)
            self.assertTrue(f.startswith("BEGIN:VCALENDAR") and f.rstrip().endswith("END:VCALENDAR"))

    def test_eds_export_matches_by_name_and_number(self):
        # What the phone's address book exports after importing Ana: its own UID, quoted parameters.
        phone = ('BEGIN:VCARD\r\nVERSION:3.0\r\nFN:Ana Test\r\n'
                 'TEL;TYPE=CELL;X-EVOLUTION-E164=555010001,"+1:x":+1 555 010 001\r\n'
                 'UID:pas-id-667545771f86b380ef673a487a715dd140e43e44\r\nEND:VCARD')
        self.assertEqual(len(items.new_vcards(VCF, phone)), 2)

    def test_remote_photos_are_dropped(self):
        card = ("BEGIN:VCARD\r\nVERSION:3.0\r\nFN:Ana\r\n"
                "PHOTO;VALUE=uri:https://tracker.example/\r\n pixel.jpg?who=you\r\n"
                "item1.LOGO:http://tracker.example/logo.png\r\n"
                "PHOTO;ENCODING=b;TYPE=PNG:iVBORw0KGgo=\r\n"
                "TEL:+1555010009\r\nEND:VCARD\r\n")
        [kept] = items.new_vcards(card, "")
        self.assertNotIn("tracker", kept)
        self.assertNotIn("pixel", kept)
        self.assertIn("PHOTO;ENCODING=b;TYPE=PNG:iVBORw0KGgo=", kept)      # a photo inside the card stays
        self.assertEqual(items.vcard_field(kept, "FN"), "Ana")
        self.assertEqual(items.vcard_field(kept, "TEL"), "+1555010009")

    def test_not_a_vcard(self):
        with self.assertRaises(items.ItemsError):
            items.new_vcards("<html>hello</html>", "")
        with self.assertRaises(items.ItemsError):
            items.new_events("BEGIN:VCARD\r\nEND:VCARD\r\n", "")


if __name__ == "__main__":
    unittest.main()
