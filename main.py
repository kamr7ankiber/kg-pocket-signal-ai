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

def calc_metrics(cs, min_score=4, atr_min_ratio=0.0003):
    closes=[x["close"] for x in cs]
    if len(cs)<205: raise RuntimeError("EMA 200 üçün ən azı 205 bağlanmış şam tələb olunur.")
    e20,e50,e200=ema(closes,20),ema(closes,50),ema(closes,200)
    rv=rsi(closes,14); mc=macd(closes)
    recent=closes[-20:]; mid=sum(recent)/20
    sd=math.sqrt(sum((v-mid)**2 for v in recent)/19)
    upper=mid+2*sd; lower=mid-2*sd
    trs=[]
    for i in range(1,len(cs)):
        cur,prev=cs[i],cs[i-1]
        trs.append(max(cur["high"]-cur["low"],abs(cur["high"]-prev["close"]),abs(cur["low"]-prev["close"])))
    alpha=1/14; atr_now=trs[0]
    for trv in trs: atr_now=alpha*trv+(1-alpha)*atr_now
    # MACD histogram və əvvəlki histogram
    fast=[ema(closes[:i],12) for i in range(1,len(closes)+1)]
    slow=[ema(closes[:i],26) for i in range(1,len(closes)+1)]
    ml=[fast[i]-slow[i] for i in range(25,len(closes))]
    ms=ema(ml,9); prev_ms=ema(ml[:-1],9)
    if any(v is None for v in (e20,e50,e200,rv,mc,ms,prev_ms)):
        raise RuntimeError("İndikator məlumatı kifayət deyil.")
    hist=ml[-1]-ms; prev_hist=ml[-2]-prev_ms
    active=(atr_now/closes[-1])>atr_min_ratio
    up=sum([closes[-1]>e200,e20>e50,50<rv<70,hist>0 and hist>prev_hist,closes[-1]>mid])
    dn=sum([closes[-1]<e200,e20<e50,30<rv<50,hist<0 and hist<prev_hist,closes[-1]<mid])
    signal="CALL" if up>=min_score and up>dn and active else "PUT" if dn>=min_score and dn>up and active else None
    return {"close":closes[-1],"ema20":e20,"ema50":e50,"ema200":e200,"rsi":rv,
      "macd":ml[-1],"macd_signal":ms,"hist":hist,"prev_hist":prev_hist,
      "bb_mid":mid,"bb_upper":upper,"bb_lower":lower,"atr":atr_now,
      "atr_ratio":atr_now/closes[-1],"active":active,"score_up":up,"score_dn":dn,"signal":signal}

def get_candles(symbol, tf, seconds, minimum):
    raw=api("/v1/candles",{"symbol":symbol,"tf":tf,"limit":250})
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

def historical_test(one, expiry_candles=3, payout=0.80):
    wins=losses=ties=0
    by_direction={"CALL":{"wins":0,"losses":0},"PUT":{"wins":0,"losses":0}}
    checked=0
    for i in range(204,len(one)-expiry_candles):
        try: m=calc_metrics(one[:i+1])
        except Exception: continue
        sig=m["signal"]
        if sig not in ("CALL","PUT"): continue
        entry=one[i]["close"]; future=one[i+expiry_candles]["close"]; checked+=1
        if abs(future-entry)<max(entry*0.000001,1e-10): ties+=1
        elif (sig=="CALL" and future>entry) or (sig=="PUT" and future<entry):
            wins+=1; by_direction[sig]["wins"]+=1
        else: losses+=1; by_direction[sig]["losses"]+=1
    decided=wins+losses
    return {"samples":checked,"wins":wins,"losses":losses,"ties":ties,
      "accuracy_pct":round(wins/decided*100,1) if decided else None,
      "break_even_pct":round(100/(1+payout),1),
      "estimated_pnl_per_unit":round(wins*payout-losses,2),
      "status":"READY" if checked else "INSUFFICIENT_DATA",
      "by_direction":{k:{**v,"accuracy_pct":round(v["wins"]/(v["wins"]+v["losses"])*100,1) if v["wins"]+v["losses"] else None} for k,v in by_direction.items()},
      "method":"Siqnal şamından 3 bağlanmış 1m şam sonrakı bağlanış; payout fərziyyəsi 80%, real payout/spread nəzərə alınmır."}

LAST_SIGNAL_CANDLE = {}
GLOBAL_SIGNAL_LOCK_UNTIL = 0.0

def analyse():
    global LAST_SIGNAL_CANDLE, SCAN_CACHE, SCAN_CACHE_AT, SCAN_CURSOR, GLOBAL_SIGNAL_LOCK_UNTIL
    if SCAN_CACHE is not None and time.monotonic()-SCAN_CACHE_AT<SCAN_CACHE_TTL:
        cached=dict(SCAN_CACHE)
        cached["scan"]=dict(cached.get("scan",{}),cached=True,cache_age_seconds=int(time.monotonic()-SCAN_CACHE_AT))
        return cached
    now_mono=time.monotonic()
    if now_mono<GLOBAL_SIGNAL_LOCK_UNTIL:
        return {"signal":"WAIT","symbol":"Bütün OTC cütləri","price":None,"buy_score":0,"sell_score":0,
          "historical_test":None,"scan":{"pairs_total":25,"pairs_in_batch":0,"pairs_checked":0,"signals_found":0,"errors":0,"rotation":"60 saniyəlik fasilə"},
          "indicators":{},"last_candle_utc":None,"next_entry_utc":datetime.now(timezone.utc).isoformat(),"expiry_seconds":180,
          "note":"Son siqnaldan sonra 60 saniyəlik təkrar siqnal fasiləsi."}
    if not KEY: raise RuntimeError("OTCFEED_API_KEY dəyişəni əlavə edilməyib.")
    sy=api("/v1/symbols"); items=sy.get("symbols",[]) if isinstance(sy,dict) else []
    preferred=["EURUSD","GBPUSD","USDJPY","AUDUSD","USDCAD","USDCHF","NZDUSD","EURGBP","EURJPY","GBPJPY","AUDJPY","EURCHF","EURAUD","EURCAD","EURNZD","GBPAUD","GBPCAD","GBPCHF","GBPNZD","AUDCAD","AUDCHF","AUDNZD","CADJPY","NZDJPY","NZDCAD"]
    ranked=[]
    for x in items:
        if not isinstance(x,dict): continue
        symbol=str(x.get("symbol","")).strip()
        broker=str(x.get("broker","")).lower().replace("_","").replace(" ","")
        if not (broker in ("pocketoption","pocketoptionotc","po") or symbol.lower().startswith("po.")): continue
        if not symbol.lower().endswith("_otc"): continue
        raw=symbol.split(".")[-1].upper().replace("_OTC","").replace("-OTC","")
        if raw not in preferred: continue
        payout=None
        for field in ("payout","payout_percent","payoutPercentage","profit","profit_percent","return_percent"):
            try:
                value=float(x.get(field))
                if 0<value<=1000: payout=value; break
            except (TypeError,ValueError): pass
        ranked.append((symbol,payout,preferred.index(raw)))
    ranked.sort(key=lambda z:(z[1] is None,-(z[1] or 0),z[2]))
    pairs=[z[0] for z in ranked[:25]]
    if not pairs: raise RuntimeError("Seçilmiş valyuta OTC cütləri OTCFeed kataloqunda tapılmadı.")
    batch_size=max(1,min(6,int(os.getenv("OTCFEED_PAIRS_PER_SCAN","3"))))
    if SCAN_CURSOR>=len(pairs): SCAN_CURSOR=0
    batch=pairs[SCAN_CURSOR:SCAN_CURSOR+batch_size]
    if len(batch)<batch_size: batch+=pairs[:batch_size-len(batch)]
    SCAN_CURSOR=(SCAN_CURSOR+batch_size)%len(pairs)
    candidates=[]; errors=[]
    now=int(datetime.now(timezone.utc).timestamp())
    for symbol in batch:
        try:
            one=get_candles(symbol,"1m",60,205)
            if now-one[-1]["time"]>150: continue
            m=calc_metrics(one)
            raw=symbol.split(".")[-1].upper().replace("_OTC","").replace("-OTC","")
            label=(raw[:3]+"/"+raw[3:] if len(raw)==6 and raw.isalpha() else raw.replace("_","/"))+" OTC"
            if m["signal"] in ("CALL","PUT") and LAST_SIGNAL_CANDLE.get(symbol)!=one[-1]["time"]:
                hist=historical_test(one)
                candidates.append({"signal":"BUY" if m["signal"]=="CALL" else "SELL","symbol":label,"raw_symbol":symbol,
                  "price":m["close"],"buy_score":m["score_up"],"sell_score":m["score_dn"],"historical_test":hist,
                  "last_candle_utc":datetime.fromtimestamp(one[-1]["time"],timezone.utc).isoformat(),
                  "next_entry_utc":datetime.now(timezone.utc).isoformat(),"expiry_seconds":180,
                  "indicators":{"EMA 20 (1m)":round(m["ema20"],6),"EMA 50 (1m)":round(m["ema50"],6),
                    "EMA 200 (1m)":round(m["ema200"],6),"RSI 14 (1m)":round(m["rsi"],2),
                    "MACD histogram (1m)":round(m["hist"],8),
                    "Bollinger Bands (1m)":f'Alt: {m["bb_lower"]:.6f} · Orta: {m["bb_mid"]:.6f} · Üst: {m["bb_upper"]:.6f}',
                    "ATR 14 (1m)":round(m["atr"],8),"ATR / qiymət":str(round(m["atr_ratio"]*100,4))+"%",
                    "Volatillik filtri":"Aktiv" if m["active"] else "Aşağı"},
                  "note":"Confluence score: "+str(m["score_up"] if m["signal"]=="CALL" else m["score_dn"])+"/5. Son bağlanmış 1m şam; müddət 3 dəqiqə. Nəticəyə zəmanət yoxdur."})
                LAST_SIGNAL_CANDLE[symbol]=one[-1]["time"]
        except Exception as e:
            errors.append({"symbol":symbol,"error":str(e)})
            if "429" in str(e) or "limit fasiləsindədir" in str(e): break
    if candidates:
        candidates.sort(key=lambda z:(z["historical_test"]["by_direction"]["CALL" if z["signal"]=="BUY" else "PUT"]["accuracy_pct"] or 0,max(z["buy_score"],z["sell_score"])),reverse=True)
        chosen=candidates[0]
        GLOBAL_SIGNAL_LOCK_UNTIL=time.monotonic()+60
        chosen["scan"]={"pairs_total":len(pairs),"pairs_in_batch":len(batch),"pairs_checked":len(batch)-len(errors),
          "signals_found":len(candidates),"errors":len(errors),"rotation":"Növbəli skan"}
        SCAN_CACHE=dict(chosen); SCAN_CACHE_AT=time.monotonic()
        return chosen
    result={"signal":"WAIT","symbol":"Bütün OTC cütləri","price":None,"buy_score":0,"sell_score":0,
      "historical_test":None,"scan":{"pairs_total":len(pairs),"pairs_in_batch":len(batch),"pairs_checked":len(batch)-len(errors),
      "signals_found":0,"errors":len(errors),"rotation":"Növbəli skan"},"indicators":{},
      "last_candle_utc":None,"next_entry_utc":datetime.now(timezone.utc).isoformat(),"expiry_seconds":180,
      "note":"CALL/PUT üçün ən azı 4/5 uyğunluq və ATR volatillik filtri tələb olunur. Hazırda uyğun setup yoxdur."}
    SCAN_CACHE=dict(result); SCAN_CACHE_AT=time.monotonic()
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
