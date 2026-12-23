#!/usr/bin/env python3
"""Compare Bloodthark parser acceptance with the vendored Futhark 0.30.1 corpus.

Build first: blood build --dev -o ./bloodthark
Optional: --oracle /path/to/futhark to independently recompute the expected
parse verdict via fmt on stdin (never modifies upstream files).
"""
import argparse
import concurrent.futures
from pathlib import Path
import subprocess
import sys

BASE = Path(__file__).resolve().parents[1]
CORPUS = BASE / "vendor/futhark/tests"
# These five files are rejected by the official v0.30.1 formatter/parser.
# Many other tests expect a *type checking* error, which is not a parser error.
REJECTED = {
    "enums/enum19.fut", "enums/enum8.fut", "errors/missing-in.fut",
    "issue1492.fut", "prefix_error.fut",
}

def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--binary", type=Path, default=BASE / "bloodthark")
    ap.add_argument("--oracle", type=Path)
    args = ap.parse_args()
    paths = sorted(CORPUS.rglob("*.fut"))
    if not paths:
        ap.error(f"missing corpus: {CORPUS}")
    expected = {str(p): p.relative_to(CORPUS).as_posix() not in REJECTED for p in paths}
    if args.oracle:
        def oracle(p):
            r = subprocess.run([str(args.oracle.resolve()), "fmt"], input=p.read_bytes(),
                               stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
            return str(p), r.returncode == 0
        with concurrent.futures.ThreadPoolExecutor(max_workers=12) as pool:
            expected = dict(pool.map(oracle, paths))
    actual = {}
    for i in range(0, len(paths), 100):
        r = subprocess.run([str(args.binary.resolve()), *map(str, paths[i:i+100])],
                           capture_output=True, text=True)
        for line in r.stdout.splitlines():
            if line.startswith("OK "):
                actual[line[3:].rsplit(" ", 1)[0]] = True
        for line in r.stderr.splitlines():
            if line.startswith("ERROR "):
                actual[line[6:].split(":", 1)[0]] = False
        if r.returncode not in (0, 1):
            print(r.stderr, file=sys.stderr)
            sys.exit(f"parser crashed with status {r.returncode}")
    diffs = [p for p, want in expected.items() if actual.get(p) != want]
    for p in diffs:
        print(f"{p}: expected {'accept' if expected[p] else 'reject'}, got {actual.get(p)}")
    print(f"{len(paths)-len(diffs)}/{len(paths)} verdicts match; "
          f"{sum(v for v in actual.values())} accepted, "
          f"{sum(not v for v in actual.values())} rejected")
    return int(bool(diffs))

if __name__ == "__main__":
    sys.exit(main())
