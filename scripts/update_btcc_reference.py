"""Update the BTCC calculator reference data; independent of the BTC pipeline."""
from datetime import datetime, time, timezone
from html.parser import HTMLParser
import json
import math
from pathlib import Path
import re
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

DEST = Path(__file__).resolve().parent.parent / "data" / "btcc-reference.json"
PURPOSE = "https://www.purposeinvest.com/funds/purpose-bitcoin-etf"
FX = "https://www.bankofcanada.ca/valet/observations/FXUSDCAD/json?recent=15"

def download(url):
    req = Request(url, headers={"User-Agent": "BTC-Cycles/1.0", "Accept": "*/*"})
    with urlopen(req, timeout=15) as r:
        return r.read().decode("utf-8")

class TextParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.skip = 0
        self.parts = []
    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "noscript", "template"):
            self.skip += 1
    def handle_endtag(self, tag):
        if tag in ("script", "style", "noscript", "template") and self.skip:
            self.skip -= 1
    def handle_data(self, data):
        if not self.skip:
            self.parts.append(data)

def official(html):
    p = TextParser()
    p.feed(html)
    flat = re.sub(r"\s+", " ", " ".join(p.parts))
    m = re.search(r"ETF\s*\(FX Hedged\)\s*\(BTCC\)(.{0,1400}?)BTC per Share\s*([0-9.,]+)\s*\(?(\d{4}-\d{2}-\d{2})", flat, re.I)
    if not m or re.search(r"ETF\s*\(Non-FX Hedged\)", m[1], re.I):
        raise ValueError("Ratio officiel BTCC non trouvé")
    ratio = float(m[2].replace(",", "."))
    if not 0 < ratio < 1:
        raise ValueError("Ratio BTC invalide")
    return {"date": m[3], "btc_per_share": ratio}

def exchange(raw):
    vals = {}
    for q in json.loads(raw)["observations"]:
        try:
            v = float(q["FXUSDCAD"]["v"])
            if math.isfinite(v) and v > 0:
                vals[q["d"]] = v
        except (KeyError, ValueError, TypeError):
            pass
    if not vals:
        raise ValueError("Taux de change indisponible")
    return vals

def prices(symbol, currency):
    import yfinance as yf
    t = yf.Ticker(symbol)
    frame = t.history(period="1mo", interval="1d", auto_adjust=False, raise_errors=True)
    meta = t.history_metadata
    if meta.get("currency") != currency or meta.get("symbol") != symbol:
        raise ValueError(f"Devise ou symbole inattendu : {symbol}")
    now = datetime.now(ZoneInfo("America/Toronto"))
    today_utc = datetime.now(timezone.utc).date()
    result = {}
    for stamp, close in frame["Close"].items():
        day = stamp.date()
        # Avoid partially formed daily candles.
        if symbol == "BTC-USD" and day >= today_utc:
            continue
        if symbol == "BTCC.TO" and (day > now.date() or (day == now.date() and now.time() < time(16, 30))):
            continue
        value = float(close)
        if math.isfinite(value) and value > 0:
            result[day.isoformat()] = value
    return result

def main():
    data = json.loads(DEST.read_text(encoding="utf-8")) if DEST.exists() else {"ticker": "BTCC.TO"}
    if data.get("ticker") != "BTCC.TO":
        raise ValueError("Référence d'un autre fonds : fichier conservé")
    def update(key, item):
        if item["date"] >= data.get(key, {}).get("date", ""):
            data[key] = item
    try:
        update("official", official(download(PURPOSE)))
    except Exception as e:
        print("BTCC ratio officiel non accessible : dernière valeur conservée.", e)
    rates = {}
    try:
        rates = exchange(download(FX))
        date = max(rates)
        update("fx", {"date": date, "cad_per_usd": rates[date]})
    except Exception as e:
        print("USD/CAD indisponible : dernière valeur conservée.", e)
    try:
        etf, btc = prices("BTCC.TO", "CAD"), prices("BTC-USD", "USD")
        date = max(set(etf) & set(btc) & set(rates))
        update("market", {"date": date, "etf_cad": round(etf[date],6),
                           "btc_usd": round(btc[date],6), "cad_per_usd": rates[date]})
    except Exception as e:
        print("Ratio de marché indisponible : dernière valeur conservée.", e)
    if not data.get("fx") or not (data.get("official") or data.get("market")):
        raise RuntimeError("Pas de référence BTCC valide")
    DEST.parent.mkdir(parents=True, exist_ok=True)
    tmp = DEST.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":"))+"\n", encoding="utf-8")
    tmp.replace(DEST)
    print("BTCC référence :", json.dumps(data, ensure_ascii=False))

if __name__ == "__main__":
    main()
