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
        with urllib.request.urlopen(req,timeout=5) as r:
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


import hashlib, threading

PAIR_HASH="7a63588404b50eda2723cb4a13c96a7d0c7aa2f1925e7640e4de3b02b1fdfea1"
TOKEN=os.getenv("TELEGRAM_BOT_TOKEN","").strip()
EXPECTED="kasimootcsignal_bot"
PAIRS=["EURUSD","GBPUSD","USDJPY","AUDUSD","USDCAD","USDCHF","NZDUSD","EURGBP","EURJPY","GBPJPY","AUDJPY","EURCHF","EURAUD","EURCAD","EURNZD","GBPAUD","GBPCAD","GBPCHF","GBPNZD","AUDCAD","AUDCHF","AUDNZD","CADJPY","NZDJPY","NZDCAD"]
"""Closed M1 bars only, aligned to UTC. Experimental demo rules."""
import math

def ema(xs,n):
    values=[xs[0]]
    for x in xs[1:]:
        values.append(values[-1]+2*(x-values[-1])/(n+1))
    return values

def rsi(xs,n=14):
    changes=[b-a for a,b in zip(xs,xs[1:])]
    up=sum(max(x,0) for x in changes[:n])/n
    down=sum(max(-x,0) for x in changes[:n])/n
    for x in changes[n:]:
        up=(up*(n-1)+max(x,0))/n
        down=(down*(n-1)+max(-x,0))/n
    return 100*up/(up+down) if up+down else 50

def analyze(rows,end):
    # rows are (minute start, open, close)
    idx={t:(o,c) for t,o,c in rows if t<end}
    if end%60 or any(t not in idx for t in range(end-250*60,end,60)):
        return 0,'M1 tarixçəsi natamamdır'
    if any(not math.isfinite(x) or x<=0 for row in idx.values() for x in row):
        return 0,'Qiymət etibarsızdır'
    def closes(n):
        edge=end-end%(n*60)
        return [idx[t-60][1] for t in range(edge-47*n*60,edge+1,n*60)]
    five,three,one=map(closes,[5,3,1])
    fast,slow=ema(five,9)[-1],ema(five,21)[-1]
    trend=1 if fast>slow and five[-1]>fast else -1 if fast<slow and five[-1]<fast else 0
    line=[a-b for a,b in zip(ema(three,12),ema(three,26))]
    hist=line[-1]-ema(line,9)[-1]
    momentum=1 if hist>0 else -1 if hist<0 else 0
    strength=rsi(one)
    o,c=idx[end-60]
    entry=1 if c>o and 52<=strength<=70 else -1 if c<o and 30<=strength<=48 else 0
    arrow={1:'↑',-1:'↓',0:'–'}
    detail=(f'M5 EMA 9/21 {arrow[trend]} • M3 MACD {arrow[momentum]}'
            f'\nM1 RSI {strength:.1f} + şam {arrow[entry]}')
    return (trend if trend==momentum==entry else 0),detail

lock=threading.Lock()
cache={}
state={"telegram":"starting","feed":"pending"}
owner=os.getenv("OWNER_ID","")
pair="EURUSD"
active=False

def clock(t):
    return time.strftime("%H:%M:%S",time.gmtime(t))

def snapshot(code):
    # Serialize website and Telegram requests and share each minute's result.
    with lock:
        now=time.time()
        edge=int(now//60)*60
        if code in cache and cache[code][0]==edge:
            d=cache[code][1].copy()
        else:
            symbol="po."+code+"_otc"
            d=dict(symbol=code+" OTC",signal="WAIT",expiry_seconds=15,
                   last="—",checked=clock(now),price=None,detail="M1 • M3 • M5",
                   valid_until=0,note="Məlumat gözlənilir")
            try:
                if not KEY:raise RuntimeError("key")
                raw=api("/v1/candles",dict(symbol=symbol,tf="1m",limit=300))
                if raw.get("symbol")!=symbol or raw.get("tf")!="1m":raise ValueError()
                bars=sorted((int(b["time"]),float(b["open"]),float(b["close"]))
                            for b in raw["candles"] if b.get("complete") is True and b["time"]+60<=edge)
                if not bars or len({t for t,o,c in bars})!=len(bars) or any(t%60 or not math.isfinite(o+c) or min(o,c)<=0 for t,o,c in bars):raise ValueError()
                end=bars[-1][0]+60
                d.update(price=bars[-1][2],last=clock(end))
                side,details=analyze(bars,end)
                d["detail"]=details.replace("\n"," • ")
                if end!=edge:
                    state["feed"]="delayed"
                    d["note"]=f"Son şam {(edge-end)//60} dəqiqə geridədir. Yalnız tarixi analiz."
                elif (raw.get("payout") or {}).get("active") is not True:
                    state["feed"]="inactive"
                    d["note"]="Açıq bazar təsdiqlənmədi."
                else:
                    state["feed"]="fresh"
                    d["note"]="Üç intervalda uyğunluq yoxdur."
                    if side and 0<=time.time()-edge<=2:
                        d.update(signal="BUY" if side>0 else "SELL",valid_until=edge+2,
                                 note="Demo • 15 saniyə • 2 saniyə gecikibsə burax.")
                    elif side:d["note"]="Giriş vaxtı keçdi."
            except Exception as exc:
                state["feed"]="limited" if "429" in str(exc) else "unavailable"
                d["note"]="OTCFeed limiti dolub." if state["feed"]=="limited" else "OTCFeed qiymətlərini yoxlamaq mümkün olmadı."
            cache[code]=(edge,d.copy())
        if d["signal"]!="WAIT" and time.time()>d["valid_until"]:
            d.update(signal="WAIT",note="Giriş vaxtı keçdi.")
        return d

def tg(method,**params):
    req=urllib.request.Request("https://api.telegram.org/bot"+TOKEN+"/"+method,json.dumps(params).encode(),{"Content-Type":"application/json"})
    with urllib.request.urlopen(req,timeout=32 if method=="getUpdates" else 5) as resp:
        return json.load(resp)["result"]

def reply(chat,msg):
    tg("sendMessage",chat_id=chat,text="KASIMO • DEMO\n"+msg,reply_markup={
        "keyboard":[["EURUSD","GBPUSD","USDJPY"],["AUDCAD","EURGBP"],["/status","/start","/stop"]],
        "resize_keyboard":True})

def render(d):
    return (d["symbol"]+" • "+d["signal"]+" • 15 s\n"+d["detail"]+"\n"+
            d["checked"]+" UTC • "+d["note"])

def handle(m):
    global active,pair,owner
    chat=m.get("chat",{})
    if chat.get("type")!="private" or time.time()-m.get("date",0)>90:return
    uid=str(chat["id"])
    cmd=m.get("text","").strip()
    if not owner and cmd.startswith("/start ") and hashlib.sha256(cmd[7:].encode()).hexdigest()==PAIR_HASH:
        owner=uid
    if uid!=owner:return
    if cmd=="/stop":
        active=False
        return reply(uid,"Avtomatik izləmə dayandı.")
    if cmd.upper() in PAIRS:pair=cmd.upper()
    if cmd.split(" ")[0]=="/start" or cmd.upper() in PAIRS:
        active=True
        return reply(uid,pair+" OTC • M1 + M3 + M5\nHər dəqiqə yoxlanır. Müddət 15 s. Gecikmiş qiymətlə siqnal verilmir.\n/status ilə yoxla.")
    if cmd=="/status":
        return reply(uid,render(snapshot(pair)))
    reply(uid,"Cüt seç və ya /start yaz.")

def poll():
    offset=0
    while True:
        try:
            if tg("getMe")["username"].lower()!=EXPECTED:
                state["telegram"]="wrong_bot"
                print("KASIMO telegram wrong_bot",flush=True)
                return
            if tg("getWebhookInfo").get("url"):
                state["telegram"]="webhook_active"
                print("KASIMO telegram webhook_active",flush=True)
                return
            state["telegram"]="ready"
            print("KASIMO telegram verified",flush=True)
            while True:
                for update in tg("getUpdates",offset=offset,timeout=22,allowed_updates=["message"]):
                    offset=update["update_id"]+1
                    handle(update.get("message",{}))
        except Exception as e:
            state["telegram"]="error_"+str(getattr(e,"code","network"))
            print("KASIMO telegram",state["telegram"],flush=True)
            time.sleep(30)

def monitor():
    previous=None
    while True:
        time.sleep(60-time.time()%60+0.08)
        if not active or not owner:
            previous=None
            continue
        code=pair
        try:
            d=snapshot(code)
            marker=(code,d["signal"])
            if active and code==pair and marker!=previous and time.time()<=d["valid_until"]:
                reply(owner,render(d))
            previous=marker
        except Exception:
            print("KASIMO notification unavailable",flush=True)

@app.get("/")
def home():
    return send_from_directory("static","index.html",max_age=0)

@app.get("/api/signal")
def signal():
    code=PAIRS[int(time.time()//60)%len(PAIRS)]
    return jsonify(ok=True,data=snapshot(code)),200,{"Cache-Control":"no-store"}

@app.get("/health")
def health():
    return jsonify(ok=True,service="KASIMO",version="mtf15",mode="read-only",**state)

def boot():
    if TOKEN:
        threading.Thread(target=poll,daemon=True).start()
        threading.Thread(target=monitor,daemon=True).start()
    else:state["telegram"]="missing"
    snapshot(pair)
    print("KASIMO feed",state["feed"],flush=True)

if not os.getenv("KASIMO_TEST"):
    threading.Thread(target=boot,daemon=True).start()
if __name__=="__main__":app.run(host="0.0.0.0",port=int(os.getenv("PORT","8080")))
