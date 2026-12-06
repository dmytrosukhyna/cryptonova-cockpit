#!/usr/bin/env bash
# 06.12: commit research outputs without losing ledger rows. The ledger is append-only, so a rebase conflict on it (two runs both
# appended) must never drop a run's results: start from the newest origin/main, append the lines this run added, put back this run's
# other files, regenerate web/research_ledger.json, commit, push; retry on a race. Waits out the posting slots first.
# Usage: ledger_commit.sh "commit message" [other files…]
set -u
msg="$1"; shift
slot() { h=$(TZ=Europe/Kyiv date +%H%M); { [ "$h" -ge 0800 ] && [ "$h" -lt 1000 ]; } || { [ "$h" -ge 1100 ] && [ "$h" -lt 1300 ]; } || { [ "$h" -ge 1500 ] && [ "$h" -lt 1700 ]; } || { [ "$h" -ge 2130 ] && [ "$h" -lt 2300 ]; }; }
while slot; do sleep 60; done
keep=$(mktemp -d)
cp data/research/ledger.jsonl "$keep/ledger.jsonl" 2>/dev/null || touch "$keep/ledger.jsonl"
for f in "$@"; do for g in $f; do [ -e "$g" ] && mkdir -p "$keep/files/$(dirname "$g")" && cp -r "$g" "$keep/files/$g"; done; done
# docs/inbox is shared with other agents: keep only what THIS run appended to each inbox file, and append it again after the reset
python3 - "$keep" <<'PY'
import os, subprocess, sys
keep = sys.argv[1]
os.makedirs(os.path.join(keep, "inbox"), exist_ok=True)
for name in sorted(os.listdir("docs/inbox")) if os.path.isdir("docs/inbox") else []:
    p = os.path.join("docs/inbox", name)
    cur = open(p, encoding="utf-8").read()
    try:
        head = subprocess.run(["git", "show", f"HEAD:{p}"], capture_output=True, text=True, check=True).stdout
    except subprocess.CalledProcessError:
        head = ""
    if cur != head and cur.startswith(head):
        open(os.path.join(keep, "inbox", name), "w", encoding="utf-8").write(cur[len(head):])
PY
git config user.name "cnq-research"; git config user.email "research@users.noreply.github.com"
for i in 1 2 3 4 5 6; do
  git fetch -q origin main && git reset -q --hard origin/main
  python3 - "$keep/ledger.jsonl" <<'PY'
import sys
mine = open(sys.argv[1], encoding="utf-8").read().splitlines()
p = "data/research/ledger.jsonl"
try:
    base = open(p, encoding="utf-8").read().splitlines()
except OSError:
    base = []
have = set(base)
add = [ln for ln in mine if ln.strip() and ln not in have]
with open(p, "a", encoding="utf-8") as f:
    for ln in add:
        f.write(ln + "\n")
print(f"ledger: +{len(add)} lines on top of origin/main ({len(base)})")
PY
  [ -d "$keep/files" ] && cp -r "$keep/files/." .
  for x in "$keep"/inbox/*; do [ -e "$x" ] || continue; mkdir -p docs/inbox; cat "$x" >> "docs/inbox/$(basename "$x")"; git add "docs/inbox/$(basename "$x")"; done
  python3 -c "import sys; sys.path.insert(0, '.'); from cnq.agents import research_loop as RL; print(RL.publish(RL.load())['line_ru'])"
  git add -f data/research/ledger.jsonl web/research_ledger.json
  for f in "$@"; do for g in $f; do [ -e "$g" ] && git add -f "$g"; done; done
  git commit -q -m "$msg" || { echo "nothing to commit"; exit 0; }
  git push -q origin HEAD:main && { echo "pushed"; exit 0; }
  sleep $((5 * i))
done
echo "::error title=ledger commit::push failed 6 times"; exit 1
