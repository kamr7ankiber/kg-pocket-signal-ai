import base64
import hmac
import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pocket_demo_bot import get_status, start_bot, stop_bot

HTML = """<!doctype html>
<html lang="az"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta name="theme-color" content="#080d18"><title>KG Pocket Signal AI</title>
<style>
:root{color-scheme:dark;--bg:#080d18;--panel:#111d30;--line:#263951;--muted:#91a4bd;--text:#edf4ff;--cyan:#62d8e8;--green:#35d69a;--red:#ff718c;--amber:#f5c66b}
*{box-sizing:border-box}body{margin:0;background:radial-gradient(ellipse at 75% -10%,#17415c 0,transparent 36%),radial-gradient(ellipse at 0 65%,#142344 0,transparent 32%),var(--bg);color:var(--text);font:14px Inter,system-ui,sans-serif;min-height:100vh}
.shell{max-width:1300px;margin:auto;padding:24px}.top{display:flex;justify-content:space-between;align-items:center;padding-bottom:22px;border-bottom:1px solid #203149}.brand{display:flex;align-items:center;gap:12px;font-weight:900;letter-spacing:.1em}.logo{display:grid;place-items:center;width:42px;height:42px;border-radius:13px;background:linear-gradient(145deg,#194b62,#142b48);border:1px solid #32617a;color:#9cecf0}.brand small{display:block;color:var(--muted);font-size:9px;letter-spacing:.2em;margin-top:4px}.live{border:1px solid #285846;background:#102b25;color:#80e8bd;padding:9px 12px;border-radius:99px;font-size:10px;font-weight:850;letter-spacing:.08em}.intro{padding:30px 0 20px}.eyebrow{color:var(--cyan);font-size:10px;font-weight:900;letter-spacing:.2em}.intro h1{font-size:clamp(27px,4vw,38px);letter-spacing:-.04em;margin:8px 0}.intro p,.hint{color:var(--muted);line-height:1.6}.intro p{margin:0}.grid{display:grid;grid-template-columns:1.5fr .8fr;gap:16px}.card{background:linear-gradient(145deg,#142238f2,#0d1727f5);border:1px solid var(--line);border-radius:18px;box-shadow:0 14px 40px #0002;padding:21px}.pair{display:flex;justify-content:space-between;align-items:center}.pairname{font-size:15px;font-weight:850}.tag{font-size:10px;color:#b7c9df;border:1px solid #344962;border-radius:99px;padding:7px 10px}.hero{display:flex;justify-content:space-between;align-items:center;gap:15px;padding:30px 0 24px}.label{font-size:10px;color:var(--muted);font-weight:850;letter-spacing:.16em}.signal{font-size:clamp(34px,5vw,48px);font-weight:950;letter-spacing:-.05em;margin-top:5px;color:var(--amber)}.signal.buy{color:var(--green)}.signal.sell{color:var(--red)}.price{text-align:right;font-size:clamp(23px,3vw,31px);font-weight:850;font-variant-numeric:tabular-nums}.price small{display:block;font-size:10px;color:var(--muted);font-weight:500;margin-top:5px}.line{height:1px;background:#263951}.stats{display:grid;grid-template-columns:repeat(3,1fr);gap:10px;padding-top:17px}.stat,.metric{background:#0b1524;border:1px solid #203149;border-radius:12px;padding:13px}.stat span,.metric span{display:block;color:var(--muted);font-size:10px}.stat strong,.metric strong{display:block;font-size:16px;margin-top:8px;font-variant-numeric:tabular-nums}.side{display:grid;gap:16px;align-content:start}.card h2{font-size:12px;letter-spacing:.08em;margin:0}.hint{font-size:11px;margin:7px 0 0}.action{width:100%;border:0;border-radius:12px;padding:14px;margin-top:17px;background:linear-gradient(100deg,#0d9e9a,#20c4b0);color:#041c20;font-weight:900;cursor:pointer}.action.stop{background:linear-gradient(100deg,#a82c51,#ed5b78);color:#fff}.action:disabled{opacity:.5}.status{display:flex;justify-content:space-between;margin-top:14px;color:var(--muted);font-size:11px}.status b{color:#9be8c6}.metrics{display:grid;grid-template-columns:repeat(2,1fr);gap:9px;margin-top:15px}.metric strong{font-size:14px}.metric small{display:block;color:var(--cyan);font-size:9px;margin-top:4px}.bottom{display:grid;grid-template-columns:1.2fr .8fr;gap:16px;margin-top:16px}.details{white-space:pre-wrap;color:#b9c8dc;line-height:1.7;font-size:12px;margin-top:13px;max-height:210px;overflow:auto}.safety{list-style:none;padding:0;margin:14px 0 0;display:grid;gap:10px}.safety li{color:#b9c8dc;font-size:11px;line-height:1.5}.safety b{color:var(--green);margin-right:7px}.foot{text-align:center;color:#71849f;font-size:10px;line-height:1.7;margin:18px 0 0}
@media(max-width:800px){.grid,.bottom{grid-template-columns:1fr}}@media(max-width:520px){.shell{padding:15px 12px 26px}.card{padding:16px}.stats{gap:7px}.stat{padding:10px}.stat strong{font-size:14px}.metrics{grid-template-columns:repeat(2,1fr)}}
</style></head><body><main class="shell">
<header class="top"><div class="brand"><div class="logo">KG</div><div>POCKET SIGNAL AI<small>MARKET INTELLIGENCE TERMINAL</small></div></div><div class="live" id="online">● PANEL HAZIRDIR</div></header>
<section class="intro"><div class="eyebrow">OTC MARKET SCANNER · M1</div><h1>Siqnal mərkəzi</h1><p>OTC bazar məlumatlarının texniki analizi və manual monitorinq.</p></section>
<div class="grid"><section class="card"><div class="pair"><div class="pairname">USD / CAD <span style="color:#91a4bd">OTC</span></div><span class="tag">1 DƏQİQƏLİK ŞAM</span></div>
<div class="hero"><div><div class="label">SON ANALİZİN NƏTİCƏSİ</div><div id="signal" class="signal">GÖZLƏ / WAIT</div></div><div class="price" id="price">—<small>SON BAĞLANMIŞ QİYMƏT</small></div></div><div class="line"></div>
<div class="stats"><div class="stat"><span>EMA 5</span><strong id="emaFast">—</strong></div><div class="stat"><span>EMA 20</span><strong id="emaSlow">—</strong></div><div class="stat"><span>RSI · 14</span><strong id="rsi">—</strong></div></div>
</section><aside class="side"><section class="card"><h2>MONİTORUN İDARƏSİ</h2><p class="hint">Skaneri başlat və ya dayandır. Bu panel Pocket Option hesabında əməliyyat açmır.</p><button class="action" id="toggle" onclick="toggleBot()">MONİTORU BAŞLAT</button><div class="status"><span>Monitor statusu</span><b id="state">DAYANIB</b></div></section>
<section class="card"><h2>İNDİKATOR PANELİ</h2><p class="hint">Hazırkı versiyada hesablanan göstəricilər</p><div class="metrics"><div class="metric"><span>EMA TREND</span><strong id="trend">—</strong><small>EMA 5 / EMA 20</small></div><div class="metric"><span>RSI MOMENTUM</span><strong id="rsiState">—</strong><small>RSI 14</small></div><div class="metric"><span>ŞAM STATUSU</span><strong id="candle">—</strong><small>DATA CHECK</small></div><div class="metric"><span>ANALİZ TF</span><strong>M1</strong><small>1 DƏQİQƏ</small></div></div></section></aside></div>
<div class="bottom"><section class="card"><h2>ANALİZ TƏFƏRRÜATI</h2><p class="hint">Son hesablamanın texniki izahı və məlumat statusu</p><div id="details" class="details">Monitoru başladın. Sistem OTCFeed-dən tamamlanmış şamları aldıqdan sonra nəticəni göstərəcək.</div></section>
<section class="card"><h2>RİSK VƏ MƏLUMAT QEYDLƏRİ</h2><ul class="safety"><li><b>✓</b>Yalnız tamamlanmış şamlar analiz edilir.</li><li><b>✓</b>Siqnal göstəricidir; qazanc və uğur faizi zəmanəti deyil.</li><li><b>✓</b>Panel hesaba qoşulmur və real əməliyyat açmır.</li><li><b>✓</b>OTCFeed qiymətləri broker terminalından fərqlənə bilər.</li></ul></section></div>
<footer class="foot">KG POCKET SIGNAL AI · OTCFeed məlumat mənbəyi · 15 saniyəlik monitor yenilənməsi<br>Demo sınağı üçündür. Siqnallar maliyyə nəticəsinə zəmanət vermir.</footer></main>
<script>
let running=false;const el=id=>document.getElementById(id);
function metric(d,name){const m=d.match(new RegExp(name+'\\s*:\\s*([0-9.eE+-]+)','i'));return m?m[1]:'—'}
function render(data){const row=(data.assets||{}).USDCAD_otc||{};running=!!data.running;el('state').textContent=running?(data.connected?'İŞLƏYİR':'BAĞLANTI'):'DAYANIB';el('online').textContent=data.connected?'● OTCFEED AKTİVDİR':'● PANEL HAZIRDIR';el('price').firstChild.textContent=row.price||'—';const sig=row.signal||'WAIT';el('signal').textContent=sig==='BUY'?'BUY / YUXARI':sig==='SELL'?'SELL / AŞAĞI':'GÖZLƏ / WAIT';el('signal').className='signal '+(sig==='BUY'?'buy':sig==='SELL'?'sell':'');const d=row.details||data.message||'Analiz gözlənilir.';el('details').textContent=d;const f=metric(d,'EMA 5'),s=metric(d,'EMA 20'),r=metric(d,'RSI \\(14\\)');el('emaFast').textContent=f;el('emaSlow').textContent=s;el('rsi').textContent=r;el('trend').textContent=f!=='—'&&s!=='—'?(Number(f)>Number(s)?'YUXARI':'AŞAĞI'):'—';el('rsiState').textContent=r==='—'?'—':Number(r).toFixed(1);el('candle').textContent=d.includes('Son bağlanmış qiymət')?'TAMAM':'GÖZLƏNİR';el('toggle').textContent=running?'MONİTORU DAYANDIR':'MONİTORU BAŞLAT';el('toggle').className='action'+(running?' stop':'')}
async function api(path){const r=await fetch(path,{method:path.includes('/api/bot/')?'POST':'GET',cache:'no-store'});const j=await r.json();if(!r.ok||j.ok===false)throw new Error(j.error||j.message||'Sorğu alınmadı');return j}
async function tick(){try{render(await api('/api/status'))}catch(e){el('details').textContent='Server statusu alınmadı: '+e.message;el('online').textContent='● BAĞLANTI XƏTASI'}}
async function toggleBot(){const b=el('toggle');b.disabled=true;try{await api('/api/bot/'+(running?'stop':'start'));await tick()}catch(e){el('details').textContent='Xəta: '+e.message}finally{b.disabled=false}}
setInterval(tick,2500);tick();
</script></body></html>"""

class DashboardHandler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        print("Dashboard:", fmt % args)

    def _authorized(self):
        password = os.getenv("WEB_PASSWORD", "")
        if not password:
            return False
        header = self.headers.get("Authorization", "")
        if not header.startswith("Basic "):
            return False
        try:
            decoded = base64.b64decode(header[6:]).decode("utf-8")
            supplied = decoded.split(":", 1)[1]
            return hmac.compare_digest(supplied, password)
        except Exception:
            return False

    def _send(self, status, body, content_type):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(body if isinstance(body, bytes) else body.encode("utf-8"))

    def _require_auth(self):
        if self._authorized():
            return True
        self.send_response(401)
        self.send_header("WWW-Authenticate", 'Basic realm="KG Pocket AI"')
        self.send_header("Content-Length", "0")
        self.end_headers()
        return False

    def do_POST(self):
        if not self._require_auth():
            return
        if self.path == "/api/bot/start":
            payload = start_bot()
            self._send(200, json.dumps(payload, ensure_ascii=False), "application/json; charset=utf-8")
        elif self.path == "/api/bot/stop":
            payload = stop_bot()
            self._send(200, json.dumps(payload, ensure_ascii=False), "application/json; charset=utf-8")
        else:
            self._send(404, "Not found", "text/plain; charset=utf-8")

    def do_GET(self):
        if not self._require_auth():
            return
        if self.path in ("/", "/index.html"):
            self._send(200, HTML, "text/html; charset=utf-8")
        elif self.path == "/api/status":
            self._send(200, json.dumps(get_status(), ensure_ascii=False), "application/json; charset=utf-8")
        elif self.path == "/api/health":
            self._send(200, json.dumps({"ok": True}), "application/json; charset=utf-8")
        else:
            self._send(404, "Not found", "text/plain; charset=utf-8")

def start_dashboard():
    if not os.getenv("WEB_PASSWORD", ""):
        print("WEB_PASSWORD təyin edilməyib; təhlükəsizlik üçün veb panel başladılmadı.")
        return
    port = int(os.getenv("PORT", "8080"))
    server = ThreadingHTTPServer(("0.0.0.0", port), DashboardHandler)
    print(f"KG Pocket Signal AI dashboard port {port} üzərində başladıldı.")
    server.serve_forever()
