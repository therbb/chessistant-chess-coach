# Chessistant Chess Coach: personal chess training from your own games

**Satranç Koçluk Defteri** ("chess coaching notebook") turns your own Chess.com and Lichess games into a personal training page. It analyzes every move with Stockfish, classifies *why* you lose games, and builds interactive exercises from the exact positions where you went wrong.

It's aimed at beginners (roughly under 1500 on Chess.com). The design principle is **simplicity**: you never have to read notation, and everything happens on the board.

> The interface is in Turkish. An English UI is on the roadmap.

![Overview: headline stats, exercise setup, mistake breakdown, rating chart, opening report](docs/screenshots/overview.png)

## Features

**Learn from your own mistakes**
- Pulls new games from **Chess.com and Lichess** with one button (incremental; variants and custom positions are skipped).
- Analyzes every move with **Stockfish** and classifies mistakes by win-percentage drop (Lichess formula): *missed the threat*, *left a piece hanging*, *fell for a tactic*, *missed a free piece / tactic / mate*, *positional*.
- Finds the **decisive mistake** in every lost game and explains the pattern behind your losses: what kind of mistake, at which game phase, and whether time pressure was really the cause.
- Rating chart per site and time control, plus an **opening report card** (games, W–D–L, score, typical engine evaluation at move 10).

**Exercises built from your games**
- Three exercise types: **See the threat**, **Blunder check** (look before you move) and **Punish the mistake**. There's also a mixed mode where the type stays hidden, just like in a real game.
- Choose by count (3/5/10) or by time (5/10/15 min), and save setups as presets (e.g. "pre-game warm-up").
- **Spaced repetition**: positions you got wrong come back more often.
- **Multi-move solutions**: the opponent's reply is played automatically and the next move is asked when the line requires it.
- After each position you can explore it freely with **live Stockfish analysis**.
- **Focus mode** (press `F`), a resizable board, keyboard shortcuts, and a mobile-friendly layout.

| Exercise (focus mode) | Mobile |
|---|---|
| ![Exercise](docs/screenshots/exercise.png) | <img src="docs/screenshots/mobile.png" width="260" alt="Mobile"> |

**Single-game review**
- Evaluation bar and clickable evaluation graph, with moves annotated `!!` `!` `?!` `?` `??`, accuracy per side, the better move drawn as an arrow, live engine lines, and free variations on the board.
- "Fix my mistakes" turns every `?`/`??` move in a game into an exercise.

![Game review with live Stockfish](docs/screenshots/review.png)

## How it works

```
update.py               full pipeline (the "Yeni oyunları çek" / "fetch new games" button runs this)
  fetch_games.py   ->   data/games.pgn          new games from Chess.com + Lichess, appended
  analyze.py       ->   data/analysis.jsonl     Stockfish eval of every move (only new games)
  classify.py      ->   data/moves.json, data/games_summary.json   mistake labels and categories
  puzzles.py       ->   data/puzzles.json       exercise positions; every legal move pre-evaluated
  build_page.py    ->   index.html              single self-contained page (template + data + stats)
server.py               small HTTP API: fetch/update, game review, live analysis, move checking
```

The page is a **single static HTML file** with the board ([chessground](https://github.com/lichess-org/chessground), the Lichess board) embedded, so it opens from disk. Legal moves come pre-computed from the data, so the browser needs no chess engine. Features that need an engine (single-game review, live analysis) talk to `server.py`.

## Tech stack

Python · [python-chess](https://python-chess.readthedocs.io/) · Stockfish (UCI) · vanilla JavaScript/HTML/CSS · chessground · Playwright (end-to-end tests) · Docker + Caddy (optional self-hosting)

## Getting started

Requirements: Python 3.10+ and [Stockfish](https://stockfishchess.org/download/).

```bash
git clone https://github.com/therbb/chessistant-chess-coach.git
cd chessistant-chess-coach
pip install -r requirements.txt
```

Point the tools to Stockfish if it isn't on your `PATH`:

```bash
export STOCKFISH_PATH=/path/to/stockfish          # Windows: set STOCKFISH_PATH=C:\tools\stockfish\stockfish.exe
```

**Just look at it:** the repo includes demo data (the author's own games), so you can open `index.html` directly in a browser. Exercises work from disk.

**Run it with the API** (needed for single-game review and live analysis):

```bash
python serve_local.py       # serves the page + API on a local port and prints the URL
```

In production, `server.py` runs the API alone (port 8801) behind a web server that serves `index.html`. See `sunucu/`.

**Use your own games:** enter your Chess.com and/or Lichess username in the boxes at the top of the page and press **"Yeni oyunları çek"** (fetch new games), or run the pipeline from the command line:

```bash
python update.py
```

The first run analyzes all your games, so it takes a while. After that, only new games are analyzed.

### Self-hosting (optional)

`sunucu/` contains a Dockerfile and a docker-compose file for the update service (Python + Stockfish). `deploy.py` builds and tests the page, then uploads it and the service code to your own server over SSH. Configure it via `.env` (see `.env.example`).

## Tests

```bash
python build_page.py && python interact.py
```

`interact.py` is a Playwright end-to-end suite. For every exercise position it plays the correct move (click-click) and a wrong move (drag-and-drop). It also covers mixed and hidden-type mode, timed mode, presets, multi-move solutions, single-game review with the live engine, focus mode at several viewport sizes, board resizing, the 390 px mobile layout, and page errors. `python readme_shots.py` regenerates the screenshots above.

## License

[GPL-3.0](LICENSE). The embedded board, [chessground](https://github.com/lichess-org/chessground), is GPL-3.0 (see `vendor/chessground/LICENSE`).
