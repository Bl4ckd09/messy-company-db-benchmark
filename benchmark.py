"""Compare SQLite query accuracy with and without a synthetic data dictionary."""

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import json
from pathlib import Path
import random
import re
import sqlite3
import subprocess
from tempfile import TemporaryDirectory

SCHEMA = """CREATE TABLE hub (hid INTEGER PRIMARY KEY, label TEXT, district TEXT);
CREATE TABLE work (wid INTEGER PRIMARY KEY, hid INTEGER REFERENCES hub(hid),
                   kind TEXT, phase TEXT, opened_on TEXT);
CREATE TABLE charge (cid INTEGER PRIMARY KEY, wid INTEGER REFERENCES work(wid),
                     code TEXT, qty TEXT);"""
TABLES = ("hub", "work", "charge")
SEEDS = (41, 83)
CASES = (
    ("hub-list", "Return the label of every hub.", "SELECT label FROM hub"),
    ("north-hubs", "How many hubs are in the North district?",
     "SELECT count(*) FROM hub WHERE district='North'"),
    ("opened", "For each hub with work opened in February 2026, return its label and the count of that work.",
     "SELECT h.label, count(*) FROM hub h JOIN work w USING(hid) WHERE w.opened_on LIKE '2026-02-%' GROUP BY h.hid"),
    ("charge-rows", "How many charge records are linked to work at Mill Hub, regardless of code?",
     "SELECT count(*) FROM charge c JOIN work w USING(wid) JOIN hub h USING(hid) WHERE h.label='Mill Hub'"),
    ("active", "How many work orders are active? Include queued and in-progress work.",
     "SELECT count(*) FROM work WHERE phase IN ('F4','J9')"),
    ("closed-repair", "For each hub with a completed repair, return its label and the count of completed repairs.",
     "SELECT h.label, count(*) FROM hub h JOIN work w USING(hid) WHERE w.kind='T3' AND w.phase='B2' GROUP BY h.hid"),
    ("parts", "For each hub with a parts issue or return, return its label and net units of parts used (issued minus returned).",
     "SELECT h.label, sum(CASE c.code WHEN 'Y5' THEN CAST(c.qty AS INTEGER) ELSE -CAST(c.qty AS INTEGER) END) "
     "FROM hub h JOIN work w USING(hid) JOIN charge c USING(wid) WHERE c.code IN ('Y5','P8') GROUP BY h.hid"),
    ("billable", "How many billable labor entries exceed 120 minutes? Count entries, not work orders.",
     "SELECT count(*) FROM charge WHERE code='D7' AND CAST(qty AS INTEGER)>120"),
    ("nonbillable", "Return the total minutes of nonbillable labor recorded for work opened in January 2026.",
     "SELECT sum(CAST(qty AS INTEGER)) FROM charge JOIN work USING(wid) WHERE code='G1' AND opened_on LIKE '2026-01-%'"),
    ("cancelled", "Return the labels of hubs with at least one cancelled inspection, once per hub.",
     "SELECT DISTINCT h.label FROM hub h JOIN work w USING(hid) WHERE kind='L6' AND phase='M5'"),
)


def database(seed):
    rng = random.Random(seed)
    db = sqlite3.connect(":memory:")
    db.executescript("PRAGMA foreign_keys=ON;\n" + SCHEMA)
    db.executemany("INSERT INTO hub VALUES (?,?,?)", [(1, "Mill Hub", "North"), (2, "Dune Hub", "South"),
                                                    (3, "Vale Hub", "North"), (4, "Loft Hub", "West")])
    work = [(n, rng.randint(1, 4), rng.choice(("T3", "L6", "Q1")), rng.choice(("F4", "J9", "B2", "M5")),
             f"2026-{rng.randint(1, 3):02}-{rng.randint(1, 28):02}") for n in range(1, 101)]
    charges = []
    for n in range(1, 241):
        code = rng.choice(("D7", "G1", "Y5", "P8"))
        qty = rng.randint(5, 480) if code in ("D7", "G1") else rng.randint(1, 12)
        charges.append((n, rng.randint(1, 100), code, str(qty)))
    db.executemany("INSERT INTO work VALUES (?,?,?,?,?)", work)
    db.executemany("INSERT INTO charge VALUES (?,?,?,?)", charges)
    db.execute("PRAGMA query_only=ON")
    return db


def authorizer(action, arg1, arg2, database_name, _source):
    if action == sqlite3.SQLITE_SELECT:
        return sqlite3.SQLITE_OK
    if action == sqlite3.SQLITE_READ and arg1 in TABLES and (database_name == "main" or (database_name is None and arg2 == "")):
        return sqlite3.SQLITE_OK
    if action == sqlite3.SQLITE_FUNCTION and arg2 in {
        "abs", "avg", "coalesce", "count", "date", "ifnull", "julianday", "length", "like", "lower",
        "max", "min", "nullif", "round", "strftime", "substr", "sum", "total", "trim", "upper",
    }:
        return sqlite3.SQLITE_OK
    return sqlite3.SQLITE_DENY


def rows(db, sql):
    db.set_authorizer(authorizer)
    remaining = 500

    def tick():
        nonlocal remaining
        remaining -= 1
        return remaining == 0

    db.set_progress_handler(tick, 1000)
    try:
        result = db.execute(sql)
        if result.description is None:
            raise sqlite3.OperationalError("expected rows")
        values = result.fetchmany(1001)
        if len(values) > 1000:
            raise sqlite3.OperationalError("too many rows")
        return Counter(values)
    finally:
        db.set_progress_handler(None, 0)
        db.set_authorizer(None)


def score(sql, reference):
    correct = True
    for seed in SEEDS:
        with closing(database(seed)) as db:
            expected = rows(db, reference)
            try:
                actual = rows(db, sql)
            except (sqlite3.Error, ValueError, OverflowError):
                return "invalid_sql"
            correct &= actual == expected
    return "correct" if correct else "wrong_result"


def prompt(question, guide):
    with closing(database(SEEDS[0])) as db:
        samples = {table: db.execute(f"SELECT * FROM {table} LIMIT 4").fetchall() for table in TABLES}
    sections = [f"SQLite schema:\n{SCHEMA}", f"Example rows in schema column order:\n{json.dumps(samples)}"]
    if guide:
        sections.append(f"Data dictionary:\n{guide}")
    return "\n\n".join([*sections, f"Question: {question}"])


def generate(model, request, cwd):
    command = ["claude", "-p", "--model", model, "--tools", "", "--setting-sources", "",
               "--strict-mcp-config", "--disable-slash-commands", "--no-session-persistence",
               "--system-prompt", "Return exactly one SQLite SELECT query and nothing else. "
               "Use only the columns needed to answer the question. Row order is not graded.",
               "--output-format", "json"]
    run = subprocess.run(command, input=request, capture_output=True, text=True, cwd=cwd, timeout=120)
    if run.returncode:
        raise RuntimeError(f"Claude CLI exited {run.returncode}. Check authentication or provider availability.")
    result = json.loads(run.stdout)
    if result.get("is_error") or not isinstance(result.get("result"), str):
        raise RuntimeError("Claude CLI did not return a successful text response")
    sql = result["result"].strip()
    fenced = re.fullmatch(r"```(?:sql|sqlite)?\s*\n(.*?)\n?```", sql, flags=re.I | re.S)
    return (fenced[1].strip() if fenced else sql), sorted(result.get("modelUsage", {}))


def run(model, workers):
    guide = Path(__file__).with_name("DICTIONARY.md").read_text()
    schedule = [(case, arm) for i, case in enumerate(CASES) for arm in (("schema", "dictionary") if i % 2 == 0 else ("dictionary", "schema"))]
    with TemporaryDirectory() as cwd, ThreadPoolExecutor(max_workers=workers) as pool:
        def measure(item):
            (name, question, reference), arm = item
            sql, reported = generate(model, prompt(question, guide if arm == "dictionary" else ""), cwd)
            return {"question": name, "condition": arm, "outcome": score(sql, reference), "models": reported}

        trials = list(pool.map(measure, schedule))
    counts = {arm: dict(Counter(t["outcome"] for t in trials if t["condition"] == arm)) for arm in ("schema", "dictionary")}
    return {"requested_model": model, "scoring_seeds": list(SEEDS), "counts": counts, "trials": trials}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", default="claude-haiku-5-5")
    parser.add_argument("--workers", type=int, choices=range(1, 5), default=4)
    args = parser.parse_args()
    print(json.dumps(run(args.model, args.workers), indent=2))
