"""Probe the news-shock feeds (status, item count, a sample) with the server's UA and a browser UA — for fixing dead sources."""
import sys, urllib.request
sys.path.insert(0, ".")
from cnq.agents import news_shock as NS

UAS = {"cnq": "Mozilla/5.0 (cnq-news)",
       "browser": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"}
EXTRA = {"coindesk_alt": "https://www.coindesk.com/arc/outboundfeeds/rss/?outputType=xml",
         "nsa_press": "https://www.nsa.gov/DesktopModules/ArticleCS/RSS.ashx?ContentType=1&Site=920&isdashboardselected=0&max=20",
         "nsa_cyber": "https://www.nsa.gov/DesktopModules/ArticleCS/RSS.ashx?ContentType=8&Site=920&max=20",
         "cisa_all": "https://www.cisa.gov/cybersecurity-advisories/cybersecurity-advisories.xml",
         "whitehouse_news": "https://www.whitehouse.gov/news/feed/",
         "ncsc": "https://www.ncsc.gov.uk/api/1/services/v1/all-rss-feed.xml",
         # 03.12 16:44: X bridges for the key accounts (no key needed if one works)
         "x_nitter_net": "https://nitter.net/cz_binance/rss", "x_nitter_poast": "https://nitter.poast.org/cz_binance/rss",
         "x_nitter_privacy": "https://nitter.privacydev.net/cz_binance/rss", "x_xcancel": "https://xcancel.com/cz_binance/rss",
         "x_rsshub": "https://rsshub.app/twitter/user/cz_binance", "x_nitter_lucabased": "https://nitter.lucabased.xyz/cz_binance/rss"}
for name, url in {**NS.FEEDS, **EXTRA}.items():
    for un, ua in UAS.items():
        try:
            req = urllib.request.Request(url, headers={"User-Agent": ua, "Accept": "application/rss+xml, application/xml, application/json, text/xml, */*"})
            with urllib.request.urlopen(req, timeout=15) as r:
                body = r.read().decode("utf-8", "ignore")
            n = len(NS.parse(name if name in NS.FEEDS else "rss", body))
            print(f"::notice title=probe {name} {un}::200 items {n} " + (body[:200].replace("\n", " ") if n == 0 else ""))
        except Exception as e:  # noqa: BLE001
            print(f"::notice title=probe {name} {un}::{type(e).__name__} {getattr(e, 'code', '')}")
