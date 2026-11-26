import os
import sqlite3
import tempfile
import unittest

from helpers import new_history_db


class FixtureTest(unittest.TestCase):
    def test_fixture_db_is_v21(self):
        with tempfile.TemporaryDirectory() as d:
            path = new_history_db(os.path.join(d, "history.sqlite"))
            c = sqlite3.connect(path)
            self.assertEqual(c.execute("select version from schema_version").fetchall(), [(21,)])
            triggers = {r[0] for r in c.execute("select name from sqlite_master where type='trigger'")}
            self.assertIn("text_events_insert_trigger", triggers)
            self.assertIn("voice_events_insert_trigger", triggers)
            c.close()


if __name__ == "__main__":
    unittest.main()
