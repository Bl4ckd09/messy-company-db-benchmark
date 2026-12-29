import json
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import sys
from contextlib import closing
from tempfile import TemporaryDirectory

sys.dont_write_bytecode = True
import run
from disguise import load_map


FAKE = '''
import json
import os
from pathlib import Path
import sys
from tempfile import NamedTemporaryFile

args = sys.argv[1:]
text = args[1]
system = args[args.index("--system-prompt") + 1]
session = Path.cwd().name
resumed = "--resume" in args
expected = ["-p", text, "--model", "claude-haiku-5-5", "--tools", "", "--setting-sources", "",
            "--strict-mcp-config", "--disable-slash-commands", "--system-prompt", system, "--output-format", "json"]
assert args == expected + (["--resume", session] if resumed else [])
assert not list(Path.cwd().iterdir())
assert sys.stdin.read() == ""
assert "ANTHROPIC_API_KEY" not in os.environ
assert "ANTHROPIC_AUTH_TOKEN" not in os.environ
mode = os.environ["BENCH_FAKE_MODE"]
with NamedTemporaryFile(mode="w", dir=os.environ["BENCH_FAKE_TRACE"], delete=False) as trace:
    json.dump(dict(session=session, resumed=resumed, text=text, system=system), trace)

if mode == "error":
    sys.exit("CLI failed")
if mode == "limit" and "money out" in system:
    print(json.dumps(dict(is_error=True, result="You've hit your limit · resets 2pm")))
    sys.exit(1)
if mode == "query" and not resumed:
    reply = 'One lookup:\\n```json\\n{"query":"SELECT 13 AS found"}\\n```'
elif mode == "invalid" and not resumed:
    reply = "not JSON"
elif mode == "no_answer":
    reply = '{"query":"SELECT 13"}'
elif mode == "sql_error":
    reply = '{"final":"SELECT missing_column"}'
elif mode == "disguised":
    reply = '{"final":"SELECT 13 FROM credit ORDER BY credit_no LIMIT 1"}'
else:
    reply = '{"final":"SELECT 13"}'
print(json.dumps(dict(result=reply, session_id=session, usage=dict(
    input_tokens=3, cache_read_input_tokens=5, cache_creation_input_tokens=7, output_tokens=11))))
'''


def test_dataset(references):
    texts = run.questions()
    assert list(texts) == list(range(1, 12))
    assert texts[6].startswith("I'm reviewing what the money leaving")
    assert texts[8].endswith("Count a contract whenever it was approved, even after 1995.")
    assert all(texts.values())
    prompts = run.system_prompts(8)
    assert all("one row per item" in prompts[setup] for setup in run.SETUPS)
    assert "money out" not in prompts["schema"]
    assert prompts["ontology"] == prompts["schema"] + "\n\n" + (run.ROOT / "ONTOLOGY.md").read_text(encoding="utf-8")
    assert "money out" in prompts["ontology"]
    assert "CREATE TABLE" in prompts["schema"] and "bench_trans" not in prompts["schema"]
    assert_clean([*texts.values(), *prompts.values()], references)

    with closing(run.worker_db()) as db:
        for entry in references:
            _, rows = run.select(db, entry["sql"])
            assert run.matches(entry["answer"], rows), (entry["n"], rows, entry["answer"])
        last = references[-1]
        _, rows = run.select(db, last["sql"].replace("type IN ('VYDAJ','VYBER')", "type='VYDAJ'"))
        assert not run.matches(last["answer"], rows)
        for sql in ("DELETE FROM account", "ATTACH DATABASE ':memory:' AS other", "SELECT 1; SELECT 2",
                    "WITH t AS (SELECT 1) DELETE FROM account"):
            try:
                run.select(db, sql)
            except sqlite3.Error:
                pass
            else:
                assert False, sql
        # Check the authorizer independently of the SQL prefix filter.
        try:
            db.execute("ATTACH DATABASE ':memory:' AS other")
        except sqlite3.DatabaseError as exc:
            assert "not authorized" in str(exc)
        else:
            assert False, "ATTACH passed the authorizer"
        columns, rows = run.select(db, "SELECT account_id FROM account LIMIT 32")
        assert len(rows) == 31
        assert '"columns": ["account_id"]' in run.preview(columns, rows)
        assert run.preview(columns, rows).endswith("[Result truncated]")
        assert len(run.preview(["text"], [("x" * 4100,)])) == 4000


def test_disguised(references):
    mapping = load_map()
    prompts = run.system_prompts(8, "disguised")
    schema, ontology = prompts["schema"], prompts["ontology"]
    body = (run.ROOT / "ONTOLOGY_DISGUISED.md").read_text(encoding="utf-8")
    assert ontology == schema + "\n\n" + body
    assert all(line not in schema for line in body.splitlines() if line)
    old_codes = {code for codes in mapping["values"].values() for code in codes if len(code) >= 3}
    assert not re.search(r"\b(?:A(?:[2-9]|1[0-6])|k_symbol)\b", schema, re.I)
    for code in old_codes:
        assert not re.search(rf"\b{re.escape(code)}\b", schema, re.I), code
    new_codes = {code for codes in mapping["values"].values() for code in codes.values()}
    for word in new_codes | set(mapping["tables"].values()):
        assert re.search(rf"\b{re.escape(word)}\b", body), word
    assert_clean(prompts.values(), references)
    result = subprocess.run([sys.executable, str(run.ROOT / "disguise.py"), "--check"], timeout=60)
    assert result.returncode == 0


def test_matching():
    ref = [["A", 1], ["B", 2]]
    assert run.matches(ref, [(2, " b ", 0), (1, "a", 0)])
    assert not run.matches(ref, [("A", 2), ("B", 1)]), "mispaired rows accepted"
    assert not run.matches(ref, [("A", 1)])
    assert not run.matches([[1]], [("1",)])
    assert not run.matches([[1, 1]], [(1, 2)])
    assert not run.matches([[1], [1]], [(1,), (2,)])
    assert run.matches([[1.005], [0.99]], [(1.0,), (1.015,)])
    assert run.matches([[1_000_000]], [(1_000_000.9,)])
    assert not run.matches([[1_000_000]], [(1_000_001.1,)])


def assert_clean(prompts, references):
    for text in prompts:
        assert "Trap:" not in text and "BIRD hint" not in text
        assert all(entry["sql"] not in text for entry in references)


def test_cli(root, references):
    fake = root / "claude"
    fake.write_text(f"#!{sys.executable}\n" + FAKE, encoding="utf-8")
    fake.chmod(0o755)
    trace = root / "trace"
    trace.mkdir()
    env = dict(os.environ, PATH=str(root) + os.pathsep + os.environ.get("PATH", ""),
               ANTHROPIC_API_KEY="not-a-secret", ANTHROPIC_AUTH_TOKEN="also-not-a-secret",
               BENCH_FAKE_TRACE=str(trace), PYTHONDONTWRITEBYTECODE="1")

    def cli(out, mode, *flags, expected=0):
        result = subprocess.run([sys.executable, str(run.ROOT / "run.py"), "--out", str(root / out), *flags],
                                env=dict(env, BENCH_FAKE_MODE=mode), capture_output=True, text=True, timeout=15)
        assert result.returncode == expected, (result.stdout, result.stderr)
        return result

    def records(out, dataset="original"):
        return run.latest_records(root / out / "results.jsonl", dataset)

    def calls():
        return [json.loads(file.read_text(encoding="utf-8")) for file in trace.iterdir()]

    common = ("--questions", "8", "--repeats", "1", "--max-queries", "1")
    disguised = (*common, "--dataset", "disguised", "--setups", "schema")

    start = cli("lookup", "query", *common, "--workers", "2")
    assert "schema | 1/1 | 100.0% | 52 | 1 | 0" in start.stdout
    lookup = records("lookup")
    assert set(lookup) == {(8, "schema", 1), (8, "ontology", 1)}
    assert all(row["dataset"] == "original" and row["outcome"] == "correct"
               and row["query_steps"] == 1 and row["predicted_rows"] == [[13]]
               and row["final_sql"] == "SELECT 13" and list(row["tokens"].values()) == [6, 10, 14, 22]
               for row in lookup.values())
    logs = calls()
    assert len(logs) == 4 and len({entry["session"] for entry in logs}) == 2
    for resumed in [entry for entry in logs if entry["resumed"]]:
        initial, = [entry for entry in logs if not entry["resumed"] and entry["session"] == resumed["session"]]
        assert initial["text"] == run.questions()[8] and initial["system"] == resumed["system"]
        assert '{"columns": ["found"], "rows": [[13]]}' in resumed["text"]
        assert "Send your" in resumed["text"]
    assert cli("lookup", "error", *common).stdout == start.stdout
    assert cli("lookup", "error", "--report").stdout == start.stdout
    assert len(calls()) == 4
    for flags in (("--model", "different"), ("--max-queries", "2")):
        assert "differs" in cli("lookup", "error", *common, *flags, expected=2).stderr
    assert len(calls()) == 4
    config_path = root / "lookup/config.json"
    config = json.loads(config_path.read_text(encoding="utf-8"))
    assert config.pop("dataset") == "original"
    config_path.write_text(json.dumps(config), encoding="utf-8")
    assert cli("lookup", "error", *common).stdout == start.stdout
    assert "dataset differs" in cli("lookup", "error", *disguised, expected=2).stderr
    assert len(calls()) == 4

    one = (*common, "--setups", "schema")
    for mode, outcome, steps in (("invalid", "correct", 1), ("no_answer", "no_answer", 1),
                                 ("error", "call_error", 0), ("sql_error", "sql_error", 0)):
        result = cli(mode, mode, *one)
        row = records(mode)[8, "schema", 1]
        assert (row["outcome"], row["query_steps"]) == (outcome, steps)
        if mode == "error":
            assert "schema | 0/0 | n/a | n/a | n/a | 1" in result.stdout
            assert "CLI failed" in row["error"]
    transcript = json.loads((root / "invalid/transcripts/q8-schema-r1.json").read_text(encoding="utf-8"))
    assert [msg["role"] for msg in transcript] == ["system", "user", "assistant", "user", "assistant"]
    assert transcript[2]["content"] == "not JSON" and "Invalid reply" in transcript[3]["content"]

    before = len(calls())
    limited = cli("limit", "limit", *common, "--questions", "8,11", "--repeats", "2", "--workers", "1")
    assert "Usage limit reached" in limited.stdout
    assert "ontology | 0/0 | n/a | n/a | n/a | 1" in limited.stdout
    assert len(calls()) == before + 2
    assert {key: row["outcome"] for key, row in records("limit").items()} == {
        (8, "schema", 1): "correct", (8, "ontology", 1): "call_error"}
    rerun = cli("limit", "invalid", *common)
    assert len(calls()) == before + 4
    assert records("limit")[8, "ontology", 1]["outcome"] == "correct"
    assert "ontology | 1/1 | 100.0% | 52 | 1 | 0" in rerun.stdout
    assert len((root / "limit/results.jsonl").read_text(encoding="utf-8").splitlines()) == 3
    assert cli("limit", "error", "--report").stdout == rerun.stdout
    cli("disguised", "disguised", *disguised)
    row = records("disguised", "disguised")[8, "schema", 1]
    assert row["dataset"] == "disguised" and row["outcome"] == "correct"
    config_path = root / "disguised/config.json"
    config = json.loads(config_path.read_text(encoding="utf-8"))
    assert config["dataset"] == "disguised"
    before = len(calls())
    assert "dataset differs" in cli("disguised", "error", *common, expected=2).stderr
    assert "dataset differs" in cli("disguised", "error", "--report", expected=2).stderr
    assert len(calls()) == before
    assert_clean((entry[field] for entry in calls() for field in ("text", "system")), references)


if __name__ == "__main__":
    references = json.loads((run.ROOT / "answers.json").read_text(encoding="utf-8"))
    test_matching()
    test_dataset(references)
    test_disguised(references)
    with TemporaryDirectory() as cwd:
        test_cli(Path(cwd), references)
    print("All benchmark checks passed")
