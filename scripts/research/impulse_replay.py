"""Today's replay of «Импульс BTC → рынок (тест)» (config/impulse_desks.json) on OKX 1m bars of today — when it would have fired,
which coins, the result. Usage: impulse_replay.py"""
import json, os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, os.path.dirname(__file__))
import impulse_study as S
from cnq.agents import impulse_desk as ID

cfg = json.load(open("config/impulse_desks.json", encoding="utf-8"))
need = ["BTC"] + cfg["top5"]
S.COINS = need
td = S.okx_today()
import pandas as pd
day0 = int(pd.Timestamp.utcnow().normalize().timestamp() * 1000)
r = ID.replay(td, cfg["variants"], cfg["top5"], day0)
for k, v in r.items():
    ent = [(c, s, pd.Timestamp(t, unit="ms").strftime("%H:%M"), e, why, rr) for c, s, t, e, why, rr in v["entries"]]
    S.note(f"impulse replay {k}", f"trades {v['trades']} win {v['win_pct']} sumR {v['sum_r']} equity {v['equity']} open {len(v['open'])}\n" +
           "\n".join(map(str, ent)))
