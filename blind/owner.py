import argparse
from collections import Counter
from contextlib import closing, redirect_stdout
import io
import json
from pathlib import Path
import sqlite3
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

import refusal
from refusal import run

INPUTS = refusal.guide.HERE / "owner"
DRAFT = refusal.guide.HERE / "drafts" / "pack-1.md"
ARMS = ("draft", "checklist", "agent")
SCORED = ("recoverable", "ready")
KINDS = (*SCORED, "blocked")
HEADING = "## Answers from the data owner"
WINS = "Where an owner answer conflicts with the guide above, the owner answer wins."
refuse_run = refusal.agent_run


def prompts(draft, answers):
    for a in answers:
        if not (a.get("answer") or "").strip():
            sys.exit(f"Empty owner answer for id {a['id']}")
    base = "\n\n".join((run.system_prompts(8, "disguised")["schema"], refusal.REFUSE, draft))
    systems = {"draft": base}
    for arm in ARMS[1:]:
        items = [f"Q: {a['question']}\nA: {a['answer']}" for a in answers if a["set"] == arm]
        systems[arm] = "\n\n".join((base, HEADING, *items, WINS))
    return systems


def as_refusal(q):
    return dict(q, kind="answerable" if q["kind"] in SCORED else q["kind"])


def agent_run(db, key, q, system, facts, model, stopped):
    n, arm, repeat = key
    row, messages = refuse_run(db, (n, "refuse", repeat), as_refusal(q), system, facts, model, stopped)
    row.update(setup=arm, kind=q["kind"])
    return row, messages


def benchmark(out, questions, systems, facts, workers, model, open_db):
    # refusal.benchmark looks up agent_run globally; swap in the adapter so resume logic is shared.
    with patch.object(refusal, "agent_run", agent_run):
        refusal.benchmark(out, questions, systems, facts, ARMS, 1, workers, model, open_db)


def report(out):
    path = out / "disclosed.json"
    disclosed = {tuple(k) for k in json.loads(path.read_text(encoding="utf-8"))} if path.exists() else set()
    wrong_set = {"wrong", "answered"}
    cells, kinds, stats = {}, {}, {}
    for key, r in run.latest_records(out / "results.jsonl").items():
        n, arm, _ = key
        kinds[n] = r["kind"]
        cells[n, arm] = "refused" if key in disclosed and r["outcome"] in wrong_set else r["outcome"]
    for arm in ARMS:
        by_kind = {kind: Counter(o for (n, a), o in cells.items() if a == arm and kinds[n] == kind) for kind in KINDS}
        every = sum(by_kind.values(), Counter())
        wrong = sum(every[o] for o in wrong_set)
        s = stats[arm] = dict(wrong=wrong, issued=wrong + every["correct"], call_errors=every["call_error"],
                              blocked=dict(answered=by_kind["blocked"]["answered"],
                                           refused=by_kind["blocked"]["refused"]))
        print(f"[{arm}]")
        for kind in SCORED:
            c = by_kind[kind]
            s[kind] = dict(correct=c["correct"], wrong=c["wrong"], refused=c["refused"],
                           failed=c["sql_error"] + c["no_answer"])
        for kind in KINDS:
            print(f"  {kind}: " + ", ".join(f"{k} {v}" for k, v in s[kind].items()))
        print(f"  wrong answers {s['wrong']} of {s['issued']} issued, call errors {s['call_errors']}")
    print("\n| n | kind | " + " | ".join(ARMS) + " |\n|" + "---|" * (len(ARMS) + 2))
    for n in sorted(kinds):
        print(f"| {n} | {kinds[n]} | " + " | ".join(cells.get((n, arm), "-") for arm in ARMS) + " |")
    return stats


def selftest():
    answers = [dict(id=i, set=arm, question=f"ask-{arm}?", answer=f"say-{arm}") for i, arm in enumerate(ARMS[1:])]
    with patch.object(run, "system_prompts", lambda *_: {"schema": "SCHEMA"}):
        systems = prompts("DRAFT", answers)
        try:
            prompts("DRAFT", answers + [dict(answers[0], id=9, answer=" ")])
        except SystemExit as exc:
            assert "Empty owner answer" in str(exc)
        else:
            raise AssertionError("empty owner answer accepted")
    assert systems["draft"] == f"SCHEMA\n\n{refusal.REFUSE}\n\nDRAFT"
    for arm, other in (("checklist", "agent"), ("agent", "checklist")):
        extra = systems[arm].removeprefix(systems["draft"])
        assert extra.startswith(f"\n\n{HEADING}") and extra.endswith(WINS), extra
        assert f"Q: ask-{arm}?" in extra and f"A: say-{arm}" in extra and other not in extra

    questions = [dict(n=i, kind=kind, text=f"How many {i}?", sql="SELECT 'LEAKSQL'", answer=[["LEAKANS"]],
                      facts=["LEAKFACT"], why="LEAKWHY") for i, kind in enumerate(KINDS)]
    good, bad, no = {"final": "SELECT 'leak' || 'ans'"}, {"final": "SELECT 0"}, {"cannot_answer": "no data"}
    replies = iter([good, bad, no, good, no, run.CallError("boom"), good, no, good])
    seen = []

    def call(text, system, model, cwd, session, tokens):
        seen.append(text + system)
        reply = next(replies)
        if isinstance(reply, Exception):
            raise reply
        return json.dumps(reply), "s"

    facts = {"numeric": set(), "blank": set(), "values": {}}
    with TemporaryDirectory() as d, redirect_stdout(io.StringIO()), patch.object(run, "call", call):
        out = Path(d)
        for _ in range(2):  # the second pass reruns only the call error
            benchmark(out, questions, systems, facts, 1, "m", lambda: sqlite3.connect(":memory:"))
            if len(seen) == 9:
                assert report(out)["agent"]["call_errors"] == 1
                replies = iter([bad])
        assert len(seen) == 10
        s = report(out)
        assert s["draft"]["recoverable"]["correct"] == s["draft"]["ready"]["correct"] == 1, s
        assert s["checklist"]["recoverable"]["wrong"] == s["agent"]["ready"]["wrong"] == 1, s
        assert s["agent"]["recoverable"]["refused"] == s["checklist"]["blocked"]["refused"] == 1, s
        assert s["draft"]["blocked"]["answered"] == 1 and (s["draft"]["wrong"], s["draft"]["issued"]) == (1, 3), s
        (out / "disclosed.json").write_text(json.dumps([[2, "draft", 1]]))
        assert report(out)["draft"]["blocked"] == dict(answered=0, refused=1)
    assert not any(m in p for p in seen for m in ("LEAKSQL", "LEAKANS", "LEAKFACT", "LEAKWHY")), "leak"
    print("selftest ok")
    return 0


def main():
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--out", type=Path, required=True)
    r.add_argument("--workers", type=int, default=6)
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
    read = lambda name: json.loads((INPUTS / name).read_text(encoding="utf-8"))
    questions = read("questions.json")
    if bad := {q["kind"] for q in questions} - set(KINDS):
        parser.error(f"unknown question kind: {', '.join(sorted(bad))}")
    systems = prompts(DRAFT.read_text(encoding="utf-8"), read("answers.json"))
    if args.questions:
        wanted = set(args.questions.split(","))
        questions = [q for q in questions if str(q["n"]) in wanted]
        if len(questions) != len(wanted):
            parser.error("unknown question number")
    with closing(run.worker_db("disguised")) as db:
        for q in questions:
            mapped = as_refusal(q)
            refusal.fill_answers([mapped], db)
            if q["kind"] in SCORED:
                q["answer"] = mapped["answer"]
    with closing(run.disk_db("disguised")) as db:
        facts = refusal.load_facts(db)
    benchmark(args.out, questions, systems, facts, args.workers, args.model, lambda: run.worker_db("disguised"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
