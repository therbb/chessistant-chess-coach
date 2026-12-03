"""README ekran görüntülerini docs/screenshots/ altına alır (yerel sunucu + Playwright).
Kullanım: python readme_shots.py   (inceleme ekranındaki canlı motor için STOCKFISH_PATH gerekir)
"""
import sys

from playwright.sync_api import sync_playwright

from interact import ROOT, cur_p, serve, solve_line, start

OUT = ROOT / "docs" / "screenshots"


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    OUT.mkdir(parents=True, exist_ok=True)
    url = serve()
    with sync_playwright() as pw:
        b = pw.chromium.launch(channel="chrome")

        # 1) Genel görünüm: istatistikler + egzersiz kurma ekranı
        pg = b.new_page(viewport={"width": 1280, "height": 900}, device_scale_factor=1.25)
        pg.goto(url); pg.wait_for_selector("#cg cg-board piece", state="attached"); pg.wait_for_timeout(600)
        pg.screenshot(path=str(OUT / "overview.png"), full_page=True)

        # 2) Egzersiz (odak modu): doğru çözülmüş bir "Tehdidi gör" pozisyonu
        start(pg, "threat", "n5", True)
        pg.click("#bFocus"); pg.wait_for_timeout(300)
        solve_line(pg, cur_p(pg)); pg.wait_for_timeout(500)
        pg.screenshot(path=str(OUT / "exercise.png"))
        pg.keyboard.press("Escape"); pg.wait_for_timeout(200)

        # 3) Tek maç incelemesi: değerlendirme grafiği, işaretli hamleler, canlı Stockfish
        pg.click("#bEnd")
        if pg.locator("#vDone").is_visible():
            pg.click("#bNew")
        pg.click('#sMode [data-m="mac"]')
        pg.click("#bGRev"); pg.wait_for_selector("#vReview:not([hidden])")
        pg.click("#rErr"); pg.wait_for_timeout(400)
        if not pg.is_checked("#rEng"):
            pg.click("#rEng")
        pg.wait_for_timeout(2500)
        pg.locator("#calisma").scroll_into_view_if_needed()
        pg.locator("#calisma").screenshot(path=str(OUT / "review.png"))
        pg.close()

        # 4) Mobil (390px)
        pg = b.new_page(viewport={"width": 390, "height": 844}, device_scale_factor=2)
        pg.goto(url); pg.wait_for_selector("#cg cg-board piece", state="attached")
        start(pg, "punish", "n5", True)
        pg.locator("#cg").scroll_into_view_if_needed()
        solve_line(pg, cur_p(pg)); pg.wait_for_timeout(500)
        pg.locator("#calisma").screenshot(path=str(OUT / "mobile.png"))
        b.close()
    for f in sorted(OUT.glob("*.png")):
        print(f.relative_to(ROOT), f"{f.stat().st_size // 1024} KB")


if __name__ == "__main__":
    main()
