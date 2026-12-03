"""Chess.com ve Lichess'ten yeni oyunları çekip data/games.pgn sonuna ekler.

Kullanım: python fetch_games.py
- Oyunlar bağlantılarına göre tekilleştirilir (Chess.com: Link, Lichess: Site).
- Sadece standart satranç: varyantlar ve özel pozisyondan başlayan oyunlar atlanır.
- Var olan oyunların sırası değişmez (analysis.jsonl'deki idx'ler oyunun dosyadaki sırası).
Sadece Python standart kütüphanesi kullanır.
"""
import calendar
import datetime as dt
import json
import re
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

from config import CHESSCOM_USER, LICHESS_USER, site_of

PGN = Path(__file__).resolve().parent / "data" / "games.pgn"
UA = {"User-Agent": "satranc-kocluk-defteri/1.0 (kisisel antrenman sayfasi)"}
HDR = re.compile(r'^\[(\w+) "(.*)"\]\s*$', re.M)
SPLIT = re.compile(r"\n\s*\n(?=\[Event )")


def get(url, accept=None):
    headers = dict(UA)
    if accept:
        headers["Accept"] = accept
    for attempt in range(4):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=60) as r:
                return r.read().decode("utf-8")
        except urllib.error.HTTPError as e:
            if e.code == 429:  # çok sık istek: bekle (Lichess bir dakika istiyor)
                time.sleep(60 if "lichess" in url else 5 * (attempt + 1))
                continue
            if e.code == 404:
                return ""
            raise
    raise RuntimeError(f"İndirilemedi: {url}")


def split_games(text):
    return [p.strip() for p in SPLIT.split(text) if p.strip().startswith("[Event ")]


def headers(game):
    return dict(HDR.findall(game.split("\n\n", 1)[0]))


def key(h):
    return (h.get("Link") or h.get("Site") or "").strip().rstrip("/")


def utc_ts(h):
    try:
        d = dt.datetime.strptime(f'{h.get("UTCDate")} {h.get("UTCTime")}', "%Y.%m.%d %H:%M:%S")
        return calendar.timegm(d.timetuple())
    except ValueError:
        return 0


def playable(game, h):
    if h.get("Variant", "Standard") not in ("Standard", "") or "FEN" in h or "SetUp" in h:
        return False
    if h.get("Result") not in ("1-0", "0-1", "1/2-1/2"):
        return False
    moves = game.split("\n\n", 1)[1] if "\n\n" in game else ""
    return bool(re.search(r"\b1\.\s*\S", moves))


def chesscom_new(known, last_ts):
    if not CHESSCOM_USER:
        return []
    arch = json.loads(get(f"https://api.chess.com/pub/player/{CHESSCOM_USER}/games/archives") or '{"archives": []}')["archives"]
    # sadece son bilinen oyunun ayı ve sonrası (günlük oyunlar uzun sürebilir, bir ay geriden başla)
    if last_ts:
        d = dt.datetime.fromtimestamp(last_ts, dt.timezone.utc)
        y, m = (d.year, d.month - 1) if d.month > 1 else (d.year - 1, 12)
        arch = [u for u in arch if tuple(map(int, u.rsplit("/", 2)[-2:])) >= (y, m)]
    out = []
    for url in arch:
        out += split_games(get(url + "/pgn"))
        time.sleep(0.5)
    return out


def lichess_new(known, last_ts):
    if not LICHESS_USER:
        return []
    url = f"https://lichess.org/api/games/user/{LICHESS_USER}?clocks=true&opening=true&sort=dateAsc"
    if last_ts:
        url += f"&since={(last_ts - 86400) * 1000}"  # bir gün geriden; tekrarlar zaten atlanıyor
    games = []
    for g in split_games(get(url, "application/x-chess-pgn")):
        h = headers(g)
        if "Link" not in h and h.get("Site", "").startswith("http"):
            # Chess.com oyunlarıyla aynı şekilde: bağlantı Link başlığında
            g = g.replace(f'[Site "{h["Site"]}"]', f'[Site "{h["Site"]}"]\n[Link "{h["Site"]}"]', 1)
        games.append(g)
    return games


def fetch(log=print):
    """Yeni oyunları games.pgn sonuna ekler, eklenen oyun sayısını {site: n} olarak döner."""
    text = PGN.read_text(encoding="utf-8") if PGN.exists() else ""
    old = split_games(text)
    user = {"chesscom": CHESSCOM_USER, "lichess": LICHESS_USER}
    known, last = set(), {"chesscom": 0, "lichess": 0}
    for g in old:
        h = headers(g)
        known.add(key(h))
        s = site_of(h)
        # son oyun tarihi sadece şu anki hesabın oyunlarından: hesap değişirse yeninin tüm oyunları gelsin
        if user[s] and user[s] in (h.get("White", "").lower(), h.get("Black", "").lower()):
            last[s] = max(last[s], utc_ts(h))
    new, added = [], {"chesscom": 0, "lichess": 0}
    for site, fn, name in (("chesscom", chesscom_new, "Chess.com"), ("lichess", lichess_new, "Lichess")):
        log(f"{name} kontrol ediliyor…")
        for g in fn(known, last[site]):
            h = headers(g)
            k = key(h)
            if not k or k in known or not playable(g, h):
                continue
            known.add(k)
            new.append((utc_ts(h), g))
            added[site] += 1
    if new:
        new.sort(key=lambda x: x[0])
        with open(PGN, "a", encoding="utf-8", newline="\n") as f:
            if text and not text.endswith("\n\n"):
                f.write("\n" if text.endswith("\n") else "\n\n")
            for _, g in new:
                f.write(g + "\n\n\n")
    return added


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    a = fetch()
    print(f"Yeni oyun: Chess.com {a['chesscom']}, Lichess {a['lichess']}")
