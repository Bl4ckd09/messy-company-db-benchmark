import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import closing
from itertools import combinations
import json
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import monotonic

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import run  # noqa: E402

EVIDENCE = HERE / "evidence"
MODEL = "claude-opus-5-6"
NUMBER = re.compile(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?")
STORAGE = {type(None): "null", int: "integer", float: "real", str: "text", bytes: "blob"}
ORDINARY = set("""account card client district loan order type date amount duration payments status
operation balance bank frequency issued gender owner leasing""".split())
SYSTEM = """You are documenting an undocumented SQLite database for colleagues who will query it.
Write one page, at most 900 words, giving the meanings of tables, columns and codes, plus data traps.
Start every bullet with exactly one of these labels:
- DATA: the statement follows from the profile.
- EVIDENCE: the statement is supported by a saved query or a note. Name which one.
- ASK: the point cannot be settled. State the question for the owner and do not guess.
Old documents may be wrong, so check them against the data.
Output only the guide, in Markdown."""


def show(v):
    return "NULL" if v is None else repr(v)


def number(v):
    if isinstance(v, (int, float)):
        return v
    if isinstance(v, str) and NUMBER.fullmatch(v.strip()):
        return float(v) if re.search(r"[.eE]", v) else int(v)
    return None


def table(header, rows):
    lines = ["|" + "|".join(header) + "|", "|" + "---|" * len(header)]
    return lines + ["|" + "|".join(map(show, row)) + "|" for row in rows] + [""]


def column(name, declared, counts):
    texts = [(v, n) for v, n in counts if isinstance(v, str)]
    filled = [(v, n) for v, n in counts if v is not None and not (isinstance(v, str) and not v.strip())]
    nums = [(number(v), n) for v, n in filled]
    numeric = bool(nums) and all(x is not None for x, _ in nums)
    facts = [f"declared {declared or '(none)'}",
             "stored " + (",".join(sorted({STORAGE[type(v)] for v, _ in counts})) or "(none)"),
             f"null {sum(n for v, n in counts if v is None)}",
             f"empty {sum(n for v, n in texts if v == '')}",
             f"whitespace {sum(n for v, n in texts if v and not v.strip())}",
             f"distinct {len(counts)}"]
    if numeric:
        if any(isinstance(v, str) for v, _ in filled):
            facts.append("numbers stored as text")
        mean = sum(x * n for x, n in nums) / sum(n for _, n in nums)
        facts += [f"min {min(x for x, _ in nums)}", f"max {max(x for x, _ in nums)}", f"mean {mean:.2f}"]
    elif len(counts) > 20:
        facts += [f"min {show(filled[0][0])}", f"max {show(filled[-1][0])}"] if filled else []
    if len(counts) <= 20:
        facts.append("values " + ", ".join(f"{show(v)}={n}" for v, n in counts))
    elif filled:
        vals = [v for v, _ in (sorted(filled, key=lambda p: number(p[0])) if numeric else filled)]
        facts.append("samples " + ", ".join(show(vals[i * len(vals) // 6]) for i in range(1, 6)))
    return f"- {name}: " + "; ".join(facts)


def profile(db):
    out = ["# Database profile", "", "distinct counts include NULL. values are shown as value=count.", ""]
    cross = ["## Cross-column facts", ""]
    for (t,) in db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' "
                           "ORDER BY name").fetchall():
        total = db.execute(f'SELECT count(*) FROM "{t}"').fetchone()[0]
        fks = sorted(f"{a} -> {ref}.{b}" for _, _, ref, a, b, *_ in db.execute(f'PRAGMA foreign_key_list("{t}")'))
        out += [f"## {t} ({total} rows)", "", "Foreign keys: " + (", ".join(fks) or "none"), ""]
        cols = db.execute(f'PRAGMA table_info("{t}")').fetchall()
        low = []
        for _, c, declared, *_ in cols:
            counts = db.execute(f'SELECT "{c}", count(*) FROM "{t}" GROUP BY 1 ORDER BY 1').fetchall()
            out.append(column(c, declared, counts))
            if len(counts) <= 20:
                low.append(c)
        out.append("")
        for a, b in combinations(low, 2):
            rows = db.execute(f'SELECT "{a}", "{b}", count(*) FROM "{t}" GROUP BY 1, 2 ORDER BY 1, 2').fetchall()
            if len(rows) <= 60:
                cross += [f"### {t}: {a} x {b}", ""] + table([a, b, "count"], rows)
        if t == "area_ref":
            order = ", ".join(str(i + 1) for i in range(len(cols)))
            rows = db.execute(f'SELECT * FROM "{t}" ORDER BY {order}').fetchall()
            cross += [f"### {t}: all rows", ""] + table([c[1] for c in cols], rows)
    return "\n".join(out + cross)


def call_stdin(text, system, cwd, tokens):
    """Same call as run.call, with the prompt on stdin to avoid the OS argument limit."""
    cmd = ["claude", "-p", "--model", MODEL, "--tools", "", "--setting-sources", "", "--strict-mcp-config",
           "--disable-slash-commands", "--system-prompt", system, "--output-format", "json"]
    env = {k: v for k, v in os.environ.items() if k not in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN")}
    try:
        result = subprocess.run(cmd, cwd=cwd, env=env, input=text, capture_output=True,
                                text=True, encoding="utf-8", errors="replace", timeout=180)
        envelope = json.loads(result.stdout or "{}")
    except (subprocess.TimeoutExpired, OSError, ValueError) as exc:
        raise run.CallError(f"Claude call failed: {exc}") from exc
    if not isinstance(envelope, dict):
        envelope = {}
    usage = envelope.get("usage") or {}
    for key in tokens:
        tokens[key] += usage.get(key, 0) or 0
    answer = envelope.get("result")
    if (result.returncode or envelope.get("is_error") or envelope.get("subtype", "success") != "success"
            or not isinstance(answer, str)):
        raise run.CallError((result.stderr + result.stdout).strip() or f"Invalid Claude response ({result.returncode})")
    return answer


def ask(text):
    tokens, start = dict.fromkeys(run.TOKEN_FIELDS, 0), monotonic()
    size = len(text.encode()) + len(SYSTEM.encode())
    with TemporaryDirectory() as cwd:
        # 128 KiB is Linux's per-argument cap; leave half of ARG_MAX for the environment.
        if size > min(120_000, os.sysconf("SC_ARG_MAX") // 2):
            answer = call_stdin(text, SYSTEM, cwd, tokens)
        else:
            answer, _ = run.call(text, SYSTEM, MODEL, cwd, None, tokens)
    if not answer.strip():
        raise run.CallError("empty draft")
    return answer, {"model": MODEL, "tokens": tokens, "seconds": round(monotonic() - start, 1)}


def draft(out, workers):
    with closing(run.disk_db("disguised")) as db:
        schema = "\n\n".join(sql for (sql,) in db.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' AND sql IS NOT NULL ORDER BY name"))
    read = lambda name: (EVIDENCE / name).read_text(encoding="utf-8")
    base = f"# Schema\n\n{schema}\n\n{read('profile.md')}"
    pack = (f"{base}\n# Saved queries (saved_queries.sql)\n\n{read('saved_queries.sql')}"
            f"\n\n# Old note (old_note.md)\n\n{read('old_note.md')}")
    out.mkdir(parents=True, exist_ok=True)
    meta_path = out / "meta.json"
    meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.exists() else {}
    jobs = {f"{kind}-{i}.md": text for kind, text in (("profile", base), ("pack", pack)) for i in (1, 2, 3)}
    failed = False
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {pool.submit(ask, text): name for name, text in jobs.items() if not (out / name).exists()}
        for future in as_completed(futures):
            name = futures[future]
            try:
                answer, meta[name] = future.result()
            except run.CallError as exc:
                print(f"FAILED {name}: {exc}", file=sys.stderr)
                failed = True
                continue
            (out / name).write_text(answer, encoding="utf-8")
            meta_path.write_text(json.dumps(meta, indent=2, sort_keys=True) + "\n", encoding="utf-8")
            print(f"wrote {out / name}")
    return 1 if failed else 0


def leaks(dirs):
    m = run.load_map()
    pairs = [p for group in (m["tables"], *m["columns"].values(), *m["values"].values()) for p in group.items()]
    disguised = {new.casefold() for _, new in pairs}
    # Single-letter codes (A-D) would match ordinary prose.
    terms = {old for old, _ in pairs if len(old) > 1 and old.casefold() not in disguised | ORDINARY}
    terms |= {"PKDD", "Berka", "BIRD"}
    pattern = re.compile(r"(?<!\w)(?:" + "|".join(map(re.escape, sorted(terms, key=len, reverse=True))) + r")(?!\w)",
                         re.I)
    hits = []
    for d in dirs:
        for path in sorted(p for p in Path(d).rglob("*") if p.is_file()):
            for i, line in enumerate(path.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
                if found := pattern.search(line):
                    hits.append(f"{path}:{i}: {found.group()}")
    return hits


def selftest():
    with closing(sqlite3.connect(":memory:")) as db:
        db.execute("CREATE TABLE t (num TEXT, code TEXT)")
        db.executemany("INSERT INTO t VALUES (?, ?)", [(str(i), "x") for i in range(2, 30)] +
                       [(None, None), ("", ""), (" ", " "), ("  ", " ")])
        lines = {line.split(":")[0]: line for line in profile(db).splitlines() if line.startswith("- ")}
    num, code = lines["- num"], lines["- code"]
    assert "numbers stored as text" in num and "numbers stored as text" not in code
    assert "null 1; empty 1; whitespace 2; distinct 32" in num
    assert "min 2; max 29;" in num
    assert "NULL=1, ''=1, ' '=2" in code
    with TemporaryDirectory() as d:
        (Path(d) / "x.md").write_text("the owner of a transaction\ncode pojistne here\n", encoding="utf-8")
        hits = leaks([d])
    assert len(hits) == 1 and "x.md:2" in hits[0], hits
    print("selftest ok")
    return 0


def main():
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("profile")
    d = sub.add_parser("draft")
    d.add_argument("--out", type=Path, default=HERE / "drafts")
    d.add_argument("--workers", type=int, default=3)
    sub.add_parser("leaks")
    sub.add_parser("selftest")
    args = parser.parse_args()
    if args.cmd == "profile":
        EVIDENCE.mkdir(exist_ok=True)
        with closing(run.disk_db("disguised")) as db:
            (EVIDENCE / "profile.md").write_text(profile(db), encoding="utf-8")
        return 0
    if args.cmd == "draft":
        return draft(args.out, args.workers)
    if args.cmd == "leaks":
        hits = leaks([EVIDENCE, HERE / "drafts"])
        for hit in hits:
            print(hit)
        return 1 if hits else 0
    return selftest()


if __name__ == "__main__":
    sys.exit(main())
