"""Guard ordinary Python socket use in the reviewed offline probes."""
import sys
import json
import ast
from contextlib import closing, nullcontext, redirect_stdout
import math
from pathlib import Path
import re
import sqlite3
from time import monotonic
from types import SimpleNamespace


def offline(event, args):
    if event in {'socket.connect', 'socket.bind', 'socket.sendto', 'socket.sendmsg',
                 'socket.getaddrinfo', 'socket.gethostbyname', 'socket.gethostbyaddr'}:
        raise PermissionError('offline source probe')


sys.addaudithook(offline)
mutant = sys.argv[1] == 'mutant'


def extract(path, names, **env):
    """Skip imports, CLI entrypoints, and definitions with external side effects."""
    tree = ast.parse(Path(path).read_text())
    wanted = set(names.split())
    def key(node):
        if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name):
            return node.targets[0].id
        return getattr(node, 'name', None)
    tree.body = [node for node in tree.body if key(node) in wanted]
    if {key(node) for node in tree.body} != wanted:
        raise RuntimeError('source declarations changed')
    exec(compile(tree, path, 'exec'), env)
    return SimpleNamespace(**env)


def messy(mutant):
    probe = extract('run.py', 'select matches same_value perfect_match', math=math,
                    re=re, closing=closing, monotonic=monotonic, sqlite3=sqlite3)
    with closing(sqlite3.connect(':memory:')) as db:
        def rows(n):
            return probe.select(db, f'WITH RECURSIVE t(i) AS (VALUES(1) UNION ALL SELECT i+1 FROM t WHERE i<{n}) SELECT i FROM t')[1]
        return dict(exact_result=probe.matches([(1,), (2,)], rows(1 if mutant else 2)),
                    complete_32_rows=rows(32) == [(i,) for i in range(1, 33)],
                    reject_extra_column=not probe.matches([(1,)], [(1, 'unrequested')]))


result = messy(mutant)
print(json.dumps(result, allow_nan=False))
