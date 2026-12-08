import csv, io, json, pathlib, urllib.request, datetime as dt, sys, re, math
root=pathlib.Path('data'); root.mkdir(exist_ok=True)
def fetch(url):
    with urllib.request.urlopen(urllib.request.Request(url,headers={'User-Agent':'Bitcoin-Cycles/2.3'}),timeout=90) as r:return r.read()
def save(name,obj):
    p=root/name; tmp=p.with_suffix('.tmp'); tmp.write_text(json.dumps(obj,separators=(',',':'))); tmp.replace(p)
def date(x):
    try:
        if re.fullmatch(r'\d{8}',str(x)):return dt.datetime.strptime(str(x),'%Y%m%d').date().isoformat()
        return dt.date.fromisoformat(str(x)[:10]).isoformat()
    except ValueError:
        try:return dt.datetime.fromtimestamp(float(x)/(1000 if float(x)>1e12 else 1),dt.timezone.utc).date().isoformat()
        except (ValueError,TypeError,OverflowError,OSError):return None
def norm(x):return re.sub('[^a-z0-9]','',str(x).lower())
def rows(a):
    out={}
    for r in a:
        try:
            d=date(r[0]); v=float(r[1]);
            if d and math.isfinite(v) and v>0:out[d]=v
        except (ValueError,TypeError,IndexError,KeyError):pass
    return sorted(out.items())
def candidates(obj,aliases):
    found=[]
    def walk(o,path=''):
        if isinstance(o,dict):
            dates=next((v for k,v in o.items() if norm(k) in ('date','dates','time','times','timestamp','timestamps','t','x') and isinstance(v,list)),None)
            for k,v in o.items():
                if norm(k) in aliases and isinstance(v,list):
                    s=rows(zip(dates,v)) if dates is not None and len(dates)==len(v) else rows(v)
                    if s:found.append((path+'/'+k,s))
                walk(v,path+'/'+k)
        elif isinstance(o,list) and o and isinstance(o[0],dict):
            if any(norm(k) in aliases for k in o[0]):
                s=rows([(next((v for k,v in r.items() if norm(k) in ('date','time','timestamp','t','x')),None),next((v for k,v in r.items() if norm(k) in aliases),None)) for r in o if isinstance(r,dict)])
                if s:found.append((path,s))
            for r in o[:20]:
                if isinstance(r,dict) and norm(r.get('name',r.get('label',''))) in aliases:
                    s=rows(r.get('data',r.get('values',[])))
                    if s:found.append((path+'/named',s))
    walk(obj);return found

def point_candidates(obj, aliases):
    if not isinstance(obj,dict):return []
    pts=obj.get('points'); out=[]
    if not isinstance(pts,list) or not pts:return out
    print('JSON name:',repr(obj.get('name')), 'sample:',repr(obj.get('sample'))[:500], 'first:',repr(pts[0])[:500], 'last:',repr(pts[-1])[:500],flush=True)
    if isinstance(pts[0],(list,tuple)):
        for i in range(1,len(pts[0])):
            out.append((f'points[date,{i}]',rows((r[0],r[i]) for r in pts if isinstance(r,(list,tuple)) and len(r)>i)))
    elif isinstance(pts[0],dict):
        datekeys={'date','time','timestamp','t','x','day','datetime'}
        for k in pts[0]:
            if norm(k) in aliases | {'value','y','v','price','usd','metric','m'}:
                out.append(('points/'+k,rows((next((v for a,v in r.items() if norm(a) in datekeys),None),r.get(k)) for r in pts if isinstance(r,dict))))
    return out

def page_value(slug):
    html=fetch('https://algoros.ai/metrics/'+slug+'/').decode(); plain=re.sub('<[^>]+>',' ',html); m=re.search(r'Today\s*\$\s*([\d,]+(?:\.\d+)?)',plain,re.I)
    if not m:raise ValueError('Valeur Today introuvable')
    return float(m.group(1).replace(',',''))
errors=[]; today=dt.datetime.now(dt.timezone.utc).date()
for slug,aliases in [('realized-price',{'realizedprice','realized','realprice','rp'}),('balanced-price',{'balancedprice','balanced','bp'})]:
    try:
        obj=json.loads(fetch('https://algoros.ai/data/'+slug+'.json')); ref=page_value(slug)
        # Generic fields allowed ONLY when independently matched to the published metric.
        c=point_candidates(obj,aliases)+candidates(obj,aliases)+candidates(obj,{'metric','value','values','data','y','v','m'})
        print(slug,'reference',ref,'candidates',[(p,len(s),s[-1] if s else None) for p,s in c],flush=True)
        if isinstance(obj,list):c.append(('root',rows(obj)))
        c=[(p,s) for p,s in c if s]
        good=[(p,s) for p,s in c if len(s)>30 and abs(s[-1][1]/ref-1)<.025 and 0<=(today-dt.date.fromisoformat(s[-1][0])).days<=7]
        if not good:raise ValueError('Aucune série validée contre la page publique; clés: '+str(list(obj)[:15] if isinstance(obj,dict) else type(obj)))
        p,s=min(good,key=lambda x:abs(x[1][-1][1]/ref-1));print(slug,p,s[-1], 'reference',ref);save(slug+'.json',{'metric':slug,'series':s,'reference':ref})
    except Exception as e:errors.append(f'{slug}: {e}')
try:
    raw=fetch('https://raw.githubusercontent.com/coinmetrics/data/master/csv/btc.csv').decode('utf-8-sig'); daily={}
    for row in csv.DictReader(io.StringIO(raw)):
        try:
            d=dt.date.fromisoformat(row['time'][:10]);v=float(row['PriceUSD']);
            if d<today and math.isfinite(v) and v>0:daily[d]=v
        except (ValueError,TypeError,KeyError):pass
    # Fill recent history with Coinbase daily candles (max 300 per request).
    start=max(min(daily),max(daily)-dt.timedelta(days=2))
    while start<today:
        end=min(today,start+dt.timedelta(days=250));url=f'https://api.exchange.coinbase.com/products/BTC-USD/candles?granularity=86400&start={start}T00:00:00Z&end={end}T00:00:00Z'
        for r in json.loads(fetch(url)):
            d=dt.datetime.fromtimestamp(r[0],dt.timezone.utc).date();v=float(r[4]);
            if d<today and v>0:daily[d]=v
        start=end
    if (today-max(daily)).days>2:raise ValueError('Historique BTC ancien')
    weeks=sorted((d,v) for d,v in daily.items() if d.weekday()==6); sma=[]
    for i in range(199,len(weeks)):
        if (weeks[i][0]-weeks[i-199][0]).days==1393:sma.append((weeks[i][0]+dt.timedelta(days=1),sum(v for _,v in weeks[i-199:i+1])/200))
    if not sma or (today-sma[-1][0]).days>7:raise ValueError('SMA récente indisponible')
    save('weekly.json',{'btc':[(d.isoformat(),v) for d,v in sorted(daily.items())],'sma':[(d.isoformat(),v) for d,v in sma]})
except Exception as e:errors.append(f'SMA: {e}')
# MVRV Z-Score: independent optional source, no impact on existing publication.
def z_series(records):
    n=0; mean=0.; m2=0.; out=[]
    for d,(market,real) in sorted(records.items()):
        n+=1; delta=market-mean; mean+=delta/n; m2+=delta*(market-mean)
        if n>=30 and m2>0: out.append([d,(market-real)/math.sqrt(m2/n)])
    return out
try:
    caps={}
    def add_cap(row):
        try:
            d=date(row['time']); m=float(row['CapMrktCurUSD']); r=float(row['CapRealUSD'])
            if d and d<today.isoformat() and math.isfinite(m) and math.isfinite(r) and m>0 and r>0: caps[d]=(m,r)
        except (KeyError,TypeError,ValueError): pass
    for row in csv.DictReader(io.StringIO(raw)): add_cap(row)
    if not caps: raise ValueError('Capitalisations historiques indisponibles')
    start=max(caps)
    url='https://community-api.coinmetrics.io/v4/timeseries/asset-metrics?assets=btc&metrics=CapMrktCurUSD,CapRealUSD&frequency=1d&page_size=10000&start_time='+start
    if (today-dt.date.fromisoformat(start)).days>2:
        while url:
            page=json.loads(fetch(url))
            for row in page.get('data',[]): add_cap(row)
            url=page.get('next_page_url')
    z=z_series(caps)
    if not z or (today-dt.date.fromisoformat(z[-1][0])).days>7: raise ValueError('Capitalisations récentes indisponibles')
    save('mvrv-zscore.json',{'metric':'mvrv-zscore','source':'Coin Metrics · écart-type cumulatif population','series':z})
    print('MVRV Z-Score:',z[-1], 'points:',len(z))
except Exception as e:
    print('MVRV Z-Score indisponible:',e,file=sys.stderr)

for e in errors:print(e,file=sys.stderr)
sys.exit(bool(errors))
