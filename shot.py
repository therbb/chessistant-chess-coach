"""Masaüstü (1280px) ve mobil (390px) ekran görüntüsü alır. Kullanım: python shot.py [ön_ek]
Çıktılar shots/ klasörüne yazılır."""
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent
SHOTS = ROOT / "shots"
out = sys.argv[1] if len(sys.argv) > 1 else "shot"

SHOTS.mkdir(exist_ok=True)
with sync_playwright() as p:
    b = p.chromium.launch(channel="chrome")
    for w, name in ((1280, "desk"), (390, "mob")):
        pg = b.new_page(viewport={"width": w, "height": 900})
        errs = []
        pg.on("pageerror", lambda e: errs.append(str(e)))
        pg.on("console", lambda m: errs.append(m.text) if m.type == "error" else None)
        pg.goto((ROOT / "index.html").as_uri())
        pg.wait_for_timeout(800)
        pg.screenshot(path=str(SHOTS / f"{out}_{name}.png"), full_page=True)
        board = pg.locator("#calisma")
        board.scroll_into_view_if_needed()
        pg.click("#bHint"); pg.wait_for_timeout(200)
        board.screenshot(path=str(SHOTS / f"{out}_{name}_hint.png"))
        pg.click("#bGame"); pg.wait_for_timeout(700)
        board.screenshot(path=str(SHOTS / f"{out}_{name}_game.png"))
        sw = pg.evaluate("document.documentElement.scrollWidth")
        print(name, "yatay taşma:", sw > w, "| hatalar:", errs or "yok")
    b.close()
