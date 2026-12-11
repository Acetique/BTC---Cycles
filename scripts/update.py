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
# MVRV Z-Score: Algoros, independent of the other metrics.
try:
    obj=json.loads(fetch('https://algoros.ai/data/mvrv-z-score.json'))
    if obj.get('name')!='mvrv-z-score' or obj.get('sample') is not False:
        raise ValueError('Identité de série ou échantillon incompatible')
    pts=obj['points']; values={}
    for row in pts:
        if not isinstance(row,list) or len(row)!=3:
            raise ValueError('Structure inattendue des points Z-Score')
        d=date(row[0])
        if row[2] is None: continue
        v=float(row[2]); price=float(row[1])
        if d and d<today.isoformat() and math.isfinite(v) and math.isfinite(price) and price>0:
            values[d]=v
    z=sorted(values.items())
    if len(z)<365 or (today-dt.date.fromisoformat(z[-1][0])).days>7:
        raise ValueError('Historique Z-Score insuffisant ou ancien')
    if not any(v<0 for _,v in z) or not any(v>0 for _,v in z):
        raise ValueError('Série signée inattendue')
    if max(abs(v) for _,v in z)>100:
        raise ValueError('Échelle Z-Score incohérente')
    save('mvrv-zscore.json',{'metric':'mvrv-zscore','source':'Algoros · historique cumulatif','series':z})
    print('MVRV Z-Score Algoros:',z[-1], 'points:',len(z))
except Exception as e:
    print('MVRV Z-Score indisponible:',e,file=sys.stderr)

# Optional on-chain series: reject unknown schema or stale values; keep last valid file.
for slug in ('reserve-risk','puell-multiple','rhodl'):
    try:
        obj=json.loads(fetch('https://algoros.ai/data/'+slug+'.json'))
        if obj.get('name')!=slug or obj.get('sample') is not False: raise ValueError('Identité ou échantillon incompatible')
        pts=obj['points']
        if not all(isinstance(r,list) and len(r)==3 for r in pts): raise ValueError('Structure inattendue')
        vals=rows((r[0],r[2]) for r in pts if r[2] is not None)
        vals=[(d,v) for d,v in vals if d<today.isoformat()]
        if len(vals)<1460 or not 0<=(today-dt.date.fromisoformat(vals[-1][0])).days<=7: raise ValueError('Historique insuffisant ou ancien')
        html=fetch('https://algoros.ai/metrics/'+slug+'/').decode()
        plain=re.sub('<[^>]+>',' ',html)
        match=re.search(r'Today\s*([\d,]+(?:\.\d+)?)',plain,re.I)
        if not match: raise ValueError('Référence publique introuvable')
        ref=float(match.group(1).replace(',',''))
        if ref<=0 or abs(vals[-1][1]/ref-1)>.05: raise ValueError('Dernière valeur incompatible avec la page publique')
        save(slug+'.json',{'metric':slug,'source':'Algoros','series':vals,'reference':ref})
        print(slug,vals[-1],len(vals),flush=True)
    except Exception as e: print('OPTIONNEL',slug,e,file=sys.stderr)

# Algoros daily SMA: derive USD from the same daily close and ratio.
try:
    slug='200-week-ma'
    obj=json.loads(fetch('https://algoros.ai/data/'+slug+'.json'))
    if obj.get('name')!=slug or obj.get('sample') is not False:
        raise ValueError('Identité ou échantillon incompatible')
    pts=obj['points']
    if not all(isinstance(r,list) and len(r)==3 for r in pts):
        raise ValueError('Structure inattendue')
    vals={}; ratios={}
    for day,price,ratio in pts:
        if price is None or ratio is None: continue
        d=date(day); price=float(price); ratio=float(ratio)
        if d and d<today.isoformat() and math.isfinite(price) and math.isfinite(ratio) and price>0 and ratio>0:
            vals[d]=price/ratio; ratios[d]=ratio
    s=sorted(vals.items())
    if len(s)<365 or not 0<=(today-dt.date.fromisoformat(s[-1][0])).days<=3:
        raise ValueError('Historique insuffisant ou ancien')
    plain=re.sub('<[^>]+>',' ',fetch('https://algoros.ai/metrics/'+slug+'/').decode())
    match=re.search(r'Today\s*([\d,]+(?:\.\d+)?)',plain,re.I)
    if not match or abs(ratios[s[-1][0]]-float(match.group(1).replace(',','')))>0.015:
        raise ValueError('Ratio incompatible avec la page publique')
    if not 1000< s[-1][1]<1000000: raise ValueError('SMA USD incohérente')
    save('sma200-algoros.json',{'metric':slug,'source':'Algoros · SMA reconstituée','series':s})
    print('SMA Algoros',s[-1],len(s),flush=True)
except Exception as e:
    print('SMA Algoros indisponible; secours hebdomadaire:',e,file=sys.stderr)


# V15.8: Algoros daily whale metrics; preserve previous valid series on partial failure.
try:
    records = {}
    old = root/'whales.json'
    if old.exists():
        for r in json.loads(old.read_text()).get('data', []):
            records[r['time']] = r
    mapping = {'addresses-100-btc':'AdrBalNtv100Cnt', 'addresses-1k-btc':'AdrBalNtv1KCnt', 'addresses-10k-btc':'AdrBalNtv10KCnt', 'whale-transactions':'TxTfrValAbUSD1MCnt', 'whale-volume':'TxTfrValAbUSD1MUSD', 'whale-supply':'WhaleSupplyPct'}
    supply = {}
    if 'raw' in globals():
        for r in csv.DictReader(io.StringIO(raw)):
            try:
                d=date(r['time']); v=float(r['SplyCur'])
                if d and math.isfinite(v) and 0<v<=21000000: supply[d]=v
            except (KeyError, ValueError, TypeError): pass
    successes=[]
    for slug, field in mapping.items():
        try:
            obj=json.loads(fetch('https://algoros.ai/data/'+slug+'.json'))
            if obj.get('name')!=slug or obj.get('sample') is not False: raise ValueError('Identité ou échantillon incompatible')
            vals={}
            for row in obj['points']:
                if not isinstance(row,list) or len(row)!=3: raise ValueError('Structure inattendue')
                d=date(row[0])
                if not d or d>=today.isoformat() or row[2] is None: continue
                price=float(row[1]); v=float(row[2])
                if not math.isfinite(v) or v<0 or not math.isfinite(price) or price<=0: raise ValueError('Valeur incohérente')
                if field=='WhaleSupplyPct' and v>100: raise ValueError('Pourcentage hors échelle')
                if field.endswith('Cnt') and (v!=int(v) or v>21000000): raise ValueError('Nombre incohérent')
                vals[d]=(price,v)
            if len(vals)<365 or (today-dt.date.fromisoformat(max(vals))).days>7: raise ValueError('Historique insuffisant ou ancien')
            if field=='WhaleSupplyPct' and max(v for _,v in vals.values())<=1: raise ValueError('Échelle pourcentage non confirmée')
            for d,(price,v) in vals.items():
                r=records.setdefault(d,{'time':d}); r['PriceUSD']=price; r[field]=v
                if field=='WhaleSupplyPct' and d in supply: r['SplyAdrBalNtv1K']=v*supply[d]/100
            successes.append(slug); print('Baleines Algoros',slug,len(vals),max(vals),vals[max(vals)][1],flush=True)
        except Exception as e: print('OPTIONNEL baleines',slug,e,file=sys.stderr)
    if not successes: raise ValueError('Aucune série Algoros validée; ancien fichier conservé')
    save('whales.json',{'source':'Algoros; avoirs BTC estimés via SplyCur Coin Metrics','data':[records[d] for d in sorted(records)]})
except Exception as e: print('OPTIONNEL baleines:',e,file=sys.stderr)

# Supply in profit: require explicit metric identity, full sample and percent units.
try:
    slug='supply-in-profit'
    obj=json.loads(fetch('https://algoros.ai/data/'+slug+'.json'))
    if obj.get('name')!=slug or obj.get('sample') is not False: raise ValueError('Identité ou échantillon incompatible')
    pts=obj['points']; vals={}
    for row in pts:
        if not isinstance(row,list) or len(row)!=3: raise ValueError('Structure inattendue')
        d=date(row[0])
        if row[2] is None: continue
        v=float(row[2])
        if d and d<today.isoformat() and math.isfinite(v) and 0<=v<=100: vals[d]=v
        elif d and d<today.isoformat(): raise ValueError('Valeur hors échelle')
    s=sorted(vals.items())
    if len(s)<365 or max(v for _,v in s)<=1 or (today-dt.date.fromisoformat(s[-1][0])).days>7: raise ValueError('Historique ou échelle incompatible')
    save(slug+'.json',{'metric':slug,'source':'Algoros','series':s})
    print(slug,s[-1],len(s))
except Exception as e: print('OPTIONNEL profit:',e,file=sys.stderr)

# Volume profile: daily Coinbase BTC-USD candles, incremental cache.
try:
    import time
    cache=root/'volume-profile.json'; candles={}
    if cache.exists():
        for r in json.loads(cache.read_text()).get('candles',[]): candles[r[0]]=r
    start=dt.date.fromisoformat(max(candles))-dt.timedelta(days=3) if candles else dt.date(2015,1,1)
    while start<today:
        end=min(today,start+dt.timedelta(days=250))
        url=f'https://api.exchange.coinbase.com/products/BTC-USD/candles?granularity=86400&start={start}T00:00:00Z&end={end}T00:00:00Z'
        batch=json.loads(fetch(url))
        if not isinstance(batch,list): raise ValueError('Réponse Coinbase invalide')
        for r in batch:
            if len(r)!=6: continue
            d=dt.datetime.fromtimestamp(r[0],dt.timezone.utc).date(); low,high,op,cl,vol=map(float,r[1:])
            if start<=d<end and all(math.isfinite(v) for v in (low,high,op,cl,vol)) and 0<low<=min(op,cl)<=max(op,cl)<=high and vol>=0:
                candles[d.isoformat()]=[d.isoformat(),low,high,op,cl,vol]
        start=end; time.sleep(.2)
    if len(candles)<30 or (today-dt.date.fromisoformat(max(candles))).days>3: raise ValueError('Historique volume insuffisant ou ancien')
    save('volume-profile.json',{'source':'Coinbase BTC-USD','granularity':86400,'candles':[candles[k] for k in sorted(candles)]})
    print('Volume Profile:',len(candles),min(candles),max(candles))
except Exception as e: print('OPTIONNEL Volume Profile:',e,file=sys.stderr)

# Additional custom risk metrics. Optional; retain last valid series on failure.
for slug in ('fees','terminal-price'):
    try:
        obj=json.loads(fetch('https://algoros.ai/data/'+slug+'.json'))
        if obj.get('name')!=slug or obj.get('sample') is not False: raise ValueError('Identité incompatible')
        vals={}
        for day,price,value in obj['points']:
            if value is None: continue
            d=date(day); v=float(value); price=float(price)
            if d and d<today.isoformat() and math.isfinite(v) and math.isfinite(price) and price>0 and v>=0 and (slug!='terminal-price' or v>0):
                vals[d]=v if slug=='fees' else price/v
        s=sorted(vals.items())
        if len(s)<1460 or (today-dt.date.fromisoformat(s[-1][0])).days>7: raise ValueError('Historique insuffisant ou ancien')
        save('custom-'+slug+'.json',{'metric':slug,'source':'Algoros','series':s})
        print('Custom',slug,s[-1],len(s))
    except Exception as e: print('OPTIONNEL custom',slug,e,file=sys.stderr)
# MCTC: try Community API when the CSV omits mining revenue.
def mctc_from_rows(records):
    cumulative=0.; result=[]; previous=None; started=False
    for r in sorted(records,key=lambda r:r['time']):
        d=date(r['time'])
        if not d or d>=today.isoformat(): continue
        day=dt.date.fromisoformat(d)
        if previous is not None and (day-previous).days!=1: raise ValueError('Historique discontinu')
        if previous is None and d>'2009-01-09': raise ValueError('Historique minier incomplet')
        previous=day
        rev=r.get('RevUSD'); cap=r.get('CapMrktCurUSD')
        if rev in (None,''):
            if d<'2010-07-18' and not started: continue
            raise ValueError('RevUSD manquant '+d)
        v=float(rev)
        if not math.isfinite(v) or v<0: raise ValueError('RevUSD invalide')
        started=started or v>0
        cumulative+=v
        if cap not in (None,'') and cumulative>0:
            ratio=float(cap)/cumulative
            if math.isfinite(ratio) and ratio>0: result.append((d,ratio))
    if len(result)<1460 or (today-dt.date.fromisoformat(result[-1][0])).days>7: raise ValueError('Historique MCTC insuffisant ou ancien')
    return result
try:
    try:
        s=mctc_from_rows(list(csv.DictReader(io.StringIO(raw))))
        source='Coin Metrics CSV'
    except Exception as e:
        print('MCTC CSV:',e,'; tentative API Community',flush=True)
        from urllib.parse import urlencode, urlparse
        base='https://community-api.coinmetrics.io/v4/timeseries/asset-metrics'
        url=base+'?'+urlencode({'assets':'btc','metrics':'RevUSD,CapMrktCurUSD','frequency':'1d','start_time':'2009-01-03','end_time':today.isoformat(),'page_size':1000})
        records=[]; seen=set()
        while url:
            if url in seen or len(seen)>=30 or urlparse(url).hostname!='community-api.coinmetrics.io': raise ValueError('Pagination API invalide')
            seen.add(url); obj=json.loads(fetch(url)); records.extend(obj['data']); url=obj.get('next_page_url')
        s=mctc_from_rows(records); source='Coin Metrics Community API'
    save('custom-mctc.json',{'metric':'mctc','source':source+' · capitalisation / revenus miniers USD cumulés','series':s})
    print('Custom MCTC',s[-1],len(s),source,flush=True)
except Exception as e: print('OPTIONNEL custom MCTC:',e,file=sys.stderr)
# Firsthand Bitcoin fallback: accept only daily, continuous revenue history.
if not (root/'custom-mctc.json').exists() or (today-dt.date.fromisoformat(json.loads((root/'custom-mctc.json').read_text())['series'][-1][0])).days>2:
    try:
        def fh_series(key):
            obj=json.loads(fetch('https://firsthandbitcoin.com/data/api/series/'+key+'.json'))
            if obj.get('source')!='Firsthand Bitcoin': raise ValueError('Source inattendue')
            for field in ('data','series','points','values'):
                a=obj.get(field)
                if isinstance(a,list):
                    out={}
                    for r in a:
                        if isinstance(r,dict): d=date(r.get('date',r.get('time',r.get('t')))); v=r.get('value',r.get('v'))
                        elif isinstance(r,list) and len(r)==2: d=date(r[0]); v=r[1]
                        else: continue
                        if d and v is not None and d<today.isoformat():
                            v=float(v)
                            if math.isfinite(v) and v>=0: out[d]=v
                    if len(out)>1460: return out
            raise ValueError('Format Firsthand non reconnu: '+str(list(obj)))
        rev=fh_series('revenue'); cap=fh_series('mcap')
        # No invented zero revenues after the first available priced day.
        start=min(rev)
        if start>'2010-07-18': raise ValueError('Revenus trop tardifs: '+start)
        records=[{'time':d,'RevUSD':rev[d],'CapMrktCurUSD':cap.get(d)} for d in sorted(rev)]
        # Before reliable USD pricing, no USD revenue can be established.
        if start>'2009-01-09':
            day=dt.date(2009,1,3)
            while day<dt.date.fromisoformat(start):
                records.append({'time':day.isoformat(),'RevUSD':None,'CapMrktCurUSD':None}); day+=dt.timedelta(days=1)
        s=mctc_from_rows(records)
        save('custom-mctc.json',{'metric':'mctc','source':'Firsthand Bitcoin · revenus USD cumulés depuis '+start,'series':s,'attribution':'Data: Firsthand Bitcoin','url':'https://firsthandbitcoin.com/data'})
        print('Custom MCTC Firsthand',s[-1],len(s),flush=True)
    except Exception as e: print('OPTIONNEL MCTC Firsthand:',e,file=sys.stderr)

# mCTC requires independently validated miner-owned supply; no proxy substituted.
print('OPTIONNEL custom mCTC: source historique des avoirs miniers non validée',flush=True)

for e in errors:print(e,file=sys.stderr)
sys.exit(bool(errors))
