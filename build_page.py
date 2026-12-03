"""Compute report stats and write index.html"""
import collections
import datetime as dt
import json
import os
import re
import statistics

from classify import wp
from config import load_accounts

G = json.load(open("data/games_summary.json", encoding="utf-8"))["games"]
M = json.load(open("data/moves.json", encoding="utf-8"))
PZ = json.load(open("data/puzzles.json", encoding="utf-8"))
NARR = json.load(open("data/narrative.json", encoding="utf-8"))  # hand-written text after looking at the numbers

DEFENSIVE = {"taşını korumasız kareye koydu", "rakibin tehdidini görmedi", "rakibin taktiğine düştü", "mat tehdidini görmedi"}
ATTACK = {"bedava taşı almadı", "taktik fırsatı kaçırdı", "matı kaçırdı"}
LABEL = {"taşını korumasız kareye koydu": "Taşı korumasız kareye koydu",
         "rakibin tehdidini görmedi": "Saldırı altındaki taşı görmedi",
         "rakibin taktiğine düştü": "Rakibin taktiğine düştü",
         "mat tehdidini görmedi": "Mat tehdidini görmedi",
         "bedava taşı almadı": "Bedava taşı almadı",
         "taktik fırsatı kaçırdı": "Taktik fırsatı kaçırdı",
         "matı kaçırdı": "Matı kaçırdı",
         "pozisyonel / plansız hamle": "Pozisyonel / plansız hamle",
         "diğer": "Diğer"}


def cls(cat):
    return "def" if cat in DEFENSIVE else ("att" if cat in ATTACK else "")


def pct(a, b):
    return round(100 * a / b) if b else 0


stats = {}
n = len(G)
w = sum(g["outcome"] == "win" for g in G); l = sum(g["outcome"] == "loss" for g in G); d = n - w - l
mine = [m for m in M]
blunders = [m for m in M if m["kind"] == "blunder"]
def_bl = [m for m in blunders if m["cat"] in DEFENSIVE]
att_bl = [m for m in blunders if m["cat"] in ATTACK]

# losses by decisive reason
losses = [g for g in G if g["outcome"] == "loss"]
lc = collections.Counter()
for g in losses:
    if g["decisive"]:
        lc[g["decisive"]["cat"]] += 1
    elif g["on_time"]:
        lc["süre"] += 1
    else:
        lc["yavaş kayıp"] += 1
loss_rows = []
for k, v in lc.most_common():
    lab = LABEL.get(k, {"süre": "Süresi bitti", "yavaş kayıp": "Tek bir an yok, yavaş kaydı"}.get(k, k))
    loss_rows.append({"l": lab, "v": v, "c": cls(k), "t": f"{pct(v, len(losses))}%"})
decisive_def = sum(v for k, v in lc.items() if k in DEFENSIVE)

# thinking time
def bucket(s):
    return "<3 sn" if s < 3 else "3–10 sn" if s < 10 else "10–30 sn" if s < 30 else "30 sn+"
BK = ["<3 sn", "3–10 sn", "10–30 sn", "30 sn+"]
timed_bl = [m for m in blunders if m["spent"] is not None and m["move_no"] > 5]
timed_all = [m for m in M if m["spent"] is not None and m["move_no"] > 5]
cb = collections.Counter(bucket(m["spent"]) for m in timed_bl)
ca = collections.Counter(bucket(m["spent"]) for m in timed_all)
time_rows = []
for b in BK:
    time_rows.append({"l": f"{b} · büyük hatalar", "v": pct(cb[b], len(timed_bl)), "c": "def", "t": f"{pct(cb[b], len(timed_bl))}%"})
    time_rows.append({"l": f"{b} · tüm hamleler", "v": pct(ca[b], len(timed_all)), "c": "", "t": f"{pct(ca[b], len(timed_all))}%"})
med_bl = statistics.median(m["spent"] for m in timed_bl) if timed_bl else 0
med_all = statistics.median(m["spent"] for m in timed_all) if timed_all else 0
# clock left at end of 10-min losses
ten = [g for g in G if g["tc"] == "10 dk"]

# phases
pc = collections.Counter(m["phase"] for m in blunders)
phase_rows = [{"l": k.capitalize(), "v": pc[k], "c": "", "t": f"{pct(pc[k], len(blunders))}%"} for k in ("açılış", "orta oyun", "oyun sonu")]

# openings
FAM = ["Italian Game", "London System", "Caro Kann Defense", "Sicilian Defense", "French Defense", "Scandinavian Defense",
       "Queens Pawn Opening", "Kings Pawn Opening", "Petrovs Defense", "Philidor Defense", "Scotch Game", "Vienna Game",
       "Ruy Lopez Opening", "Bishops Opening", "Four Knights Game", "Three Knights Opening", "Englund Gambit", "Kings Gambit",
       "Queens Gambit", "Pirc Defense", "Modern Defense", "Alekhine Defense", "Center Game", "Ponziani Opening",
       "Nimzowitsch Defense", "Owens Defense", "Kings Indian", "Dutch Defense", "Indian Game", "Slav Defense", "Englund", "Danish Gambit"]
TRN = {"Italian Game": "İtalyan", "London System": "London", "Caro Kann Defense": "Caro-Kann", "Sicilian Defense": "Sicilya",
       "French Defense": "Fransız", "Scandinavian Defense": "İskandinav", "Queens Pawn Opening": "Vezir piyonu açılışı",
       "Kings Pawn Opening": "Şah piyonu açılışı", "Petrovs Defense": "Petrov", "Philidor Defense": "Philidor",
       "Scotch Game": "İskoç", "Vienna Game": "Viyana", "Ruy Lopez Opening": "İspanyol (Ruy Lopez)", "Bishops Opening": "Fil açılışı",
       "Four Knights Game": "Dört At", "Three Knights Opening": "Üç At", "Kings Gambit": "Şah gambiti", "Queens Gambit": "Vezir gambiti",
       "Pirc Defense": "Pirc", "Modern Defense": "Modern", "Alekhine Defense": "Alekhine", "Center Game": "Merkez oyunu",
       "Ponziani Opening": "Ponziani", "Nimzowitsch Defense": "Nimzowitsch", "Owens Defense": "Owen", "Dutch Defense": "Hollanda",
       "Indian Game": "Hint oyunu", "Slav Defense": "Slav", "Englund Gambit": "Englund gambiti", "Danish Gambit": "Danimarka gambiti"}


def family(name):
    if "London" in name:
        return "London System"
    if name.startswith("Giuoco Piano") or name.startswith("Italian Game"):
        return "Italian Game"
    if name.startswith("Kings Pawn Opening Kings Knight") or name in ("Kings Pawn Opening 1...e5",):
        return "e4 e5 (rakip sıra dışı)"
    for f in FAM:
        if name.lower().startswith(f.lower()):
            return f
    return " ".join(name.split()[:2])


ev10 = collections.defaultdict(list)
moves_by_game = collections.defaultdict(list)
for m in M:
    moves_by_game[m["g"]].append(m)
for g in G:
    ms = [m for m in moves_by_game[g["idx"]] if m["move_no"] == 11]
    if ms:
        ev10[g["idx"]] = ms[0]["before"]
og = collections.defaultdict(list)
for g in G:
    og[(family(g["opening"]), g["white"])].append(g)
open_rows = []
for (fam, white), gs in og.items():
    if len(gs) < 7:
        continue
    ww = sum(x["outcome"] == "win" for x in gs); ll = sum(x["outcome"] == "loss" for x in gs); dd = len(gs) - ww - ll
    evs = [ev10[x["idx"]] for x in gs if x["idx"] in ev10]
    avg = statistics.median(evs) if evs else 0
    word = "eşit" if abs(avg) < 80 else (f"+{avg/100:.1f}" if avg > 0 else f"{avg/100:.1f}").replace(".", ",")
    open_rows.append({"name": TRN.get(fam, fam), "color": "Beyaz" if white else "Siyah", "n": len(gs),
                      "wdl": f"{ww}–{dd}–{ll}", "score": round(100 * (ww + dd / 2) / len(gs)), "ev": word})
open_rows.sort(key=lambda r: -r["n"])

# rating series
def ts(date):
    return dt.datetime.strptime(date, "%Y.%m.%d").timestamp()
rating = []
SERIES = (("chesscom", "10 dk", "#b58863", "10 dk"), ("chesscom", "5 dk", "#5b7fa6", "5 dk"),
          ("lichess", "10 dk", "#5f8a4a", "Lichess 10 dk"), ("lichess", "5 dk", "#8a6aa8", "Lichess 5 dk"),
          ("lichess", "3 dk", "#a05a5a", "Lichess 3 dk"))
for site, tcn, col, name in SERIES:
    pts = [[ts(g["date"]), g["my_elo"]] for g in G if g["site"] == site and g["tc"] == tcn and g["my_elo"]]
    if site == "lichess":
        pts = pts[5:]  # Lichess 1500'den başlar, ilk oyunlardaki geçici puan grafiği bozuyor
    if len(pts) < (8 if site == "lichess" else 3):
        continue
    # smooth: rolling mean of 5
    sm = []
    for i in range(len(pts)):
        win = pts[max(0, i - 4): i + 1]
        sm.append([pts[i][0], round(sum(p[1] for p in win) / len(win))])
    rating.append({"name": name, "color": col, "pts": sm})
years = []
for y in range(int(G[0]["date"][:4]), int(G[-1]["date"][:4]) + 2):
    for mo, lab in ((1, f"Oca {y}"), (7, f"Tem {y}")):
        years.append({"t": dt.datetime(y, mo, 1).timestamp(), "l": lab})

last = {tcn: next((g["my_elo"] for g in reversed(G) if g["tc"] == tcn and g["site"] == "chesscom" and g["my_elo"]), None)
        for tcn in ("10 dk", "5 dk")}
# kazanır durumdayken kaybedilen: hamlemden sonra kazanma şansım en az bir kez %75'e çıktı, yine de kaybettim
by_game = collections.defaultdict(list)
for m in M:
    by_game[m["g"]].append(m)
won_lost = sum(1 for g in losses if any(wp(m["after"]) >= 75 for m in by_game[g["idx"]]))
AY = "Ocak Şubat Mart Nisan Mayıs Haziran Temmuz Ağustos Eylül Ekim Kasım Aralık".split()
month = lambda d: f"{AY[int(d[5:7]) - 1]} {d[:4]}"
num = lambda x: f"{x:.1f}".replace(".", ",")
facts = {
    "n": n, "w": w, "l": l, "d": d, "blunders": len(blunders), "bl_per_game": round(len(blunders) / n, 1),
    "def_share": pct(len(def_bl), len(def_bl) + len(att_bl)), "att": len(att_bl), "def": len(def_bl),
    "decisive_def_share": pct(decisive_def, len(losses)), "losses": len(losses), "lc": dict(lc),
    "med_bl": round(med_bl), "med_all": round(med_all), "fast_bl": pct(cb["<3 sn"] + cb["3–10 sn"], len(timed_bl)),
    "fast_all": pct(ca["<3 sn"] + ca["3–10 sn"], len(timed_all)), "phase": dict(pc), "last": last,
    "first_date": G[0]["date"], "last_date": G[-1]["date"], "tc": dict(collections.Counter(g["tc"] for g in G)),
    "open_rows": open_rows, "won_lost": won_lost,
    "by_site": dict(collections.Counter(g["site"] for g in G)),
    "by_tc": {t: {"n": len(x), "score": round(100 * sum((g["outcome"] == "win") + 0.5 * (g["outcome"] == "draw") for g in x) / len(x)),
                  "bl": round(sum(g["blunders"] for g in x) / len(x), 2)}
              for t in ("5 dk", "10 dk") for x in [[g for g in G if g["tc"] == t]]},
}
json.dump(facts, open("data/facts.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)

# narrative.json'daki {yer_tutucu}'lar her build'de güncel rakamla doldurulur (otomatik güncellemede metin eskimesin)
peak10 = max(((g["my_elo"], g["date"]) for g in G if g["site"] == "chesscom" and g["tc"] == "10 dk" and g["my_elo"]), default=None)
lc_att = sum(v for k, v in lc.items() if k in ATTACK)
PH = {
    "n": n, "n_chesscom": facts["by_site"].get("chesscom", 0), "n_lichess": facts["by_site"].get("lichess", 0),
    "first_month": month(G[0]["date"]), "last_month": month(G[-1]["date"]),
    "losses": len(losses), "def_losses": decisive_def, "def_loss_share": pct(decisive_def, len(losses)),
    "att_losses": lc_att, "won_lost": won_lost, "blunders": len(blunders), "bl_per_game": num(len(blunders) / n),
    "last10": last["10 dk"] or "–", "last5": last["5 dk"] or "–", "med_bl": round(med_bl), "med_all": round(med_all),
    "n_puzzles": len(PZ),
    "peak10": peak10[0] if peak10 else "–", "peak10_month": month(peak10[1]) if peak10 else "",
    "bl_first": num(sum(g["blunders"] for g in G[:150]) / max(1, len(G[:150]))),
    "bl_last": num(sum(g["blunders"] for g in G[-100:]) / max(1, len(G[-100:]))),
}


def fill(x):
    if isinstance(x, str):
        return re.sub(r"\{(\w+)\}", lambda m: str(PH[m.group(1)]) if m.group(1) in PH else m.group(0), x)
    if isinstance(x, list):
        return [fill(v) for v in x]
    if isinstance(x, dict):
        return {k: fill(v) for k, v in x.items()}
    return x


NARR = fill(NARR)

stats = {
    "title": NARR["title"], "lede": NARR["lede"], "figs": NARR["figs"],
    "loss": {"title": NARR["loss_title"], "lede": NARR["loss_lede"], "rows": loss_rows},
    "time": {"title": NARR["time_title"], "lede": NARR["time_lede"], "rows": time_rows, "note": NARR["time_note"]},
    "phase": {"title": NARR["phase_title"], "lede": NARR["phase_lede"], "rows": phase_rows},
    "open": {"title": NARR["open_title"], "lede": NARR["open_lede"], "rows": open_rows},
    "plan": NARR["plan"], "method": NARR["method"], "ratingLede": NARR["rating_lede"],
    "rating": rating, "years": years,
}

# Chessground (lichess) inlined so index.html stays a single file that works offline.
CG = "vendor/chessground/"
cg_js = open(CG + "chessground.min.js", encoding="utf-8").read()
cg_js, n_exp = re.subn(r"export\s*\{\s*(\w+) as Chessground[^}]*\};?\s*$", r"window.Chessground=\1;", cg_js)
assert n_exp == 1, "chessground.min.js export biçimi değişmiş"
cg_js = "(()=>{" + cg_js + "})();"
cg_css = "\n".join(open(CG + f, encoding="utf-8").read()
                   for f in ("chessground.base.css", "chessground.brown.css", "chessground.cburnett.css"))

html = open("template.html", encoding="utf-8").read()
html = html.replace("/*__CG_CSS__*/", cg_css)
html = html.replace("/*__CG_JS__*/", cg_js.replace("</", "<\\/"))
_acc = load_accounts()
meta = {"n": n, "by_site": facts["by_site"], "last_date": G[-1]["date"],
        "accounts": {"chesscom": _acc["chesscom"], "lichess": _acc["lichess"]},
        "built": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}
# Tek maç modu için maç listesi (yeniden eskiye); incelemenin kendisi sunucudan (/api/oyun) gelir
games_list = [{"idx": g["idx"], "date": g["date"], "tc": g["tc"], "out": g["outcome"], "white": g["white"],
               "site": g["site"], "opp": g["black_name"] if g["white"] else g["white_name"], "opp_elo": g["opp_elo"],
               "opening": g["opening"], "bl": g["blunders"], "mi": g["mistakes"], "link": g["link"]} for g in reversed(G)]
html = html.replace("__DATA__", json.dumps({"stats": stats, "puzzles": PZ, "meta": meta, "games": games_list}, ensure_ascii=False).replace("</", "<\\/"))
OUT = os.environ.get("OUT_HTML", "index.html")
open(OUT, "w", encoding="utf-8").write(html)
print("ok", len(html) // 1024, "KB")
