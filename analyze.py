"""Analyze every position of every game with Stockfish. Output: data/analysis.jsonl

Artımlı: analysis.jsonl'de olmayan oyunları analiz edip dosyanın sonuna ekler.
idx = oyunun data/games.pgn içindeki sırası (fetch_games.py hep sona ekler, sıra bozulmaz).
"""
import json
import os
import re
import sys
from multiprocessing import Pool

import chess
import chess.engine
import chess.pgn

from config import MY_NAMES
from fetch_games import split_games

STOCKFISH = os.environ.get("STOCKFISH_PATH", "stockfish")
PROCS = int(os.environ.get("ANALYZE_PROCS", "2"))
NODES = 50000
CLK = re.compile(r"\[%clk (\d+):(\d+):(\d+(?:\.\d+)?)\]")

engine = None


def init():
    global engine
    engine = chess.engine.SimpleEngine.popen_uci(STOCKFISH)
    engine.configure({"Threads": 1, "Hash": 64})


def score_to_cp(pov):
    s = pov.white()
    if s.is_mate():
        m = s.mate()
        return (100000 - abs(m)) * (1 if m > 0 else -1), m
    return s.score(), None


def analyse_game(args):
    idx, pgn_text = args
    import io
    g = chess.pgn.read_game(io.StringIO(pgn_text))
    h = g.headers
    me_white = h["White"].lower() in MY_NAMES
    board = g.board()
    moves = []
    node = g
    while node.variations:
        nxt = node.variations[0]
        mv = nxt.move
        fen = board.fen()
        info = engine.analyse(board, chess.engine.Limit(nodes=NODES))
        cp, mate = score_to_cp(info["score"])
        pv = [m.uci() for m in info.get("pv", [])[:8]]
        clk = None
        mm = CLK.search(nxt.comment or "")
        if mm:
            clk = int(mm.group(1)) * 3600 + int(mm.group(2)) * 60 + float(mm.group(3))
        moves.append({
            "fen": fen, "san": board.san(mv), "uci": mv.uci(),
            "cp": cp, "mate": mate, "pv": pv, "clk": clk,
            "white": board.turn == chess.WHITE,
        })
        board.push(mv)
        node = nxt
    # final position eval
    if board.is_game_over():
        o = board.outcome()
        fcp = 0 if o.winner is None else (100000 if o.winner else -100000)
        fm = None
    else:
        info = engine.analyse(board, chess.engine.Limit(nodes=NODES))
        fcp, fm = score_to_cp(info["score"])
    return {
        "idx": idx,
        "headers": dict(h),
        "me_white": me_white,
        "moves": moves,
        "final_fen": board.fen(),
        "final_cp": fcp,
        "final_mate": fm,
    }


def done_ids(path="data/analysis.jsonl"):
    """Analizi bitmiş idx'ler. Yarım kalmış son satır varsa (kesinti) dosyayı temizler."""
    if not os.path.exists(path):
        return set()
    good, bad = [], False
    for line in open(path, encoding="utf-8"):
        try:
            good.append((json.loads(line)["idx"], line if line.endswith("\n") else line + "\n"))
        except (ValueError, KeyError):
            bad = True
    if bad:
        with open(path, "w", encoding="utf-8") as f:
            f.writelines(l for _, l in good)
    return {i for i, _ in good}


def main(log=print):
    parts = split_games(open("data/games.pgn", encoding="utf-8").read())
    have = done_ids()
    jobs = [(i, p) for i, p in enumerate(parts) if i not in have]
    if not jobs:
        log("Analiz edilecek yeni oyun yok.")
        return 0
    done = 0
    log(f"{len(jobs)} yeni oyun analiz ediliyor…")
    with Pool(min(PROCS, len(jobs)), initializer=init) as pool, open("data/analysis.jsonl", "a", encoding="utf-8") as out:
        for res in pool.imap_unordered(analyse_game, jobs, chunksize=1):
            out.write(json.dumps(res) + "\n")
            out.flush()
            done += 1
            log(f"Analiz: {done}/{len(jobs)} oyun")
    return len(jobs)


if __name__ == "__main__":
    main()
