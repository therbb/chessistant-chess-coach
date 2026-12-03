"""Sayfadaki "Yeni oyunları çek" düğmesinin arkasındaki küçük servis (sunucuda Docker içinde çalışır).

    POST /api/guncelle  -> update.py'yi arka planda başlatır (zaten çalışıyorsa yenisini başlatmaz).
                           Gövde {"chesscom": "...", "lichess": "..."} ise önce hesaplar kontrol edilip kaydedilir.
    GET  /api/durum     -> data/status.json (state: running | done | error, msg, added, rebuilt)
    GET  /api/hesaplar  -> {"chesscom": "...", "lichess": "..."}
    GET  /api/oyun?idx=N -> tek maç incelemesi (review.game)
    POST /api/analiz    -> {"fen", "moves": [uci...], "multipv"}: yasal hamleler + canlı Stockfish devamları
    POST /api/dene      -> {"fen", "uci", "best", "tol"}: egzersiz hamlesini en iyi hamleyle karşılaştırır

Caddy satranc sitesinde /api/* isteklerini buraya yönlendirir. Sadece standart kütüphane.
"""
import json
import os
import subprocess
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Lock

import config
import review
from fetch_games import get

ROOT = Path(__file__).resolve().parent
STATUS = ROOT / "data" / "status.json"
PORT = int(os.environ.get("PORT", "8801"))
proc, lock = None, Lock()


def read_status():
    try:
        st = json.loads(STATUS.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        st = {"state": "idle", "msg": ""}
    if proc is not None and proc.poll() is not None and proc.returncode and st.get("state") == "running":
        st = {"state": "error", "msg": "Güncelleme beklenmedik şekilde durdu (data/update.log)."}
    return st


def start():
    global proc
    with lock:
        if proc is not None and proc.poll() is None:
            return False
        STATUS.write_text(json.dumps({"state": "running", "msg": "Başlatılıyor…", "added": 0, "rebuilt": False},
                                     ensure_ascii=False), encoding="utf-8")
        proc = subprocess.Popen([sys.executable, "update.py"], cwd=ROOT,
                                env=dict(os.environ, PYTHONIOENCODING="utf-8"),
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return True


SITES = {"chesscom": ("Chess.com", "Chess.com'da", "Chess.com'a", "https://api.chess.com/pub/player/{}"),
         "lichess": ("Lichess", "Lichess'te", "Lichess'e", "https://lichess.org/api/user/{}")}


def check_accounts(body):
    """Yeni adları doğrula; sorun varsa Türkçe hata mesajı, yoksa None döner ve kaydeder."""
    cur = config.load_accounts()
    new = {}
    for k, (name, name_da, name_a, url) in SITES.items():
        v = str(body.get(k, cur[k]) or "").strip().lower()
        if v and not config.NAME_RE.match(v):
            return f"{name} kullanıcı adı geçersiz: harf, rakam, - ve _ olabilir."
        if v and v != cur[k]:
            try:
                if not get(url.format(v)):
                    return f"{name_da} '{v}' adında bir kullanıcı bulunamadı."
            except Exception:
                return f"{name_a} ulaşılamadı, kullanıcı adı kontrol edilemedi."
        new[k] = v
    if not any(new.values()):
        return "En az bir kullanıcı adı girmelisin."
    if new != {k: cur[k] for k in SITES}:
        config.save_accounts(new["chesscom"], new["lichess"])
    return None


class H(BaseHTTPRequestHandler):
    def send(self, code, obj):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path.split("?")[0] == "/api/durum":
            return self.send(200, read_status())
        if self.path.split("?")[0] == "/api/oyun":
            q = dict(x.split("=", 1) for x in (self.path.split("?") + [""])[1].split("&") if "=" in x)
            try:
                g = review.game(int(q.get("idx", "")))
            except ValueError:
                g = None
            return self.send(200, g) if g else self.send(404, {"msg": "Maç bulunamadı."})
        if self.path.split("?")[0] == "/api/hesaplar":
            a = config.load_accounts()
            return self.send(200, {"chesscom": a["chesscom"], "lichess": a["lichess"]})
        self.send(404, {"msg": "yok"})

    def body(self):
        n = int(self.headers.get("Content-Length") or 0)
        try:
            b = json.loads(self.rfile.read(min(n, 16384)) or b"{}") if n else {}
        except ValueError:
            b = {}
        return b if isinstance(b, dict) else {}

    def do_POST(self):
        path = self.path.split("?")[0]
        if path in ("/api/analiz", "/api/dene"):
            b = self.body()
            try:
                if path == "/api/analiz":
                    moves = [str(u) for u in b.get("moves") or []]
                    return self.send(200, review.analyse(str(b["fen"]), moves, int(b.get("multipv", 3))))
                return self.send(200, review.try_move(str(b["fen"]), str(b["uci"]), b.get("best"), float(b.get("tol", 10)),
                                                     [str(u) for u in b.get("moves") or []], int(b.get("step", 0))))
            except (KeyError, ValueError, TypeError) as e:
                return self.send(400, {"msg": f"Geçersiz istek: {e}"})
        if self.path.split("?")[0] == "/api/guncelle":
            n = int(self.headers.get("Content-Length") or 0)
            if n:
                try:
                    body = json.loads(self.rfile.read(min(n, 4096)) or b"{}")
                except ValueError:
                    body = {}
                if proc is not None and proc.poll() is None:
                    return self.send(200, read_status())  # zaten çalışıyor; adları şimdi değiştirme
                err = check_accounts(body if isinstance(body, dict) else {})
                if err:
                    return self.send(400, {"state": "error", "msg": err})
            started = start()
            return self.send(202 if started else 200, read_status())
        self.send(404, {"msg": "yok"})

    def log_message(self, fmt, *args):
        sys.stderr.write("%s %s\n" % (self.address_string(), fmt % args))


if __name__ == "__main__":
    (ROOT / "data").mkdir(exist_ok=True)
    print(f"satranç servisi :{PORT}", flush=True)
    ThreadingHTTPServer(("0.0.0.0", PORT), H).serve_forever()
