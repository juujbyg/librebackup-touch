"""Test helpers: an empty history database with the phone's exact schema (v21)."""
import os
import sqlite3
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SCHEMA = os.path.join(HERE, "fixtures", "history-schema-v21.sql")
SAMPLE_ACCOUNT = "ofono/ofono/ril_0"
sys.path.insert(0, os.path.dirname(HERE))   # the utbackup package (tests run with python -I)


def new_history_db(path):
    with open(SCHEMA, encoding="utf-8") as f:
        sql = "".join(line for line in f if not line.startswith("-- schema_version"))
    c = sqlite3.connect(path)
    c.executescript(sql)
    if c.execute("select count(*) from schema_version").fetchone()[0] == 0:
        c.execute("insert into schema_version values (21)")
    c.commit()
    c.close()
    return path
