import base64
import hmac
import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from pocket_demo_bot import get_status, start_bot, stop_bot


HTML = """<!doctype html>
<html lang="az"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>KG Pocket Signal AI · USD/CAD OTC</title>
<style>
:root{color-scheme:dark;--bg:#080d18;--line:#263650;--muted:#9aaac2}
*{box-sizing:border-box}body{margin:0;background:radial-gradient(circle at 80% 0,#172d52 0,transparent 38%),var(--bg);color:#eef4ff;font:15px system-ui,sans-serif}
main{max-width:760px;margin:auto;padding:24px 15px 44px}header{display:flex;justify-content:space-between;align-items:center;margin-bottom:32px;gap:10px}
.brand{font-weight:850;letter-spacing:.5px}.logo{display:inline-grid;place-items:center;background:#1d3765;border:1px solid #31558e;border-radius:12px;padding:9px;margin-right:9px;color:#9acaff}
.pill,.status{border:1px solid #285a4a;background:#102c25;color:#75e5b7;padding:6px 10px;border-radius:99px;font-size:12px}
h1{font-size:clamp(27px,5vw,39px);margin:0 0 8px}.sub{color:var(--muted);margin:0 0 22px;line-height:1.55}
.card{background:linear-gradient(145deg,#151f33,#0e1727);border:1px solid var(--line);border-radius:18px;padding:20px;margin-top:15px}
.topline{display:flex;justify-content:space-between;align-items:center;gap:10px}.price{font-size:32px;font-weight:800;margin:17px 0 5px}
.signal{font-size:25px;font-weight:850;margin:7px 0 13px}.result{white-space:pre-wrap;line-height:1.65;color:#d6e2f5;overflow-wrap:anywhere}
button{width:100%;border:0;border-radius:13px;padding:15px;margin-top:13px;background:linear-gradient(90deg,#0f766e,#14b8a6);color:white;font-weight:800;font-size:15px;cursor:pointer}
button.stop{background:linear-gradient(90deg,#9f1239,#e11d48)}button:disabled{opacity:.55;cursor:wait}
.meta{color:var(--muted);font-size:12px;margin-top:12px;line-height:1.6}@media(max-width:520px){main{padding:18px 12px 34px}.card{padding:16px}}
</style></head><body><main>
<header><div class="brand"><span class="logo">KG</span>POCKET SIGNAL AI</div><span class="pill" id="online">PANEL HAZIRDIR</span></header>
<h1>USD/CAD OTC siqnalı</h1>
<p class="sub">Yalnız oxuma və texniki analiz · Manual rejim · Hesaba qoşulmur · Əməliyyat açmır</p>
<section class="card">
<div class="topline"><b>USD/CAD OTC</b><span class="status" id="state">DAYANIB</span></div>
<div class="price" id="price">—</div><div class="signal" id="signal">GÖZLƏ (WAIT)</div>
<div class="result" id="details">Siqnal monitorunu başladaraq OTCFeed məlumatı əsasında analizi işə sal.</div>
<button id="toggle" onclick="toggleBot()">SİQNAL BOTUNU BAŞLAT</button>
<div class="meta" id="updated">Məlumat mənbəyi: OTCFeed · Tamamlanmış 1 dəqiqəlik şamlar · 15 saniyəlik yenilənmə</div>
</section>
<section class="card"><b>İş prinsipi</b><p class="sub" style="margin:10px 0 0">Bot yalnız USD/CAD OTC məlumatlarını oxuyur. EMA, RSI, MACD, Bollinger, Stochastic, ADX və çoxzamanlı trend filtrləri ilə BUY / SELL / WAIT nəticəsi verir. Əməliyyatı yalnız özün manual edə bilərsən.</p></section>
<p class="meta">Analiz balı qazanma ehtimalı deyil və qazanc zəmanəti vermir. OTCFeed məlumatı ilə Pocket Option qiymətləri arasında fərq ola bilər. Əvvəlcə demo sınağı et.</p>
</main>
<script>
let running=false;
async function action(name){const response=await fetch('/api/bot/'+name,{method:'POST'});const data=await response.json();if(!response.ok||!data.ok)throw new Error(data.error||data.message||'Sorğu alınmadı');return data;}
function render(data){
 const row=(data.assets||{}).USDCAD_otc||{};running=!!data.running;
 document.getElementById('state').textContent=running?(data.connected?'MƏLUMAT AKTİVDİR':'BAĞLANTI'):'DAYANIB';
 document.getElementById('online').textContent=data.connected?'OTCFEED AKTİVDİR':'PANEL HAZIRDIR';
 document.getElementById('price').textContent=row.price||'—';
 const signal=row.signal||'WAIT';const label=signal==='BUY'?'YUXARI (CALL)':signal==='SELL'?'AŞAĞI (PUT)':'GÖZLƏ (WAIT)';
 const el=document.getElementById('signal');el.textContent=label;el.style.color=signal==='BUY'?'#4ade80':signal==='SELL'?'#fb7185':'#e2e8f0';
 document.getElementById('details').textContent=row.details||data.message||'Analiz gözlənilir.';
 document.getElementById('updated').textContent='Mənbə: OTCFeed · Şam: 1 dəqiqə · Monitor sorğusu: 15 saniyə'+(row.updated?' · Son yenilənmə: '+new Date(row.updated).toLocaleTimeString():'');
 const button=document.getElementById('toggle');button.textContent=running?'SİQNAL BOTUNU DAYANDIR':'SİQNAL BOTUNU BAŞLAT';button.className=running?'stop':'';
}
async function tick(){try{const response=await fetch('/api/status');if(!response.ok)throw new Error('Server '+response.status);render(await response.json());}catch(e){document.getElementById('details').textContent='Status alınmadı: '+e.message;}}
async function toggleBot(){const button=document.getElementById('toggle');button.disabled=true;try{await action(running?'stop':'start');await tick();}catch(e){document.getElementById('details').textContent='Xəta: '+e.message;}finally{button.disabled=false;}}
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
