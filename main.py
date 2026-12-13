import os, json, math, time, urllib.parse, urllib.request
from urllib.error import HTTPError
from datetime import datetime, timezone
from flask import Flask, jsonify, send_from_directory

app=Flask(__name__,static_folder="static")
KEY=os.getenv("OTCFEED_API_KEY","")
BASE="https://otcfeed.com"
API_LAST_CALL=0.0
API_COOLDOWN_UNTIL=0.0
API_MIN_INTERVAL=float(os.getenv("OTCFEED_MIN_INTERVAL","1.8"))
SCAN_CACHE=None
SCAN_CACHE_AT=0.0
SCAN_CURSOR=0
SCAN_CACHE_TTL=20

def api(path,params=None):
    url=BASE+path+("?"+urllib.parse.urlencode(params or {}) if params else "")
    h={"Accept":"application/json","User-Agent":"KG-Pocket-Signal-AI/4.0"}
    if KEY: h["Authorization"]="Bearer "+KEY
    global API_LAST_CALL, API_COOLDOWN_UNTIL
    if time.monotonic()<API_COOLDOWN_UNTIL:
        remaining=int(API_COOLDOWN_UNTIL-time.monotonic())+1
        raise RuntimeError("OTCFeed limit fasiləsindədir. "+str(remaining)+" saniyə sonra yenidən yoxlanacaq.")
    wait=API_MIN_INTERVAL-(time.monotonic()-API_LAST_CALL)
    if wait>0: time.sleep(wait)
    req=urllib.request.Request(url,headers=h)
    try:
        with urllib.request.urlopen(req,timeout=12) as r:
            API_LAST_CALL=time.monotonic()
            data=json.loads(r.read().decode())
    except HTTPError as e:
        API_LAST_CALL=time.monotonic()
        if e.code==429:
            retry=e.headers.get("Retry-After","60")
            try: cooldown=max(30,min(300,int(retry)))
            except (TypeError,ValueError): cooldown=60
            API_COOLDOWN_UNTIL=time.monotonic()+cooldown
            raise RuntimeError("OTCFeed sorğu limitini aşdı (429). "+str(cooldown)+" saniyə fasilə verildi.")
        raise RuntimeError("OTCFeed HTTP xətası: "+str(e.code))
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

def preparation_direction(m1,m5,x1,x5):
    # Erkən xəbərdarlıq: tam siqnaldan əvvəl istiqamətə yaxınlaşmanı göstərir.
    buy=(m1["buy"]>=2 and m5["buy"]>=2 and m1["buy"]>m1["sell"] and
         m1["adx"]>=12 and m5["adx"]>=10 and x1["buy_extra"]>=1)
    sell=(m1["sell"]>=2 and m5["sell"]>=2 and m1["sell"]>m1["buy"] and
          m1["adx"]>=12 and m5["adx"]>=10 and x1["sell_extra"]>=1)
    if buy and not sell:return "BUY"
    if sell and not buy:return "SELL"
    return None

def historical_test(one, five):
    wins=losses=ties=0
    by_direction={"BUY":{"wins":0,"losses":0},"SELL":{"wins":0,"losses":0}}
    checked=0
    for i in range(50,len(one)-1):
        m1c=one[:i+1]; t=one[i]["time"]
        m5c=[x for x in five if x["time"]<=t]
        if len(m5c)<50: continue
        try:
            m1=calc_metrics(m1c); m5=calc_metrics(m5c)
            x1=advanced_metrics(m1c); x5=advanced_metrics(m5c)
            sig=evaluate_setup(m1,m5,x1,x5)
        except Exception: continue
        if sig not in ("BUY","SELL"): continue
        entry=one[i]["close"]; exit_price=one[i+1]["close"]; checked+=1
        if abs(exit_price-entry)<max(entry*0.000001,1e-10): ties+=1
        elif (sig=="BUY" and exit_price>entry) or (sig=="SELL" and exit_price<entry):
            wins+=1;by_direction[sig]["wins"]+=1
        else:
            losses+=1;by_direction[sig]["losses"]+=1
    decided=wins+losses
    return {"samples":checked,"wins":wins,"losses":losses,"ties":ties,
      "accuracy_pct":round(wins/decided*100,1) if decided else None,
      "status":"READY" if checked>=15 and decided>=12 else "INSUFFICIENT_DATA",
      "by_direction":{k:{**v,"accuracy_pct":round(v["wins"]/(v["wins"]+v["losses"])*100,1) if v["wins"]+v["losses"] else None} for k,v in by_direction.items()},
      "method":"Növbəti bağlanmış 1m şamın bağlanışı; payout/spread nəzərə alınmır."}

LAST_SIGNAL_CANDLE = {}
PENDING_SETUP = None
GLOBAL_SIGNAL_LOCK_UNTIL = 0.0

def analyse():
    global LAST_SIGNAL_CANDLE, SCAN_CACHE, SCAN_CACHE_AT, SCAN_CURSOR, PENDING_SETUP, GLOBAL_SIGNAL_LOCK_UNTIL
    if SCAN_CACHE is not None and time.monotonic()-SCAN_CACHE_AT<SCAN_CACHE_TTL:
        cached=dict(SCAN_CACHE)
        cached["scan"]=dict(cached.get("scan",{}),cached=True,cache_age_seconds=int(time.monotonic()-SCAN_CACHE_AT))
        return cached
    now_mono=time.monotonic()
    if PENDING_SETUP and now_mono-PENDING_SETUP.get("created_at",now_mono)>240:
        PENDING_SETUP=None
    if now_mono<GLOBAL_SIGNAL_LOCK_UNTIL:
        return {"signal":"WAIT","symbol":"Bütün OTC cütləri","price":None,"buy_score":0,"sell_score":0,
          "historical_test":None,"scan":{"pairs_total":25,"pairs_in_batch":0,"pairs_checked":0,"signals_found":0,"preparing":0,"errors":0,"rotation":"Qlobal siqnal fasiləsi"},
          "indicators":{},"last_candle_utc":None,"next_entry_utc":datetime.now(timezone.utc).isoformat(),"expiry_seconds":60,
          "note":"Təsdiqlənmiş siqnaldan sonra digər cütlərə keçməzdən əvvəl 60 saniyəlik fasilə."}
    if not KEY:raise RuntimeError("OTCFEED_API_KEY dəyişəni əlavə edilməyib.")
    sy=api("/v1/symbols");items=sy.get("symbols",[]) if isinstance(sy,dict) else []
    # Payout faizi feed-də varsa ona görə sıralayırıq; yoxdursa seçilmiş likvid valyuta OTC siyahısı.
    preferred=["EURUSD","GBPUSD","USDJPY","AUDUSD","USDCAD","USDCHF","NZDUSD",
      "EURGBP","EURJPY","GBPJPY","AUDJPY","EURCHF","EURAUD","EURCAD","EURNZD",
      "GBPAUD","GBPCAD","GBPCHF","GBPNZD","AUDCAD","AUDCHF","AUDNZD","CADJPY",
      "NZDJPY","NZDCAD"]
    ranked=[]
    for x in items:
        if not isinstance(x,dict):continue
        s=str(x.get("symbol","")).strip()
        b=str(x.get("broker","")).lower().replace("_","").replace(" ","")
        is_po=(b in ("pocketoption","pocketoptionotc","po") or s.lower().startswith("po."))
        if not (is_po and s.lower().endswith("_otc")):continue
        raw=s.split(".")[-1].upper().replace("_OTC","").replace("-OTC","")
        if raw not in preferred:continue
        payout=None
        for field in ("payout","payout_percent","payoutPercentage","profit","profit_percent","return_percent"):
            try:
                value=float(x.get(field))
                if 0<value<=1000:
                    payout=value
                    break
            except (TypeError,ValueError):
                pass
        ranked.append((s,payout,preferred.index(raw)))
    # Payout məlumatı olan cütlər əvvəl, ən yüksək faiz yuxarıda; qalanlar prioritet siyahısına görə.
    ranked.sort(key=lambda z:(z[1] is None, -(z[1] or 0), z[2]))
    pairs=[z[0] for z in ranked[:25]]
    if not pairs:raise RuntimeError("Seçilmiş 25 valyuta OTC cütü OTCFeed kataloqunda tapılmadı.")
    batch_size=max(1,min(6,int(os.getenv("OTCFEED_PAIRS_PER_SCAN","3"))))
    if SCAN_CURSOR>=len(pairs): SCAN_CURSOR=0
    batch=pairs[SCAN_CURSOR:SCAN_CURSOR+batch_size]
    if len(batch)<batch_size:
        batch+=pairs[:batch_size-len(batch)]
    SCAN_CURSOR=(SCAN_CURSOR+batch_size)%len(pairs)
    if PENDING_SETUP:
        batch=[PENDING_SETUP["symbol"]]
    candidates=[];preparations=[];errors=[]
    now=int(datetime.now(timezone.utc).timestamp())
    for symbol in batch:
        try:
            one=get_candles(symbol,"1m",60,60)
            five=get_candles(symbol,"5m",300,60)
            m1=calc_metrics(one);m5=calc_metrics(five)
            x1=advanced_metrics(one);x5=advanced_metrics(five)
            if now-one[-1]["time"]>150 or now-five[-1]["time"]>600:
                continue
            raw_signal=evaluate_setup(m1,m5,x1,x5)
            prep=preparation_direction(m1,m5,x1,x5)
            pending_direction=PENDING_SETUP.get("direction") if PENDING_SETUP and PENDING_SETUP.get("symbol")==symbol else None
            confirm_ready=bool(pending_direction and prep==pending_direction and
              ((pending_direction=="BUY" and m1["buy"]>=3 and m5["buy"]>=2 and m1["buy"]>m1["sell"] and m1["adx"]>=14 and m5["adx"]>=12 and x1["buy_extra"]>=1 and x5["buy_extra"]>=1) or
               (pending_direction=="SELL" and m1["sell"]>=3 and m5["sell"]>=2 and m1["sell"]>m1["buy"] and m1["adx"]>=14 and m5["adx"]>=12 and x1["sell_extra"]>=1 and x5["sell_extra"]>=1)))
            test=historical_test(one,five) if raw_signal in ("BUY","SELL") or confirm_ready else None
            raw_label=symbol.split(".")[-1].upper().replace("_OTC","").replace("-OTC",""); symbol_label=(raw_label[:3]+"/"+raw_label[3:] if len(raw_label)==6 and raw_label.isalpha() else raw_label.replace("_","/"))+" OTC"
            pending_match=bool(PENDING_SETUP and PENDING_SETUP.get("symbol")==symbol)
            candle_time=one[-1]["time"]
            if pending_match:
                wanted=PENDING_SETUP["direction"]
                if candle_time<=PENDING_SETUP["candle_time"]:
                    preparations.append({"signal":"PREPARE "+wanted,"symbol":symbol_label,"raw_symbol":symbol,"buy_score":m1["buy"],"sell_score":m1["sell"],
                      "historical_test":None,"last_candle_utc":datetime.fromtimestamp(candle_time,timezone.utc).isoformat(),
                      "next_entry_utc":datetime.now(timezone.utc).isoformat(),"expiry_seconds":60,
                      "indicators":{"ADX 14 (1m)":round(m1["adx"],2),"ADX 14 (5m)":round(m5["adx"],2)},
                      "note":"Eyni cüt üzrə yeni bağlanmış şam gözlənilir."})
                elif confirm_ready:
                    direction=test["by_direction"][wanted] if test else {}
                    enough=(test and test["status"]=="READY" and direction.get("accuracy_pct") is not None and direction.get("wins",0)+direction.get("losses",0)>=8)
                    if enough and direction["accuracy_pct"]>=55 and LAST_SIGNAL_CANDLE.get(symbol)!=candle_time:
                        candidates.append({"signal":wanted,"symbol":symbol_label,"raw_symbol":symbol,"price":m1["close"],
                          "buy_score":m1["buy"],"sell_score":m1["sell"],"historical_test":test,
                          "last_candle_utc":datetime.fromtimestamp(candle_time,timezone.utc).isoformat(),
                          "next_entry_utc":datetime.now(timezone.utc).isoformat(),"expiry_seconds":60,
                          "indicators":{"RSI 14 (1m)":round(m1["rsi"],2),"ADX 14 (1m)":round(m1["adx"],2),
                            "ADX 14 (5m)":round(m5["adx"],2),"EMA trend (1m)":"Bullish" if m1["ema9"]>m1["ema21"] else "Bearish",
                            "EMA trend (5m)":"Bullish" if m5["ema9"]>m5["ema21"] else "Bearish",
                            "MACD (1m)":"Bullish" if m1["macd"][0]>m1["macd"][1] else "Bearish",
                            "CCI 20 (1m)":round(x1["cci"],2),"Williams %R (1m)":round(x1["willr"],2),
                            "Şam modeli (1m)":x1["pattern"]},
                          "note":"Eyni OTC cütündə növbəti bağlanmış şam orta səviyyəli texniki və tarixi filtrləri keçdi. Nəticəyə zəmanət yoxdur."})
                    else:
                        PENDING_SETUP={"symbol":symbol,"direction":wanted,"candle_time":candle_time,"created_at":now_mono}
                        preparations.append({"signal":"PREPARE "+wanted,"symbol":symbol_label,"raw_symbol":symbol,"buy_score":m1["buy"],"sell_score":m1["sell"],
                          "historical_test":test,"last_candle_utc":datetime.fromtimestamp(candle_time,timezone.utc).isoformat(),
                          "next_entry_utc":datetime.now(timezone.utc).isoformat(),"expiry_seconds":60,
                          "indicators":{"ADX 14 (1m)":round(m1["adx"],2),"ADX 14 (5m)":round(m5["adx"],2)},
                          "note":"Texniki istiqamət davam edir, tarixi keyfiyyət filtri hələ kifayət etmir; təsdiq gözlənilir."})
                elif prep==wanted:
                    PENDING_SETUP={"symbol":symbol,"direction":wanted,"candle_time":candle_time,"created_at":now_mono}
                    preparations.append({"signal":"PREPARE "+wanted,"symbol":symbol_label,"raw_symbol":symbol,"buy_score":m1["buy"],"sell_score":m1["sell"],
                      "historical_test":None,"last_candle_utc":datetime.fromtimestamp(candle_time,timezone.utc).isoformat(),
                      "next_entry_utc":datetime.now(timezone.utc).isoformat(),"expiry_seconds":60,
                      "indicators":{"ADX 14 (1m)":round(m1["adx"],2),"ADX 14 (5m)":round(m5["adx"],2)},
                      "note":"İlkin istiqamət qalır, lakin təsdiq şərtləri hələ tamamlanmayıb."})
                else:
                    PENDING_SETUP=None
            elif raw_signal in ("BUY","SELL") or prep:
                wanted=raw_signal if raw_signal in ("BUY","SELL") else prep
                preparations.append({"signal":"PREPARE "+wanted,"symbol":symbol_label,"raw_symbol":symbol,"buy_score":m1["buy"],"sell_score":m1["sell"],
                  "historical_test":None,"last_candle_utc":datetime.fromtimestamp(candle_time,timezone.utc).isoformat(),
                  "next_entry_utc":datetime.now(timezone.utc).isoformat(),"expiry_seconds":60,
                  "indicators":{"ADX 14 (1m)":round(m1["adx"],2),"ADX 14 (5m)":round(m5["adx"],2)},
                  "note":"İlkin uyğunluq aşkarlandı. BUY/SELL yalnız eyni cütdə növbəti bağlanmış 1m şam təsdiqləsə veriləcək."})
        except Exception as e:
            errors.append({"symbol":symbol,"error":str(e)})
            if "429" in str(e) or "limit fasiləsindədir" in str(e):
                break
    if candidates:
        candidates.sort(key=lambda z:(z["historical_test"]["by_direction"][z["signal"]]["accuracy_pct"],z["buy_score"] if z["signal"]=="BUY" else z["sell_score"]),reverse=True)
        chosen=candidates[0]
        LAST_SIGNAL_CANDLE[chosen["raw_symbol"]]=ts(chosen["last_candle_utc"])
        PENDING_SETUP=None
        GLOBAL_SIGNAL_LOCK_UNTIL=time.monotonic()+60
        chosen["scan"]={"pairs_total":len(pairs),"pairs_in_batch":len(batch),"pairs_checked":len(batch)-len(errors),"signals_found":len(candidates),"preparing":len(preparations),"errors":len(errors)}
        chosen["scan"]["pairs_total"]=len(pairs); chosen["scan"]["pairs_in_batch"]=len(batch); chosen["scan"]["rotation"]="Növbəli skan"
        SCAN_CACHE=dict(chosen); SCAN_CACHE_AT=time.monotonic()
        return chosen
    if preparations:
        preparations.sort(key=lambda z:max(z["buy_score"],z["sell_score"]),reverse=True)
        chosen=preparations[0]
        PENDING_SETUP={"symbol":chosen.pop("raw_symbol"),"direction":chosen["signal"].replace("PREPARE ",""),"candle_time":ts(chosen["last_candle_utc"]),"created_at":time.monotonic()}
        chosen["scan"]={"pairs_total":len(pairs),"pairs_checked":len(batch)-len(errors),"signals_found":0,"preparing":len(preparations),"errors":len(errors)}
        chosen["scan"]["pairs_total"]=len(pairs); chosen["scan"]["pairs_in_batch"]=len(batch); chosen["scan"]["rotation"]="Növbəli skan"
        SCAN_CACHE=dict(chosen); SCAN_CACHE_AT=time.monotonic()
        return chosen
    result={"signal":"WAIT","symbol":"Bütün OTC cütləri","price":None,"buy_score":0,"sell_score":0,
      "historical_test":None,"scan":{"pairs_total":len(pairs),"pairs_in_batch":len(batch),"pairs_checked":len(batch)-len(errors),"signals_found":0,"preparing":0,"errors":len(errors)},
      "indicators":{},"last_candle_utc":None,"next_entry_utc":datetime.now(timezone.utc).isoformat(),"expiry_seconds":60,
      "note":"Hazırda bu skan qrupunda uyğun OTC setup yoxdur. Cütlər növbəli qaydada yoxlanılır; növbəti skanda başqa cütlər yoxlanacaq."}
    SCAN_CACHE=dict(result); SCAN_CACHE_AT=time.monotonic()
    result["scan"]["rotation"]="Növbəli skan"
    return result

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
