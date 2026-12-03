"""Hack / security incident → the coins to short (owner 03.12.2026 17:15). config/hack_entities.json maps chains (native + ecosystem
tokens), exchanges (their token), bridges (their token + the chains they link) and security words (quantum / ECDSA → the ECDSA chains).
Protocol tokens: DefiLlama /protocols (name → symbol), cached by the caller. extract(text) → [(coin, role)] in priority order:
the named protocol / exchange token first, then the chain's native token, then its ecosystem tokens; stablecoins never."""
from __future__ import annotations

import json
import os
import re

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..")
_MAP = None


def emap() -> dict:
    global _MAP
    if _MAP is None:
        with open(os.path.join(ROOT, "config", "hack_entities.json"), encoding="utf-8") as f:
            _MAP = json.load(f)
    return _MAP


def protocols_index(protocols: list) -> dict:
    """DefiLlama /protocols → {lower name: (SYMBOL, [chains lower])} for protocols with a token"""
    out = {}
    for p in protocols or []:
        sym = str(p.get("symbol") or "").upper()
        nm = str(p.get("name") or "").strip().lower()
        if nm and sym and sym != "-" and len(nm) >= 4:
            out[nm] = (sym, [str(c).lower() for c in p.get("chains") or []])
    return out


def extract(text: str, protos: dict | None = None, chain_hint: list | None = None, cex: bool = False) -> list[tuple[str, str]]:
    m = emap()
    t = " " + re.sub(r"\s+", " ", str(text or "").lower()) + " "
    never = set(m["never"])
    out: list[tuple[str, str]] = []

    def add(c, role):
        if c and c not in never and c not in [x for x, _ in out]:
            out.append((c, role))
    # 1. a named protocol (longest name first)
    chains = [c.lower() for c in chain_hint or []]
    for nm in sorted(protos or {}, key=len, reverse=True):
        if re.search(r"(?<![a-z0-9])" + re.escape(nm) + r"(?![a-z0-9])", t):
            sym, chs = protos[nm]
            add(sym, "protocol")
            chains += chs[:1]
            break
    # 2. an exchange
    for ex, tok in sorted(m["exchanges"].items(), key=lambda x: -len(x[0])):
        if re.search(r"(?<![a-z0-9])" + re.escape(ex) + r"(?![a-z0-9])", t):
            add(tok, "exchange")
            break
    # 3. a bridge
    for br, toks in m["bridges"].items():
        if re.search(r"(?<![a-z0-9])" + re.escape(br) + r"(?![a-z0-9])", t):
            for x in toks:
                add(x, "bridge")
    # 4. $TICKERs
    for x in re.findall(r"\$([A-Za-z][A-Za-z0-9]{1,9})\b", str(text or "")):
        add(x.upper(), "ticker")
    # 5. chains named in the text or given
    for ch, v in m["chains"].items():
        if ch in chains or re.search(r"(?<![a-z0-9])" + re.escape(ch) + r"(?![a-z0-9])", t):
            add(v.get("native"), "chain")
            for x in v.get("eco") or []:
                add(x, "chain_eco")
    # 5b. a native coin named by its ticker («$1.5B in ETH drained»)
    for ch, v in m["chains"].items():
        nat = v.get("native")
        if nat and len(nat) >= 3 and re.search(r"(?<![A-Za-z0-9])" + re.escape(nat) + r"(?![A-Za-z0-9])", str(text or "")):
            add(nat, "named")
    # 6. cryptography / quantum
    for w, toks in m["security"].items():
        if w in t:
            for x in toks:
                add(x, "security")
    return out
