"""Chess.com'daki tüm oyunlarını tek bir PGN dosyasına indirir.

Kullanım:
    python chesscom_export.py KULLANICIADI

Çıktı: KULLANICIADI_chesscom.pgn (scriptin çalıştığı klasöre yazılır)
Sadece Python standart kütüphanesi kullanır, ek kurulum gerekmez.
"""
import json
import sys
import time
import urllib.error
import urllib.request

API = "https://api.chess.com/pub/player/{user}/games/archives"
# Chess.com, isteklerde açıklayıcı bir User-Agent bekliyor
HEADERS = {"User-Agent": "personal-pgn-export/1.0"}


def get(url: str) -> bytes:
    for attempt in range(3):
        try:
            req = urllib.request.Request(url, headers=HEADERS)
            with urllib.request.urlopen(req, timeout=30) as resp:
                return resp.read()
        except urllib.error.HTTPError as e:
            if e.code == 429:  # çok hızlı istek, biraz bekle
                time.sleep(5 * (attempt + 1))
                continue
            raise
    raise RuntimeError(f"İndirilemedi: {url}")


def main() -> None:
    if len(sys.argv) != 2:
        print("Kullanım: python chesscom_export.py KULLANICIADI")
        sys.exit(1)

    user = sys.argv[1].strip().lower()
    archives = json.loads(get(API.format(user=user)))["archives"]
    print(f"{len(archives)} aylık arşiv bulundu.")

    out_name = f"{user}_chesscom.pgn"
    total = 0
    with open(out_name, "w", encoding="utf-8") as out:
        for url in archives:
            pgn = get(url + "/pgn").decode("utf-8").strip()
            if not pgn:
                continue
            count = pgn.count("[Event ")
            total += count
            print(f"  {url.rsplit('/', 2)[-2]}/{url.rsplit('/', 1)[-1]}: {count} oyun")
            out.write(pgn + "\n\n")
            time.sleep(0.5)  # Chess.com sıralı ve yavaş istek istiyor

    print(f"\nBitti: {total} oyun -> {out_name}")


if __name__ == "__main__":
    main()
