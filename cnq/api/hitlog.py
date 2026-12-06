"""Detector hit log, 30 days (06.12, the research loop: the post-mortem's «первым увидел» column needs history the live pulse
does not keep). Every minute the velocity loop copies the NEW hits of the detectors from their own state files into
data/velocity/hitlog.jsonl — read-only towards the detectors:
  • скорость — velocity.json hits (t, tier, dir, rules);
  • новости — news_shock.json shocks (source, seen_t, severity, direction, title ≤ 80 chars);
  • квант — news_shock state.json «quantum» items (t, cls, coins, title ≤ 80 chars);
  • фигура — patterns.json flags (coin, tf, kind, status; the time it was first seen);
  • толпа — data/crowd/crowd.json signals (crowd extreme / surge against the price / divergence with the large traders).
Public via GET /v2/diag/hits: the same class of content the public /v2/diag pulse already shows (no orders, no owner data).
Stdlib only."""
from __future__ import annotations

import json
import os
import time

DAYS = 30
DAY = 86_400_000


def collect(vel: dict, shock: dict, ns_state: dict, pats: dict, now: int, crowd: dict | None = None) -> list:
    out = []
    for x in (crowd or {}).get("signals") or []:               # 06.12: «толпа vs крупные» (cnq/agents/crowd.signals)
        try:
            t = int(x[0])
        except (TypeError, ValueError, IndexError):
            continue
        out.append({"k": f"c:{t}:{str(x[1])[:40]}", "t": t, "kind": "толпа", "text": str(x[1])[:140]})
    for h in (vel or {}).get("hits") or []:
        try:
            t = int(h.get("t"))
        except (TypeError, ValueError):
            continue
        rules = ",".join(str(r.get("rule")) for r in h.get("rules") or [] if isinstance(r, dict))[:80]
        out.append({"k": f"v:{t}:{h.get('dir')}", "t": t, "kind": "скорость", "text": f"{h.get('tier')} {h.get('dir')} {rules}".strip()})
    for s in (shock or {}).get("shocks") or []:
        try:
            t = int(s.get("seen_t"))
        except (TypeError, ValueError):
            continue
        title = (s.get("title") or "")[:80]
        out.append({"k": f"n:{t}:{title[:30]}", "t": t, "kind": "новости",
                    "text": f"{s.get('source')}, сила {s.get('severity')}, {s.get('direction')}: {title}"})
    for q in (ns_state or {}).get("quantum") or []:
        try:
            t = int(q.get("t"))
        except (TypeError, ValueError):
            continue
        out.append({"k": f"q:{q.get('id') or t}", "t": t, "kind": "квант",
                    "text": f"{q.get('cls')} {','.join(q.get('coins') or [])}: {(q.get('title') or '')[:80]}"})
    for f in (pats or {}).get("flags") or []:
        t = f.get("t") or (pats or {}).get("t") or now
        try:
            t = int(t)
        except (TypeError, ValueError):
            t = now
        out.append({"k": f"p:{f.get('coin')}:{f.get('tf')}:{f.get('kind')}:{f.get('level')}", "t": t, "kind": "фигура",
                    "text": f"{f.get('coin')} {f.get('tf')} {f.get('kind')} {f.get('status') or ''}".strip()})
    return out


def load(path: str) -> list:
    rows = []
    try:
        with open(path, encoding="utf-8") as f:
            for ln in f:
                try:
                    rows.append(json.loads(ln))
                except ValueError:
                    pass
    except OSError:
        pass
    return rows


def merge(path: str, entries: list, now: int | None = None) -> int:
    """append the entries whose key is new; drop rows older than 30 days (the file is rewritten only when something expires)"""
    now = int(now or time.time() * 1000)
    rows = load(path)
    seen = {r.get("k") for r in rows}
    new = [e for e in entries if e["k"] not in seen and now - e["t"] <= DAYS * DAY]
    keep = [r for r in rows if now - int(r.get("t") or 0) <= DAYS * DAY]
    if len(keep) < len(rows):
        with open(path + ".tmp", "w", encoding="utf-8") as f:
            for r in keep + new:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
        os.replace(path + ".tmp", path)
    elif new:
        with open(path, "a", encoding="utf-8") as f:
            for r in new:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
    return len(new)


def public(path: str, now: int | None = None) -> dict:
    now = int(now or time.time() * 1000)
    rows = sorted((r for r in load(path) if now - int(r.get("t") or 0) <= DAYS * DAY), key=lambda r: r["t"])
    return {"days": DAYS, "n": len(rows), "hits": [[r["t"], r["kind"], r["text"]] for r in rows]}
