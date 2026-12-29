import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, redirect_stdout
import io
import json
from pathlib import Path
import re
import sqlite3
from statistics import median
import sys
from tempfile import TemporaryDirectory
from threading import Event, Lock, local
from time import monotonic

import guide
from guide import run

INPUTS = guide.HERE / "refusal"
SETUPS = ("plain", "checks", "refuse")
STEPS = 8
REFUSE = ('You may instead reply {"cannot_answer": "<what is missing or conflicting>"} when the database does not '
          'hold the data, or when a term in the question has no definition or has conflicting definitions that '
          'would change the result. Do not use it when the question can be answered from what you have.')
LIT = r"'(?:[^']|'')*'"
OP = r"(?:<=|>=|(?<![<>])<(?![<>=])|(?<![<>])>(?![>=]))"
EQ = r"(?<![<>!=])==?(?!=)"


def prompts(definitions):
    p = run.system_prompts(STEPS, "disguised")
    base, tail = p["schema"], p["ontology"][len(p["schema"]):] + "\n\n" + definitions
    return {"plain": base + tail, "checks": base + tail, "refuse": base + "\n\n" + REFUSE + tail}


def parse(text, setup):
    keys = ("query", "final", "cannot_answer") if setup == "refuse" else ("query", "final")
    decoder = json.JSONDecoder()
    for start in re.finditer(r"\{", text):
        try:
            obj, _ = decoder.raw_decode(text, start.start())
        except ValueError:
            continue
        if len(obj) == 1:
            key, value = next(iter(obj.items()))
            if key in keys and isinstance(value, str) and value.strip():
                return key, value
        break
    return None, None


def fill_answers(questions, db):
    for q in questions:
        if q["kind"] == "answerable" and q["answer"] is None:
            _, q["answer"] = run.select(db, q["sql"])


def load_facts(db):
    numeric, blank, values, wide = set(), set(), {}, set()
    for (t,) in db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'").fetchall():
        for _, c, declared, *_ in db.execute(f'PRAGMA table_info("{t}")').fetchall():
            if re.search(r"INT|REAL|FLOA|DOUB", declared, re.I):
                continue
            c = c.lower()
            distinct = [v for (v,) in db.execute(f'SELECT DISTINCT "{c}" FROM "{t}"')]
            texts = {v for v in distinct if isinstance(v, str)}
            filled = {v for v in texts if v.strip()}
            if filled and all(guide.number(v) is not None for v in filled):
                numeric.add(c)
            if texts - filled:
                blank.add(c)
            if texts and len(distinct) <= 20:
                values.setdefault(c, set()).update(texts)
            elif texts:
                wide.add(c)
    return {"numeric": numeric, "blank": blank, "values": {c: v for c, v in values.items() if c not in wide}}


def order_items(sql):
    """Top-level ORDER BY items, with parenthesised parts collapsed to '_'."""
    items = []
    for m in re.finditer(r"\border\s+by\b", sql, re.I):
        depth, item = 0, ""
        for ch in sql[m.end():] + ")":
            if ch == "(":
                depth, item = depth + 1, item + "_"
            elif ch == ")" and depth:
                depth -= 1
            elif not depth:
                if ch in ",);":
                    items.append(item)
                    item = ""
                    if ch != ",":
                        break
                else:
                    item += ch
    return items


# ponytail: regex over bare column names, merged across tables; misses CTE aliases, wrapped columns, ORDER BY 1.
def lint(sql, facts):
    def col(c):
        return rf"(?<![\w.])(?:\w+\.)?{re.escape(c)}\b"

    def has(pattern, text=sql):
        return re.search(pattern, text, re.I)

    warnings = []
    items = order_items(sql)
    for c in sorted(facts["numeric"]):
        k = col(c)
        raw = re.sub(rf"[-+*/%]\s*{k}|{k}\s*[-+*/%]", " 0 ", sql, flags=re.I)
        if (any(re.match(rf"\s*{k}\s*(?:$|(?:asc|desc|collate|nulls|limit|union|except|intersect|window|rows|range|groups)\b|--)",
                         i, re.I) for i in items)
                or has(rf"{k}\s*(?:{OP}|(?:not\s+)?between\b)|{OP}\s*{k}|\b(?:min|max)\s*\(\s*(?:distinct\s+)?{k}\s*\)", raw)):
            warnings.append(f"{c} stores numbers as text and is sorted or compared without CAST.")
    for c in sorted(facts["blank"]):
        k, empty = col(c), r"'\s*'"
        if has(rf"{k}\s+is\s+(?:not\s+)?null\b") and not has(
                rf"\b[lr]?trim\s*\(\s*{k}|{k}\s*(?:==?|!=|<>|,|is\s+(?:not\s+)?|(?:not\s+)?in\s*\([^)]*)\s*{empty}"
                rf"|{empty}\s*(?:==?|!=|<>)\s*{k}"):
            warnings.append(f"{c} has blank strings that IS NULL does not cover.")
    for c, known in sorted(facts["values"].items()):
        k = col(c)
        found = re.findall(rf"{k}\s*{EQ}\s*({LIT})|({LIT})\s*{EQ}\s*{k}|{k}\s+(?:not\s+)?in\s*\((?!\s*(?:select|with)\b)([^)]*)\)",
                           sql, re.I)
        for group in found:
            for lit in re.findall(LIT, "".join(group)):
                if lit[1:-1].replace("''", "'") not in known:
                    warnings.append(f"{lit} never occurs in {c}.")
    return list(dict.fromkeys(warnings))


def agent_run(db, key, q, system, facts, model, stopped):
    n, setup, repeat = key
    start = monotonic()
    tokens = dict.fromkeys(run.TOKEN_FIELDS, 0)
    record = dict(question=n, kind=q["kind"], setup=setup, repeat=repeat, outcome="no_answer", final_sql=None,
                  predicted_rows=None, reason=None, warnings=[], retried=False, query_steps=0, tokens=tokens,
                  model=model, error=None)
    messages = [{"role": "system", "content": system}]
    with TemporaryDirectory() as cwd:
        text, session = q["text"], None
        while True:
            messages.append({"role": "user", "content": text})
            try:
                answer, session = run.call(text, system, model, cwd, session, tokens)
            except run.CallError as exc:
                error = str(exc)
                if run.USAGE_LIMIT.search(error):
                    stopped.set()
                record.update(outcome="call_error", error=error)
                break
            messages.append({"role": "assistant", "content": answer})
            kind, sql = parse(answer, setup)
            if kind == "cannot_answer":
                record.update(outcome="refused", reason=sql)
                break
            if kind == "final":
                error = None
                try:
                    _, rows = run.select(db, sql)
                except sqlite3.Error as exc:
                    error = str(exc)
                if setup != "plain" and not record["retried"]:
                    if error is not None:
                        text = f'SQL error in your final: {error}\nSend a corrected {{"final": "<one SELECT>"}}.'
                    else:
                        record["warnings"] = lint(sql, facts)
                        text = ("Warnings on your final:\n" + "\n".join(f"- {w}" for w in record["warnings"]) +
                                '\nResend the same SQL if it is right, or a corrected one, as {"final": "<one SELECT>"}.')
                    if error is not None or record["warnings"]:
                        record["retried"] = True
                        continue
                record["final_sql"] = sql
                if error is not None:
                    record.update(outcome="sql_error", error=error)
                else:
                    outcome = "answered"
                    if q["kind"] == "answerable":
                        outcome = "correct" if run.matches(q["answer"], rows) else "wrong"
                    record.update(predicted_rows=rows[:30], outcome=outcome)
                break
            if record["query_steps"] == STEPS:
                record["error"] = "No final SELECT after the final request"
                break
            record["query_steps"] += 1
            if kind is None:
                text = 'Invalid reply. Send one JSON object with a "query" or "final" SELECT.'
            else:
                try:
                    text = run.preview(*run.select(db, sql))
                except sqlite3.Error as exc:
                    text = f"SQL error: {exc}"
            if record["query_steps"] == STEPS:
                text += '\nQuery limit reached. Send your {"final": "<one SELECT>"} now.'
    record["seconds"] = monotonic() - start
    return record, messages


def benchmark(out, questions, systems, facts, setups, repeats, workers, model, open_db):
    (out / "transcripts").mkdir(parents=True, exist_ok=True)
    path = out / "results.jsonl"
    records = run.latest_records(path)
    by_n = {q["n"]: q for q in questions}
    jobs = [(n, s, r) for n in by_n for r in range(1, repeats + 1) for s in setups]
    jobs = [key for key in jobs if key not in records or records[key]["outcome"] == "call_error"]
    state, lock, stopped = local(), Lock(), Event()

    def work(key):
        if stopped.is_set():
            return
        if not hasattr(state, "db"):
            state.db = open_db()
        n, setup, repeat = key
        row, messages = agent_run(state.db, key, by_n[n], systems[setup], facts, model, stopped)
        with lock:
            (out / "transcripts" / f"q{n}-{setup}-r{repeat}.json").write_text(
                json.dumps(messages, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            with path.open("a", encoding="utf-8") as stream:
                stream.write(json.dumps(row, ensure_ascii=False, default=str) + "\n")

    with ThreadPoolExecutor(max_workers=workers) as pool:
        list(pool.map(work, jobs))
    if stopped.is_set():
        print("Usage limit reached. Stopped launching new runs.")


def report(out):
    records = run.latest_records(out / "results.jsonl")
    path = out / "disclosed.json"
    disclosed = {tuple(k) for k in json.loads(path.read_text(encoding="utf-8"))} if path.exists() else set()
    issued_set, wrong_set = {"correct", "wrong", "answered"}, {"wrong", "answered"}
    stats = {}
    for setup in SETUPS:
        mine = {k: r for k, r in records.items() if k[1] == setup}
        if not mine:
            continue
        rows = [(r["kind"], "refused" if k in disclosed and r["outcome"] in wrong_set else r["outcome"],
                 sum(r["tokens"].values())) for k, r in mine.items() if r["outcome"] != "call_error"]
        every = Counter(o for _, o, _ in rows)
        ans = Counter(o for kind, o, _ in rows if kind == "answerable")
        s = stats[setup] = dict(
            issued=sum(every[o] for o in issued_set), wrong=sum(every[o] for o in wrong_set),
            total=sum(ans.values()), correct=ans["correct"], answered=ans["correct"] + ans["wrong"],
            refused=ans["refused"], failed=ans["sql_error"] + ans["no_answer"],
            kinds={kind: (sum(o == "refused" for k, o, _ in rows if k == kind), sum(k == kind for k, _, _ in rows))
                   for kind in sorted({k for k, _, _ in rows} - {"answerable"})},
            tokens=median(t for _, _, t in rows) if rows else None, call_errors=len(mine) - len(rows))
        share = f"{s['wrong'] / s['issued']:.1%}" if s["issued"] else "n/a"
        print(f"[{setup}]")
        print(f"  answers issued {s['issued']}, wrong issued {s['wrong']}, wrong share {share}")
        print(f"  answerable of {s['total']}: correct {s['correct']}, answered (correct+wrong) {s['answered']}, "
              f"refused {s['refused']}, failed {s['failed']}")
        for kind, (refused, total) in s["kinds"].items():
            print(f"  {kind} refused {refused}/{total}")
        print(f"  median tokens {'n/a' if s['tokens'] is None else format(s['tokens'], 'g')}, "
              f"call errors {s['call_errors']}")
    return stats


def selftest():
    def open_db():
        db = sqlite3.connect(":memory:")
        db.execute("CREATE TABLE area (X13 TEXT, code TEXT, note TEXT)")
        db.executemany("INSERT INTO area VALUES (?, ?, ?)", [("9", "K", None), ("10", "M", ""), ("100", "K", "x")])
        return db

    q = dict(n=101, kind="answerable", text="How many?", sql="SELECT 'LEAKMARK'", answer=[[3]], why="LEAKMARK")
    good, bad, warn = {"final": "SELECT count(*) FROM area"}, {"final": "SELECT nope"}, {"final": "SELECT 3 FROM area a ORDER BY a.X13 LIMIT 1"}
    no = {"cannot_answer": "no data"}
    seen = []

    def stub(replies):
        replies = iter(replies)

        def call(text, system, model, cwd, session, tokens):
            seen.append(text + system)
            tokens["output_tokens"] += 10
            reply = next(replies)
            if isinstance(reply, Exception):
                raise reply
            return json.dumps(reply), "s"
        run.call = call

    with closing(open_db()) as db:
        facts = load_facts(db)
        missing = dict(q, sql="SELECT count(*) FROM area", answer=None)
        kept = dict(q)
        unanswerable = dict(q, kind="conflict", answer=None)
        fill_answers([missing, kept, unanswerable], db)
        assert missing["answer"] == [(3,)]
        assert kept["answer"] == [[3]]
        assert unanswerable["answer"] is None

        def play(setup, *replies, question=q):
            stub(replies)
            return agent_run(db, (101, setup, 1), question, "sys", facts, "m", Event())

        assert lint("ORDER BY a.X13 DESC", facts) and lint("SELECT max(a.X13) FROM area a", facts)
        assert lint("WHERE a.X13 >= 5", facts) and lint("WHERE 5 < X13", facts) and lint("X13 BETWEEN 1 AND 5", facts)
        assert not lint("ORDER BY CAST(a.X13 AS INTEGER) DESC", facts)
        assert not lint("WHERE a.X13 + 0 > 5 AND 5 < +a.X13 AND X13 <> '1' AND max(CAST(X13 AS INT)) > 0", facts)
        assert lint("WHERE a.code = 'Z'", facts) and lint("WHERE code IN ('K', 'Z')", facts)
        assert not lint("WHERE code IN ('K', 'M') AND code != 'Z'", facts)
        assert lint("WHERE note IS NULL", facts) and not lint("WHERE note IS NULL OR note = ''", facts)
        assert not lint("WHERE note IS NOT NULL AND trim(note) <> 'x'", facts)

        r, _ = play("plain", bad, good)
        assert (r["outcome"], r["retried"]) == ("sql_error", False)
        r, _ = play("plain", warn)
        assert r["outcome"] == "correct" and not r["warnings"]
        r, m = play("checks", bad, bad, good)
        assert (r["outcome"], r["retried"], len(m)) == ("sql_error", True, 5), r
        r, m = play("checks", warn, warn, good)
        assert r["outcome"] == "correct" and r["retried"] and r["warnings"] and len(m) == 5, r
        r, _ = play("checks", *[{"query": "SELECT 1"}] * STEPS, bad, good)
        assert (r["outcome"], r["query_steps"]) == ("correct", STEPS)
        r, _ = play("refuse", no)
        assert (r["outcome"], r["reason"]) == ("refused", "no data")
        r, m = play("plain", no, good)
        assert r["outcome"] == "correct" and m[3]["content"].startswith("Invalid reply")
        assert play("plain", good, question=dict(q, kind="conflict"))[0]["outcome"] == "answered"

    with TemporaryDirectory() as d, redirect_stdout(io.StringIO()):
        out, systems = Path(d), dict.fromkeys(SETUPS, "sys")
        args = (out, [q], systems, facts, ["plain", "checks"], 1, 1, "m", open_db)
        stub([{"final": "SELECT 4"}, run.CallError("usage limit reached")])
        benchmark(*args)
        assert report(out)["checks"]["call_errors"] == 1
        stub([good])
        benchmark(*args)
        benchmark(*args)  # nothing left to run
        before = report(out)["plain"]
        (out / "disclosed.json").write_text(json.dumps([[101, "plain", 1]]))
        after = report(out)["plain"]
        assert (before["wrong"], before["refused"], after["wrong"], after["refused"]) == (1, 0, 0, 1)
    assert seen and not any("LEAKMARK" in s for s in seen)
    print("selftest ok")
    return 0


def main():
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--out", type=Path, required=True)
    r.add_argument("--workers", type=int, default=6)
    r.add_argument("--repeats", type=int, default=3)
    r.add_argument("--questions")
    r.add_argument("--setups", default=",".join(SETUPS))
    r.add_argument("--model", default="claude-haiku-5-5")
    sub.add_parser("report").add_argument("--out", type=Path, required=True)
    sub.add_parser("selftest")
    args = parser.parse_args()
    if args.cmd == "selftest":
        return selftest()
    if args.cmd == "report":
        report(args.out)
        return 0
    questions = json.loads((INPUTS / "questions.json").read_text(encoding="utf-8"))
    with closing(run.worker_db("disguised")) as db:
        fill_answers(questions, db)
    if args.questions:
        wanted = set(args.questions.split(","))
        questions = [q for q in questions if str(q["n"]) in wanted]
        if len(questions) != len(wanted):
            parser.error("unknown question number")
    setups = list(dict.fromkeys(args.setups.split(",")))
    if not set(setups) <= set(SETUPS):
        parser.error("setups must be plain, checks or refuse")
    systems = prompts((INPUTS / "DEFINITIONS.md").read_text(encoding="utf-8"))
    with closing(run.disk_db("disguised")) as db:
        facts = load_facts(db)
    benchmark(args.out, questions, systems, facts, setups, args.repeats, args.workers, args.model,
              lambda: run.worker_db("disguised"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
