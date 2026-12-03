"""Tahtada her pozisyonu dener: doğru hamle (tıkla-tıkla) "Doğru" demeli, oyunda oynanan hamle
(sürükle-bırak) "Olmadı" demeli. Ayrıca sağ tıkla ok çizimini ve sayfa hatalarını kontrol eder.

Kullanım: python interact.py   (önce python build_page.py)
"""
import json
import os
import shutil
import sys
import threading
from http.server import ThreadingHTTPServer
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent
SHOTS = ROOT / "shots"
P = json.load(open(ROOT / "data" / "puzzles.json", encoding="utf-8"))
PZ = {p["id"]: p for p in P}
GL = {"threat": "Tehdidi gör", "check": "Hamle öncesi kontrol", "punish": "Fırsatı yakala"}
groups = {"threat": [], "check": [], "punish": []}
for p in P:
    groups[p["group"]].append(p)


def serve():
    """index.html'i ve /api/* uçlarını (server.py) yerelde sunar; tek maç modu ve canlı motor sunucu ister."""
    import server as srv

    class TH(srv.H):
        def do_GET(self):
            if self.path.startswith("/api/"):
                return super().do_GET()
            body = (ROOT / "index.html").read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass

    httpd = ThreadingHTTPServer(("127.0.0.1", 0), TH)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return f"http://127.0.0.1:{httpd.server_port}/"


SF = os.environ.get("STOCKFISH_PATH", "stockfish")
HAVE_SF = bool(shutil.which(SF) or os.path.isfile(SF))


def center(pg, sq, white):
    """Pixel center of a square on the chessground board."""
    box = pg.locator("#cg cg-board").bounding_box()
    f, r = ord(sq[0]) - 97, int(sq[1]) - 1
    col, row = (f, 7 - r) if white else (7 - f, r)
    s = box["width"] / 8
    return box["x"] + (col + 0.5) * s, box["y"] + (row + 0.5) * s


def click_move(pg, u, white):
    for sq in (u[:2], u[2:4]):
        pg.mouse.click(*center(pg, sq, white))


def drag_move(pg, u, white):
    x1, y1 = center(pg, u[:2], white)
    x2, y2 = center(pg, u[2:4], white)
    pg.mouse.move(x1, y1)
    pg.mouse.down()
    pg.mouse.move((x1 + x2) / 2, (y1 + y2) / 2, steps=5)
    pg.mouse.move(x2, y2, steps=5)
    pg.mouse.up()


def to_setup(pg):
    if pg.locator("#vRun").is_visible():
        pg.click("#bEnd")
    if pg.locator("#vDone").is_visible():
        pg.click("#bNew")


def start(pg, typ, length, show):
    """Egzersiz kur ekranından bir egzersiz başlatır (length: n3/n5/n10 ya da t5/t10/t15)."""
    to_setup(pg)
    pg.click('#sMode [data-m="egz"]')
    pg.click(f'#sType [data-v="{typ}"]')
    pg.click(f'#sCount [data-v="{length}"], #sTime [data-v="{length}"]')
    if pg.is_checked("#sShow") != show:
        pg.click("#sShow")
    pg.click("#bStart")


def cur_p(pg):
    return PZ[pg.get_attribute("#board", "data-pid")]


def wait_fb(pg, sel, prefixes, timeout=8000):
    pg.wait_for_function("([s, ps]) => ps.some(p => document.querySelector(s).innerText.startsWith(p))", arg=[sel, prefixes], timeout=timeout)
    return pg.inner_text(sel)


def multi_step_tests(pg, checks):
    """Çok hamleli çözüm: doğru yol sonuna kadar, ikinci hamlede hata; çözülünce Stockfish analizi."""
    multi = [p for p in P if p.get("steps")]
    checks["çok hamleli pozisyon var"] = bool(multi)
    if not multi:
        return
    p = multi[0]; w = p["white"]
    start(pg, p["group"], "n10", True)
    i = next(k for k in range(pg.locator("#dots .pdot").count())
             if (pg.click(f'#dots .pdot[data-i="{k}"]') or True) and pg.get_attribute("#board", "data-pid") == p["id"])
    click_move(pg, p["best"], w); pg.wait_for_timeout(100)
    first = pg.inner_text("#fb")
    pg.wait_for_function("document.querySelector('#fb').innerText.startsWith('Rakip')", timeout=3000)
    for k, st in enumerate(p["steps"]):
        click_move(pg, st["best"], w); pg.wait_for_timeout(100)
        if k < len(p["steps"]) - 1:
            pg.wait_for_function("document.querySelector('#fb').innerText.startsWith('Rakip')", timeout=3000)
    done = pg.inner_text("#fb")
    checks["çok hamleli: doğru yol"] = first.startswith("Doğru, devam") and done.startswith(f"Doğru! {len(p['steps']) + 1} hamlelik")
    # ikinci hamlede hata (başka pozisyona gidip dönünce sonuç sayılmış olur; burada sadece metin kontrolü)
    pg.click("#bReset"); click_move(pg, p["best"], w)
    pg.wait_for_function("document.querySelector('#fb').innerText.startsWith('Rakip')", timeout=3000)
    wrong = next(m["u"] for m in p["steps"][0]["moves"] if not m["ok"])
    drag_move(pg, wrong, w); pg.wait_for_timeout(600)
    checks["çok hamleli: ikinci hamlede hata"] = pg.inner_text("#fb").startswith("Olmadı. İlk hamlen doğruydu")
    # çözüldükten sonra analiz
    vis = pg.locator("#ana").is_visible()
    pg.check("#aEng")
    pg.wait_for_selector("#aLines .rline", timeout=8000)
    n0 = int(pg.get_attribute("#aLines", "data-n"))
    pg.locator("#aLines .rline").first.click()
    pg.wait_for_function(f"document.querySelector('#aLines').dataset.n == '{n0 + 1}' && document.querySelector('#aLines .rline')", timeout=8000)
    pg.screenshot(path=str(SHOTS / "exercise_analysis.png"), clip={"x": 0, "y": 300, "width": 1280, "height": 760})
    pg.click("#aUndo"); pg.wait_for_function(f"document.querySelector('#aLines').dataset.n == '{n0}'", timeout=8000)
    pg.uncheck("#aEng")
    pg.click("#bNext")
    checks["egzersiz sonrası analiz"] = vis and not pg.locator("#aBody").is_visible()


def game_tests(pg, checks):
    """Tek maç: son maçtaki hatalardan egzersiz (sunucu kontrolü), Maçta incele, inceleme ekranı, canlı motor, varyant."""
    import review
    multi_step_tests(pg, checks)
    to_setup(pg)
    pg.click('#sMode [data-m="mac"]')
    idx = int(pg.input_value("#gSel"))
    g = review.game(idx)
    errs = [r for r in g["plies"] if r.get("me") and r["cls"] in ("?", "??")]
    checks["tek maç: kart"] = pg.locator("#gCard").is_visible() and str(len(errs)) in pg.inner_text("#bGErr")
    if errs:
        pg.click("#bGErr"); pg.wait_for_selector("#vRun:not([hidden])")
        n = pg.locator("#dots .pdot").count()
        r = errs[0]; white = r["w"]
        checks["tek maç: hata sayısı"] = n == len(errs) and pg.get_attribute("#board", "data-pid") == f"g{idx}-{r['i']}"
        drag_move(pg, r["u"], white)
        bad = wait_fb(pg, "#fb", ["Olmadı", "Doğru"])
        pg.click("#bReset"); click_move(pg, r["best"], white)
        ok = wait_fb(pg, "#fb", ["Olmadı", "Doğru"])
        checks["tek maç: sunucu hamle kontrolü"] = bad.startswith("Olmadı") and ok.startswith("Doğru")
        pg.click("#bAnalyze"); pg.wait_for_selector("#vReview:not([hidden])")
        checks["maçta incele: doğru hamlede"] = pg.locator(f'#rMoves button.on[data-k="{r["i"]}"]').count() == (1 if r["i"] else 0)
        pg.click("#bRBack"); pg.wait_for_selector("#vRun:not([hidden])")
        pg.click("#bEnd"); pg.click("#bDRev"); pg.wait_for_selector("#vReview:not([hidden])")
    else:
        pg.click("#bGRev"); pg.wait_for_selector("#vReview:not([hidden])")
    # inceleme: ilerleme, işaretler, sonraki hata
    for _ in range(3):
        pg.click("#rNext")
    on3 = pg.locator('#rMoves button.on[data-k="3"]').count() == 1
    pg.locator("#calisma").scroll_into_view_if_needed()
    pg.keyboard.press("ArrowRight")
    on4 = pg.locator('#rMoves button.on[data-k="4"]').count() == 1
    checks["inceleme: ileri / klavye"] = on3 and on4 and pg.locator("#mbadge").is_visible()
    if errs:
        pg.click("#rErr")
        txt = pg.inner_text("#rInfo")
        checks["inceleme: sonraki hatam"] = ("Hata" in txt or "Büyük hata" in txt) and "Daha iyisi" in txt and pg.inner_text("#mbadge") in ("?", "??")
        pg.screenshot(path=str(SHOTS / "review.png"), clip={"x": 0, "y": 300, "width": 1280, "height": 760})
    # canlı motor + satıra tıklayınca varyant + oyuna dön
    pg.click("#rFirst")
    pg.check("#rEng")
    pg.wait_for_selector("#rLines .rline", timeout=8000)
    lines = pg.locator("#rLines .rline").count()
    alt = next(u for u in g["plies"][0]["legal"] if u != g["plies"][0]["u"])
    drag_move(pg, alt, g["me_white"])
    pg.wait_for_function("document.querySelector('#rInfo').innerText.startsWith('Varyant')", timeout=8000)
    pg.wait_for_selector("#rLines .rline", timeout=8000)
    pg.screenshot(path=str(SHOTS / "review_var.png"), clip={"x": 0, "y": 300, "width": 1280, "height": 760})
    pg.click("#rBackVar")
    back = pg.inner_text("#rInfo").startswith("Başlangıç")
    checks["canlı motor ve varyant"] = lines >= 2 and back
    pg.uncheck("#rEng")
    pg.click("#bRBack")


def solve_line(pg, p):
    """Doğru çözümü sonuna kadar oynar (çok hamleli pozisyonlarda rakibin cevabını bekleyerek), son geri bildirimi döner."""
    click_move(pg, p["best"], p["white"])
    pg.wait_for_timeout(100)  # chessground calls movable.events.after via setTimeout
    for st in p.get("steps") or []:
        pg.wait_for_function("document.querySelector('#fb').innerText.startsWith('Rakip')", timeout=3000)
        click_move(pg, st["best"], p["white"]); pg.wait_for_timeout(100)
    return pg.inner_text("#fb")


def main():
    SHOTS.mkdir(exist_ok=True)
    res, errs, checks = [], [], {}
    with sync_playwright() as pw:
        b = pw.chromium.launch(channel="chrome")
        pg = b.new_page(viewport={"width": 1280, "height": 900})
        pg.on("pageerror", lambda e: errs.append(str(e)))
        pg.on("console", lambda m: errs.append(m.text) if m.type == "error" else None)
        url = serve()
        pg.goto(url)
        pg.wait_for_selector("#cg cg-board piece")
        pg.locator("#calisma").scroll_into_view_if_needed()
        checks["açılışta egzersiz kur ekranı"] = pg.locator("#vSetup").is_visible() and not pg.locator("#vRun").is_visible()
        pg.screenshot(path=str(SHOTS / "setup.png"), clip={"x": 0, "y": 300, "width": 1280, "height": 760})

        # her türden 10 istenir, türde 7 var: hepsi gelmeli; her pozisyonda doğru ve yanlış hamle
        for g, items in groups.items():
            start(pg, g, "n10", True)
            n = pg.locator("#dots .pdot").count()
            checks[f"{g}: {len(items)} pozisyon"] = n == len(items)
            seen = set()
            for i in range(n):
                pg.click(f'#dots .pdot[data-i="{i}"]')
                p = cur_p(pg); seen.add(p["id"])
                ok = solve_line(pg, p)
                pg.click("#bReset")
                drag_move(pg, p["played"], p["white"])
                pg.wait_for_timeout(550)
                bad = pg.inner_text("#fb")
                res.append((p["id"], ok.startswith("Doğru"), bad.startswith("Olmadı")))
            checks[f"{g}: hepsi farklı"] = seen == {p["id"] for p in items}
            pg.click("#bEnd")
            checks[f"{g}: özet"] = pg.locator("#vDone").is_visible() and f"{n}/{n}" in pg.inner_text("#dFigs")
            if g == "threat":
                pg.screenshot(path=str(SHOTS / "summary.png"), clip={"x": 0, "y": 300, "width": 1280, "height": 760})

        # karışık + tür gizli: tür önce görünmez, doğru hamleden sonra görünür; yanlışlar tekrar çözülebilir
        start(pg, "mix", "n5", False)
        labels = ("Tehdidi gör", "Hamle öncesi kontrol", "Fırsatı yakala")
        p = cur_p(pg)
        before = pg.inner_text("#ptitle") + pg.inner_text("#pprompt")
        click_move(pg, p["best"], p["white"]); pg.wait_for_timeout(100)
        checks["karışık: tür gizli"] = not any(l in before for l in labels)
        checks["karışık: tür çözümden sonra"] = GL[p["group"]] in pg.inner_text("#fb") and GL[p["group"]] in pg.inner_text("#ptitle")
        pg.click("#bNext"); p2 = cur_p(pg)
        drag_move(pg, p2["played"], p2["white"]); pg.wait_for_timeout(550)
        checks["karışık: yanlışta tür hâlâ gizli"] = GL[p2["group"]] not in pg.inner_text("#ptitle")
        pg.screenshot(path=str(SHOTS / "wrong.png"), clip={"x": 0, "y": 300, "width": 1280, "height": 760})
        pg.click("#bEnd")
        checks["karışık: özet 1/5"] = "1/5" in pg.inner_text("#dFigs") and pg.locator("#bWrong").is_visible()
        pg.click("#bWrong")
        checks["yanlışları tekrar"] = pg.inner_text("#clock") == "1 / 1" and cur_p(pg)["id"] == p2["id"]

        # süreli: geri sayım, havuz bitince pozisyonlar tekrar gelir
        start(pg, "threat", "t5", True)
        clk = pg.inner_text("#clock")
        for _ in range(9):
            pg.click("#bNext")
        checks["süreli: sayaç"] = clk in ("5:00", "4:59", "4:58") and pg.locator("#dots .pdot").count() == 10

        # kayıtlı egzersiz: kaydet, yeniden yüklemede dursun, tıklayınca aynı ayarlarla başlasın
        to_setup(pg)
        pg.click('#sMode [data-m="egz"]')
        pg.click('#sType [data-v="mix"]'); pg.click('#sCount [data-v="n3"]')
        if pg.is_checked("#sShow"):
            pg.click("#sShow")
        pg.fill("#sName", "Oyun öncesi ısınma"); pg.click("#bSave")
        pg.reload(); pg.wait_for_selector("#cg cg-board piece")
        pre = pg.locator("#sPresets .pgo")
        checks["kayıt: listede"] = pre.count() == 1 and "Oyun öncesi ısınma" in pre.inner_text()
        pre.click()
        checks["kayıt: aynı ayarlar"] = pg.inner_text("#clock") == "1 / 3" and not any(l in pg.inner_text("#ptitle") for l in labels)
        to_setup(pg)

        if HAVE_SF:
            game_tests(pg, checks)
        else:
            print("UYARI: Stockfish bulunamadı (STOCKFISH_PATH), tek maç / canlı analiz testleri atlandı")

        # right-click arrow (user layer) must not be wiped by system arrows, and left click clears it
        start(pg, "punish", "n3", True)
        p = cur_p(pg)
        x1, y1 = center(pg, "a1", p["white"]); x2, y2 = center(pg, "c3", p["white"])
        pg.mouse.move(x1, y1); pg.mouse.down(button="right"); pg.mouse.move(x2, y2, steps=5); pg.mouse.up(button="right")
        drawn = pg.locator("#cg svg.cg-shapes g g").count()
        click_move(pg, p["best"], p["white"])
        pg.screenshot(path=str(SHOTS / "right.png"), clip={"x": 0, "y": 300, "width": 1280, "height": 760})

        # board resize grip: drag shrinks, size survives reload, focus mode keeps its own size, double click resets
        bw = lambda: pg.locator("#board").bounding_box()["width"]
        def drag_grip(d):
            g = pg.locator("#grip").bounding_box(); x, y = g["x"] + g["width"] / 2, g["y"] + g["height"] / 2
            pg.mouse.move(x, y); pg.mouse.down(); pg.mouse.move(x + d, y + d, steps=8); pg.mouse.up(); pg.wait_for_timeout(150)
        w0 = bw(); drag_grip(-150); w1 = bw()
        pg.reload(); pg.wait_for_selector("#cg cg-board piece"); w2 = bw()
        pg.click("#bFocus"); pg.wait_for_timeout(200); f0 = bw(); drag_grip(-100); f1 = bw()
        pg.keyboard.press("Escape"); pg.wait_for_timeout(200); w3 = bw()
        pg.dblclick("#grip"); pg.wait_for_timeout(150); w4 = bw()
        pg.click("#bFocus"); pg.dblclick("#grip"); pg.keyboard.press("Escape"); pg.wait_for_timeout(150)
        resize = dict(küçüldü=abs(w0 - 150 - w1) < 3, korundu=abs(w1 - w2) < 1, odak_ayrı=abs(f0 - f1 - 100) < 3 and abs(w3 - w2) < 1,
                      sıfırlandı=abs(w4 - w0) < 1)

        # focus mode: other sections hidden, board fully on screen, moves work, Esc leaves
        focus = []
        start(pg, "threat", "n5", True)
        for w, h, name in ((1280, 800, "desk"), (1366, 768, "laptop"), (1920, 1080, "fhd"), (2000, 1134, "wide"), (390, 844, "mob")):
            pg.set_viewport_size({"width": w, "height": h})
            pg.click('#dots .pdot[data-i="0"]'); p = cur_p(pg)
            pg.click("#bFocus"); pg.wait_for_timeout(300)
            box = pg.locator("#cg cg-board").bounding_box()
            fits = box["x"] >= 0 and box["y"] >= 0 and box["x"] + box["width"] <= w + 1 and box["y"] + box["height"] <= h + 1
            panel = pg.locator(".panel").bounding_box()
            fits = fits and panel["width"] >= min(360, w - 32) and panel["y"] + 40 < h  # panel readable, not squeezed
            hidden = pg.evaluate("getComputedStyle(document.body).overflow") == "hidden" and pg.locator("#calisma").evaluate("e => getComputedStyle(e).position") == "fixed"
            click_move(pg, p["best"], p["white"]); pg.wait_for_timeout(100)
            moved = pg.inner_text("#fb").startswith("Doğru")
            pg.screenshot(path=str(SHOTS / f"focus_{name}.png"))
            pg.keyboard.press("Escape"); pg.wait_for_timeout(200)
            back = not pg.evaluate("document.body.classList.contains('focus')")
            focus.append((name, fits and hidden and moved and back, dict(sığıyor=fits, gizli=hidden, hamle=moved, çıkış=back)))
        # mobilde egzersiz kur ekranı: yatay taşma yok
        to_setup(pg)
        checks["mobil kurma ekranı taşmıyor"] = pg.evaluate("document.documentElement.scrollWidth") <= 390
        pg.locator("#calisma").screenshot(path=str(SHOTS / "setup_mob.png"))
        b.close()
    if HAVE_SF:
        import review
        if review._eng:
            review._eng.quit()

    failed = [r for r in res if not (r[1] and r[2])]
    for r in res:
        print(("OK  " if r[1] and r[2] else "FAIL"), r[0], "doğru:", r[1], "yanlış:", r[2])
    print(f"{len(res) - len(failed)}/{len(res)} pozisyon geçti")
    print("sağ tık oku çizildi:", drawn > 0)
    for k, v in checks.items():
        print("OK  " if v else "FAIL", k)
    for name, ok, d in focus:
        print("odak modu", name, "OK" if ok else "FAIL", d)
    print("boyut ayarı:", "OK" if all(resize.values()) else "FAIL", resize)
    print("sayfa hataları:", errs or "yok")
    if failed or errs or drawn == 0 or len(res) != 21 or not all(ok for _, ok, _ in focus) or not all(resize.values()) or not all(checks.values()):
        sys.exit(1)


if __name__ == "__main__":
    main()
