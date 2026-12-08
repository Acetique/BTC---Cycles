import csv, io, json, pathlib, urllib.request, datetime, sys
root=pathlib.Path('data'); root.mkdir(exist_ok=True)
def fetch(url):
    with urllib.request.urlopen(urllib.request.Request(url,headers={'User-Agent':'Bitcoin-Cycles/2.2'}),timeout=90) as r: return r.read()
def save(name,obj):
    p=root/name; tmp=p.with_suffix('.tmp'); tmp.write_text(json.dumps(obj,separators=(',',':'))); tmp.replace(p)
errors=[]
for slug in ('realized-price','balanced-price'):
    try:
        obj=json.loads(fetch(f'https://algoros.ai/data/{slug}.json'))
        if not isinstance(obj,(dict,list)) or not obj: raise ValueError('JSON vide')
        save(slug+'.json',obj)
    except Exception as e: errors.append(f'{slug}: {e}')
try:
    raw=fetch('https://raw.githubusercontent.com/coinmetrics/data/master/csv/btc.csv').decode('utf-8-sig')
    today=datetime.datetime.now(datetime.timezone.utc).date(); daily=[]
    for row in csv.DictReader(io.StringIO(raw)):
        try:
            d=datetime.date.fromisoformat(row['time'][:10]); v=float(row['PriceUSD'])
            if d<today and v>0: daily.append([d.isoformat(),v])
        except (ValueError,TypeError,KeyError): continue
    daily.sort(); weeks=[r for r in daily if datetime.date.fromisoformat(r[0]).weekday()==6]; sma=[]
    for i in range(199,len(weeks)):
        if (datetime.date.fromisoformat(weeks[i][0])-datetime.date.fromisoformat(weeks[i-199][0])).days==199*7:
            sma.append([weeks[i][0],sum(r[1] for r in weeks[i-199:i+1])/200])
    if not sma: raise ValueError('200 semaines consécutives indisponibles')
    save('weekly.json',{'btc':daily,'sma':sma})
except Exception as e: errors.append(f'SMA: {e}')
for e in errors: print(e,file=sys.stderr)
sys.exit(bool(errors))

