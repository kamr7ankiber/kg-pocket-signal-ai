import base64
import hmac
import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from main import ASSETS, analyse, find_po_symbol, get_symbols
from backtest import run_backtest
from pocket_demo_bot import get_status, start_bot, stop_bot


HTML = "<!doctype html>\n<html lang=\"az\">\n<head>\n<meta charset=\"utf-8\"><meta name=\"viewport\" content=\"width=device-width,initial-scale=1\">\n<title>KG Pocket Signal AI · Hybrid Pro</title>\n<style>\n:root{color-scheme:dark;--bg:#080d18;--panel:#111a2b;--line:#23314a;--muted:#91a0b8;--blue:#60a5fa}\n*{box-sizing:border-box}body{margin:0;background:radial-gradient(circle at 80% 0,#14264a 0,transparent 34%),var(--bg);color:#eef4ff;font:15px system-ui,-apple-system,Segoe UI,sans-serif}\nmain{max-width:980px;margin:auto;padding:24px 16px 48px}.top{display:flex;justify-content:space-between;align-items:center;gap:12px;margin-bottom:30px}\n.brand{display:flex;align-items:center;gap:12px;font-weight:800;font-size:18px}.logo{background:#1d3765;border:1px solid #31558e;border-radius:13px;padding:10px;color:#8fc2ff}\n.pill{border:1px solid #176b4b;background:#0d2c24;color:#6ee7b7;padding:6px 11px;border-radius:99px;font-size:12px}\nh1{font-size:clamp(27px,5vw,40px);margin:0 0 8px}p.sub{color:var(--muted);margin:0 0 24px}\n.grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:14px}.card{background:linear-gradient(145deg,#141f33,#0f1727);border:1px solid var(--line);border-radius:18px;padding:19px}\n.metric span,.muted{color:var(--muted);font-size:13px}.metric strong{display:block;font-size:30px;margin-top:8px}.green{color:#4ade80}.red{color:#fb7185}\n.section{margin-top:16px}.settings{display:grid;grid-template-columns:repeat(3,1fr);gap:10px}.setting{background:#0b1424;border:1px solid var(--line);border-radius:12px;padding:13px}.setting small{display:block;color:var(--muted);margin-bottom:5px}\nbutton{width:100%;margin-top:16px;border:0;border-radius:13px;padding:16px;background:linear-gradient(90deg,#2563eb,#3b82f6);color:white;font-weight:800;font-size:15px;cursor:pointer}\nbutton:disabled{opacity:.55;cursor:wait}.result{white-space:pre-wrap;line-height:1.65;color:#d8e3f5;min-height:60px}\n.status{display:inline-flex;padding:5px 9px;border-radius:99px;background:#263247;color:#dbeafe;font-size:12px;font-weight:700}\n.footer{margin-top:18px;color:var(--muted);font-size:12px;line-height:1.6}\n@media(max-width:620px){main{padding:18px 13px}.settings{grid-template-columns:1fr 1fr}.card{padding:15px}}\n</style></head>\n<body><main>\n<header class=\"top\"><div class=\"brand\"><div class=\"logo\">KG</div><span>POCKET SIGNAL AI</span></div><span class=\"pill\" id=\"online\">PANEL HAZIRDIR</span></header>\n<h1>Trading Dashboard</h1><p class=\"sub\">Hybrid Pro · Çoxzamanlı analiz · OTC · Manual rejim</p>\n<div class=\"grid\">\n <div class=\"card metric\"><span>BUY siqnalları</span><strong class=\"green\" id=\"buy\">—</strong></div>\n <div class=\"card metric\"><span>SELL siqnalları</span><strong class=\"red\" id=\"sell\">—</strong></div>\n</div>\n<div class=\"card section\"><b>Analiz parametrləri</b><div class=\"settings\" style=\"margin-top:13px\">\n <div class=\"setting\"><small>Strategiya</small><b>Hibrid</b></div><div class=\"setting\"><small>İndikatorlar</small><b>EMA · RSI · MACD</b></div><div class=\"setting\"><small>Müddət</small><b>1 dəqiqə</b></div>\n <div class=\"setting\"><small>Bazar</small><b>OTC</b></div><div class=\"setting\"><small>Əməliyyat</small><b>Manual</b></div><div class=\"setting\"><small>Risk filtri</small><b>Aktiv</b></div>\n</div><button id=\"scan\" onclick=\"scan()\">BAZARI ANALİZ ET</button><button id=\"test\" onclick=\"backtest()\" style=\"background:linear-gradient(90deg,#475569,#64748b)\">BACKTEST ET</button></div>\n<div class=\"card section\"><div style=\"display:flex;justify-content:space-between;align-items:center;gap:10px\"><b>Son analiz</b><span class=\"status\" id=\"state\">WAIT</span></div><div class=\"result\" id=\"result\" style=\"margin-top:13px\">Analiz başlatmaq üçün düyməyə toxun. Sistem 1m girişini 5m və 15m trend, üç qrup səsverməsi ilə təsdiqləyir.</div></div>\n<div class=\"card section\"><b>Tarixi backtest</b><div class=\"result\" id=\"backtest-result\" style=\"margin-top:10px\">Backtest düyməsinə basaraq son tarixi şamlar üzrə sınaq apar.</div></div>\n<div class=\"card section\"><div style=\"display:flex;justify-content:space-between;align-items:center;gap:10px\"><b>POCKET OPTION OTC · DEMO BOT</b><span class=\"status\" id=\"demo-status\">DAYANIB</span></div><p class=\"sub\" style=\"margin:8px 0 0\">USDCAD OTC · 10 saniyə · 1 demo vahidi · maksimum 300 əməliyyat</p><div class=\"settings\" style=\"margin-top:13px\"><div class=\"setting\"><small>Demo balansı</small><b id=\"demo-balance\">—</b></div><div class=\"setting\"><small>Cari qiymət</small><b id=\"demo-price\">—</b></div><div class=\"setting\"><small>Siqnal</small><b id=\"demo-signal\">WAIT</b></div><div class=\"setting\"><small>Qələbə / Məğlubiyyət</small><b id=\"demo-record\">0 / 0</b></div><div class=\"setting\"><small>Qələbə nisbəti</small><b id=\"demo-rate\">—</b></div><div class=\"setting\"><small>Demo mənfəəti</small><b id=\"demo-profit\">0.00</b></div></div><div class=\"result\" id=\"demo-trade\" style=\"margin-top:12px\">Botu başlatmaq üçün düyməyə toxun. SSID yalnız Railway dəyişənindən oxunur.</div><div class=\"muted\" id=\"demo-last\" style=\"margin-top:8px\">Son nəticə: —</div><button id=\"demo-toggle\" onclick=\"toggleDemo()\" style=\"background:linear-gradient(90deg,#0f766e,#14b8a6)\">DEMO BOTU BAŞLAT</button></div><div class=\"footer\">EUR/USD OTC Hybrid Pro analiz paneli manual texniki siqnal verir. Ayrı Pocket Option bölməsi isə yalnız Railway-də PO_DEMO_SSID ilə təsdiqlənən DEMO hesabına qoşulur və istifadəçi düyməsi ilə 10 saniyəlik demo əməliyyatları başladır. Real hesab təsdiqlənərsə bot dərhal dayanır. Heç bir nəticə qazanc zəmanəti deyil; avtomatik ticarət risklidir.</div>\n</main>\n<script>\nlet demoRunning=false;
async function demoAction(action){const res=await fetch('/api/pocket-demo/'+action,{method:'POST'});const d=await res.json();if(!res.ok||!d.ok)throw new Error(d.error||'Sorğu alınmadı');return d;}
async function demoTick(){try{const res=await fetch('/api/pocket-demo/status');if(!res.ok)throw new Error('Server cavabı: '+res.status);const d=await res.json();document.getElementById('demo-status').textContent=d.running?(d.demo_verified?'DEMO TƏSDİQLƏNDİ':'BAĞLANTI'):'DAYANIB';document.getElementById('demo-price').textContent=d.price===null?'—':Number(d.price).toFixed(5);document.getElementById('demo-balance').textContent=d.balance===null?'—':Number(d.balance).toFixed(2);document.getElementById('demo-signal').textContent=d.signal||'WAIT';document.getElementById('demo-record').textContent=d.wins+' / '+d.losses+' · bərabər '+d.draws;document.getElementById('demo-rate').textContent=d.win_rate===null?'—':d.win_rate+'%';document.getElementById('demo-profit').textContent=(d.profit>=0?'+':'')+Number(d.profit).toFixed(2);document.getElementById('demo-trade').textContent=d.message;document.getElementById('demo-last').textContent='Son nəticə: '+d.last_result;demoRunning=!!d.running;document.getElementById('demo-toggle').textContent=demoRunning?'DEMO BOTUNU DAYANDIR':'DEMO BOTU BAŞLAT';}catch(e){document.getElementById('demo-trade').textContent='Status alınmadı: '+e.message;}}
async function toggleDemo(){const b=document.getElementById('demo-toggle');b.disabled=true;try{if(demoRunning)await demoAction('stop');else await demoAction('start');await demoTick();}catch(e){document.getElementById('demo-trade').textContent='Xəta: '+e.message;}finally{b.disabled=false;}}
setInterval(demoTick,2000);demoTick();
async function backtest(){const b=document.getElementById('test'),r=document.getElementById('backtest-result');b.disabled=true;b.textContent='BACKTEST HESABLANIR...';r.textContent='Tarixi şamlar yoxlanılır...';try{const res=await fetch('/api/backtest');if(!res.ok)throw new Error('Server cavabı: '+res.status);const d=await res.json();if(!d.ok)throw new Error(d.error||'Backtest xətası');let lines=['Ümumi siqnallar: '+d.total_signals,'Qalib: '+d.wins+' | Məğlub: '+d.losses,'Nəticə faizi: '+(d.win_rate===null?'hesablamaq üçün siqnal yoxdur':d.win_rate+'%'),'','Aktivlər:'];for(const x of d.rows){lines.push(x.asset+': '+(x.error||('siqnal '+x.signals+' · qalib '+x.wins+' · məğlub '+x.losses+' · '+(x.win_rate===null?'—':x.win_rate+'%'))))}lines.push('',d.method);r.textContent=lines.join('\\n')}catch(e){r.textContent='Backtest alınmadı: '+e.message}finally{b.disabled=false;b.textContent='BACKTEST ET'}}\nasync function scan(){const b=document.getElementById('scan'),r=document.getElementById('result'),s=document.getElementById('state');b.disabled=true;b.textContent='ANALİZ EDİLİR...';s.textContent='SCAN';r.textContent='Bazar məlumatları yoxlanılır...';\ntry{const res=await fetch('/api/signals');if(!res.ok)throw new Error('Server cavabı: '+res.status);const d=await res.json();document.getElementById('buy').textContent=d.buy_count;document.getElementById('sell').textContent=d.sell_count;s.textContent=d.buy_count+d.sell_count?'SIGNAL':'WAIT';r.textContent=d.report;document.getElementById('online').textContent='API CAVAB VERİR'}\ncatch(e){s.textContent='ERROR';r.textContent='Analiz alınmadı: '+e.message}\nfinally{b.disabled=false;b.textContent='YENİDƏN ANALİZ ET'}}\n</script></body></html>"


class DashboardHandler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        # Sorğu jurnallarında Authorization başlığı yazılmır.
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


    def do_POST(self):
        if not self._authorized():
            self.send_response(401)
            self.send_header("WWW-Authenticate", 'Basic realm="KG Pocket AI"')
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        if self.path == "/api/pocket-demo/start":
            payload = start_bot()
            self._send(200 if payload.get("ok") else 400, json.dumps(payload, ensure_ascii=False), "application/json; charset=utf-8")
            return
        if self.path == "/api/pocket-demo/stop":
            payload = stop_bot()
            self._send(200, json.dumps(payload, ensure_ascii=False), "application/json; charset=utf-8")
            return
        self._send(404, "Not found", "text/plain; charset=utf-8")

    def do_GET(self):
        if not self._authorized():
            self.send_response(401)
            self.send_header("WWW-Authenticate", 'Basic realm="KG Pocket AI"')
            self.send_header("Content-Length", "0")
            self.end_headers()
            return

        if self.path in ("/", "/index.html"):
            self._send(200, HTML, "text/html; charset=utf-8")
            return
        if self.path == "/api/pocket-demo/status":
            self._send(200, json.dumps(get_status(), ensure_ascii=False), "application/json; charset=utf-8")
            return
        if self.path == "/api/health":
            self._send(200, json.dumps({"ok": True}), "application/json; charset=utf-8")
            return
        if self.path == "/api/backtest":
            try:
                payload = run_backtest()
                self._send(200, json.dumps({"ok": True, **payload}, ensure_ascii=False), "application/json; charset=utf-8")
            except Exception as exc:
                self._send(502, json.dumps({"ok": False, "error": f"{type(exc).__name__}: {exc}"}, ensure_ascii=False), "application/json; charset=utf-8")
            return
        if self.path == "/api/signals":
            try:
                symbols = get_symbols()
                rows = []
                buy_count = sell_count = 0
                for wanted, label in ASSETS.items():
                    try:
                        symbol = find_po_symbol(symbols, wanted)
                        result, warning = analyse(symbol)
                        if warning:
                            rows.append(f"⚪ {label}: WAIT\n{warning}")
                        else:
                            direction, details = result
                            if direction == "BUY":
                                buy_count += 1
                                icon = "🟢"
                            elif direction == "SELL":
                                sell_count += 1
                                icon = "🔴"
                            else:
                                icon = "⚪"
                            rows.append(f"{icon} {label}: {direction or 'WAIT'}\n{details}")
                    except Exception as exc:
                        rows.append(f"⚠️ {label}: {type(exc).__name__}: {exc}")
                report = "\n\n".join(rows)
                if buy_count + sell_count == 0:
                    report += "\n\nGüclü filtrdən keçən siqnal yoxdur."
                report += "\n\nQeyd: Bu texniki analizdir, qazanc zəmanəti deyil."
                payload = {"ok": True, "buy_count": buy_count, "sell_count": sell_count, "report": report}
                self._send(200, json.dumps(payload, ensure_ascii=False), "application/json; charset=utf-8")
            except Exception as exc:
                self._send(502, json.dumps({"ok": False, "error": f"{type(exc).__name__}: {exc}"}, ensure_ascii=False), "application/json; charset=utf-8")
            return
        self._send(404, "Not found", "text/plain; charset=utf-8")


def start_dashboard():
    password = os.getenv("WEB_PASSWORD", "")
    if not password:
        print("WEB_PASSWORD təyin edilməyib; təhlükəsizlik üçün veb panel başladılmadı.")
        return
    port = int(os.getenv("PORT", "8080"))
    server = ThreadingHTTPServer(("0.0.0.0", port), DashboardHandler)
    print(f"KG Pocket Signal AI dashboard port {port} üzərində başladıldı.")
    server.serve_forever()
