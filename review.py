"""Tek maç incelemesi ve canlı Stockfish analizi (server.py bunu kullanır).

    game(idx)              -> maçın her hamlesi: değerlendirme, en iyi hamle, işaret (!!, !, ★, ✓, ?!, ?, ??),
                              yasal hamleler, Türkçe açıklamalar, iki tarafın doğruluk yüzdesi.
                              "Harika (!)" için ikinci en iyi hamle gerekir; bu, ilk açılışta motorla hesaplanıp
                              data/review/<idx>.json'a yazılır, sonra anında gelir.
    analyse(fen, moves, n) -> pozisyon (+ üstüne oynanan hamleler) için yasal hamleler ve n en iyi devam.
    try_move(fen, uci, best, tol) -> egzersizde oynanan hamleyi en iyi hamleyle aynı aramada karşılaştırır.

Komut satırı: python review.py [N]  -> son N maçın (varsayılan 10) incelemesini önceden hesaplar.
"""
import json
import math
import os
import sys
import threading
from pathlib import Path

import chess
import chess.engine

from classify import wp, mat_diff, after_line
from puzzles import desc, line_desc, keep_going, MAX_STEPS

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
CACHE = DATA / "review"
STOCKFISH = os.environ.get("STOCKFISH_PATH", "stockfish")
REVIEW_V = 1  # işaret kuralları değişince artır, önbellek yenilensin
LIVE_TIME = 0.5  # canlı analizde pozisyon başına saniye
TRY_TIME = 0.6   # egzersiz hamlesi kontrolünde

DEF = {"taşını korumasız kareye koydu": "check",
       "rakibin tehdidini görmedi": "threat", "rakibin taktiğine düştü": "threat", "mat tehdidini görmedi": "threat",
       "bedava taşı almadı": "punish", "taktik fırsatı kaçırdı": "punish", "matı kaçırdı": "punish"}

# ---------------------------------------------------------------- veri (dosya değişince yeniden okunur)
_data = {"mtime": None, "games": {}, "cats": {}}
_dlock = threading.Lock()


def _load():
    files = [DATA / "analysis.jsonl", DATA / "moves.json"]
    mt = tuple(f.stat().st_mtime if f.exists() else 0 for f in files)
    with _dlock:
        if _data["mtime"] == mt:
            return _data
        games = {}
        for line in open(files[0], encoding="utf-8"):
            g = json.loads(line)
            games[g["idx"]] = g
        cats = {}
        if files[1].exists():
            for m in json.load(open(files[1], encoding="utf-8")):
                if m.get("cat"):
                    cats[(m["g"], m["i"])] = m["cat"]
        _data.update(mtime=mt, games=games, cats=cats)
        return _data


# ---------------------------------------------------------------- motor (tek süreç, sırayla)
_eng = None
_elock = threading.Lock()
_latest = [0]


def _engine():
    global _eng
    if _eng is None:
        _eng = chess.engine.SimpleEngine.popen_uci(STOCKFISH)
        _eng.configure({"Threads": int(os.environ.get("LIVE_THREADS", "2")), "Hash": 64})
    return _eng


def _analyse(board, limit, **kw):
    global _eng
    try:
        return _engine().analyse(board, limit, **kw)
    except (chess.engine.EngineError, chess.engine.EngineTerminatedError, OSError):
        try:
            _eng and _eng.close()
        except Exception:
            pass
        _eng = None
        return _engine().analyse(board, limit, **kw)


def cp_of(score, pov):
    """(cp, mate) pov açısından; mat 100000'e yakın sayı olarak."""
    s = score.pov(pov)
    if s.is_mate():
        m = s.mate()
        return (100000 - abs(m)) * (1 if m > 0 else -1), m
    return s.score(), None


# ---------------------------------------------------------------- işaretler
CLS = {"!!": "Parlak hamle", "!": "Harika hamle", "best": "En iyi hamle", "good": "İyi hamle",
       "?!": "Eksik hamle", "?": "Hata", "??": "Büyük hata"}


def accuracy(drop):
    """Lichess'in hamle doğruluğu formülü (kazanma yüzdesi kaybından)."""
    return max(0.0, min(100.0, 103.1668 * math.exp(-0.04354 * max(0.0, drop)) - 3.1669))


def _second_gaps(g, cand):
    """Aday hamlelerde en iyi ile ikinci en iyi hamle arasındaki kazanma yüzdesi farkı (önbellekli)."""
    f = CACHE / f"{g['idx']}.json"
    try:
        c = json.loads(f.read_text(encoding="utf-8"))
        if c.get("v") == REVIEW_V and c.get("n") == len(g["moves"]):
            return {int(k): v for k, v in c["gap"].items()}
    except (OSError, ValueError):
        pass
    gap = {}
    with _elock:
        for i in cand:
            m = g["moves"][i]
            b = chess.Board(m["fen"])
            info = _analyse(b, chess.engine.Limit(nodes=60000), multipv=2)
            if len(info) < 2:
                continue
            w1 = wp(cp_of(info[0]["score"], b.turn)[0])
            w2 = wp(cp_of(info[1]["score"], b.turn)[0])
            gap[i] = round(w1 - w2, 1)
    CACHE.mkdir(exist_ok=True)
    tmp = f.with_suffix(".tmp")
    tmp.write_text(json.dumps({"v": REVIEW_V, "n": len(g["moves"]), "gap": gap}), encoding="utf-8")
    os.replace(tmp, f)
    return gap


def game(idx):
    d = _load()
    g = d["games"].get(idx)
    if g is None:
        return None
    mv = g["moves"]
    evals = [m["cp"] for m in mv] + [g["final_cp"]]
    mates = [m["mate"] for m in mv] + [g.get("final_mate")]
    n = len(mv)
    rows, cand = [], []
    for i, m in enumerate(mv):
        sign = 1 if m["white"] else -1
        wb, wa = wp(sign * evals[i]), wp(sign * evals[i + 1])
        drop = wb - wa
        b = chess.Board(m["fen"])
        best = m["pv"][0] if m["pv"] else None
        is_best = m["uci"] == best
        if drop >= 20 and wa < 85:
            cls = "??"
        elif drop >= 10 and wa < 90:
            cls = "?"
        elif drop >= 5 and wa < 95:
            cls = "?!"
        elif is_best or drop < 1:
            cls = "best"
            # Parlak: taş feda eden (rakibin en iyi cevabından sonra en az 2 puan eksik) ama en iyi olan hamle
            nxt_best = mv[i + 1]["pv"][0] if i + 1 < n and mv[i + 1]["pv"] else None
            if nxt_best and wb < 95 and wa >= 45:
                b2 = b.copy(); b2.push_uci(m["uci"])
                try:
                    rep = chess.Move.from_uci(nxt_best)
                    if b2.is_capture(rep):
                        b3 = b2.copy(); b3.push(rep)
                        if mat_diff(b3, b.turn) - mat_diff(b, b.turn) <= -2:
                            cls = "!!"
                except ValueError:
                    pass
            prev_to = mv[i - 1]["uci"][2:4] if i else None
            recapture = prev_to == m["uci"][2:4] and b.piece_at(chess.parse_square(prev_to)) is not None
            if cls == "best" and wb <= 92 and wa >= 40 and b.legal_moves.count() > 1 and not recapture:
                cand.append(i)  # "harika" adayı: ikinci en iyi hamleye bakılacak
        else:
            cls = "good"
        rows.append({"i": i, "w": m["white"], "san": m["san"], "u": m["uci"], "fen": m["fen"],
                     "cp": evals[i], "mate": mates[i], "cls": cls, "drop": round(drop, 1), "best": best,
                     "clk": m["clk"]})
    gaps = _second_gaps(g, cand) if cand else {}
    for i, gp in gaps.items():
        if gp >= 15 and rows[i]["cls"] == "best":
            rows[i]["cls"] = "!"

    h = g["headers"]
    tc = h.get("TimeControl", "")
    inc = int(tc.split("+")[1]) if "+" in tc else 0
    base = int(tc.split("+")[0]) if tc.split("+")[0].isdigit() else None
    prev = {True: base, False: base}
    acc = {True: [], False: []}
    for r, m in zip(rows, mv):
        b = chess.Board(m["fen"])
        r["txt"] = desc(b, m["uci"])
        r["legal"] = [x.uci() for x in b.legal_moves]
        if r["best"]:
            r["best_txt"] = desc(b, r["best"])
            r["line_txt"] = line_desc(m["fen"], m["pv"], 5)
        if m["clk"] is not None and prev[r["w"]] is not None:
            r["spent"] = round(max(0.0, prev[r["w"]] - m["clk"] + inc), 1)
        if m["clk"] is not None:
            prev[r["w"]] = m["clk"]
        acc[r["w"]].append(accuracy(max(0.0, r["drop"])))
        if r["w"] == g["me_white"]:
            r["me"] = True
            cat = d["cats"].get((idx, r["i"]))
            if cat:
                r["cat"] = cat
                r["grp"] = DEF.get(cat)
            if r["cls"] in ("?", "??"):
                # oyunda oynanan hamleden sonra rakibin en iyi devamı ve malzeme sonucu (egzersiz için)
                b2 = b.copy(); b2.push_uci(m["uci"])
                rep = mv[r["i"] + 1]["pv"] if r["i"] + 1 < n else []
                r["reply_txt"] = line_desc(b2.fen(), rep, 3)
                r["reply"] = rep[:4]
                r["pmat"] = mat_diff(after_line(b2.fen(), rep, 4), b.turn) - mat_diff(b, b.turn)
    end = chess.Board(mv[-1]["fen"]) if mv else chess.Board()
    if mv:
        end.push_uci(mv[-1]["uci"])
    counts = {}
    for r in rows:
        k = "me" if r.get("me") else "opp"
        counts.setdefault(k, {}).setdefault(r["cls"], 0)
        counts[k][r["cls"]] += 1
    mean = lambda xs: round(sum(xs) / len(xs)) if xs else None
    return {
        "idx": idx, "me_white": g["me_white"], "white": h.get("White"), "black": h.get("Black"),
        "white_elo": h.get("WhiteElo"), "black_elo": h.get("BlackElo"), "result": h.get("Result"),
        "term": h.get("Termination", ""), "date": h.get("UTCDate") or h.get("Date"), "link": h.get("Link") or h.get("Site"),
        "tc": tc, "plies": rows, "counts": counts,
        "acc": {"me": mean(acc[g["me_white"]]), "opp": mean(acc[not g["me_white"]])},
        "final": {"fen": end.fen(), "cp": evals[-1], "mate": mates[-1], "legal": [x.uci() for x in end.legal_moves]},
        "cls_names": CLS,
    }


# ---------------------------------------------------------------- canlı analiz
def analyse(fen, moves=(), multipv=3):
    """fen + moves sonrası pozisyon: yasal hamleler, oynanan hamlelerin açıklaması ve en iyi devamlar (beyaz açısından)."""
    b = chess.Board(fen)
    played = []
    for u in moves[:200]:
        mv = chess.Move.from_uci(u)
        if mv not in b.legal_moves:
            raise ValueError("yasal değil: " + u)
        played.append({"u": u, "san": b.san(mv), "txt": desc(b, u)})
        b.push(mv)
    out = {"fen": b.fen(), "turn": "white" if b.turn else "black", "check": b.is_check(),
           "played": played, "legal": [x.uci() for x in b.legal_moves], "lines": []}
    if b.is_game_over():
        o = b.outcome()
        out["over"] = "Mat!" if o.termination == chess.Termination.CHECKMATE else "Oyun bitti (berabere)."
        out["cp"] = 0 if o.winner is None else (100000 if o.winner else -100000)
        return out
    if multipv <= 0:
        return out
    me = _latest[0] = _latest[0] + 1
    with _elock:
        if me != _latest[0]:
            out["stale"] = True  # bu arada daha yeni bir istek geldi, eskisini hesaplama
            return out
        info = _analyse(b, chess.engine.Limit(time=LIVE_TIME), multipv=min(multipv, 5))
    for k, x in enumerate(info):
        cp, mate = cp_of(x["score"], chess.WHITE)
        pv = [m.uci() for m in x.get("pv", [])[:8]]
        out["lines"].append({"cp": cp, "mate": mate, "pv": pv, "txt": line_desc(b.fen(), pv, 4)})
        if k == 0:
            out["cp"], out["mate"], out["depth"] = cp, mate, x.get("depth")
    return out


def try_move(fen, uci, best=None, tol=10, moves=(), step=0):
    """Egzersiz: hamleyi en iyi hamleyle aynı aramada değerlendir. Dönen alanlar sayfadaki puzzles.json
    hamleleriyle aynı biçimde (u, ok, cp, mat, reply, reply_txt, txt). moves: fen'den bu yana oynanan hamleler
    (çok hamleli çözümde önceki adımlar), step: kaçıncı adım (0 = ilk hamle).
    Hamle doğruysa ve çözüm sürüyorsa (puzzles.keep_going) "next" de döner: rakibin cevabından sonraki adım."""
    b = chess.Board(fen)
    for u in moves[:20]:
        b.push_uci(u)
    me = b.turn
    mv = chess.Move.from_uci(uci)
    if mv not in b.legal_moves:
        raise ValueError("yasal değil")
    txt = desc(b, uci)
    b2 = b.copy(); b2.push(mv)
    if b2.is_checkmate():
        return {"u": uci, "ok": True, "cp": 100000, "mat": 0, "reply": [], "reply_txt": [], "txt": txt}
    roots = [mv]
    if best and best != uci:
        bm = chess.Move.from_uci(best)
        if bm in b.legal_moves:
            roots.append(bm)
    with _elock:
        info = _analyse(b, chess.engine.Limit(time=TRY_TIME), multipv=len(roots), root_moves=roots)
    res = {}
    for x in info:
        pv = x.get("pv", [])
        if pv:
            res[pv[0].uci()] = (cp_of(x["score"], me)[0], [m.uci() for m in pv[1:7]])
    cp, reply = res.get(uci, (None, []))
    if cp is None:  # beklenmedik: hamle tek başına değerlendirilsin
        with _elock:
            x = _analyse(b2, chess.engine.Limit(time=TRY_TIME))
        cp, reply = cp_of(x["score"], me)[0], [m.uci() for m in x.get("pv", [])[:6]]
    top = max([cp] + [v[0] for v in res.values()])
    ok = wp(top) - wp(cp) <= tol
    mat = mat_diff(after_line(b2.fen(), reply, 4), me) - mat_diff(b, me)
    out = {"u": uci, "ok": ok, "cp": cp, "mat": mat, "reply": reply[:4],
           "reply_txt": line_desc(b2.fen(), reply, 3), "txt": txt, "next": None}
    if ok and reply and step < MAX_STEPS:
        b3 = b2.copy(); b3.push_uci(reply[0])
        if not b3.is_game_over():
            with _elock:
                info = _analyse(b3, chess.engine.Limit(time=TRY_TIME), multipv=3)
            lines = [x for x in info if x.get("pv")]
            if len(lines) >= 2:
                line = [m.uci() for m in lines[0]["pv"][:7]]
                if keep_going(b3, [wp(cp_of(x["score"], me)[0]) for x in lines], line):
                    out["next"] = {"legal": [x.uci() for x in b3.legal_moves], "best": line[0],
                                   "best_txt": desc(b3, line[0]), "best_line_txt": line_desc(b3.fen(), line, 4)}
    return out


def warm(n=10):
    """Son n maçın "harika hamle" hesaplarını önceden yap (update.py yeni oyunlardan sonra çağırır)."""
    d = _load()
    key = lambda i: (d["games"][i]["headers"].get("UTCDate", ""), d["games"][i]["headers"].get("UTCTime", ""))
    for idx in sorted(d["games"], key=key)[-n:]:
        game(idx)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    try:
        warm(int(sys.argv[1]) if len(sys.argv) > 1 else 10)
        print("inceleme önbelleği hazır")
    finally:
        if _eng is not None:  # açık motor süreci Python'un kapanmasını engeller
            _eng.quit()
