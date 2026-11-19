# Proiect TPI — Monitorizarea Microclimatului și a Umidității Solului pe un Teren Agricol în Pantă

## Team
- Ghiriti Denisa
- Koncz Melania
- Tămâian Răzvan

## IoT Scenario

### Sistemul fizic simulat
Proiectul simulează un sistem IoT amplasat pe un teren agricol în pantă cu o lungime de 100 m și înclinație de 30°, pe care sunt distribuite 5 stații de monitorizare: de la baza văii (`Y = 5 m`) până pe creastă (`Y = 95 m`).

Modelul fizic surprinde două fenomene naturale esențiale:
1. **Scurgerea apei pe pantă (Runoff):** Din cauza înclinației de 30°, o parte din apa de ploaie nu intră în sol în vârful pantei, ci se scurge la vale. Astfel, baza pantei acumulează mai multă apă, în timp ce creasta rămâne mai uscată.
2. **Infiltrarea pe verticală în sol (Percolare):** Apa pătrunde treptat prin 3 straturi de adâncime (5 cm, 25 cm și 60 cm), în timp ce radiația solară și temperatura evaporă apa din stratul superficial.

### Senzori utilizați
Fiecare stație transmite date de la 7 senzori (4 de suprafață și 3 în sol):

| Senzor | Rol în simulare |
| :--- | :--- |
| **Temperatură aer** | Simulează ciclul zi/noapte și influențează direct umiditatea aerului și uscarea solului |
| **Umiditate aer** | Indică stresul termic/hidric de la suprafața culturii (scade când temperatura crește) |
| **Radiație solară** | Determină viteza de evaporare a apei din stratul superficial al solului |
| **Precipitații** | Măsoară cantitatea de apă căzută și declanșează calculul de infiltrare și scurgere pe pantă |
| **Umiditate sol – 5 cm** | Stratul de suprafață: reacționează imediat la ploaie și se usucă rapid la soare |
| **Umiditate sol – 25 cm** | Zona rădăcinilor active, unde apa ajunge mai lent prin percolare |
| **Umiditate sol – 60 cm** | Rezerva de apă din adâncime (strat tampon stabil), evidențiind acumularea la baza pantei |

### Anomaliile așteptate
- **Dezechilibru extrem Creastă vs. Vale:** Secetă pedologică pe creastă (umiditate minimă de 10% la suprafață) simultan cu exces de apă / băltire la baza văii în stratul profund.
- **Anomalii de infiltrare (Sol compactat):** Senzorul de ploaie și cel de la 5 cm indică apă din abundență, dar umiditatea la 25 cm și 60 cm nu crește.
- **Căderea unei stații:** Oprirea unei stații dintr-o zonă critică a pantei, crescând eroarea de estimare între stațiile rămase.
- **Senzor defect / Valori înghețate:** Salturi bruște, imposibile fizic, sau pierderea conexiunii cu Gateway-ul.

## Architecture
Sensor Simulator (`sensors.py`, 5 procese) → Edge / Gateway (`gateway.py`, `asyncio` TCP) → Cloud / Backend (`backend.py`, API + Storage) → Frontend (Vizualizare & Dashboard)

```mermaid
flowchart LR
    S["5x Procese Senzor<br/>(sensors.py)"] -- "TCP / JSON + ACK" --> GW["Edge / Gateway<br/>(gateway.py - asyncio)"]
    GW -- "HTTP REST" --> BE["Cloud / Backend<br/>(backend.py + Storage)"]
    BE --> FE["Frontend / Dashboard<br/>(plot_results.py / UI)"]
```

## Research Question
- **RQ1 (Optimizarea poziției pe pantă):** Cum putem așeza un număr minim de stații de-a lungul pantei (0 m – 100 m) astfel încât eroarea de predicție a umidității pe întregul teren să fie minimă?
- **RQ2 (Formula de influență pe adâncime):** Putem prezice cu acuratețe umiditatea la 60 cm folosind doar 2 senzori de adâncime (5 cm și 25 cm), reducând costul unei stații?
- **RQ3 (Impactul unghiului pantei):** Cum influențează înclinația terenului (30°) și radiația solară diferența de umiditate și timpul de acumulare a apei între creastă și vale?

## Hypothesis
- **H1:** O distribuție neuniformă a stațiilor (cu densitate mai mare în zonele extreme: vale și creastă) produce o eroare de predicție mai mică decât amplasarea uniformă.
- **H2:** Datorită dinamicii de percolare, umiditatea la 60 cm poate fi estimată din seriile de timp de la 5 cm și 25 cm cu o eroare medie sub 5%.
- **H3:** Creșterea unghiului pantei amplifică diferența de umiditate între bază și creastă și accelerează atingerea pragului minim de umiditate pe creastă.

## Baseline
- **Monitorizare uniformă, statică:** Amplasarea senzorilor la distanțe egale pe pantă, echiparea fiecărei stații cu toți cei 3 senzori de adâncime și stocarea brută a datelor fără filtrare pe edge sau predicție între straturi.

## Proposed Approach
- Simularea concurentă a unui sistem IoT pe teren înclinat, cu procesare asincronă pe Gateway (`asyncio`) și stocare centralizată în Backend.
- Modelarea matematică/ML a relației dintre straturile solului și poziția pe pantă pentru a reduce numărul de senzori fizici necesari și pentru a detecta automat anomaliile (sol compactat, senzori defecți, stres hidric extrem).

## Experimental Plan
- **Dataset / generated data:** Set de date sintetic generat în timp real de `sensors.py` (5 stații, frecvență 1 Hz/stație, pachete JSON cu 7 parametri de mediu și sol + poziție/altitudine).
- **Scenarios:**
  1. Funcționare normală (ciclu diurn zi/noapte + episoade periodice de ploaie).
  2. Injectare anomalii: căderea unei stații, sol compactat (blocarea percolării), valori înghețate/aberrante.
  3. Testarea cu subseturi de stații (ex. 3 vs. 5 stații) și fără senzorul de 60 cm.
- **Controlled variables:** Lungimea pantei (100 m), unghiul pantei (30°), intervalul de eșantionare (1 s), rata de evaporare și coeficienții de percolare.
- **Evaluation metrics:**
  - *Sistem / Rețea:* Throughput Gateway (pachete/sec), rată de pierdere pachete, latență TCP/HTTP.
  - *Predicție / Analiză:* MAE / RMSE pentru estimarea umidității la 60 cm și pe profilul pantei; acuratețea detecției de anomalii.

## Technology Stack
- **Sensor simulation:** Python (`multiprocessing`, `math`, `random`)
- **Edge:** Python (`asyncio` TCP server — `gateway.py`)
- **Communication:** TCP Sockets (JSON + ACK) între senzori și Gateway; HTTP/REST între Gateway și Backend
- **Cloud:** Python (FastAPI / Flask) + Storage (CSV / SQLite)
- **Frontend:** Matplotlib (`plot_results.py`) / Streamlit (dashboard live)
- **ML / AI:** Pandas, Scikit-learn (regresie pentru predicția umidității și detecție de anomalii)