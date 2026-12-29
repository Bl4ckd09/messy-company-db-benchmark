import argparse
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from contextlib import closing
import json
import math
import os
from pathlib import Path
import re
import sqlite3
from statistics import median
import subprocess
from tempfile import TemporaryDirectory
from threading import Event, Lock, local
from time import monotonic

from disguise import DISGUISED_DB, ORIGINAL_DB, add_indexes, load_map, read_only

ROOT = Path(__file__).resolve().parent
DATASETS = {
    "original": (ORIGINAL_DB, ROOT / "ONTOLOGY.md"),
    "disguised": (DISGUISED_DB, ROOT / "ONTOLOGY_DISGUISED.md"),
}
SETUPS = ("schema", "ontology")
TOKEN_FIELDS = ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens", "output_tokens")
USAGE_LIMIT = re.compile(
    r"(?:usage|rate|session|weekly|daily|spend) limit|hit your limit|limit reached|"
    r"out of (?:extra )?usage|quota (?:exceeded|exhausted)|too many requests|rate_limit_error",
    re.I,
)


def questions():
    sections = re.split(r"^## (\d+)\.[^\n]*\n", (ROOT / "QUESTIONS.md").read_text(encoding="utf-8"), flags=re.M)
    return {
        int(n): "\n".join(line for line in re.split(r"^- Trap:", text, maxsplit=1, flags=re.M)[0].splitlines()
                        if not line.lstrip().startswith(("- BIRD hint", "BIRD hint"))).strip()
        for n, text in zip(sections[1::2], sections[2::2])
    }


def disk_db(dataset="original"):
    return read_only(DATASETS[dataset][0])


def system_prompts(max_queries, dataset="original"):
    with closing(disk_db(dataset)) as db:
        schema = "\n\n".join(sql for (sql,) in db.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' AND sql IS NOT NULL ORDER BY name"
        ))
    base = (
        "Answer business questions on a read-only SQLite database.\n\n"
        f"{schema}\n\n"
        'Each reply must be exactly one JSON object: {"query": "<one SELECT>"} to look at data, '
        'or {"final": "<one SELECT whose result is the full answer>"}. '
        f"You have at most {max_queries} query steps before you must give your final SELECT. "
        "The final result must have one column per requested value, with rounding as the question asks."
        " If the answer covers several items, return one row per item, and repeat any overall value on every row."
    )
    return {"schema": base, "ontology": base + "\n\n" + DATASETS[dataset][1].read_text(encoding="utf-8")}


def worker_db(dataset="original"):
    db = sqlite3.connect(":memory:")
    with closing(disk_db(dataset)) as source:
        source.backup(db)
    add_indexes(db, load_map() if dataset == "disguised" else None)
    db.execute("PRAGMA query_only=ON")
    allowed = {sqlite3.SQLITE_SELECT, sqlite3.SQLITE_READ, sqlite3.SQLITE_FUNCTION, sqlite3.SQLITE_RECURSIVE}
    db.set_authorizer(lambda action, *_: sqlite3.SQLITE_OK if action in allowed else sqlite3.SQLITE_DENY)
    return db


def select(db, sql):
    if not re.match(r"\s*(?:SELECT|WITH)\b", sql, re.I):
        raise sqlite3.OperationalError("Only one SELECT or WITH statement is allowed")
    deadline = monotonic() + 60
    db.set_progress_handler(lambda: monotonic() >= deadline, 1000)
    try:
        with closing(db.execute(sql)) as cursor:
            return [column[0] for column in cursor.description], cursor.fetchmany(31)
    finally:
        db.set_progress_handler(None, 0)


def preview(columns, rows):
    text = json.dumps({"columns": columns, "rows": rows[:30]}, ensure_ascii=False, default=str)
    if len(rows) <= 30 and len(text) <= 4000:
        return text
    suffix = "\n[Result truncated]"
    return text[:4000 - len(suffix)] + suffix


def same_value(a, b):
    if type(a) in (int, float) and type(b) in (int, float):
        return a == b or math.isclose(a, b, abs_tol=0.011, rel_tol=1e-6)
    if isinstance(a, str) and isinstance(b, str):
        return a.strip().casefold() == b.strip().casefold()
    return type(a) is type(b) and a == b


def perfect_match(masks):
    # Tolerance can give a row multiple partners. Reassign rather than pair greedily.
    owners = [-1] * len(masks)

    def assign(row, seen):
        choices = masks[row]
        while choices & ~seen[0]:
            bit = (choices & ~seen[0]) & -(choices & ~seen[0])
            seen[0] |= bit
            slot = bit.bit_length() - 1
            if owners[slot] == -1 or assign(owners[slot], seen):
                owners[slot] = row
                return True
        return False

    return all(assign(row, [0]) for row in sorted(range(len(masks)), key=lambda row: masks[row].bit_count()))


def matches(reference, predicted):
    if len(reference) != len(predicted):
        return False
    if not reference:
        return True
    width = len(predicted[0])
    if width < len(reference[0]):
        return False
    candidates = []
    for i in range(len(reference[0])):
        options = []
        for j in range(width):
            masks = tuple(sum(1 << k for k, actual in enumerate(predicted) if same_value(ref[i], actual[j]))
                          for ref in reference)
            if perfect_match(masks):
                options.append((j, masks))
        candidates.append(options)
    candidates.sort(key=len)

    def search(depth, used, rows):
        if depth == len(candidates):
            return True
        for j, masks in candidates[depth]:
            if j in used:
                continue
            joint = tuple(a & b for a, b in zip(rows, masks))
            if perfect_match(joint) and search(depth + 1, used | {j}, joint):
                return True
        return False

    return search(0, set(), ((1 << len(reference)) - 1,) * len(reference))


def reply_object(text):
    decoder = json.JSONDecoder()
    for start in re.finditer(r"\{", text):
        try:
            obj, _ = decoder.raw_decode(text, start.start())
        except ValueError:
            continue
        if len(obj) == 1:
            key, sql = next(iter(obj.items()))
            if key in ("query", "final") and isinstance(sql, str) and sql.strip():
                return key, sql
        break
    return None, None


class CallError(Exception):
    pass


def call(text, system, model, cwd, session, tokens):
    cmd = ["claude", "-p", text, "--model", model, "--tools", "", "--setting-sources", "",
           "--strict-mcp-config", "--disable-slash-commands", "--system-prompt", system, "--output-format", "json"]
    if session is not None:
        cmd += ["--resume", session]
    env = os.environ.copy()
    for key in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN"):
        env.pop(key, None)
    try:
        result = subprocess.run(cmd, cwd=cwd, env=env, stdin=subprocess.DEVNULL, capture_output=True,
                                text=True, encoding="utf-8", errors="replace", timeout=180)
    except subprocess.TimeoutExpired as exc:
        raise CallError("Claude call timed out after 180 seconds") from exc
    except OSError as exc:
        raise CallError(str(exc)) from exc
    try:
        envelope = json.loads(result.stdout)
    except ValueError:
        envelope = {}
    if not isinstance(envelope, dict):
        envelope = {}
    usage = envelope.get("usage") or {}
    for key in tokens:
        tokens[key] += usage.get(key, 0) or 0
    answer = envelope.get("result")
    session = envelope.get("session_id")
    if result.returncode or envelope.get("is_error") or envelope.get("subtype", "success") != "success" or not (
        isinstance(answer, str) and isinstance(session, str) and session
    ):
        raise CallError("\n".join(filter(None, (result.stderr.strip(), result.stdout.strip())))
                        or f"Invalid Claude response (exit {result.returncode})")
    return answer, session


def agent_run(db, key, question, system, reference, args, stopped):
    n, setup, repeat = key
    start = monotonic()
    tokens = dict.fromkeys(TOKEN_FIELDS, 0)
    record = dict(question=n, setup=setup, repeat=repeat, outcome="no_answer", final_sql=None,
                  predicted_rows=None, query_steps=0, tokens=tokens, model=args.model,
                  dataset=args.dataset, error=None)
    messages = [{"role": "system", "content": system}]
    with TemporaryDirectory() as cwd:
        text, session = question, None
        for step in range(args.max_queries + 1):
            messages.append({"role": "user", "content": text})
            try:
                answer, session = call(text, system, args.model, cwd, session, tokens)
            except CallError as exc:
                error = str(exc)
                if USAGE_LIMIT.search(error):
                    stopped.set()
                record.update(outcome="call_error", error=error)
                break
            messages.append({"role": "assistant", "content": answer})
            kind, sql = reply_object(answer)
            if kind == "final":
                record["final_sql"] = sql
                try:
                    _, rows = select(db, sql)
                except sqlite3.Error as exc:
                    record.update(outcome="sql_error", error=str(exc))
                else:
                    record.update(predicted_rows=rows[:30], outcome="correct" if matches(reference, rows) else "wrong")
                break
            if step == args.max_queries:
                record["error"] = "No final SELECT after the final request"
                break
            record["query_steps"] += 1
            if kind is None:
                text = 'Invalid reply. Send one JSON object with a "query" or "final" SELECT.'
            else:
                try:
                    text = preview(*select(db, sql))
                except sqlite3.Error as exc:
                    text = f"SQL error: {exc}"
            if step + 1 == args.max_queries:
                text += '\nQuery limit reached. Send your {"final": "<one SELECT>"} now.'
    record["seconds"] = monotonic() - start
    return record, messages


def latest_records(path, dataset="original"):
    records = {}
    if path.exists():
        with path.open(encoding="utf-8") as lines:
            for line in lines:
                if line.strip():
                    row = json.loads(line)
                    if row.get("dataset", "original") != dataset:
                        raise ValueError("dataset differs from a saved result")
                    records[row["question"], row["setup"], row["repeat"]] = row
    return records


def report(records):
    def scored(n, setup):
        return [row for row in records.values() if row["setup"] == setup and row["outcome"] != "call_error"
                and (n is None or row["question"] == n)]

    def count(rows):
        return sum(row["outcome"] == "correct" for row in rows)

    print("Question | schema correct/total | ontology correct/total")
    for n in sorted({key[0] for key in records}):
        groups = [scored(n, setup) for setup in SETUPS]
        print(f"{n:>8} | " + " | ".join(f"{count(rows)}/{len(rows)}" for rows in groups))
    print("Setup | Correct/total | Accuracy | Median tokens | Median steps | call_error")
    for setup in SETUPS:
        rows = scored(None, setup)
        errors = sum(row["outcome"] == "call_error" and row["setup"] == setup for row in records.values())
        stats = (f"{count(rows) / len(rows):.1%} | {median(sum(row['tokens'].values()) for row in rows):g} | "
                 f"{median(row['query_steps'] for row in rows):g}") if rows else "n/a | n/a | n/a"
        print(f"{setup} | {count(rows)}/{len(rows)} | {stats} | {errors}")


def benchmark(args, texts, setups, numbers, records, path):
    # Only answer rows are needed for scoring. Reference SQL never enters a run.
    answers = {entry["n"]: entry["answer"] for entry in json.loads((ROOT / "answers.json").read_text(encoding="utf-8"))}
    prompts = system_prompts(args.max_queries, args.dataset)
    jobs = ((n, s, r) for n in numbers for r in range(1, args.repeats + 1) for s in setups)
    jobs = (key for key in jobs if key not in records or records[key]["outcome"] == "call_error")
    state, lock, stopped = local(), Lock(), Event()

    def work(key):
        if not hasattr(state, "db"):
            state.db = worker_db(args.dataset)
        if stopped.is_set():
            return
        n, setup, repeat = key
        row, messages = agent_run(state.db, key, texts[n], prompts[setup], answers[n], args, stopped)
        with lock:
            (args.out / "transcripts" / f"q{n}-{setup}-r{repeat}.json").write_text(
                json.dumps(messages, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            with path.open("a", encoding="utf-8") as stream:
                stream.write(json.dumps(row, ensure_ascii=False, default=str) + "\n")
            records[key] = row

    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        pending = set()
        while True:
            while len(pending) < args.workers and not stopped.is_set():
                key = next(jobs, None)
                if key is None:
                    break
                pending.add(pool.submit(work, key))
            if not pending:
                break
            done, pending = wait(pending, return_when=FIRST_COMPLETED)
            for future in done:
                future.result()
    if stopped.is_set():
        print("Usage limit reached. Stopped launching new runs.")


def main():
    parser = argparse.ArgumentParser(description="Compare schema and ontology text-to-SQL runs.")
    parser.add_argument("--dataset", choices=DATASETS, default="original")
    parser.add_argument("--questions", help="Comma-separated question numbers (default: all)")
    parser.add_argument("--setups", default=",".join(SETUPS))
    parser.add_argument("--repeats", type=int, default=5)
    parser.add_argument("--model", default="claude-haiku-5-5")
    parser.add_argument("--max-queries", type=int, default=8)
    parser.add_argument("--workers", type=int, default=2)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--report", action="store_true")
    args = parser.parse_args()
    config_path = args.out / "config.json"
    saved = json.loads(config_path.read_text(encoding="utf-8")) if config_path.exists() else None
    if saved is not None and saved.get("dataset", "original") != args.dataset:
        parser.error("dataset differs from the saved configuration")
    path = args.out / "results.jsonl"
    try:
        records = latest_records(path, args.dataset)
    except ValueError as exc:
        parser.error(str(exc))
    if args.report:
        report(records)
        return
    if min(args.repeats, args.workers) < 1 or args.max_queries < 0:
        parser.error("repeats and workers must be positive, and max-queries cannot be negative")
    texts = questions()
    try:
        numbers = list(dict.fromkeys(map(int, args.questions.split(",")))) if args.questions is not None else list(texts)
    except ValueError:
        parser.error("questions must be comma-separated integers")
    if any(n not in texts for n in numbers):
        parser.error("unknown question number")
    setups = list(dict.fromkeys(s.strip() for s in args.setups.split(",")))
    if any(s not in SETUPS for s in setups):
        parser.error("setups must be schema, ontology, or both")
    config = {"model": args.model, "max_queries": args.max_queries}
    if saved is not None:
        if any(saved.get(key) != value for key, value in config.items()):
            parser.error("model or max_queries differs from the saved configuration")
    else:
        args.out.mkdir(parents=True, exist_ok=True)
        config_path.write_text(json.dumps(dict(config, dataset=args.dataset), indent=2) + "\n", encoding="utf-8")
    (args.out / "transcripts").mkdir(exist_ok=True)
    benchmark(args, texts, setups, numbers, records, path)
    report(records)


if __name__ == "__main__":
    main()
