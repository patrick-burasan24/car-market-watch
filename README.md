# 🚗 Car Market Watch

**Pipeline de scraping pentru anunțuri auto cu alerte de preț**

Botul urmărește anunțuri de pe [Autovit.ro](https://www.autovit.ro), salvează istoricul prețurilor într-o bază SQLite și scrie alertele în [`reports/ALERTS.md`](reports/ALERTS.md). Rulează singur în cloud (GitHub Actions) la fiecare ~6 ore, până pe **11 decembrie 2026**, fără niciun calculator pornit.

> 🧪 Perioada **20 noiembrie – 1 decembrie 2026** conține **date simulate** pentru demo (id-uri `SIM…`, marcate `is_simulated = 1`). De pe 1 decembrie, datele vin din rulări reale.

---

## Cum funcționează

```
config.toml ─▶ fetcher ─▶ parser ─▶ storage ─▶ alerts ─▶ report
               (politicos) (JSON din  (SQLite)   (reguli)  (Markdown)
                           pagină)
```

| Modul | Rol | Concept din curs |
|---|---|---|
| `fetcher.py` | Singurul cod care face cereri HTTP | robots.txt, User-Agent, ≥1 cerere/s, backoff 429/503, oprire la 401/402/403 |
| `robots.py` | Parser robots.txt **cu wildcard-uri** (`*`, `$`) | `urllib.robotparser` nu le suportă, iar Autovit le folosește |
| `parser.py` | Extrage anunțurile din `<script id="__NEXT_DATA__">` | „Încearcă întâi ușa cea mai ieftină”: JSON, nu clase CSS |
| `storage.py` | SQLite cu 4 tabele: `runs`, `listings`, `observations`, `alerts` | Interogări parametrizate (anti SQL injection) |
| `alerts.py` | Reguli de alertă | Mediană în loc de medie (robustă la valori aberante) |
| `simulate.py` | Istoric fictiv, prin aceeași logică de alertă | Determinist (seed fix) |
| `report.py` | Generează `reports/ALERTS.md` | – |

### Tipuri de alertă

- **📉 Scădere preț**: un anunț urmărit scade cu ≥ `min_drop_pct`% **sau** ≥ `min_drop_abs` EUR.
- **🎯 Sub țintă**: un anunț ajunge la sau sub `max_price` din căutarea lui.
- **💎 Ofertă bună**: un anunț **nou** e cu ≥ `deal_pct`% sub mediana anunțurilor comparabile (aceeași căutare, an ±1).

Toate pragurile sunt în [`config.toml`](config.toml).

---

## Reguli de bun-simț respectate (slide-ul 21 din curs)

1. Autovit nu oferă un API public pentru listări, așa că citim paginile publice.
2. **robots.txt** e verificat înainte de fiecare URL. Autovit interzice `*_price*` și `*[order]=*`, deci **nu** filtrăm sau sortăm prin URL. Filtrul de preț se face local.
3. Ne **identificăm** în User-Agent (`CarMarketWatch/1.0 …`).
4. Cel puțin **2 s** între cereri (+ jitter); la 429/503 așteptăm (respectând `Retry-After`).
5. **Cache** per rulare: nicio pagină nu e cerută de două ori.
6. **Fără** ocolirea protecțiilor anti-bot (fără `curl_cffi`/impersonare, fără CAPTCHA). Dacă primim 401/402/403, rularea se oprește și apare ca ⛔ în raport.
7. **Fără date personale**: câmpul `seller` (nume, telefon) e ignorat de parser.
8. Păstrăm URL-ul sursă și data fiecărei observații și doar câmpurile necesare.

Volumul: 3 căutări × 2 pagini = **6 cereri la 6 ore** (~24 pe zi), mult sub ce generează un singur om care navighează pe site.

---

## Rulare locală (Windows, CMD)

```bat
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
pip install -e . --no-deps

pytest                                  :: 11 teste, fără rețea
python -m carwatch report               :: regenerează raportul din baza existentă
python -m carwatch run                  :: o rulare reală (face cereri la Autovit)
python -m carwatch seed-fake --reset    :: regenerează istoricul simulat
```

## Punere în cloud (o singură dată)

1. Creează un repo nou pe GitHub (ex. `car-market-watch`) și dă push la cod.
2. În `config.toml`, înlocuiește `CHANGE-ME` din `user_agent` cu username-ul tău.
3. Pe GitHub: **Settings → Actions → General → Workflow permissions** și alege **Read and write permissions** (botul face commit cu datele noi).
4. **Actions → Car Market Watch → Run workflow** pentru un prim test manual.
5. De acum rulează singur. După 11 decembrie, comanda `run` iese fără să scrapeze. Poți dezactiva workflow-ul din tab-ul Actions.

## Limitări cunoscute

- GitHub poate întârzia job-urile programate cu 5–30 de minute când e aglomerat.
- Dacă Autovit blochează IP-urile GitHub (403), botul **nu** încearcă să ocolească blocarea. Rularea apare ca ⛔ și raportul o arată.
- Dacă Autovit își schimbă structura paginii, rularea apare ca ⚠️ cu „0 anunțuri”. Parserul are o rezervă JSON-LD, dar mai săracă (fără km/oraș).
- Comparăm prețuri doar în aceeași monedă (EUR vs. RON ar cere cursul BNR).

## Structura proiectului

```
car-market-watch/
├── .github/workflows/scrape.yml   # programarea în cloud
├── config.toml                    # CE urmărește botul
├── src/carwatch/                  # codul
├── tests/                         # pytest, fără rețea
├── data/carwatch.db               # baza de date (actualizată de bot)
└── reports/ALERTS.md              # raportul (actualizat de bot)
```
