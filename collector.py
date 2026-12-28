"""MacroLens collector: fetch feeds, classify with transparent rules, archive."""
import hashlib, html, json, os, re, sys, urllib.request, xml.etree.ElementTree as ET
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import urlsplit, urlunsplit

PILLARS = {
 "Growth": r"gdp|gross domestic|growth|recession|employment|unemployment|payrolls?|jobs|labou?r market|retail (sales|trade)|industrial production|manufacturing|pmi|trade balance|exports?|imports?",
 "Policy": r"monetary policy|interest rates?|bank rate|policy rate|rate (cut|hike|decision)s?|fomc|governing council|fiscal|budget|tax(es|ation)?|tariffs?|regulation|quantitative (easing|tightening)",
 "Inflation": r"inflation|disinflation|deflation|cpi|hicp|pce|consumer prices?|producer prices?|price index|price stability|wages?|earnings",
 "Monetary Risk": r"financial stability|liquidity|banking (stress|crisis)|default|sovereign debt|bond yields?|credit (risk|spreads?|conditions)|capital (flows|requirements)|currency intervention|exchange rates?|volatility|money supply",
 "Geopolitics": r"war|conflict|sanctions?|ceasefire|military|missiles?|elections?|coup|geopolitic\w*|trade war|opec|invasion|diplomatic",
}
COUNTRIES = {  # country: (currency, pattern)
 "US": ("USD", r"united states|U\.S\.|america[n]?|federal reserve|washington"),
 "Euro area": ("EUR", r"euro ?area|eurozone|european (union|central bank)|germany|france|italy|spain"),
 "UK": ("GBP", r"united kingdom|britain|british|bank of england|UK"),
 "Japan": ("JPY", r"japan(ese)?|bank of japan|yen"),
 "Canada": ("CAD", r"canada|canadian"),
 "Australia": ("AUD", r"australian?"),
 "New Zealand": ("NZD", r"new zealand"),
 "Switzerland": ("CHF", r"switzerland|swiss"),
 "China": ("CNY", r"china|chinese|beijing"),
 "Nigeria": ("NGN", r"nigerian?|naira"),
}
INDUSTRIES = {
 "Energy": r"oil|crude|natural gas|energy|opec",
 "Banking & finance": r"banks?|banking|insurers?|lending",
 "Manufacturing": r"manufactur\w+|factory|industrial|automakers?",
 "Housing": r"housing|mortgages?|home (sales|prices)|construction",
 "Agriculture": r"agricultur\w+|food|crops?|farm\w*",
 "Technology": r"technology|semiconductors?|chips|AI|software",
 "Metals & mining": r"mining|metals?|steel|copper|gold|iron ore",
}

def find(pattern, text):
    # Short all-capital names (UK, AI, U.S.) must match case exactly.
    found = []
    for part in re.split(r"\|(?![^()]*\))", pattern):
        flags = 0 if part in ("UK", "AI", r"U\.S\.") else re.I
        m = re.search(rf"(?<!\w)(?:{part})(?!\w)", text, flags)
        if m: found.append(m.group(0))
    return found

def local(el): return el.tag.rsplit("}", 1)[-1]

def clean(s):
    s = re.sub(r"<[^>]+>", " ", html.unescape(s or ""))
    return " ".join(s.split())

def parse_date(s):
    if not s: return None
    s = s.strip()
    for fn in (parsedate_to_datetime, lambda v: datetime.fromisoformat(v.replace("Z", "+00:00"))):
        try:
            d = fn(s)
            return (d if d.tzinfo else d.replace(tzinfo=timezone.utc)).astimezone(timezone.utc).isoformat()
        except (ValueError, TypeError): pass
    return None

def canonical(url):
    p = urlsplit(url.strip())
    q = "&".join(x for x in p.query.split("&") if not x.startswith(("utm_", "at_")))
    return urlunsplit((p.scheme, p.netloc.lower(), p.path, q, ""))

def parse_feed(data, src, now):
    if b"<!ENTITY" in data: raise ValueError("unsafe XML")
    items = []
    for el in ET.fromstring(data.lstrip()).iter():
        if local(el) not in ("item", "entry"): continue
        f, link = {}, None
        for c in el:
            name = local(c)
            if name == "link":
                if c.get("rel", "alternate") == "alternate":
                    link = link or c.get("href") or (c.text or "").strip()
            else: f.setdefault(name, "".join(c.itertext()))
        title = clean(f.get("title"))
        if not title or not link or not link.startswith(("http://", "https://")): continue
        url = canonical(link)
        summary = clean(f.get("description") or f.get("summary"))[:300]
        published = parse_date(f.get("pubDate") or f.get("published") or f.get("date") or f.get("updated"))
        items.append(classify({
            "id": hashlib.sha256(url.encode()).hexdigest()[:16], "title": title, "summary": summary,
            "url": url, "source": src["name"], "source_type": src["type"],
            "institution": src["institution"], "feed_url": src["url"],
            "published": published, "collected": now}, src))
    return items

def classify(item, src):
    text = f'{item["title"]}. {item["summary"]}'
    ev = {p: hits for p, rx in PILLARS.items() if (hits := find(rx, text))}
    countries = [src["country"]] if src["country"] else []
    currencies = [src["currency"]] if src["currency"] else []
    for name, (cur, rx) in COUNTRIES.items():
        if find(rx, text):
            if name not in countries: countries.append(name)
            if cur not in currencies: currencies.append(cur)
    pillars = list(ev) or ([src["hint"]] if src["hint"] else [])
    item.update(pillars=pillars or ["Unclassified"], evidence=ev, countries=countries,
                currencies=currencies,
                industries=[n for n, rx in INDUSTRIES.items() if find(rx, text)])
    return item

def fetch(url):
    agent = os.environ.get("USER_AGENT") or "MacroLensPersonal/1.0 (personal research)"
    req = urllib.request.Request(url, headers={"User-Agent": agent, "Accept": "*/*"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read(5_000_000)

def load(path, default):
    if not os.path.exists(path): return default
    with open(path, encoding="utf-8") as f: return json.load(f)

def save(path, obj):
    with open(path, "w", encoding="utf-8") as f: json.dump(obj, f, ensure_ascii=False, indent=1)

def archive(items, root="data"):
    os.makedirs(root, exist_ok=True)
    months, new = {}, 0
    index = load(f"{root}/index.json", {})  # id -> month
    for it in items:
        m = index.get(it["id"]) or (it["published"] or it["collected"])[:7]
        if m not in months:
            months[m] = {x["id"]: x for x in load(f"{root}/{m}.json", [])}
        if it["id"] not in months[m]:
            months[m][it["id"]] = it
            index[it["id"]] = m
            new += 1
    for m, rows in months.items():
        save(f"{root}/{m}.json", list(rows.values()))
    save(f"{root}/index.json", index)
    save(f"{root}/months.json", sorted(set(index.values()), reverse=True))
    return new

def main():
    now = datetime.now(timezone.utc).isoformat()
    items, health = [], []
    for src in load("feeds.json", []):
        try:
            got = parse_feed(fetch(src["url"]), src, now)
            items += got
            health.append({"source": src["name"], "ok": bool(got), "items": len(got),
                           "error": "" if got else "no items parsed"})
        except Exception as e:
            health.append({"source": src["name"], "ok": False, "items": 0, "error": str(e)[:200]})
    new = archive(items)
    save("data/health.json", {"run": now, "new": new, "sources": health})
    for h in health:
        print("OK  " if h["ok"] else "FAIL", h["source"], h["items"], h["error"])
    print("new items:", new)
    if not items: sys.exit("Every source failed")

if __name__ == "__main__":
    main()
