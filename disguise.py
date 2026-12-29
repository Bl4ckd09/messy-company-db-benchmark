import argparse
from collections import Counter
from contextlib import closing
from itertools import groupby, zip_longest
import json
from pathlib import Path
import re
import sqlite3
from tempfile import NamedTemporaryFile


ROOT = Path(__file__).resolve().parent
ORIGINAL_DB = ROOT / "data/bird/financial.sqlite"
DISGUISED_DB = ROOT / "data/disguised/bank.sqlite"
MAP_PATH = ROOT / "disguise.json"
BLANK = (None, "", " ")


def read_only(path):
    return sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)


def load_map():
    return json.loads(MAP_PATH.read_text(encoding="utf-8"))


def quote(name):
    return '"' + name.replace('"', '""') + '"'


def literal(code):
    return "'" + code.replace("'", "''") + "'"


def identifiers(names):
    return ", ".join(map(quote, names))


def schema(db):
    return db.execute("SELECT name, sql FROM sqlite_schema WHERE sql IS NOT NULL ORDER BY name")


def columns(db, table):
    return list(db.execute(f"PRAGMA table_info({quote(table)})"))


def unique(names, label):
    names = list(names)
    if len(set(names)) != len(names):
        raise ValueError(f"{label}: names or codes collide")


def table_columns(db, mapping):
    tables = [name for (name,) in db.execute(
        "SELECT name FROM sqlite_schema WHERE type='table' ORDER BY name"
    )]
    unique((mapping["tables"][table].casefold() for table in tables), "tables")
    value_columns = set(mapping["values"])
    layouts = {}
    for table in tables:
        info = {row[1]: row for row in columns(db, table)}
        rename = mapping["columns"][table]
        unique((rename[col].casefold() for col in info), table)
        order = mapping["column_order"].get(table, list(info))
        if len(order) != len(info) or set(order) != info.keys():
            raise ValueError(f"{table}: column_order must list every column exactly once")
        layouts[table] = [info[col] for col in order]
        value_columns.difference_update(f"{table}.{col}" for col in info)
    if value_columns:
        raise ValueError(f"Unknown mapped value columns: {sorted(value_columns)}")
    for field, codes in mapping["values"].items():
        unique(codes.values(), field)
        if any(code in BLANK for code in (*codes, *codes.values())):
            raise ValueError(f"{field}: cannot remap blank codes")
    return layouts


def primary_key(info):
    return [col for _, col, _, _, _, rank in sorted(info, key=lambda row: row[-1]) if rank]


def create_table(db, table, info, mapping):
    rename = mapping["columns"][table]
    names = {col: quote(rename[col]) for _, col, *_ in info}
    width = max(map(len, names.values()))
    pk = primary_key(info)
    definitions = []
    for _, col, kind, required, default, _ in info:
        definition = f"{names[col]:<{width}} {kind}"
        if default is not None:
            definition += f" default {default}"
        definition += " not null" if required else " null"
        if pk == [col]:
            definition += "\n        primary key"
        definitions.append(definition)
    if len(pk) > 1:
        definitions.append(f"primary key ({identifiers(rename[col] for col in pk)})")
    foreign_keys = db.execute(f"PRAGMA foreign_key_list({quote(table)})")
    for _, group in groupby(foreign_keys, key=lambda row: row[0]):
        entries = list(group)
        _, _, target, _, _, on_update, on_delete, _ = entries[0]
        local = identifiers(rename[row[3]] for row in entries)
        refs = identifiers(mapping["columns"][target][row[4]] for row in entries)
        clause = f"foreign key ({local}) references {quote(mapping['tables'][target])} ({refs})"
        if on_update != "NO ACTION":
            clause += f" on update {on_update.lower()}"
        if on_delete != "NO ACTION":
            clause += f" on delete {on_delete.lower()}"
        definitions.append(clause)
    body = ",\n    ".join(definitions)
    return f"CREATE TABLE {quote(mapping['tables'][table])}\n(\n    {body}\n)"


def translators(mapping, table, names, reverse=False):
    for index, col in enumerate(names):
        field = f"{table}.{col}"
        if field in mapping["values"]:
            codes = mapping["values"][field]
            yield index, field, {new: old for old, new in codes.items()} if reverse else codes


def translate_rows(rows, translations):
    if not translations:
        yield from rows
        return
    for row in rows:
        row = list(row)
        for index, field, codes in translations:
            value = row[index]
            if value not in BLANK:
                try:
                    row[index] = codes[value]
                except KeyError:
                    raise ValueError(f"{field}: unmapped value {value!r}") from None
        yield tuple(row)


def build(source, mapping, layouts):
    DISGUISED_DB.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=DISGUISED_DB.parent, delete=False) as temp:
        path = Path(temp.name)
    try:
        with closing(sqlite3.connect(path)) as dest, dest:
            for table, info in layouts.items():
                dest.execute(create_table(source, table, info, mapping))
                names = [row[1] for row in info]
                rows = source.execute(f"SELECT {identifiers(names)} FROM {quote(table)}")
                translated = translate_rows(rows, list(translators(mapping, table, names)))
                slots = ", ".join("?" for _ in names)
                dest.executemany(f"INSERT INTO {quote(mapping['tables'][table])} VALUES ({slots})", translated)
        path.replace(DISGUISED_DB)
    finally:
        path.unlink(missing_ok=True)


def typed(row):
    return tuple((type(value), value) for value in row)


def check_rows(source, dest, mapping, layouts):
    for table, info in layouts.items():
        names = [row[1] for row in info]
        rename = mapping["columns"][table]
        pk = primary_key(info)
        # Every benchmark table has an unchanged integer primary key. Sorting on it
        # pairs full rows deterministically without retaining the ledger in Python.
        originals = source.execute(
            f"SELECT {identifiers(names)} FROM {quote(table)} ORDER BY {identifiers(pk)}"
        )
        disguised = dest.execute(
            f"SELECT {identifiers(rename[col] for col in names)} FROM {quote(mapping['tables'][table])}"
            f" ORDER BY {identifiers(rename[col] for col in pk)}"
        )
        restored = translate_rows(disguised, list(translators(mapping, table, names, reverse=True)))
        for row, recovered in zip_longest(originals, restored):
            if row is None or recovered is None or row != recovered or any(
                type(a) is not type(b) for a, b in zip(row, recovered)
            ):
                raise ValueError(f"{table}: original row {row!r} differs from restored row {recovered!r}")


def add_indexes(db, mapping=None):
    for table, col in (("trans", "account_id"), ("disp", "account_id"), ("disp", "client_id")):
        name, column = (mapping["tables"][table], mapping["columns"][table][col]) if mapping else (table, col)
        db.execute(f"CREATE INDEX {quote(f'bench_{name}_{column}')} ON {quote(name)}({quote(column)})")


def check_answers(dest, mapping, original_layouts):
    with closing(sqlite3.connect(":memory:")) as db:
        dest.backup(db)
        add_indexes(db, mapping)
        for table, names in original_layouts.items():
            reverse = {index: codes for index, _, codes in translators(mapping, table, names, reverse=True)}
            result = []
            for index, col in enumerate(names):
                expr = quote(mapping["columns"][table][col])
                if index in reverse:
                    cases = " ".join(f"WHEN {literal(new)} THEN {literal(old)}" for new, old in reverse[index].items())
                    expr = f"CASE {expr} {cases} ELSE {expr} END"
                result.append(f"{expr} AS {quote(col)}")
            db.execute(f"CREATE TEMP VIEW {quote(table)} AS SELECT {', '.join(result)} "
                       f"FROM main.{quote(mapping['tables'][table])}")
        for entry in json.loads((ROOT / "answers.json").read_text(encoding="utf-8")):
            actual = Counter(map(typed, db.execute(entry["sql"])))
            if actual != Counter(map(typed, entry["answer"])):
                raise ValueError(f"question {entry['n']}: restored SQL differs from the stored answer")


def check_schema(dest, mapping):
    renamings = [mapping["tables"], *mapping["columns"].values(), *mapping["values"].values()]
    blocked = {old for names in renamings for old, new in names.items() if old.casefold() != new.casefold()}
    tokens = re.compile(r"(?<!\w)(?:" + "|".join(map(re.escape, sorted(blocked))) + r")(?!\w)", re.I)
    for _, sql in schema(dest):
        # DATE is a declared type here, not an occurrence of the old date column.
        sql = re.sub(r'^( +"(?:[^"\n]|"")+" +)DATE\b', r"\1", sql, flags=re.M | re.I)
        if match := tokens.search(sql):
            raise ValueError(f"original identifier or code {match.group()!r} appears in the schema")


def main(argv=None):
    parser = argparse.ArgumentParser(description="Build or check the disguised SQLite benchmark.")
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args(argv)
    mapping = load_map()
    with closing(read_only(ORIGINAL_DB)) as source:
        layouts = table_columns(source, mapping)
        if not args.check:
            build(source, mapping, layouts)
            return 0
        original_layouts = {table: [row[1] for row in columns(source, table)] for table in layouts}
        with closing(read_only(DISGUISED_DB)) as dest:
            failed = False
            for label, check, inputs in (
                ("Rows", check_rows, (source, dest, mapping, layouts)),
                ("Answers", check_answers, (dest, mapping, original_layouts)),
                ("Schema", check_schema, (dest, mapping)),
            ):
                try:
                    check(*inputs)
                except (ValueError, KeyError, sqlite3.Error) as exc:
                    print(f"{label}: FAIL: {exc}")
                    failed = True
                else:
                    print(f"{label}: OK")
            return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
