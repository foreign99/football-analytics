# Football Analytics — The Kroos Vacuum

Deterministic football (soccer) analytics combining competitive playing intuition, unit-tested statistical/spatial modeling, and verified agentic workflows.

## Flagship Thesis: The Deep Controller Multiplier

> *How Toni Kroos's post-Casemiro shift into a deep left-pocket controller held Real Madrid together—and why stacking world-class attackers couldn't replace him.*

After Casemiro left Real Madrid in August 2022, Kroos played deeper and aged from 32 to 34—yet his passing volume per 90 **increased every single season** (La Liga, FBref/Opta):

| Season | Tactical Era | Minutes | Passes Att. | Passes / 90 | Pass Comp % |
| --- | --- | ---: | ---: | ---: | ---: |
| 2021–22 | Final year of KCM (with Casemiro) | 2,103 | 2,176 | 93.1 | 95.1% |
| 2022–23 | Post-Casemiro transition (deep #6 / *regista*) | 2,155 | 2,369 | 98.9 | 94.4% |
| 2023–24 | Final season (4-4-2 diamond, Liga + UCL double) | 2,124 | 2,417 | 102.4 | 94.7% |

---

## Micro-Level Proof: "The Kroos Zone" (StatsBomb Open Data, Euro 2024)

![The Kroos Zone — Euro 2024 Progressive Passes & Switches](outputs/kroos_zone_euro2024.png)

All metrics below are computed deterministically from StatsBomb Open Data (5 Germany matches at UEFA Euro 2024) and checked by [`verify.py`](src/football_analytics/verify.py):

| Player | Passes (Comp %) | Open-Play Prog. Passes | Open-Play Switches (>35m) | Under Pressure (Comp %) | Left Half-Space Share | Mean ± Std Pass Length |
| --- | --- | ---: | ---: | --- | ---: | --- |
| **Toni Kroos** | **545 (89.7%)** | **87** | **10** | **73 (90.4%)** | **32.1%** | **17.2m ± 10.8m** |
| Joshua Kimmich | 411 (89.3%) | 45 | 0 | 41 (92.7%) | 0.5% | 15.2m ± 8.3m |
| Robert Andrich | 234 (89.3%) | 27 | 4 | 15 (80.0%) | 22.2% | 14.7m ± 9.3m |
| İlkay Gündoğan | 168 (86.3%) | 11 | 3 | 25 (72.0%) | 18.5% | 13.6m ± 9.0m |

---

## Real Madrid Open-Play Study (45 Matches — La Liga + 3 UCL Finals)

All 45 post-2014 Real Madrid matches in StatsBomb Open Data (including 11 El Clásicos and the 2016, 2017, and 2018 UEFA Champions League Finals) were independently verified in [`outputs/verification_report_madrid.json`](outputs/verification_report_madrid.json) (45/45 official score reconciliation + Python vs. DuckDB SQL cross-checks + converged Markov-chain xT):

| Player | Passes (Comp %) | Open-Play Prog. Passes | Open-Play Switches (>35m) | Under Pressure (Comp %) | Left Half-Space Share | Open-Play Pass xT |
| --- | --- | ---: | ---: | --- | ---: | ---: |
| **Toni Kroos** | **3,408 (90.7%)** | **492** | **147** | **374 (87.7%)** | **36.2%** | **+5.50** |
| Luka Modrić | 2,641 (89.3%) | 374 | 72 | 328 (87.5%) | 12.7% | +7.28 |
| Casemiro | 1,240 (86.5%) | 145 | 73 | 179 (76.5%) | 27.3% | +1.22 |

> **Key Finding:** Across 45 Real Madrid matches, Kroos completed **147 open-play switches > 35m**—more than Luka Modrić (72) and Casemiro (73) **combined**—with **36.2%** of all his passes coming from the Left Half-Space ("Kroos Zone").

### 9:16 Vertical Instagram Reel Visuals & Voiced MP4 (1080×1920, 30 fps)
- **Animated Reel MP4 (with Neural Voiceover + Burned-In & Embedded Captions):** [`outputs/01_the_kroos_vacuum_reel.mp4`](outputs/01_the_kroos_vacuum_reel.mp4)
- **Subtitle Track (SRT):** [`outputs/01_the_kroos_vacuum_reel.srt`](outputs/01_the_kroos_vacuum_reel.srt)
- [`outputs/kroos_real_madrid_reel_9x16.png`](outputs/kroos_real_madrid_reel_9x16.png)
- [`outputs/kroos_zone_euro2024_reel_9x16.png`](outputs/kroos_zone_euro2024_reel_9x16.png)
- Story #1 Reel Script: [`stories/01-the-kroos-vacuum-reel.md`](stories/01-the-kroos-vacuum-reel.md)

---

## Core Architecture: Verified Math Only

1. **Deterministic Engine (`src/football_analytics/`):** All coordinate transforms, progressive passes, switches, and valuation models live in versioned Python/DuckDB modules—never raw LLM arithmetic.
2. **Automated Guardrails (`verify.py`):** Every output is checked against domain invariants (probability bounds, Markov row sums, pitch coordinate bounds, match-score reconciliation, sample-size warnings).
3. **Test Suite (`tests/`):** Full `pytest` coverage across coordinate math, verification guardrails, metric calculations, and plot generation.

---

## Quickstart

```bash
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"

# Ingest Germany Euro 2024 StatsBomb Open Data into local DuckDB
.\.venv\Scripts\python.exe -m football_analytics.ingest_statsbomb

# Generate the Kroos Zone pitch visualization
.\.venv\Scripts\python.exe -m football_analytics.plots

# Run verification tests and linter
.\.venv\Scripts\python.exe -m pytest -v
.\.venv\Scripts\ruff.exe check src tests
```
