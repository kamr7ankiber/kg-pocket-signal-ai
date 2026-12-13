import os, json, math, urllib.parse, urllib.request
from datetime import datetime, timezone
from flask import Flask, jsonify, send_from_directory

app=Flask(__name__,static_folder="static")
KEY=os.getenv("OTCFEED_API_KEY","")
BASE="https://otcfeed.com"

def api(path,params=None):
    url=BASE+path+("?"+urllib.parse.urlencode(params or {}) if params else "")
    h={"Accept":"application/json","User-Agent":"KG-Pocket-Signal-AI/4.0"}
    if KEY: h["Authorization"]="Bearer "+KEY
    req=urllib.request.Request(url,headers=h)
    with urllib.request.urlopen(req,timeout=12) as r: data=json.loads(r.read().decode())
    if isinstance(data,dict) and data.get("ok") is False: raise RuntimeError(data.get("error","OTCFeed xətası"))
    return data

def ts(v):
    try:return int(float(v))
    except (TypeError,ValueError):
        d=datetime.fromisoformat(str(v).replace("Z","+00:00"))
        if d.tzinfo is None:d=d.replace(tzinfo=timezone.utc)
        return int(d.timestamp())

def ema(a,n):
    if len(a)<n:return None
    k=2/(n+1);v=sum(a[:n])/n
    for x in a[n:]:v=k*x+(1-k)*v
    return v

def rsi(a,n=14):
    if len(a)<=n:return None
    d=[a[i]-a[i-1] for i in range(1,len(a))]
    g=sum(max(x,0) for x in d[:n])/n;l=sum(max(-x,0) for x in d[:n])/n
    for x in d[n:]:g=(g*(n-1)+max(x,0))/n;l=(l*(n-1)+max(-x,0))/n
    return 100 if l==0 else 100-100/(1+g/l)

def macd(a):
    if len(a)<40:return None
    line=[ema(a[:i],12)-ema(a[:i],26) for i in range(26,len(a)+1)]
    s=ema(line,9)
    return (line[-1],s) if s is not None else None

def adx(c,n=14):
    if len(c)<2*n+1:return None
    tr=[];p=[];m=[]
    for i in range(1,len(c)):
        x,y=c[i],c[i-1];u=x["high"]-y["high"];d=y["low"]-x["low"]
        tr.append(max(x["high"]-x["low"],abs(x["high"]-y["close"]),abs(x["low"]-y["close"])))
        p.append(u if u>d and u>0 else 0);m.append(d if d>u and d>0 else 0)
    dx=[]
    for j in range(n,len(tr)+1):
        t=sum(tr[j-n:j])
        if t:
            a=100*sum(p[j-n:j])/t;b=100*sum(m[j-n:j])/t
            dx.append(100*abs(a-b)/(a+b) if a+b else 0)
    return sum(dx[-n:])/len(dx[-n:]) if dx else None

def advanced_metrics(cs, n=20):
    if len(cs)<n+2: raise RuntimeError("Əlavə indikatorlar üçün şam sayı kifayət deyil.")
    closes=[x["close"] for x in cs]
    recent=closes[-n:]
    mid=sum(recent)/n
    variance=sum((x-mid)**2 for x in recent)/n
    sd=math.sqrt(variance)
    upper=mid+2*sd; lower=mid-2*sd
    tr=[]
    for i in range(1,len(cs)):
        x,y=cs[i],cs[i-1]
        tr.append(max(x["high"]-x["low"],abs(x["high"]-y["close"]),abs(x["low"]-y["close"])))
    atr=sum(tr[-14:])/min(14,len(tr))
    typical=[(x["high"]+x["low"]+x["close"])/3 for x in cs[-20:]]
    tp=sum(typical)/len(typical)
    md=sum(abs(x-tp) for x in typical)/len(typical)
    cci=0 if md==0 else (typical[-1]-tp)/(0.015*md)
    hh=max(x["high"] for x in cs[-14:]); ll=min(x["low"] for x in cs[-14:])
    will=-50 if hh==ll else -100*(hh-closes[-1])/(hh-ll)
    prev,cur=cs[-2],cs[-1]
    bullish_engulf=(cur["close"]>cur["open"] and prev["close"]<prev["open"] and cur["open"]<=prev["close"] and cur["close"]>=prev["open"])
    bearish_engulf=(cur["close"]<cur["open"] and prev["close"]>prev["open"] and cur["open"]>=prev["close"] and cur["close"]<=prev["open"])
    body=abs(cur["close"]-cur["open"]); wick_up=cur["high"]-max(cur["open"],cur["close"]); wick_dn=min(cur["open"],cur["close"])-cur["low"]
    pin_bull=wick_dn>max(body*2,atr*0.25) and wick_up<body
    pin_bear=wick_up>max(body*2,atr*0.25) and wick_dn<body
    pattern="Bullish engulfing" if bullish_engulf else "Bearish engulfing" if bearish_engulf else "Bullish pin bar" if pin_bull else "Bearish pin bar" if pin_bear else "No clear pattern"
    return {"bb_mid":mid,"bb_upper":upper,"bb_lower":lower,"atr":atr,"cci":cci,"willr":will,"pattern":pattern,
            "buy_extra":sum([closes[-1]>mid,cci>0,will>-50]),
            "sell_extra":sum([closes[-1]<mid,cci<0,will<-50])}

def calc_metrics(cs):
    a=[x["close"] for x in cs]
    e9,e21,e50=ema(a,9),ema(a,21),ema(a,50)
    rv=rsi(a);mc=macd(a);ax=adx(cs)
    hi=max(x["high"] for x in cs[-14:]);lo=min(x["low"] for x in cs[-14:])
    st=50 if hi==lo else 100*(a[-1]-lo)/(hi-lo)
    if any(x is None for x in (e9,e21,e50,rv,mc,ax)):
        raise RuntimeError("İndikator məlumatı kifayət deyil.")
    buy=sum([e9>e21,e21>e50,mc[0]>mc[1],50<rv<70,st>50])
    sell=sum([e9<e21,e21<e50,mc[0]<mc[1],30<rv<50,st<50])
    return {"close":a[-1],"ema9":e9,"ema21":e21,"ema50":e50,"rsi":rv,
            "macd":mc,"adx":ax,"stoch":st,"buy":buy,"sell":sell}

def get_candles(symbol, tf, seconds, minimum):
    raw=api("/v1/candles",{"symbol":symbol,"tf":tf,"limit":180})
    by_time={}
    for x in raw.get("candles",[]) if isinstance(raw,dict) else []:
        if not isinstance(x,dict) or x.get("complete") is not True or any(x.get(k) is None for k in ("time","open","high","low","close")):continue
        try:
            c={k:float(x[k]) for k in ("open","high","low","close")}
            c["time"]=ts(x["time"])
        except (TypeError,ValueError,OverflowError):
            continue
        if min(c["open"],c["high"],c["low"],c["close"])<=0 or c["high"]<max(c["open"],c["close"]) or c["low"]>min(c["open"],c["close"]):continue
        by_time[c["time"]]=c
    ordered=[by_time[k] for k in sorted(by_time)]
    if not ordered:raise RuntimeError(f"{tf} üçün etibarlı bağlanmış şam tapılmadı.")
    # Köhnə tarixçədəki boşluq siqnalı dayandırmasın: yalnız ən son fasiləsiz ardıcıllıq götürülür.
    segment=[ordered[-1]]
    for candle in reversed(ordered[:-1]):
        if segment[0]["time"]-candle["time"]!=seconds:
            break
        segment.insert(0,candle)
    if len(segment)<minimum:
        raise RuntimeError(f"{tf} üzrə son fasiləsiz şam sayı azdır: {len(segment)}/{minimum}. Feed tarixçəsi hələ dolmayıb.")
    return segment

LAST_SIGNAL_CANDLE = None

def evaluate_setup(m1, m5, x1, x5):
    aligned=(m1["buy"]>=4 and m5["buy"]>=3) or (m1["sell"]>=4 and m5["sell"]>=3)
    extra_buy=x1["buy_extra"]>=2 and x5["buy_extra"]>=2
    extra_sell=x1["sell_extra"]>=2 and x5["sell_extra"]>=2
    stretched_buy=m1["close"]>=x1["bb_upper"]
    stretched_sell=m1["close"]<=x1["bb_lower"]
    if m1["adx"]<18 or m5["adx"]<16 or not aligned:
        return "WAIT"
    if m1["buy"]>=4 and m5["buy"]>=3 and m1["buy"]>m1["sell"] and extra_buy and not stretched_buy:
        return "BUY"
    if m1["sell"]>=4 and m5["sell"]>=3 and m1["sell"]>m1["buy"] and extra_sell and not stretched_sell:
        return "SELL"
    return "WAIT"

def historical_test(one, five):
    # Keçmiş siqnallar yalnız həmin anda məlum olan bağlanmış şamlardan hesablanır.
    # Növbəti 1m şamın bağlanış qiyməti 60 saniyəlik nəticə üçün proxy-dir.
    wins=losses=ties=0
    by_direction={"BUY":{"wins":0,"losses":0},"SELL":{"wins":0,"losses":0}}
    checked=0
    first=max(50, 0)
    last=min(len(one)-1, len(one)-1)
    for i in range(first,last):
        m1c=one[:i+1]
        t=one[i]["time"]
        m5c=[x for x in five if x["time"]<=t]
        if len(m5c)<50: continue
        try:
            m1=calc_metrics(m1c); m5=calc_metrics(m5c)
            x1=advanced_metrics(m1c); x5=advanced_metrics(m5c)
            sig=evaluate_setup(m1,m5,x1,x5)
        except Exception:
            continue
        if sig not in ("BUY","SELL"): continue
        entry=one[i]["close"]; exit_price=one[i+1]["close"]
        checked+=1
        if abs(exit_price-entry) < max(entry*0.000001, 1e-10):
            ties+=1
        elif (sig=="BUY" and exit_price>entry) or (sig=="SELL" and exit_price<entry):
            wins+=1; by_direction[sig]["wins"]+=1
        else:
            losses+=1; by_direction[sig]["losses"]+=1
    decided=wins+losses
    accuracy=round(wins/decided*100,1) if decided else None
    return {"samples":checked,"wins":wins,"losses":losses,"ties":ties,
      "accuracy_pct":accuracy,"minimum_samples":30,
      "status":"READY" if checked>=30 and decided>=25 else "INSUFFICIENT_DATA",
      "by_direction":{k:{**v,"accuracy_pct":round(v["wins"]/(v["wins"]+v["losses"])*100,1) if v["wins"]+v["losses"] else None} for k,v in by_direction.items()},
      "method":"Sonrakı bağlanmış 1m şamın bağlanışı ilə müqayisə; payout/spread nəzərə alınmır."}

LAST_SIGNAL_CANDLE = None

def analyse():
    global LAST_SIGNAL_CANDLE
    if not KEY:raise RuntimeError("OTCFEED_API_KEY dəyişəni əlavə edilməyib.")
    sy=api("/v1/symbols");items=sy.get("symbols",[]) if isinstance(sy,dict) else []
    found=[]
    for x in items:
        if not isinstance(x,dict):continue
        s=str(x.get("symbol","")).strip();b=str(x.get("broker","")).lower().replace("_","").replace(" ","")
        if (b in ("pocketoption","pocketoptionotc","po") or s.lower().startswith("po.")) and s.lower().endswith("eurusd_otc"):found.append(s)
    if len(found)!=1:raise RuntimeError("EUR/USD OTC simvolu kataloqda dəqiq təsdiqlənmədi.")
    one=get_candles(found[0],"1m",60,60)
    five=get_candles(found[0],"5m",300,60)
    m1=calc_metrics(one);m5=calc_metrics(five)
    x1=advanced_metrics(one);x5=advanced_metrics(five)
    now=int(datetime.now(timezone.utc).timestamp())
    if now-one[-1]["time"]>150:raise RuntimeError("1m şamları köhnədir; canlı məlumat təsdiqlənmədi.")
    if now-five[-1]["time"]>600:raise RuntimeError("5m şamları köhnədir; canlı məlumat təsdiqlənmədi.")
    signal=evaluate_setup(m1,m5,x1,x5)
    test=historical_test(one,five)
    # Tarixi nümunə azdırsa, nəticə etibarlı filtr kimi istifadə edilmir və yeni giriş bloklanır.
    if signal in ("BUY","SELL"):
        direction=test["by_direction"][signal]
        if test["status"]!="READY" or direction["accuracy_pct"] is None or direction["wins"]+direction["losses"]<15 or direction["accuracy_pct"]<55:
            signal="WAIT"
    last=one[-1]["time"]
    if signal in ("BUY","SELL"):
        if LAST_SIGNAL_CANDLE == last:
            signal="WAIT"
        else:
            LAST_SIGNAL_CANDLE = last
    return {"signal":signal,"symbol":"EUR/USD OTC","price":m1["close"],
      "buy_score":m1["buy"],"sell_score":m1["sell"],"historical_test":test,
      "indicators":{"EMA 9 (1m)":round(m1["ema9"],6),"EMA 21 (1m)":round(m1["ema21"],6),
        "EMA 50 (1m)":round(m1["ema50"],6),"RSI 14 (1m)":round(m1["rsi"],2),
        "MACD (1m)":"Bullish" if m1["macd"][0]>m1["macd"][1] else "Bearish",
        "ADX 14 (1m)":round(m1["adx"],2),"Stochastic (1m)":round(m1["stoch"],2),
        "RSI 14 (5m)":round(m5["rsi"],2),"ADX 14 (5m)":round(m5["adx"],2),
        "5m trend":"Bullish" if m5["ema9"]>m5["ema21"] else "Bearish",
        "Bollinger upper (1m)":round(x1["bb_upper"],6),"Bollinger middle (1m)":round(x1["bb_mid"],6),
        "Bollinger lower (1m)":round(x1["bb_lower"],6),"ATR 14 (1m)":round(x1["atr"],6),
        "CCI 20 (1m)":round(x1["cci"],2),"Williams %R (1m)":round(x1["willr"],2),
        "Şam modeli (1m)":x1["pattern"],"Əlavə BUY təsdiqi":str(x1["buy_extra"])+"/3 (1m), "+str(x5["buy_extra"])+"/3 (5m)",
        "Əlavə SELL təsdiqi":str(x1["sell_extra"])+"/3 (1m), "+str(x5["sell_extra"])+"/3 (5m)"},
      "last_candle_utc":datetime.fromtimestamp(last,timezone.utc).isoformat(),
      "next_entry_utc":datetime.now(timezone.utc).isoformat(),"expiry_seconds":60,
      "note":"1 dəqiqəlik siqnal 1m və 5m bağlanmış şamların indikatorları ilə yoxlanır. Tarixi sınaq sonrakı 1m şamın bağlanışını ölçür; minimum nümunə/istiqamət nəticəsi uyğun deyilsə WAIT. Tarixi nəticə gələcək qazancı zəmanət vermir və OTC qiymət fərqi/payout nəzərə alınmır. Sayt əməliyyat açmır."}

@app.get("/")
def home():return send_from_directory("static","index.html")
@app.get("/api/signal")
def signal():
    try:
        response=jsonify({"ok":True,"data":analyse()})
        response.headers["Cache-Control"]="no-store, no-cache, must-revalidate, max-age=0"
        response.headers["Pragma"]="no-cache"
        response.headers["Expires"]="0"
        return response
    except Exception as e:
        response=jsonify({"ok":False,"error":str(e),"signal":"WAIT"})
        response.status_code=503
        response.headers["Cache-Control"]="no-store, no-cache, must-revalidate, max-age=0"
        response.headers["Pragma"]="no-cache"
        response.headers["Expires"]="0"
        return response
@app.get("/health")
def health():return jsonify({"ok":True,"service":"KG POCKET SIGNAL AI","mode":"read-only"})
if __name__=="__main__":app.run(host="0.0.0.0",port=int(os.getenv("PORT","8080")))
