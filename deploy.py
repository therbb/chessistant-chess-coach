"""Sayfayı üretir, test eder ve kendi sunucuna (SSH) yükler.

Kullanım:
    python deploy.py            # sunucudan yeni oyunları al -> build -> interact.py testi -> yükle
    python deploy.py --no-test  # testi atla (önerilmez)

Ayarlar ortam değişkenlerinden ya da .env dosyasından (git'e girmez) okunur:
    DEPLOY_HOST   SSH hedefi, ör. kullanici@192.168.1.10   (zorunlu)
    DEPLOY_WEB    Caddy/nginx'in sunduğu klasör, ev dizinine göre (varsayılan stacks/caddy/satranc)
    DEPLOY_APP    "Yeni oyunları çek" servisinin klasörü (varsayılan stacks/satranc)
    DEPLOY_URL    bitince yazdırılacak adres(ler), isteğe bağlı

Sunucuda iki şey var:
  $DEPLOY_WEB/index.html   web sunucusunun sunduğu sayfa
  $DEPLOY_APP/             "Yeni oyunları çek" servisi (Docker, server.py + Stockfish, bkz. sunucu/)
      app/  kodun kopyası + data/. Oyunlar (games.pgn, analysis.jsonl) sunucuda birikir,
            bu yüzden önce oradan indirilir; yerel veri sunucudakinden eskiyse üzerine yazılır.

SSH anahtarla. Sayfa önce geçici dosyaya yüklenir, sonra yerine taşınır.
"""
import io
import os
import subprocess
import sys
import tarfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def _load_dotenv():
    """.env içindeki ANAHTAR=değer satırlarını (ortamda yoksa) ortama ekler."""
    env = ROOT / ".env"
    if env.exists():
        for line in env.read_text(encoding="utf-8").splitlines():
            k, sep, v = line.partition("=")
            if sep and not line.lstrip().startswith("#"):
                os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


_load_dotenv()
HOST = os.environ.get("DEPLOY_HOST", "")
WEB = os.environ.get("DEPLOY_WEB", "stacks/caddy/satranc")   # ev dizinine göre
APP = os.environ.get("DEPLOY_APP", "stacks/satranc")
SSH = ["-o", "BatchMode=yes", "-o", "ConnectTimeout=10"]
ENV = dict(os.environ, PYTHONIOENCODING="utf-8")

CODE = ["config.py", "fetch_games.py", "analyze.py", "classify.py", "puzzles.py", "build_page.py",
        "update.py", "server.py", "review.py", "template.html", "data/narrative.json", "data/legacy_ids.json",
        *[f"vendor/chessground/{f}" for f in ("chessground.min.js", "chessground.base.css",
                                              "chessground.brown.css", "chessground.cburnett.css", "LICENSE")]]
RAW = ["data/games.pgn", "data/analysis.jsonl"]  # sunucuda biriken ham veri
DERIVED = ["data/moves.json", "data/games_summary.json", "data/puzzles.json", "data/puzzle_evals.json"]


def run(*cmd, inp=None):
    print("»", " ".join(cmd), flush=True)
    r = subprocess.run(cmd, cwd=ROOT, env=ENV, input=inp)
    if r.returncode:
        sys.exit(f"Durdu: '{' '.join(cmd)}' başarısız (kod {r.returncode}). Hiçbir şey yüklenmedi.")


def ssh_out(cmd):
    r = subprocess.run(["ssh", *SSH, HOST, cmd], capture_output=True, text=True, encoding="utf-8")
    return r.stdout if r.returncode == 0 else None


def lines(path):
    p = ROOT / path
    return sum(1 for _ in open(p, encoding="utf-8")) if p.exists() else 0


def pull_raw():
    """Sunucuda daha çok analiz edilmiş oyun varsa ham veriyi indir ve türetilmiş dosyaları yeniden üret."""
    out = ssh_out(f"wc -l < {APP}/app/data/analysis.jsonl 2>/dev/null || echo 0")
    remote = int(out.strip() or 0) if out is not None else 0
    local = lines("data/analysis.jsonl")
    if remote <= local:
        return False
    print(f"Sunucuda {remote - local} yeni oyun var, indiriliyor.")
    for f in RAW:
        run("scp", *SSH, f"{HOST}:{APP}/app/{f}", f)
    # türetilmiş dosyaları yerel kodla üret (classify/puzzles yerelde değişmiş olabilir)
    run(sys.executable, "classify.py")
    run(sys.executable, "puzzles.py")
    return True


def push_files(files):
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as t:
        for f in files:
            if (ROOT / f).exists():
                t.add(ROOT / f, arcname=f)
    run("ssh", *SSH, HOST, f"mkdir -p {APP}/app && tar xzf - -C {APP}/app", inp=buf.getvalue())


def push_code(with_raw):
    push_files(CODE + (RAW + DERIVED if with_raw else []))


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    if not HOST:
        sys.exit("DEPLOY_HOST tanımlı değil. .env dosyasına DEPLOY_HOST=kullanici@sunucu yaz (bkz. .env.example).")
    server_has_app = ssh_out(f"test -f {APP}/app/data/analysis.jsonl && echo var") == "var\n"
    if server_has_app:
        # sayfadan değiştirilen kullanıcı adları (yoksa config.py varsayılanları)
        subprocess.run(["scp", *SSH, f"{HOST}:{APP}/app/data/accounts.json", "data/accounts.json"],
                       cwd=ROOT, capture_output=True)
        pull_raw()
    run(sys.executable, "build_page.py")
    if "--no-test" not in sys.argv:
        run(sys.executable, "interact.py")
    # server.py ve onun yüklediği modüller süreç açıkken bir kez okunur; değiştilerse servisi yeniden başlat
    SERVICE = ["server.py", "review.py", "puzzles.py", "classify.py", "config.py", "fetch_games.py"]
    before = ssh_out(f"cd {APP}/app && sha256sum {' '.join(SERVICE)} 2>/dev/null")
    push_code(with_raw=not server_has_app)
    if ssh_out(f"cd {APP}/app && sha256sum {' '.join(SERVICE)} 2>/dev/null") != before:
        run("ssh", *SSH, HOST, f"cd {APP} && docker compose restart satranc")
    if server_has_app:  # sunucunun türetilmiş verisi de yüklenen sayfayla aynı olsun
        push_files(DERIVED)
    run("scp", *SSH, "index.html", f"{HOST}:{WEB}/.index.html.tmp")
    run("ssh", *SSH, HOST, f"mv {WEB}/.index.html.tmp {WEB}/index.html")
    url = os.environ.get("DEPLOY_URL", "")
    print("\nYüklendi." + (f" {url}" if url else ""))


if __name__ == "__main__":
    main()
