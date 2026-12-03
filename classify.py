"""Turn raw engine evals into per-move labels and summary stats. Output: data/games_summary.json, data/moves.json"""
import collections
import json
import math
import re
import sys

import chess

from config import site_of

VAL = {chess.PAWN: 1, chess.KNIGHT: 3, chess.BISHOP: 3, chess.ROOK: 5, chess.QUEEN: 9, chess.KING: 0}
TR_PIECE = {chess.PAWN: "piyon", chess.KNIGHT: "at", chess.BISHOP: "fil", chess.ROOK: "kale",
            chess.QUEEN: "vezir", chess.KING: "şah"}


def wp(cp):
    cp = max(-10000, min(10000, cp))
    return 50 + 50 * (2 / (1 + math.exp(-0.00368208 * cp)) - 1)


def material(board, color):
    return sum(VAL[p.piece_type] for p in board.piece_map().values() if p.color == color)


def mat_diff(board, color):
    return material(board, color) - material(board, not color)


def after_line(fen, ucis, n):
    b = chess.Board(fen)
    for u in ucis[:n]:
        try:
            b.push_uci(u)
        except Exception:
            break
    return b


def is_endgame(board):
    nonpawn = sum(VAL[p.piece_type] for p in board.piece_map().values()
                  if p.piece_type not in (chess.PAWN, chess.KING))
    return nonpawn <= 26  # roughly: queens off or few pieces left


def hanging_before(board, sq, me):
    """Was my piece on sq already attacked and insufficiently defended (opponent to move hypothetically)?"""
    p = board.piece_at(sq)
    if not p or p.color != me:
        return False
    attackers = board.attackers(not me, sq)
    if not attackers:
        return False
    defenders = board.attackers(me, sq)
    min_att = min(VAL[board.piece_at(a).piece_type] or 100 for a in attackers)
    return (not defenders) or min_att < VAL[p.piece_type]


def time_control_label(tc):
    base = tc.split("+")[0]
    if "/" in base or not base.isdigit():  # Chess.com günlük "1/86400", Lichess yazışmalı "-"
        return "daily"
    b = int(base)
    return {300: "5 dk", 600: "10 dk", 180: "3 dk", 900: "15 dk"}.get(b, f"{b//60} dk")


def elo(v):
    """Lichess'te puansız rakip '?' olabiliyor."""
    return int(v) if str(v).isdigit() else None


def opening_name(h):
    """Chess.com: ECOUrl'den ('Caro-Kann-Defense-Advance...'), Lichess: Opening başlığından
    ('Caro-Kann Defense: Advance Variation'). İkisi de 'Caro Kann Defense Advance Variation' olur."""
    if h.get("ECOUrl"):
        return h["ECOUrl"].rsplit("/", 1)[-1].replace("-", " ")
    return re.sub(r"\s+", " ", re.sub(r"[-:,'.]", " ", h.get("Opening", ""))).replace(" s ", "s ").strip()


def main():
    games = [json.loads(l) for l in open("data/analysis.jsonl", encoding="utf-8")]
    games.sort(key=lambda g: (g["headers"].get("UTCDate", ""), g["headers"].get("UTCTime", "")))
    all_moves = []
    game_rows = []
    for g in games:
        h = g["headers"]
        me = chess.WHITE if g["me_white"] else chess.BLACK
        sign = 1 if g["me_white"] else -1
        mv = g["moves"]
        tc = h.get("TimeControl", "")
        inc = int(tc.split("+")[1]) if "+" in tc else 0
        base = int(tc.split("+")[0]) if tc.split("+")[0].isdigit() else None
        evals = [m["cp"] for m in mv] + [g["final_cp"]]
        res = h["Result"]
        outcome = "draw" if res == "1/2-1/2" else ("win" if (res == "1-0") == g["me_white"] else "loss")
        my_elo = elo(h["WhiteElo"] if g["me_white"] else h["BlackElo"])
        opp_elo = elo(h["BlackElo"] if g["me_white"] else h["WhiteElo"])
        prev_clk = base
        labels = []
        for i, m in enumerate(mv):
            if m["white"] != g["me_white"]:
                continue
            before = sign * evals[i]
            after = sign * evals[i + 1]
            drop = wp(before) - wp(after)
            spent = None
            if m["clk"] is not None and prev_clk is not None:
                spent = max(0.0, prev_clk - m["clk"] + inc)
            if m["clk"] is not None:
                prev_clk = m["clk"]
            board = chess.Board(m["fen"])
            move = chess.Move.from_uci(m["uci"])
            fullmove = board.fullmove_number
            phase = "açılış" if fullmove <= 10 else ("oyun sonu" if is_endgame(board) else "orta oyun")
            row = {"g": g["idx"], "i": i, "move_no": fullmove, "san": m["san"], "uci": m["uci"],
                   "fen": m["fen"], "before": before, "after": after, "drop": round(drop, 1),
                   "spent": spent, "clk": m["clk"], "phase": phase, "best": m["pv"][0] if m["pv"] else None,
                   "best_pv": m["pv"], "cat": None, "detail": None}
            if drop >= 20 and wp(after) < 85:
                kind = "blunder"
            elif drop >= 10 and wp(after) < 90:
                kind = "mistake"
            else:
                kind = None
            row["kind"] = kind
            if kind:
                nxt = mv[i + 1] if i + 1 < len(mv) else None
                b_after = board.copy()
                b_after.push(move)
                opp_pv = nxt["pv"] if nxt else []
                # material outcome of opponent's best line
                gained_by_opp = 0
                if opp_pv:
                    line_end = after_line(b_after.fen(), opp_pv, 6)
                    gained_by_opp = mat_diff(b_after, me) - mat_diff(line_end, me)
                opp_mate = nxt is not None and nxt["mate"] is not None and (sign * nxt["cp"]) < 0
                # what my best move would have gained
                my_gain = 0
                if m["pv"]:
                    best_end = after_line(m["fen"], m["pv"], 5)
                    my_gain = mat_diff(best_end, me) - mat_diff(board, me)
                played_line_end = after_line(m["fen"], [m["uci"]] + opp_pv, 5)
                played_gain = mat_diff(played_line_end, me) - mat_diff(board, me)
                cat, detail = "diğer", None
                if opp_mate and abs(nxt["mate"]) <= 4:
                    # was there a mate threat already before my move?
                    cat = "mat tehdidini görmedi"
                elif gained_by_opp >= 2 and opp_pv:
                    tgt = chess.Move.from_uci(opp_pv[0]).to_square
                    cap = b_after.piece_at(tgt)
                    first_is_capture = b_after.is_capture(chess.Move.from_uci(opp_pv[0]))
                    if first_is_capture and tgt == move.to_square:
                        cat = "taşını korumasız kareye koydu"
                    elif first_is_capture and cap and hanging_before(board, tgt, me):
                        cat = "rakibin tehdidini görmedi"
                    else:
                        # threat could be a fork/check that wins material
                        cat = "rakibin taktiğine düştü"
                    detail = {"lost": gained_by_opp}
                elif my_gain - played_gain >= 2:
                    best_mv = chess.Move.from_uci(m["pv"][0])
                    if board.is_capture(best_mv) and hanging_before(board, best_mv.to_square, not me):
                        cat = "bedava taşı almadı"
                    else:
                        cat = "taktik fırsatı kaçırdı"
                    detail = {"missed": my_gain - played_gain}
                elif m["mate"] is not None and sign * m["cp"] > 0 and m["mate"] and abs(m["mate"]) <= 4:
                    cat = "matı kaçırdı"
                elif opp_pv and (b_after.gives_check(chess.Move.from_uci(opp_pv[0])) or b_after.is_capture(chess.Move.from_uci(opp_pv[0]))) and before - after >= 250:
                    cat = "rakibin taktiğine düştü"
                else:
                    cat = "pozisyonel / plansız hamle"
                row["cat"], row["detail"] = cat, detail
                row["opp_reply"] = opp_pv[:6]
            labels.append(row)
            all_moves.append(row)
        # decisive moment in losses: last move where my win% went from >=35 to <=20 and never recovered
        decisive = None
        my_wps = [(r, wp(r["after"])) for r in labels]
        if outcome == "loss":
            for j, (r, w) in enumerate(my_wps):
                if r["kind"] and wp(r["before"]) >= 35 and w <= 25 and all(x <= 40 for _, x in my_wps[j:]):
                    decisive = r
                    break
        term = h.get("Termination", "")
        game_rows.append({
            "idx": g["idx"], "date": h.get("UTCDate"), "tc": time_control_label(tc), "outcome": outcome,
            "my_elo": my_elo, "opp_elo": opp_elo, "white": g["me_white"], "site": site_of(h),
            "opening": opening_name(h),
            "eco": h.get("ECO"), "link": h.get("Link") or h.get("Site"), "term": term,
            "on_time": "on time" in term or term == "Time forfeit", "n_moves": len(labels),
            "blunders": sum(1 for r in labels if r["kind"] == "blunder"),
            "mistakes": sum(1 for r in labels if r["kind"] == "mistake"),
            "decisive": {k: decisive[k] for k in ("i", "cat", "move_no", "san", "phase", "spent")} if decisive else None,
            "white_name": h["White"], "black_name": h["Black"],
        })
    json.dump({"games": game_rows}, open("data/games_summary.json", "w", encoding="utf-8"), ensure_ascii=False)
    json.dump(all_moves, open("data/moves.json", "w", encoding="utf-8"), ensure_ascii=False)
    print(len(game_rows), "games", len(all_moves), "my moves")


if __name__ == "__main__":
    main()
