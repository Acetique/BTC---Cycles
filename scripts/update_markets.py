import os, re, json, math
from pathlib import Path
import yfinance as yf

out = Path('data/markets'); out.mkdir(parents=True, exist_ok=True)
requested = os.environ.get('MARKET_SYMBOLS','').upper().replace(',', ' ').split()
symbols = sorted(set(requested + [p.stem for p in out.glob('*.json')] + ['AAPL','NVDA','BB.TO','VGRO.TO','SPY','BTC-USD','ETH-USD']))
failed=[]
for symbol in symbols:
    if not re.fullmatch(r'[A-Z0-9^.=\-]{1,32}',symbol):
        failed.append(symbol); continue
    try:
        df=yf.Ticker(symbol).history(period='10y',interval='1d',auto_adjust=False)
        rows=[]
        for date,r in df.iterrows():
            vals=[float(r[k]) for k in ['Low','High','Open','Close','Volume']]
            if all(math.isfinite(x) for x in vals) and vals[0]>0 and vals[1]>=vals[0]:
                rows.append([int(date.timestamp()),*vals])
        if not rows: raise ValueError('aucune donnée')
        target=out/(symbol+'.json'); tmp=target.with_suffix('.tmp')
        tmp.write_text(json.dumps({'symbol':symbol,'rows':rows},allow_nan=False,separators=(',',':'))); tmp.replace(target)
        print(symbol,len(rows))
    except Exception as e:
        print(symbol,e); failed.append(symbol)
if failed: print('Échecs (cache existant conservé):', ', '.join(failed))
if not list(out.glob('*.json')): raise SystemExit('Aucune série disponible')
