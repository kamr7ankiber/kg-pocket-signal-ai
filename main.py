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

def analyse():
    if not KEY:raise RuntimeError("OTCFEED_API_KEY dəyişəni əlavə edilməyib.")
    sy=api("/v1/symbols");items=sy.get("symbols",[]) if isinstance(sy,dict) else []
    found=[]
    for x in items:
        if not isinstance(x,dict):continue
        s=str(x.get("symbol","")).strip();b=str(x.get("broker","")).lower().replace("_","").replace(" ","")
        if (b in ("pocketoption","pocketoptionotc","po") or s.lower().startswith("po.")) and s.lower().endswith("usdcad_otc"):found.append(s)
    if len(found)!=1:raise RuntimeError("USD/CAD OTC simvolu kataloqda dəqiq təsdiqlənmədi.")
    raw=api("/v1/candles",{"symbol":found[0],"tf":"30s","limit":180})
    cs=[]
    for x in raw.get("candles",[]) if isinstance(raw,dict) else []:
        if not isinstance(x,dict) or x.get("complete") is not True or any(x.get(k) is None for k in ("time","open","high","low","close")):continue
        c={k:float(x[k]) for k in ("open","high","low","close")};c["time"]=ts(x["time"])
        if min(c["open"],c["high"],c["low"],c["close"])<=0 or c["high"]<max(c["open"],c["close"]) or c["low"]>min(c["open"],c["close"]):continue
        cs.append(c)
    cs.sort(key=lambda x:x["time"])
    if len(cs)<60:raise RuntimeError(f"30s bağlanmış şamlar kifayət deyil: {len(cs)}/60.")
    if any(cs[i]["time"]-cs[i-1]["time"]!=30 for i in range(1,len(cs))):raise RuntimeError("30s şam ardıcıllığında boşluq var; siqnal bloklandı.")
    a=[x["close"] for x in cs];e9,e21,e50=ema(a,9),ema(a,21),ema(a,50);rv=rsi(a);mc=macd(a);ax=adx(cs)
    hi=max(x["high"] for x in cs[-14:]);lo=min(x["low"] for x in cs[-14:]);st=50 if hi==lo else 100*(a[-1]-lo)/(hi-lo)
    if any(x is None for x in (e9,e21,e50,rv,mc,ax)):raise RuntimeError("İndikator məlumatı kifayət deyil.")
    buy=sum([e9>e21,e21>e50,mc[0]>mc[1],50<rv<70,st>50])
    sell=sum([e9<e21,e21<e50,mc[0]<mc[1],30<rv<50,st<50])
    signal="BUY" if ax>=18 and buy>=4 and buy>sell else "SELL" if ax>=18 and sell>=4 and sell>buy else "WAIT"
    last=cs[-1]["time"]
    return {"signal":signal,"symbol":"USD/CAD OTC","price":a[-1],"buy_score":buy,"sell_score":sell,
      "indicators":{"EMA 9":round(e9,6),"EMA 21":round(e21,6),"EMA 50":round(e50,6),"RSI 14":round(rv,2),"MACD":"Bullish" if mc[0]>mc[1] else "Bearish","ADX 14":round(ax,2),"Stochastic":round(st,2)},
      "last_candle_utc":datetime.fromtimestamp(last,timezone.utc).isoformat(),
      "next_entry_utc":datetime.fromtimestamp(last+30,timezone.utc).isoformat(),"expiry_seconds":30,
      "note":"Vaxt OTCFeed şamlarından hesablanıb. Pocket Option server saatı ilə sinxronluq təsdiqlənməyib."}

@app.get("/")
def home():return send_from_directory("static","index.html")
@app.get("/api/signal")
def signal():
    try:return jsonify({"ok":True,"data":analyse()})
    except Exception as e:return jsonify({"ok":False,"error":str(e),"signal":"WAIT"}),503
@app.get("/health")
def health():return jsonify({"ok":True,"service":"KG POCKET SIGNAL AI","mode":"read-only"})
if __name__=="__main__":app.run(host="0.0.0.0",port=int(os.getenv("PORT","8080")))
