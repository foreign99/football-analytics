# Story #1 (Instagram Reel Script — 45s): The Kroos Vacuum

> **Core Thesis:** Real Madrid didn't just lose a midfielder when Toni Kroos retired—they lost the deep thermostat that made a team of superstars work.
> **Verification Status:** All Euro 2024 numbers independently cross-checked (Python vs. DuckDB SQL + official score reconciliation + Markov xT invariants) in `outputs/verification_report.json`. La Liga 2021–24 totals sourced from FBref/Opta.

---

## Script & Shot List (9:16 Vertical Reel)

### 0:00–0:05 | HOOK (Pattern Interrupt)
- **Visual:** Bold dark-mode stat card: *"Real Madrid added the best attackers in the world. Why did they lose control of big games?"*
- **Voiceover:** *"Everyone thinks Real Madrid's problem is up front. The data says it started 50 yards behind them—the day Toni Kroos retired."*

### 0:05–0:16 | BEAT 1 — The Counterintuitive Post-Casemiro Shift
- **Visual:** Animated 3-bar chart of Kroos's La Liga passes per 90 (2021–24):
  - `2021–22 (with Casemiro)`: **93.1 passes / 90** (95.1%)
  - `2022–23 (post-Casemiro)`: **98.9 passes / 90** (94.4%)
  - `2023–24 (age 34, UCL + Liga double)`: **102.4 passes / 90** (94.7%)
- **Voiceover:** *"When Casemiro left in 2022, Ancelotti dropped Kroos deeper. Most fans thought his legs were gone. Instead, his passing volume went UP three seasons in a row—peaking at 102 passes per 90 at age 34."*

### 0:16–0:30 | BEAT 2 — Inside "The Kroos Zone" (Spatial Proof)
- **Visual:** Zoom into `outputs/kroos_zone_euro2024.png` — highlight the dashed gold **Left Half-Space** box (`32.1% of all passes`), then animate the **87 open-play progressive passes** and **10 switches > 35m**.
- **Voiceover:** *"Look at his final tournament at Euro 2024. Nearly one-third of all his passes came from this exact left pocket outside the opponent's press. From there: 87 open-play progressive passes—over 3x his pivot partner—10 switches over 35 meters, and 90.4% accuracy while under pressure."*

### 0:30–0:42 | BEAT 3 — Why Superstars Can't Replace a Thermostat
- **Visual:** Split-screen tactical graphic: **Controlled Tempo (Kroos)** vs. **Stretched Transition Chaos (Post-Kroos)**.
- **Voiceover:** *"Vinícius, Mbappé, and Bellingham are built for chaos and speed. Kroos was the thermostat who decided when to speed up and when to put a game to sleep. Without that deep controller, big matches turn into basketball games—and elite teams punish you."*

### 0:42–0:45 | CLOSER / CTA
- **Visual:** Clean end card: *"Next up: Which 3 midfielders in Europe actually match Kroos's profile? Follow for Part 2."*
- **Voiceover:** *"Next reel: we run a similarity model across Europe's top 5 leagues to find who can actually fill the Kroos vacuum."*
