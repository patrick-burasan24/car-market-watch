# Car Market Watch: contribuțiile echipei
 
Proiect: pipeline de scraping pentru anunțuri auto (Autovit.ro), cu stocare în SQLite și alerte de preț.
 
Repo: <https://github.com/patrick-burasan24/car-market-watch>
 
| Membru | Parte din proiect | Module |
|---|---|---|
| **Burasan Cristian-Patrick** | Logica web scraper-ului | `fetcher.py`, `parser.py`, `robots.py` |
| **Modoran Rareș-Andrei** | Simularea datelor | `simulate.py` |
| **Dumitrescu David-Antoniu** | Baza de date | `storage.py` |
 
---
 
## Burasan Cristian-Patrick: logica web scraper-ului
 
A scris, împreună cu Modoran Rareș-Andrei, logica prin care botul obține anunțurile de pe Autovit.ro.
 
- **Descărcarea paginilor** (`fetcher.py`): doar pagini publice, cu limite de timp pentru rețea și cu o limită a dimensiunii răspunsului.
- **Politețe față de site** (`robots.py`): respectă `robots.txt`, păstrează un ritm rezonabil între cereri și reia cererile cu pauze tot mai lungi în caz de eroare. Nu ocolește protecțiile anti-bot.
- **Extragerea datelor** (`parser.py`): citește JSON-ul din pagină, nu clasele CSS, deci e mai puțin fragilă la schimbări de design. Datele vânzătorilor sunt ignorate.
 
## Modoran Rareș-Andrei: simularea datelor
 
A construit generatorul de istoric fictiv (`simulate.py`), folosit la demonstrație pentru perioada 20 noiembrie – 1 decembrie 2026.
 
- **Rulări simulate** la fiecare 6 ore, ca ale botului real, cu anunțuri inventate care își schimbă prețul, apar sau dispar (se „vând").
- **Aceeași logică de alertă** ca în cazul datelor reale: fiecare rulare simulată trece prin `pipeline.process_listings`.
- **Reproductibilitate**: generatorul folosește `random.Random(seed)`, deci același seed produce mereu același istoric (comanda `seed-fake`).
- **Onestitate față de date**: toate rândurile au `is_simulated = 1`, id-urile încep cu „SIM", iar adresele nu duc spre anunțuri reale. Raportul le marchează cu 🧪.
 
## Dumitrescu David-Antoniu: baza de date
 
A proiectat și implementat stocarea în SQLite (`storage.py`), un singur fișier `data/carwatch.db` păstrat în repo.
 
- **Schema cu patru tabele**: `runs`, `listings`, `observations`, `alerts`.
- **Integritate**: constrângeri `UNIQUE` care împiedică duplicatele, de exemplu `UNIQUE (listing_id, kind, new_price)` pentru alerte, deci nu se repetă aceeași alertă.
- **Securitate**: toate interogările SQL sunt parametrizate cu `?`, fără concatenare de șiruri, ca să se evite injecția SQL.
- **Separarea datelor reale de cele simulate**: coloana `is_simulated` și filtrarea ei la calculul comparabilelor.
- **Potrivit pentru cloud**: SQLite nu are nevoie de server, iar baza se descarcă și se urcă înapoi la fiecare rulare pe GitHub Actions.
 
