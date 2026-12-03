"""Yeni oyunları çek → sadece yenileri analiz et → classify → puzzles → build. Sayfadaki
"Yeni oyunları çek" düğmesi bunu sunucuda server.py üzerinden çalıştırır.

Kullanım: python update.py
Durum data/status.json'a yazılır (server.py /api/durum bunu okur), ayrıntılar data/update.log'da.
OUT_DIR ortam değişkeni verilirse yeni index.html oraya (atomik olarak) konur, yoksa proje klasörüne.
"""
import datetime as dt
import json
import os
import subprocess
import sys
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
STATUS = DATA / "status.json"
LOG = DATA / "update.log"
OUT_DIR = Path(os.environ.get("OUT_DIR", ROOT))
ENV = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUNBUFFERED="1")


def now():
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


state = {"state": "running", "msg": "", "added": 0, "rebuilt": False, "started": now(), "finished": None}


def status(msg=None, **kw):
    if msg is not None:
        state["msg"] = msg
    state.update(kw)
    tmp = STATUS.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, STATUS)
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(f"{now()} {state['state']} {state['msg']}\n")


def step(msg, script, show_output=False):
    """Bir pipeline adımını ayrı süreçte çalıştır; show_output ise her satırı durum olarak göster."""
    status(msg)
    p = subprocess.Popen([sys.executable, script], cwd=ROOT, env=ENV, text=True, encoding="utf-8",
                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    tail = []
    for line in p.stdout:
        line = line.rstrip()
        tail = (tail + [line])[-20:]
        if show_output and line:
            status(line)
    if p.wait():
        raise RuntimeError(f"{script} başarısız:\n" + "\n".join(tail))


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    os.chdir(ROOT)
    LOG.parent.mkdir(exist_ok=True)
    try:
        sys.path.insert(0, str(ROOT))
        import analyze
        import fetch_games
        added = fetch_games.fetch(log=status)
        n = sum(added.values())
        pending = len(fetch_games.split_games((DATA / "games.pgn").read_text(encoding="utf-8"))) - len(analyze.done_ids())
        dirty = DATA / ".rebuild"  # yeni oyun geldi ama sayfa henüz üretilemedi (önceki çalışma yarıda kaldı)
        if n:
            dirty.touch()
        if n == 0 and pending <= 0 and not dirty.exists():
            status("Yeni oyun yok.", state="done", added=0, finished=now())
            return
        state["added"] = n
        step(f"{pending} oyun analiz ediliyor…", "analyze.py", show_output=True)
        step("Hatalar sınıflandırılıyor…", "classify.py")
        step("Tahta pozisyonları seçiliyor…", "puzzles.py")
        step("Son maçların incelemesi hazırlanıyor…", "review.py")
        tmp = OUT_DIR / ".index.html.tmp"
        ENV["OUT_HTML"] = str(tmp)
        step("Sayfa hazırlanıyor…", "build_page.py")
        html = tmp.read_text(encoding="utf-8")
        pz = json.loads((DATA / "puzzles.json").read_text(encoding="utf-8"))
        groups = {p["group"] for p in pz}
        if "const D = {" not in html or groups != {"threat", "check", "punish"}:
            raise RuntimeError(f"Sayfa kontrolü başarısız (gruplar: {sorted(groups)})")
        os.replace(tmp, OUT_DIR / "index.html")
        dirty.unlink(missing_ok=True)
        parts = [f"{name} {added[k]}" for k, name in (("chesscom", "Chess.com"), ("lichess", "Lichess")) if added[k]]
        status(f"{n} yeni oyun eklendi ({', '.join(parts)})." if n else "Analiz tamamlandı.",
               state="done", rebuilt=True, finished=now())
    except Exception as e:
        with open(LOG, "a", encoding="utf-8") as f:
            traceback.print_exc(file=f)
        status(f"Hata: {str(e).splitlines()[0][:200]}", state="error", finished=now())
        sys.exit(1)


if __name__ == "__main__":
    main()
