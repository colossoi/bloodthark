#!/usr/bin/env python3
"""Compare the unchecked AST against Futhark's dev --pretty-print --ast."""
import argparse
import concurrent.futures
import json
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CORPUS = ROOT / "vendor/futhark/tests"
TOKEN = re.compile(r'"(?:\\.|[^"\\])*"|[-+]?(?:\d+\.\d*|\d*\.\d+|\d+)(?:[eE][-+]?\d+)?|[A-Za-z_]\w*|:\||[^\s()]')

def tokens(s):
    return TOKEN.findall(s)

def compare(want, got):
    w, g = tokens(want), tokens(got)
    for i, (x,y) in enumerate(zip(w,g)):
        if x == y:
            continue
        try:
            # Display formats for floating point numbers may differ.
            if ('.' in x or 'e' in x.lower()) and ('.' in y or 'e' in y.lower()) and float(x) == float(y):
                continue
        except ValueError:
            pass
        return f"{i}: expected {' '.join(w[max(0,i-4):i+12])}; got {' '.join(g[max(0,i-4):i+12])}"
    if len(w) != len(g):
        return f"token count: expected {len(w)}, got {len(g)}"
    return None

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--oracle', type=Path, required=True)
    p.add_argument('--binary', type=Path, default=ROOT/'bloodthark')
    p.add_argument('--cache', type=Path)
    p.add_argument('--filter', default='')
    a = p.parse_args()
    paths = [x for x in sorted(CORPUS.rglob('*.fut')) if a.filter in str(x.relative_to(CORPUS))]
    def oracle(f):
        r = subprocess.run([str(a.oracle.resolve()), 'dev', '--pretty-print', '--ast', str(f)],capture_output=True,text=True)
        return str(f.relative_to(CORPUS)), r.stdout.strip() if r.returncode == 0 else None
    if a.cache and a.cache.exists():
        expected=json.loads(a.cache.read_text())
    else:
        with concurrent.futures.ThreadPoolExecutor(max_workers=12) as pool:
            expected=dict(pool.map(oracle, paths))
        if a.cache: a.cache.write_text(json.dumps(expected))
    good=bad=0
    for i in range(0,len(paths),50):
        chunk=paths[i:i+50]
        r=subprocess.run([str(a.binary.resolve()),'--ast',*map(str,chunk)],capture_output=True,text=True)
        rejected={s.split(':',1)[0][6:] for s in r.stderr.splitlines() if s.startswith('ERROR ')}
        if r.returncode not in (0,1):
            print('CRASH',chunk[0],r.stderr[:500]); bad+=len(chunk); continue
        out=iter(r.stdout.splitlines())
        for f in chunk:
            rel=str(f.relative_to(CORPUS))
            want=expected[rel]
            got=None if str(f) in rejected else next(out,None)
            d=compare(want,got) if want is not None and got is not None else ('accept/reject mismatch' if want != got else None)
            if d: print(f'{rel}: {d}'); bad+=1
            else: good+=1
    print(f'{good}/{good+bad} AST/verdict comparisons match')
    return bool(bad)
if __name__=='__main__':
    raise SystemExit(main())
