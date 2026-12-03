# Satranç Koçluk Defteri

Kendi Chess.com (`stewikaru`) ve Lichess (`therbb23`) oyunlarımdan kişisel bir satranç antrenman sayfası üreten araç. Açık kaynak (GPL-3.0), ücretsiz ve yeni başlayanlara (Chess.com'da 1500 altı) yönelik bir araca dönüşüyor. Tasarım ilkesi: **sadelik**. Kullanıcı notasyon okumak zorunda kalmamalı, her şey tahtada olmalı.

## Pipeline

```
update.py           = aşağıdaki zincirin tamamı (sayfadaki "Yeni oyunları çek" düğmesi bunu çalıştırır)
  fetch_games.py    -> data/games.pgn sonuna yeni oyunlar (Chess.com + Lichess, Link'e göre tekil)
  analyze.py        -> data/analysis.jsonl   (sadece analiz edilmemiş oyunlar, sona ekler; 50k node, 2 süreç)
  classify.py       -> data/moves.json, data/games_summary.json (hata etiketleri)
  puzzles.py        -> data/puzzles.json     (21 pozisyon, her yasal hamle ayrıca değerlendirilir, çok hamleli çözümde devam adımları `steps`;
                       data/puzzle_evals.json önbelleği sayesinde sadece yeni adaylar motorla hesaplanır)
  review.py         -> data/review/<idx>.json (son 10 maçın "harika hamle" hesabı, önbellek)
  build_page.py     -> index.html            (template.html + data/narrative.json + istatistikler + maç listesi)
```

- Kullanıcı adları sayfadaki kutulardan değiştirilir (düğmeye basınca `POST /api/guncelle` gövdesiyle gider; sunucu o sitede kullanıcı var mı diye bakıp `data/accounts.json`'a yazar, git'te yok). Varsayılanlar `config.py`'de. `history` şimdiye kadar kullanılan tüm adlar: `MY_NAMES` buradan, böylece hesap değişse de eski oyunlarda hangi taraf olduğun bulunur. Eski hesabın oyunları sayfada kalır. `fetch_games.py` "son oyun tarihini" sadece şu anki hesabın oyunlarından hesaplar. Varyant (Atomic, 960 vb.) ve özel pozisyon oyunları atlanır.
- **idx = oyunun `games.pgn` içindeki sırası.** `fetch_games.py` hep sona ekler; dosyadaki sırayı bozma, yoksa analysis.jsonl ile eşleşme kayar.
- `games_summary.json`'da her oyunun `site` alanı var (`chesscom`/`lichess`). Puan grafiği site+süre başına ayrı seri; manşetteki puan Chess.com'unki. Lichess serilerinde ilk 5 oyun (geçici puan) atlanır.
- Pozisyon kimlikleri kalıcı: `grup-<fen+oynanan hamle sha1'inin 8 hanesi>`. Eski `threat-1` biçimli ilerleme `data/legacy_ids.json` ile tarayıcıda bir kereliğine taşınır.
- `chesscom_export.py` eski tek seferlik indirme betiği, artık `fetch_games.py` kullanılıyor.
- Stockfish yolu `STOCKFISH_PATH` ortam değişkeninden okunur (varsayılan `stockfish`). Windows'ta ör. `set STOCKFISH_PATH=C:\tools\stockfish\stockfish.exe`.
- `data/narrative.json` el yazısı metinler (başlık, açıklamalar, plan). Değişen rakamlar `{n}`, `{losses}`, `{last10}` gibi yer tutucularla yazılır, `build_page.py` (`PH` sözlüğü) her build'de doldurur. Yeni bir sayı eklerken `PH`'ye ekle; metne sabit sayı yazma, otomatik güncellemede eskir. Hâlâ sabit olan yorumlar var (ör. "%72'si", Caro-Kann cümlesi). `data/facts.json` her build'de hesaplanan ham rakamlar.
- **Tek maç / inceleme (`review.py`, sunucuda):** `game(idx)` maçın her hamlesini `analysis.jsonl`'den işaretler: `??` (≥20 düşüş, classify'daki büyük hata), `?` (≥10), `?!` (≥5), `★` en iyi, `✓` iyi, `!!` (en iyi + rakibin en iyi cevabından sonra ≥2 puan malzeme feda), `!` (en iyi ve ikinci en iyi hamle ≥15 kazanma yüzdesi geride; geri almalar hariç). `!` için ikinci en iyi hamle gerekir, ilk açılışta hesaplanıp `data/review/` altında saklanır (`REVIEW_V` artırınca yenilenir). Doğruluk Lichess formülü. `analyse()` canlı Stockfish (0.5 sn, MultiPV 3; yeni istek gelince bekleyen eskisi `stale` döner), `try_move()` egzersiz hamlesini en iyi hamleyle aynı aramada (`root_moves`) karşılaştırır. Tarayıcıda satranç kuralı yok: yasal hamleler ve varyant FEN'leri sunucudan gelir.
- `interact.py`: Playwright ile her pozisyonda doğru/yanlış hamle tıklama testi. `shot.py`: ekran görüntüsü. `readme_shots.py`: README görselleri (`docs/screenshots/`). `serve_local.py`: sayfa + `/api/*` tek süreçte, yerel deneme için.
- **Oyun verisinin asıl kaynağı sunucu** (`$DEPLOY_APP/app/data/`): düğmeyle gelen oyunlar orada birikir. `deploy.py` önce oradan yeni ham veriyi (games.pgn, analysis.jsonl) indirir, yerelde classify+puzzles çalıştırır.

## Yayın (kendi sunucun)

- `python deploy.py`: sunucudan yeni oyunları al → build → `interact.py` → kodu `$DEPLOY_APP/app/`'e, `index.html`'i `$DEPLOY_WEB/`'e yükler (SSH anahtarla). Sunucu adresi ve klasörler `.env`'de (`DEPLOY_HOST`, `DEPLOY_WEB`, `DEPLOY_APP`, `DEPLOY_URL`; örnek `.env.example`). Test geçmezse yüklemez. Yüklenen kod dosyaları `deploy.py`'deki `CODE` listesinde; yeni bir .py eklersen oraya da ekle.
- Statik sayfayı Caddy sunuyor. `Cache-Control: no-cache`, deploy sonrası yenileme yeterli. `/api/*` → `localhost:8801`.
- Gerçek sunucu bilgileri (IP, kullanıcı, adresler) `CLAUDE.local.md`'de (git'e girmez).
- `deploy.py` servis kodu (`server.py`, `review.py` ve içe aktardıkları) değiştiyse konteyneri `docker compose restart satranc` ile yeniden başlatır.
- **"Yeni oyunları çek" servisi:** `$DEPLOY_APP` Docker yığını (`sunucu/Dockerfile`, `sunucu/docker-compose.yml`; konteyner `satranc`, Stockfish 17.1, kullanıcı 1000). `server.py`: `POST /api/guncelle` `update.py`'yi başlatır (aynı anda tek), `GET /api/durum` `data/status.json`'u döner, `GET /api/oyun?idx=` maç incelemesi, `POST /api/analiz` canlı analiz, `POST /api/dene` egzersiz hamlesi kontrolü. Yeni sayfa doğrudan `/out/index.html`'e (Caddy klasörü) atomik yazılır. Sunucuda Playwright testi yok, sadece basit kontrol. Süre: yeni oyun yoksa ~3 sn, birkaç yeni oyunla ~20 sn. Log: `app/data/update.log`. `server.py` değişirse `docker compose restart`; diğer dosyalar her çalıştırmada yeniden okunur.
- İlerleme `localStorage`'da, yani her cihaz ve adres için ayrı.

## Hata sınıflandırması (classify.py)

- Kazanma yüzdesi: Lichess formülü `wp(cp)`. Büyük hata: ≥20 puan düşüş; hata: ≥10.
- Kategoriler: savunma (taşı korumasız kareye koydu, saldırı altındaki taşı görmedi, rakibin taktiğine düştü, mat tehdidini görmedi), saldırı (bedava taşı almadı, taktik fırsatı kaçırdı, matı kaçırdı), pozisyonel.
- Kayıplarda "belirleyici hata": kazanma yüzdesi ≥35'ten ≤25'e düşen ve sonra 40'ı geçmeyen ilk hata.
- Kurallar sezgisel. Bazı hatalar yanlış kategoriye düşebilir.

## Sayfa (template.html)

- Tek dosya, çalışırken dış bağımlılık yok (sadece Google Fonts). Tahta [chessground](https://github.com/lichess-org/chessground) 9.2.1 (Lichess'in tahtası, **GPL-3.0**): `vendor/chessground/` altındaki JS ve CSS'i `build_page.py` sayfanın içine gömüyor (`/*__CG_JS__*/`, `/*__CG_CSS__*/`). Taş görselleri cburnett.
- Hamleler: tıkla-tıkla ve sürükle-bırak (fare ve dokunmatik), yasal hedefler noktayla gösteriliyor. Yasal hamleler `puzzles.json`'dan `movable.dests` olarak veriliyor, tarayıcıda satranç motoru yok.
- Sağ tık + sürükle ok çizer, sağ tık tek kare daire çizer. Shift/Ctrl kırmızı, Alt mavi, ikisi birden sarı. Sol tık temizler. Kullanıcı çizimleri `drawable.shapes` içinde, sistemin okları (`arrows()`) `autoShapes` içinde, yani ayrı katmanlarda. Pozisyon değişince (`fen` set edilince) kullanıcı çizimleri silinir.
- Chessground `movable.events.after`'ı `setTimeout` ile çağırır. Testte hamleden sonra kısa bir bekleme gerekir.
- Odak modu: `#bFocus` ya da F tuşu. `body.focus` sınıfı çalışma bölümünü kararmış sayfanın üstünde bir kart olarak açar (tarayıcı tam ekranı kullanılmıyor; sayfa genişliği 1240px sınırı odakta kalkıyor). Esc, Çık düğmesi ya da karartılmış alana tıklama ile çıkılır, ←/→ ve R kısayolları var. `#odak` adresiyle doğrudan odak modunda açılır (telefonda ana ekrana eklemek için). Mobilde panel sırası değişir: soru, geri bildirim, düğmeler tahtanın hemen altına gelir.
- Tahta boyutu: sağ alt köşedeki tutamaç (`#grip`) sürüklenerek ayarlanır, çift tık varsayılana döndürür. Normal mod `--ub`, odak modu `--ubf` CSS değişkeniyle ayrı ayrı; `localStorage` `koc-board` anahtarında. Normal modda panel 360px altına sıkışmaz. 900px altında (mobil) tutamaç gizli, tahta tam genişlik.
- **Egzersiz akışı:** Sayfa "Egzersiz kur" ekranıyla açılır (`#vSetup`), pozisyonlar kendiliğinden gelmez. Seçimler: tür (Karışık ya da üç türden biri), uzunluk (3/5/10 pozisyon ya da 5/10/15 dk), "türü baştan göster". Tür gizliyse genel bir soru metni çıkar, tür doğru hamleden ya da "Çözümü göster"den sonra açılır. Çözme ekranı `#vRun` (sayaç/ilerleme `#clock`, `Bitir`), özet `#vDone` (ilk denemede doğru, ortalama çözüm süresi, "Yanlışları tekrar çöz"). Sayı modunda türdeki pozisyon sayısından fazlası istenirse hepsi gelir; süreli modda havuz biterse pozisyonlar tekrar gelir (son 3 hariç). `#board[data-pid]` o anki pozisyonun kimliği (test bunu okur).
- Kurma ekranında iki sekme: "Egzersiz kur" ve **"Tek maç"** (`#sMac`): maç listesi `D.games` (sayfaya gömülü, yeniden eskiye), ilk seçenek son oyun. "Hatalarımı çöz" maçtaki `?`/`??` hamlelerimi sırayla egzersiz yapar (`group: 'game'`, aralıklı tekrara girmez, hamle `/api/dene` ile kontrol edilir). "Maçı incele" ve egzersizdeki "Maçta incele" inceleme ekranını (`#vReview`) açar: değerlendirme çubuğu (`#evalbar`), tıklanabilir grafik, işaretli hamle listesi (figürlü SAN), tahtada işaret rozeti (`#mbadge`), yeşil ok = daha iyisi, mavi ok = canlı motorun ilk tercihi, "Stockfish canlı analiz" anahtarı (`koc-eng`), tahtada farklı hamle oynayınca varyant. ←/→/Home/End klavye. Tek maç ve canlı analiz sadece sunucudaki sayfada çalışır (`file://`'da kapalı).
- **Çok hamleli çözüm:** doğru hamleden sonra rakibin cevabı otomatik oynanır ve `puzzles.keep_going` kuralı uyarsa sıradaki hamle de sorulur (en fazla 3 hamle): en iyi hamleyle kazanma yüzdesi ≥50, en fazla 2 iyi hamle, ve ya tek iyi hamle (ikinci ≥12 geride) ya da malzeme kazancı henüz alınmamış (≥2). Hazır pozisyonlarda `steps` önceden hesaplanır (sadece en iyi hamle yolunda; başka bir iyi ilk hamle çözümü bitirir), maç pozisyonlarında `/api/dene` `next` döner. Sayfada `ex` (adım, adımın verisi, oynanan hamleler) tutar. İkinci adımda hata = yanlış.
- **Egzersiz sonrası analiz:** pozisyon sonuçlanınca (doğru, yanlış ya da çözüme bakma) `#ana` kutusu çıkar; "Stockfish ile analiz et" tahtadaki pozisyondan canlı analiz açar (`/api/analiz`, iki taraf serbest hamle, Geri al, Başlangıç pozisyonu). Anahtar inceleme ekranındakiyle ortak (`koc-eng`), açıksa sonraki pozisyonlarda kendiliğinden başlar.
- Ayarlar adla kaydedilir (ör. "Oyun öncesi ısınma"); kayıtlı egzersize tıklamak aynı ayarlarla **yeni** bir seçim yapar. `localStorage` `koc-egz`: `{last, saved:[{name,type,len,show}]}`.
- Aralıklı tekrar: `koc-sr` her pozisyon için kutu (`b`, 0–5). İlk denemede doğru +1, yanlış ya da çözüme bakmak 0, ipucuyla doğru değişmez. Seçim ağırlığı `BOXW` (kutu 0 → 8 … kutu 4+ → 1), hiç görülmemiş 5.
- İlerleme `localStorage` `koc-v1` anahtarında (try/catch ile).

## Sıradaki işler

1. ~~Sürükle-bırak~~ ve 2. ~~Sağ tık ile ok/kare işaretleme~~: chessground ile yapıldı.
3. ~~Karışık mod~~: egzersiz kurma ekranının parçası olarak yapıldı (tür gizleme, aralıklı tekrar, kayıtlı egzersizler).
4. **Süreli mod (isteğe bağlı, yumuşak):** Süre seçeneği (5/10/15 dk) ve özetteki ortalama ilk hamle süresi var; kalan: pozisyon başına hedef süre ve renk değişimi. Geri sayımla "süre bitti, kaybettin" yapma. Analiz, hataların acele yüzünden olmadığını gösteriyor (büyük hatalarda ortanca 9 sn, tüm hamlelerde 7 sn). Onun yerine kronometre göster: pozisyon başına harcanan süreyi kaydet, isteğe bağlı bir hedef süre sun (ör. 10 dk oyun için 45 sn) ve aşıldığında sadece rengi değiştir. Özette ortalama çözüm süresini göster.
5. ~~Güncelleme komutu~~: `update.py` + sayfadaki düğme (Chess.com + Lichess). Kalan: bir önceki haftaya göre "oyun başına büyük hata" değişimini sayfada göstermek.
6. Daha sonra: Türkçe/İngilizce arayüz, başka kullanıcılar için hesap adlarını arayüzden almak.

## Kurallar

- Arayüz Türkçe. Taş adları: piyon, at, fil, kale, vezir, şah. Hamle açıklamaları "At e5→f7 (piyon alır), şah" biçiminde.
- Her değişiklikten sonra `python build_page.py` ve `python interact.py` çalışsın ve 21 pozisyonun hepsinde doğru (tıkla-tıkla) / yanlış (sürükle-bırak) testi geçsin (her tür için 10'luk bir egzersiz kurarak). Test sayfayı yerel bir sunucudan açar (`server.py` uçlarıyla) ve ayrıca karışık/gizli tür, süreli mod, kayıtlı egzersiz, özet, tek maç (sunucu hamle kontrolü, inceleme, canlı motor, varyant), sağ tık okunu ve sayfa hatalarını kontrol eder. Tek maç testleri için `STOCKFISH_PATH` gerekir; yoksa uyarıyla atlanır, başarısız olursa çıkış kodu 1 döner. `python shot.py` masaüstü/mobil görüntüleri `shots/` klasörüne alır.
- Mobilde (390px) tahta tam genişlikte ve kullanılabilir kalmalı.

## Açık kaynak / public repo

- **Repo:** https://github.com/therbb/chessistant-chess-coach (public, lisans **GPL-3.0**, zorunlu çünkü gömülü chessground GPL-3.0). Dal `main`, uzak `origin`. 3 Aralık 2026'da sıfır geçmişle açıldı; önceki 13 commit'lik özel geçmiş yerelde yedekte (yeri `CLAUDE.local.md`'de).
- **Bu klasör doğrudan public repoya bağlı.** Her commit ve push herkese açık. Push etmeden önce:
  1. `python build_page.py` ve `python interact.py` geçsin (yukarıdaki kural).
  2. Kişisel bilgi taraması: `gitleaks git .` ve `gitleaks dir .` temiz olsun; ayrıca koda, `CLAUDE.md`'ye ya da commit mesajına IP, ev sunucusu kullanıcı adı, `.local` adresleri, e-posta, yerel dosya yolu yazılmadığını kontrol et.
  3. Commit kimliği repo içinde ayarlı: `therbb <47938739+therbb@users.noreply.github.com>`. Değiştirme, gerçek e-posta girmesin.
- **Özel olan her şey git dışında:** `.env` (deploy ayarları, örnek: `.env.example`), `CLAUDE.local.md` (ev sunucusu notları, Claude Code otomatik okur), ev sunucusu handoff dosyası (`.git/info/exclude` ile yerelde hariç), `data/accounts.json`, `data/review/`, `data/status.json`, `data/update.log`, `shots/`. Yeni bir özel dosya eklenirse önce `.gitignore`'a ekle.
- **`data/` demo veri olarak repoda:** kendi oyunlarım (`stewikaru` / `therbb23`) bilerek public. Clone'layan herkes sayfayı ve testleri hazır veriyle çalıştırabiliyor. `config.py` varsayılan adları da bu yüzden benim hesaplarım.
- **README İngilizce, arayüz Türkçe.** Arayüzde görünür bir değişiklik yapınca `python readme_shots.py` ile `docs/screenshots/` görsellerini yenile (`.gitignore`'daki `*.png` kuralının tek istisnası bu klasör). README'deki özellik listesini de güncel tut.
- Dış katkıları kabul edersek GPL-3.0 altında gelir. `vendor/chessground/LICENSE` dosyası kalmalı.
