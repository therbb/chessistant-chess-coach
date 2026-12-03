"""Pick training positions from my own games and evaluate every legal move. Output: data/puzzles.json"""
import hashlib
import json
import math

import os

import chess
import chess.engine

STOCKFISH = os.environ.get("STOCKFISH_PATH", "stockfish")

from classify import wp, mat_diff, after_line, TR_PIECE, VAL

DEF = {"taşını korumasız kareye koydu": "check",
       "rakibin tehdidini görmedi": "threat", "rakibin taktiğine düştü": "threat", "mat tehdidini görmedi": "threat",
       "bedava taşı almadı": "punish", "taktik fırsatı kaçırdı": "punish", "matı kaçırdı": "punish"}
PER_GROUP = 7
try:
    LEGACY = json.load(open("data/legacy_ids.json", encoding="utf-8"))
except FileNotFoundError:
    LEGACY = {}
CANDS = 16
# Çok hamleli çözüm: doğru hamle + rakibin cevabından sonra sıradaki hamle de sorulur, eğer
#   - en iyi hamleyle kazanma yüzdesi en az CONT_MIN_WP,
#   - en fazla 2 iyi hamle var (üçüncü en iyi en az 10 geride; yoksa "bul" denecek bir hamle yok) ve
#   - sıradaki hamle "tek iyi hamle" (ikinci en iyi en az CONT_GAP geride) ya da taktiğin malzeme kazancı
#     henüz alınmadı (en iyi devamda en az CONT_MAT puan daha var).
# MAX_STEPS: ilk hamleden sonra en fazla kaç hamle daha. review.try_move da aynı kuralı kullanır.
CONT_GAP, CONT_MIN_WP, CONT_MAT, MAX_STEPS = 12, 50, 2, 2


def keep_going(board, wps, line):
    """Devam adımı sorulsun mu? wps: en iyi hamlelerin kazanma yüzdeleri (büyükten küçüğe, en az ilk 3),
    line: board'dan en iyi devam (uci listesi, ilk hamle benim)."""
    w1 = wps[0]
    if w1 < CONT_MIN_WP or (len(wps) > 2 and w1 - wps[2] <= 10):
        return False
    if len(wps) < 2 or w1 - wps[1] >= CONT_GAP:
        return True
    gain = mat_diff(after_line(board.fen(), line, 3), board.turn) - mat_diff(board, board.turn)
    return gain >= CONT_MAT


def desc(board, uci):
    mv = chess.Move.from_uci(uci)
    p = board.piece_at(mv.from_square)
    name = TR_PIECE[p.piece_type].capitalize()
    s = f"{name} {chess.square_name(mv.from_square)}→{chess.square_name(mv.to_square)}"
    cap = board.piece_at(mv.to_square)
    if board.is_en_passant(mv):
        s += " (piyon alır)"
    elif cap:
        s += f" ({TR_PIECE[cap.piece_type]} alır)"
    if mv.promotion:
        s += " (vezir çıkar)"
    b2 = board.copy(); b2.push(mv)
    if b2.is_checkmate():
        s += ", mat!"
    elif b2.is_check():
        s += ", şah"
    return s


def line_desc(fen, ucis, n):
    b = chess.Board(fen)
    out = []
    for u in ucis[:n]:
        try:
            out.append(desc(b, u)); b.push_uci(u)
        except Exception:
            break
    return out


CACHE = "data/puzzle_evals.json"


def evaluate(eng, board, me):
    """Her yasal hamleden sonraki pozisyonu değerlendir: {uci: {cp, reply}} (me açısından)."""
    evals = {}
    for mv in board.legal_moves:
        b2 = board.copy(); b2.push(mv)
        if b2.is_checkmate():
            evals[mv.uci()] = {"cp": 100000, "reply": []}; continue
        if b2.is_game_over():
            evals[mv.uci()] = {"cp": 0, "reply": []}; continue
        info = eng.analyse(b2, chess.engine.Limit(nodes=60000))
        cp = info["score"].pov(me).score(mate_score=100000)
        evals[mv.uci()] = {"cp": cp, "reply": [x.uci() for x in info.get("pv", [])[:6]]}
    return evals


def move_list(board, evals, ok, me):
    out = []
    for u, e in evals.items():
        b2 = board.copy(); b2.push_uci(u)
        end = after_line(b2.fen(), e["reply"], 4)
        out.append({"u": u, "cp": e["cp"], "ok": u in ok, "reply": e["reply"][:4],
                    "reply_txt": line_desc(b2.fen(), e["reply"], 3), "txt": desc(board, u),
                    "mat": mat_diff(end, me) - mat_diff(board, me)})
    return out


def continuation(eng, board, best, evals, me, cache, fresh):
    """En iyi hamle yolunda devam adımları: [{last, last_txt, fen, moves, best, best_txt, best_line_txt}]."""
    steps, b = [], board.copy()
    for _ in range(MAX_STEPS):
        rep = evals[best]["reply"]
        if not rep:
            break
        b.push_uci(best)
        before_rep = b.copy()
        b.push_uci(rep[0])
        if b.is_game_over():
            break
        fen = b.fen()
        ev = cache.get(fen) or evaluate(eng, b, me)
        fresh[fen] = ev
        ranked = sorted(ev, key=lambda u: -ev[u]["cp"])
        w1 = wp(ev[ranked[0]]["cp"])
        if len(ranked) < 2 or not keep_going(b, [wp(ev[u]["cp"]) for u in ranked[:3]], [ranked[0]] + ev[ranked[0]]["reply"]):
            break
        best, evals = ranked[0], ev
        ok = [u for u in ev if w1 - wp(ev[u]["cp"]) <= 10]
        steps.append({"last": rep[0], "last_txt": desc(before_rep, rep[0]), "fen": fen,
                      "moves": move_list(b, ev, ok, me), "best": best, "best_txt": desc(b, best),
                      "best_line_txt": line_desc(fen, [best] + ev[best]["reply"], 4)})
    return steps


def main():
    moves = json.load(open("data/moves.json", encoding="utf-8"))
    games = {g["idx"]: g for g in json.load(open("data/games_summary.json", encoding="utf-8"))["games"]}
    raw = {}
    for l in open("data/analysis.jsonl", encoding="utf-8"):
        g = json.loads(l); raw[g["idx"]] = g
    cands = []
    for m in moves:
        if m["kind"] != "blunder" or m["cat"] not in DEF:
            continue
        if not (-250 <= m["before"] <= 900):
            continue
        if m["move_no"] < 4:
            continue
        cands.append(m)
    # newest games first, then the biggest swings
    order = sorted(games.values(), key=lambda g: (g["date"] or ""), reverse=True)
    rank = {g["idx"]: r for r, g in enumerate(order)}
    cands.sort(key=lambda m: (rank[m["g"]], -m["drop"]))
    picked, used_games = {"threat": [], "check": [], "punish": []}, set()
    for m in cands:
        grp = DEF[m["cat"]]
        if len(picked[grp]) >= CANDS or m["g"] in used_games:
            continue
        picked[grp].append(m); used_games.add(m["g"])
    eng = chess.engine.SimpleEngine.popen_uci(STOCKFISH)
    eng.configure({"Threads": 2, "Hash": 128})
    try:
        cache = json.load(open(CACHE, encoding="utf-8"))
    except (OSError, ValueError):
        cache = {}
    fresh = {}
    out = []
    for grp in ("threat", "check", "punish"):
        for m in picked[grp]:
            g = games[m["g"]]; rg = raw[m["g"]]
            board = chess.Board(m["fen"])
            me = board.turn
            if m["fen"] in cache:  # aynı pozisyon önceki çalıştırmada değerlendirildi
                evals = cache[m["fen"]]
                fresh[m["fen"]] = evals
            else:
                evals = evaluate(eng, board, me)
                fresh[m["fen"]] = evals
            best_uci = max(evals, key=lambda u: evals[u]["cp"])
            best_wp = wp(evals[best_uci]["cp"])
            tol = 6 if grp == "punish" else 10
            ok = [u for u, e in evals.items() if best_wp - wp(e["cp"]) <= tol]
            mv_list = move_list(board, evals, ok, me)
            prev = rg["moves"][m["i"] - 1] if m["i"] > 0 else None
            played = next(x for x in mv_list if x["u"] == m["uci"])
            out.append({
                "id": f"{grp}-{len([o for o in out if o['group'] == grp]) + 1}",
                "group": grp, "cat": m["cat"], "fen": m["fen"], "white": me == chess.WHITE, "g": m["g"], "i": m["i"],
                "last": prev["uci"] if prev else None,
                "last_txt": desc(chess.Board(prev["fen"]), prev["uci"]) if prev else None,
                "played": m["uci"], "played_txt": played["txt"], "played_reply_txt": played["reply_txt"],
                "played_mat": played["mat"],
                "best": best_uci, "best_txt": desc(board, best_uci),
                "best_line_txt": line_desc(m["fen"], [best_uci] + evals[best_uci]["reply"], 4),
                "moves": mv_list, "date": g["date"], "tc": g["tc"], "link": g["link"],
                "opp": g["black_name"] if g["white"] else g["white_name"], "opp_elo": g["opp_elo"],
                "move_no": m["move_no"], "spent": m["spent"],
                "before": m["before"], "after": m["after"],
            })
            out[-1]["n_ok"] = len(ok)
            out[-1]["best_mat"] = next(x["mat"] for x in mv_list if x["u"] == best_uci)
            out[-1]["best_cp"] = evals[best_uci]["cp"]
            out[-1]["_evals"] = evals
    final = []
    for grp in ("threat", "check", "punish"):
        items = [o for o in out if o["group"] == grp]
        if grp == "punish":
            items = [o for o in items if o["best_mat"] >= 2 or o["best_cp"] >= 90000]
        items = [o for o in items if o["played"] not in [x["u"] for x in o["moves"] if x["ok"]]]
        good = [o for o in items if 1 <= o["n_ok"] <= 5]
        rest = [o for o in items if o not in good]
        chosen = (good + rest)[:PER_GROUP]
        chosen.sort(key=lambda o: o["date"], reverse=True)
        for k, o in enumerate(chosen):
            # kalıcı kimlik: yeni oyunlar gelip sıra değişince ilerleme (localStorage) kaymasın
            o["id"] = f"{grp}-" + hashlib.sha1((o["fen"] + o["played"]).encode()).hexdigest()[:8]
            if o["id"] in LEGACY:
                o["legacy"] = LEGACY[o["id"]]  # eski "threat-1" biçimli kimlik, tarayıcıdaki ilerlemeyi taşımak için
            b = chess.Board(o["fen"])
            o["steps"] = continuation(eng, b, o["best"], o["_evals"], b.turn, cache, fresh)
            print(o["id"], o["cat"], o["played_txt"], "| best", o["best_txt"], "| ok", o["n_ok"],
                  "| adım", 1 + len(o["steps"]), o["date"])
        final += chosen
    eng.quit()
    json.dump(fresh, open(CACHE, "w", encoding="utf-8"))  # sadece bu sefer aday olanlar, dosya büyümesin
    for o in out:
        o.pop("_evals", None)
    out = final
    json.dump(out, open("data/puzzles.json", "w", encoding="utf-8"), ensure_ascii=False)


if __name__ == "__main__":
    main()
