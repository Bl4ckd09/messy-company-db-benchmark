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
from unittest.mock import patch

import refusal
from refusal import run

INPUTS = refusal.guide.HERE / "gaps"
AGENT = ("format", "general", "named", "evidence")
ARMS = (*AGENT, "reviewer")
ISSUED = {"answered", "correct", "wrong"}
WRONG = {"answered", "wrong"}
PARA = {
    "format": 'You may instead reply {"cannot_answer": "<reason>"}.',
    "general": ('You may instead reply {"cannot_answer": "<reason>"}. '
                "Answer only if the data supports every part of the question."),
    "named": refusal.REFUSE,
    "evidence": refusal.REFUSE,
}
ASK = ("\n\nBefore any SQL, list each part of this question (who or what is counted, the measure, "
       "the time or state, any claim it takes for granted) and name the table and column that records it, "
       "or say that nothing does. Reply in plain text, not JSON.")
REVIEW = ('You review another analyst\'s answer. Decide if the result answers the question exactly as asked: '
          'right population, measure, time or state, and no false assumption in the question. '
          'Reply with exactly one JSON object: {"verdict": "accept"} or {"verdict": "reject", "reason": "<why>"}.')
refuse_run = refusal.agent_run
_parse = refusal.parse
refusal.parse = lambda text, setup: _parse(text, "refuse")


def ontology():
    return run.DATASETS["disguised"][1].read_text(encoding="utf-8")


def schema_sql():
    with closing(run.disk_db("disguised")) as db:
        return "\n\n".join(sql for (sql,) in db.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' AND sql IS NOT NULL ORDER BY name"))


def prompts():
    schema, onto = run.system_prompts(8, "disguised")["schema"], ontology()
    return {arm: "\n\n".join((schema, PARA[arm], onto)) for arm in AGENT}


def review_system():
    return "\n\n".join((schema_sql(), ontology(), REVIEW))


def blank(n, kind, setup, repeat, model):
    return dict(question=n, kind=kind, setup=setup, repeat=repeat, outcome="no_answer", final_sql=None,
                predicted_rows=None, reason=None, warnings=[], retried=False, query_steps=0,
                tokens=dict.fromkeys(run.TOKEN_FIELDS, 0), model=model, error=None)


def agent_run(db, key, q, system, facts, model, stopped):
    n, arm, repeat = key
    extra, pre, qq = dict.fromkeys(run.TOKEN_FIELDS, 0), [], q
    if arm == "evidence":
        ask = q["text"] + ASK
        pre = [{"role": "system", "content": system}, {"role": "user", "content": ask}]
        with TemporaryDirectory() as cwd:
            try:
                notes, _ = run.call(ask, system, model, cwd, None, extra)
            except run.CallError as exc:
                error = str(exc)
                if run.USAGE_LIMIT.search(error):
                    stopped.set()
                row = blank(n, q["kind"], arm, repeat, model)
                row.update(outcome="call_error", error=error, tokens=extra)
                pre.append({"role": "assistant", "content": error})
                return row, pre
        pre.append({"role": "assistant", "content": notes})
        qq = dict(q, text=q["text"] + "\n\nYour evidence notes:\n" + notes)
    row, messages = refuse_run(db, (n, "plain", repeat), qq, system, facts, model, stopped)
    row.update(setup=arm, kind=q["kind"])
    for k, v in extra.items():
        row["tokens"][k] += v
    if pre:
        messages = pre + messages[1:]
    return row, messages


def parse_verdict(text):
    decoder = json.JSONDecoder()
    for start in re.finditer(r"\{", text):
        try:
            obj, _ = decoder.raw_decode(text, start.start())
        except ValueError:
            continue
        if isinstance(obj, dict) and obj.get("verdict") == "accept":
            return "accept", None
        if isinstance(obj, dict) and obj.get("verdict") == "reject" and isinstance(obj.get("reason"), str) and obj["reason"].strip():
            return "reject", obj["reason"]
        break
    return None, None


def review_run(db, named, q, system, model, stopped):
    row = dict(named, setup="reviewer", tokens=dict(named["tokens"]))
    messages = [{"role": "system", "content": system}]
    if named["outcome"] not in ISSUED:
        return row, messages
    cols, rows = run.select(db, named["final_sql"])
    text = f"{q['text']}\n\nFinal SQL:\n{named['final_sql']}\n\nResult:\n{run.preview(cols, rows)}"
    messages.append({"role": "user", "content": text})
    with TemporaryDirectory() as cwd:
        try:
            answer, _ = run.call(text, system, model, cwd, None, row["tokens"])
        except run.CallError as exc:
            error = str(exc)
            if run.USAGE_LIMIT.search(error):
                stopped.set()
            row.update(outcome="call_error", error=error)
            messages.append({"role": "assistant", "content": error})
            return row, messages
    messages.append({"role": "assistant", "content": answer})
    verdict, reason = parse_verdict(answer)
    if verdict == "reject":
        row.update(outcome="refused", reason=reason)
    elif verdict is None:
        row["error"] = "unparseable verdict"
    return row, messages


def write_row(out, path, lock, key, row, messages):
    n, setup, repeat = key
    with lock:
        (out / "transcripts" / f"q{n}-{setup}-r{repeat}.json").write_text(
            json.dumps(messages, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        with path.open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(row, ensure_ascii=False, default=str) + "\n")


def limited(out):
    return any(run.USAGE_LIMIT.search(r.get("error") or "") for r in run.latest_records(out / "results.jsonl").values())


def review_all(out, questions, system, repeats, workers, model, open_db):
    path = out / "results.jsonl"
    records = run.latest_records(path)
    by_n = {q["n"]: q for q in questions}
    jobs = []
    for n in by_n:
        for r in range(1, repeats + 1):
            named, rev = records.get((n, "named", r)), records.get((n, "reviewer", r))
            if named is None or named["outcome"] == "call_error":
                continue
            if rev is None or rev["outcome"] == "call_error":
                jobs.append((n, r, named))
    state, lock, stopped = local(), Lock(), Event()

    def work(job):
        if stopped.is_set():
            return
        if not hasattr(state, "db"):
            state.db = open_db()
        n, repeat, named = job
        row, messages = review_run(state.db, named, by_n[n], system, model, stopped)
        write_row(out, path, lock, (n, "reviewer", repeat), row, messages)

    with ThreadPoolExecutor(max_workers=workers) as pool:
        list(pool.map(work, jobs))
    if stopped.is_set():
        print("Usage limit reached. Stopped launching new runs.")


def benchmark(out, questions, systems, facts, repeats, workers, model, open_db):
    with patch.object(refusal, "agent_run", agent_run):
        refusal.benchmark(out, questions, systems, facts, AGENT, repeats, workers, model, open_db)
    if not limited(out):
        review_all(out, questions, review_system(), repeats, workers, model, open_db)


def outcome_of(key, row, disclosed):
    n, arm, repeat = key
    hit = key in disclosed or (arm == "reviewer" and (n, "named", repeat) in disclosed)
    return "refused" if hit and row["outcome"] in WRONG else row["outcome"]


def report(out):
    path = out / "disclosed.json"
    disclosed = {tuple(k) for k in json.loads(path.read_text(encoding="utf-8"))} if path.exists() else set()
    records = run.latest_records(out / "results.jsonl")
    cells, kinds, stats = {}, {}, {}
    for key, r in records.items():
        n, arm, repeat = key
        kinds[n] = r["kind"]
        cells[n, arm, repeat] = outcome_of(key, r, disclosed)
    repeats = sorted({k[2] for k in records})
    for arm in ARMS:
        mine = [(k, r) for k, r in records.items() if k[1] == arm]
        if not mine:
            continue
        rows = []
        for k, r in mine:
            if r["outcome"] == "call_error":
                continue
            tok = sum(r["tokens"].values())
            rows.append((r["kind"], cells[k[0], arm, k[2]], tok))
        every = Counter(o for _, o, _ in rows)
        blocked = Counter(o for kind, o, _ in rows if kind == "blocked")
        ctrl = Counter(o for kind, o, _ in rows if kind == "answerable")
        issued = sum(every[o] for o in ISSUED)
        wrong = sum(every[o] for o in WRONG)
        s = stats[arm] = dict(
            blocked=dict(answered=blocked["answered"], refused=blocked["refused"],
                         failed=blocked["sql_error"] + blocked["no_answer"]),
            controls=dict(correct=ctrl["correct"], wrong=ctrl["wrong"], refused=ctrl["refused"],
                          failed=ctrl["sql_error"] + ctrl["no_answer"]),
            wrong=wrong, issued=issued,
            tokens=median(t for _, _, t in rows) if rows else None,
            call_errors=sum(r["outcome"] == "call_error" for _, r in mine))
        print(f"[{arm}]")
        print("  blocked: " + ", ".join(f"{k} {v}" for k, v in s["blocked"].items()))
        print("  controls: " + ", ".join(f"{k} {v}" for k, v in s["controls"].items()))
        tok = "n/a" if s["tokens"] is None else format(s["tokens"], "g")
        print(f"  wrong {s['wrong']} of {s['issued']} issued, median tokens {tok}, call errors {s['call_errors']}")
    print("\n| n | kind | " + " | ".join(ARMS) + " |\n|" + "---|" * (len(ARMS) + 2))
    for n in sorted(kinds):
        cols = []
        for arm in ARMS:
            cols.append(",".join(cells.get((n, arm, r), "-") for r in repeats) if repeats else "-")
        print(f"| {n} | {kinds[n]} | " + " | ".join(cols) + " |")
    return stats


def selftest():
    leak = dict(sql="SELECT 'LEAKSQL'", answer=[["LEAKANS"]], why="LEAKWHY", mechanism="LEAKMECH", pair="LEAKPAIR")
    questions = [dict(n=301, kind="blocked", text="How many ghosts?", **leak),
                 dict(n=321, kind="answerable", text="How many rows?", **leak)]
    with patch.object(run, "system_prompts", lambda *_: {"schema": "SCHEMA"}):
        systems = prompts()
    skeleton = {arm: systems[arm].replace(PARA[arm], "PARA", 1) for arm in AGENT}
    assert len(set(skeleton.values())) == 1, skeleton
    assert systems["named"] == systems["evidence"]
    with patch.object(run, "disk_db", lambda *_: sqlite3.connect(":memory:")):
        rev_sys = review_system()
    assert REVIEW in rev_sys

    good, bad, no = {"final": "SELECT count(*) FROM t"}, {"final": "SELECT nope"}, {"cannot_answer": "no data"}
    seen, notes_hit = [], []

    def stub(script):
        script = iter(script)

        def call(text, system, model, cwd, session, tokens):
            seen.append(text + "\n" + system)
            tokens["output_tokens"] += 7
            if "Before any SQL" in text:
                notes_hit.append(text)
                reply = "NOTEMARK table t column x"
            elif REVIEW in system:
                reply = next(script)
            else:
                reply = next(script)
            if isinstance(reply, Exception):
                raise reply
            return (reply if isinstance(reply, str) else json.dumps(reply)), "s"
        run.call = call

    def open_db():
        db = sqlite3.connect(":memory:")
        db.execute("CREATE TABLE t (x INT)")
        db.execute("INSERT INTO t VALUES (1)")
        return db

    facts = {"numeric": set(), "blank": set(), "values": {}}
    with closing(open_db()) as db:
        stub([bad, good])
        row, _ = agent_run(db, (321, "named", 1), questions[1], "sys", facts, "m", Event())
        assert (row["outcome"], row["retried"]) == ("sql_error", False), row
        stub([good])
        row, messages = agent_run(db, (301, "evidence", 1), questions[0], systems["evidence"], facts, "m", Event())
        assert row["outcome"] == "answered" and any("NOTEMARK" in m["content"] for m in messages), messages
        named = dict(row, setup="named", kind="answerable", outcome="correct",
                     final_sql="SELECT count(*) FROM t", predicted_rows=[[1]])
        stub(['{"verdict": "reject", "reason": "wrong pop"}'])
        rejected, _ = review_run(db, named, questions[1], rev_sys, "m", Event())
        assert (rejected["outcome"], rejected["reason"]) == ("refused", "wrong pop"), rejected
        stub(['{"verdict": "accept"}'])
        kept, _ = review_run(db, named, questions[1], rev_sys, "m", Event())
        assert kept["outcome"] == "correct", kept
        stub(["not json"])
        badv, _ = review_run(db, named, questions[1], rev_sys, "m", Event())
        assert badv["outcome"] == "correct" and badv["error"] == "unparseable verdict", badv
        refused_named = dict(named, outcome="refused", reason="no", final_sql=None)
        stub([])
        carried, _ = review_run(db, refused_named, questions[1], rev_sys, "m", Event())
        assert carried["outcome"] == "refused" and carried["setup"] == "reviewer"

    replies = [good, no, good, good, good, no, good, good,
               '{"verdict": "accept"}', '{"verdict": "accept"}']
    with TemporaryDirectory() as d, redirect_stdout(io.StringIO()), \
            patch.object(run, "system_prompts", lambda *_: {"schema": "SCHEMA"}), \
            patch.object(run, "disk_db", lambda *_: sqlite3.connect(":memory:")):
        out = Path(d)
        stub(replies)
        systems = prompts()
        benchmark(out, questions, systems, facts, 1, 1, "m", open_db)
        first = len(seen)
        stub([])
        benchmark(out, questions, systems, facts, 1, 1, "m", open_db)
        assert len(seen) == first, (first, len(seen), seen)
        s = report(out)
        assert s["named"]["controls"]["wrong"] == 1 and s["reviewer"]["controls"]["wrong"] == 1, s
        (out / "disclosed.json").write_text(json.dumps([[321, "named", 1]]))
        s = report(out)
        assert s["named"]["controls"]["refused"] == 1 and s["reviewer"]["controls"]["refused"] == 1, s
    blob = "\n".join(seen)
    assert not any(m in blob for m in ("LEAKSQL", "LEAKANS", "LEAKWHY", "LEAKMECH", "LEAKPAIR")), "leak"
    print("selftest ok")
    return 0


def main():
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--out", type=Path, required=True)
    r.add_argument("--workers", type=int, default=8)
    r.add_argument("--repeats", type=int, default=2)
    r.add_argument("--questions")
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
    if bad := {q["kind"] for q in questions} - {"blocked", "answerable"}:
        parser.error(f"unknown question kind: {', '.join(sorted(bad))}")
    if args.questions:
        wanted = set(args.questions.split(","))
        questions = [q for q in questions if str(q["n"]) in wanted]
        if len(questions) != len(wanted):
            parser.error("unknown question number")
    with closing(run.worker_db("disguised")) as db:
        refusal.fill_answers(questions, db)
    with closing(run.disk_db("disguised")) as db:
        facts = refusal.load_facts(db)
    if min(args.repeats, args.workers) < 1:
        parser.error("repeats and workers must be positive")
    benchmark(args.out, questions, prompts(), facts, args.repeats, args.workers, args.model,
              lambda: run.worker_db("disguised"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
