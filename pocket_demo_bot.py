"""Pocket Option OTC signal monitor: DEMO data only, manual trading only."""
import asyncio, inspect, os, threading
from datetime import datetime, timezone
ASSETS=("EURUSD_otc","USDCAD_otc"); MIN_CANDLES=30; MAX_CANDLES=120
_lock=threading.RLock(); _stop_event=threading.Event(); _thread=None
_state={"running":False,"connected":False,"demo_verified":False,"assets":{a:{"price":None,"signal":"WAIT","rsi":None,"updated":None} for a in ASSETS},"message":"Bot başladılmayıb","updated":None}
async def maybe_await(v): return await v if inspect.isawaitable(v) else v
def price_of(x):
    v=x.get("close",x.get("price",x.get("last"))) if isinstance(x,dict) else getattr(x,"close",getattr(x,"price",getattr(x,"last",None)))
    if v is None: raise ValueError("Məlumatda qiymət yoxdur")
    return float(v)
def ema(v,p):
    if len(v)<p:return None
    a=2/(p+1);r=float(v[0])
    for x in v[1:]:r=float(x)*a+r*(1-a)
    return r
def rsi(v,p=14):
    if len(v)<=p:return None
    c=[b-a for a,b in zip(v[-p-1:-1],v[-p:])];g=sum(x for x in c if x>0)/p;l=-sum(x for x in c if x<0)/p
    return 100.0 if l==0 and g else 50.0 if l==0 else 100-100/(1+g/l)
def analyse(v):
    if len(v)<MIN_CANDLES:return "WAIT",None
    f,s,m=ema(v[-40:],5),ema(v[-60:],20),rsi(v)
    if f is None or s is None or m is None:return "WAIT",m
    if f>s and 50<=m<68:return "BUY",m
    if f<s and 32<m<=50:return "SELL",m
    return "WAIT",m
def get_status():
    with _lock:return {"running":_state["running"],"connected":_state["connected"],"demo_verified":_state["demo_verified"],"assets":{k:dict(v) for k,v in _state["assets"].items()},"message":_state["message"],"updated":_state["updated"]}
async def _watch(client,asset):
    prices=[];prev="WAIT";stream=await maybe_await(client.subscribe_symbol(asset))
    async for item in stream:
        if _stop_event.is_set():break
        try:p=price_of(item)
        except Exception:continue
        prices.append(p)
        if len(prices)>MAX_CANDLES:prices.pop(0)
        sig,m=analyse(prices);now=datetime.now(timezone.utc).isoformat()
        with _lock:
            _state["assets"][asset].update({"price":p,"signal":sig,"rsi":round(m,2) if m is not None else None,"updated":now});_state["updated"]=now
            if len(prices)<MIN_CANDLES:_state["message"]=asset+": qiymət məlumatları toplanır."
            elif sig!="WAIT" and sig!=prev:_state["message"]=asset+": yeni "+sig+" siqnalı. Əməliyyatı yalnız manual et."
        prev=sig
async def _wait_stop():
    while not _stop_event.is_set():await asyncio.sleep(.25)
async def _run():
    ssid=os.getenv("PO_DEMO_SSID","").strip()
    if not ssid:raise RuntimeError("PO_DEMO_SSID Railway dəyişəni əlavə edilməyib.")
    from BinaryOptionsToolsV2.pocketoption import PocketOptionAsync
    client=PocketOptionAsync(ssid=ssid)
    try:
        await asyncio.sleep(5);await maybe_await(client.wait_for_assets())
        if await maybe_await(client.is_demo()) is not True:raise RuntimeError("Demo hesab təsdiqlənmədi. Məlumat axını dayandırıldı.")
        with _lock:_state.update({"demo_verified":True,"connected":True,"message":"DEMO hesab təsdiqləndi. EUR/USD və USD/CAD OTC axınları açılır."})
        tasks=[asyncio.create_task(_watch(client,a)) for a in ASSETS];stopper=asyncio.create_task(_wait_stop())
        done,pending=await asyncio.wait(tasks+[stopper],return_when=asyncio.FIRST_COMPLETED);_stop_event.set()
        for t in pending:t.cancel()
        await asyncio.gather(*pending,return_exceptions=True)
        for t in done:
            if t is not stopper and t.exception():raise t.exception()
        with _lock:_state["message"]="Siqnal monitoru dayandırıldı."
    finally:
        try:await maybe_await(client.shutdown())
        except Exception:pass
def _worker():
    try:asyncio.run(_run())
    except Exception as e:
        with _lock:_state["message"]=f"Bot dayandı: {type(e).__name__}: {e}"
    finally:
        with _lock:
            _state["running"]=False;_state["connected"]=False
            for r in _state["assets"].values():r["signal"]="WAIT"
def start_bot():
    global _thread
    with _lock:
        if _state["running"]:return {"ok":True,"message":"Monitor artıq işləyir.","state":get_status()}
        if not os.getenv("PO_DEMO_SSID","").strip():return {"ok":False,"error":"Railway Variables bölməsində PO_DEMO_SSID əlavə edilməyib."}
        _stop_event.clear()
        for r in _state["assets"].values():r.update({"price":None,"signal":"WAIT","rsi":None,"updated":None})
        _state.update({"running":True,"connected":False,"demo_verified":False,"message":"Pocket Option DEMO bağlantısı qurulur..."})
        _thread=threading.Thread(target=_worker,name="pocket-option-signals",daemon=True);_thread.start()
        return {"ok":True,"message":"Siqnal monitoru başladılır.","state":get_status()}
def stop_bot():
    if not get_status()["running"]:return {"ok":True,"message":"Monitor hazırda işləmir.","state":get_status()}
    _stop_event.set()
    with _lock:_state["message"]="Dayandırma əmri göndərildi..."
    return {"ok":True,"message":"Dayandırma əmri göndərildi.","state":get_status()}
