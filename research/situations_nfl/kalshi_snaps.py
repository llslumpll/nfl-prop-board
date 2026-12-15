"""Kalshi rung prices over time, rebuilt from the repo's own history of data/kalshi_ladders_nfl.json (a new version
about every 20 minutes since Nov 26 2026). Setup (blobs fetched in one batch):
  git clone --bare --filter=blob:none --shallow-since=2026-11-24 --single-branch <repo> hist.git
  python3 kalshi_snaps.py hist.git snap.parquet
"""
import json, subprocess, sys
import pandas as pd
repo, out = sys.argv[1:3]
F = "data/kalshi_ladders_nfl.json"
git = ["git", "-C", repo]
log = subprocess.run(git + ["log", "--format=%H %cI", "main", "--", F], capture_output=True, text=True, check=True).stdout.split("\n")
B = []
for l in filter(None, log):
    h, d = l.split()
    B.append((subprocess.run(git + ["rev-parse", f"{h}:{F}"], capture_output=True, text=True, check=True).stdout.strip(), d))
subprocess.run(git + ["-c", "fetch.negotiationAlgorithm=noop", "fetch", "-q", "--no-tags", "--no-write-fetch-head",
                      "--filter=blob:none", "origin", "--stdin"], input="\n".join(sorted({b for b, _ in B})) + "\n", text=True, check=True)
p = subprocess.Popen(git + ["cat-file", "--batch"], stdin=subprocess.PIPE, stdout=subprocess.PIPE)
rows = []
for b, d in reversed(B):
    p.stdin.write((b + "\n").encode()); p.stdin.flush()
    raw = p.stdout.read(int(p.stdout.readline().split()[2])); p.stdout.read(1)
    rows += [(d, l["ticker"], l["stat"], l["player"], l["event"], l["rung"], l.get("ask"), l.get("bid"))
             for l in json.loads(raw).get("legs") or []]
x = pd.DataFrame(rows, columns="t ticker stat player event rung ask bid".split())
x["t"] = pd.to_datetime(x.t, utc=True)
x.to_parquet(out)
print(len(x), "quotes", x.ticker.nunique(), "rungs", x.t.nunique(), "snapshots")
