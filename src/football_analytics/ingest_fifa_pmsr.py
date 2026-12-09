"""Download and parse FIFA World Cup 2026 Post Match Summary Reports (FIFA Training Centre PDFs).

Per player and match we read: position, minutes played (from the lineup page's substitution
and red-card icons), and the "In Possession - Distributions" table (passes, switches, line
breaks, ball progressions). Team totals on the Key Statistics page are kept for cross-checks.

FIFA's terms allow private, non-commercial use of this content. Publishing derived data
needs FIFA's written permission (Terms of Service, sections 5.3 and 6.2).
"""

from __future__ import annotations

import logging
import re
import time
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path

import duckdb
import pandas as pd
import pdfplumber

ROOT = Path(__file__).resolve().parents[2]
RAW_DIR = ROOT / "data" / "raw" / "fifa_wc2026_pmsr"
DB_PATH = ROOT / "data" / "processed" / "fifa_wc2026.duckdb"
SITE = "https://www.fifatrainingcentre.com"
HUB_PAGES = [
    f"{SITE}/en/fifa-world-cup-2026/match-report-hub.php",
    f"{SITE}/en/fifa-world-cup-2026/match-report-hub-knockout-stage.php",
]
PDF_HREF = re.compile(r'href="(/media/native/tournaments/fifa-world-cup/2026/PMSR-M[^"]+\.pdf)"', re.IGNORECASE)
USER_AGENT = "Mozilla/5.0 (research script; football-analytics)"
DOWNLOAD_DELAY_S = 1.5

SUB_OFF = (0.8627, 0.149, 0.149)
SUB_ON = (0.0196, 0.5882, 0.4118)
YELLOW = (0.9843, 0.749, 0.1412)
RED_CARD = (0.973, 0.443, 0.443)
MID_X = 480.0  # lineup page splits home (left) and away (right) at the page centre
# The goal-timeline chart sits between these bounds; minute markers can sit as far in as x=640.
LEFT_COL_MAX_X = 300.0
RIGHT_COL_MIN_X = 630.0

DIST_COLUMNS = [
    "passes_att", "passes_comp", "pass_pct", "switches", "crosses_att", "crosses_comp",
    "lb_att", "lb_comp", "lb_pct", "ball_progressions", "take_ons", "step_ins", "attempts", "goals",
]  # fmt: skip
DIST_ROW = re.compile(r"^(\d{1,2})\s+(.+?)\s+((?:(?:\d+%?|-)\s+){13}(?:\d+%?|-))$")
TEAM_TOTALS = re.compile(r"^(\d+) \((\d+)\) Total Passes \(Complete\) (\d+) \((\d+)\)$")
TEAM_LINE_BREAKS = re.compile(r"^(\d+) Completed Line Breaks (\d+)$")
HEADER = re.compile(r"^\s*(.+?) (\d+) - (\d+) (.+)$")
STAGE = re.compile(r"^(.+?) - Match (\d+)$")

logging.getLogger("pdfminer").setLevel(logging.ERROR)


# ---------------------------------------------------------------- download


def report_urls(hub_pages: list[str] = HUB_PAGES) -> list[str]:
    hrefs: set[str] = set()
    for page in hub_pages:
        html = _get(page).decode("utf-8", errors="ignore")
        hrefs.update(PDF_HREF.findall(html))
    return sorted(SITE + urllib.parse.quote(h) for h in hrefs)


def _get(url: str) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=60) as resp:
        return resp.read()


def match_no(name: str) -> int:
    return int(re.search(r"PMSR-M(\d+)", name, re.IGNORECASE).group(1))


def download_reports(raw_dir: Path = RAW_DIR) -> list[Path]:
    """Fetch every report once (cached on disk), politely spaced."""
    raw_dir.mkdir(parents=True, exist_ok=True)
    paths: list[Path] = []
    for url in report_urls():
        out = raw_dir / f"M{match_no(url):03d}.pdf"
        if not out.exists():
            out.write_bytes(_get(url))
            time.sleep(DOWNLOAD_DELAY_S)
        paths.append(out)
    return paths


# ---------------------------------------------------------------- parsing


@dataclass(frozen=True)
class LineupRow:
    side: int  # 0 = home (left column), 1 = away (right column)
    number: int
    position: str
    name: str
    starter: bool
    sub_on: int | None
    sub_off: int | None
    red: int | None


def _near(color: object, target: tuple[float, float, float]) -> bool:
    return isinstance(color, tuple) and len(color) == 3 and all(abs(a - b) < 0.02 for a, b in zip(color, target, strict=True))


def _icon_kind(page: pdfplumber.page.Page, word: dict) -> str:
    """Classify a minute marker by the coloured icon drawn just left of it."""
    tagged = [("curve", o) for o in page.curves] + [("rect", o) for o in page.rects]
    left = [(k, o) for k, o in tagged if abs(o["top"] - word["top"]) < 8 and word["x0"] - 22 < o["x0"] < word["x0"]]
    colors = [o.get("non_stroking_color") for _, o in left]
    if any(k == "rect" and _near(o.get("non_stroking_color"), RED_CARD) for k, o in left):
        return "red"
    if any(_near(c, SUB_OFF) for c in colors):
        return "off"
    if any(_near(c, SUB_ON) for c in colors):
        return "on"
    if any(_near(c, YELLOW) for c in colors):
        return "yellow"
    return "other"


def _minute(text: str) -> int:
    parts = [int(p) for p in re.findall(r"\d+", text)]
    return min(sum(parts), 120)


def _row_words(words: list[dict]) -> list[list[dict]]:
    rows: dict[int, list[dict]] = {}
    for w in words:
        rows.setdefault(round(w["top"] / 3), []).append(w)
    return [sorted(rows[k], key=lambda w: w["x0"]) for k in sorted(rows)]


def _player_from_tokens(tokens: list[dict], side: int) -> tuple[int, str, str] | None:
    """Left rows read '8 MF Fabian RUIZ'; right rows read 'Nicolas TAGLIAFICO DF 3' (pos may be glued: 'FW10')."""
    texts = [t["text"] for t in tokens if not t["text"].endswith("'")]
    if side == 0:
        if len(texts) < 2 or not texts[0].isdigit():
            return None
        pos, first = texts[1][:2], texts[1][2:]
        name = " ".join([first, *texts[2:]] if first else texts[2:])
        return int(texts[0]), pos, name
    if len(texts) < 2:
        return None
    last, rest = texts[-1], texts[:-1]
    m = re.fullmatch(r"(GK|DF|MF|FW)(\d+)", last)
    if m:
        return int(m.group(2)), m.group(1), " ".join(rest)
    if last.isdigit() and rest and rest[-1] in {"GK", "DF", "MF", "FW"}:
        return int(last), rest[-1], " ".join(rest[:-1])
    return None


def parse_lineups(page: pdfplumber.page.Page) -> list[LineupRow]:
    words = page.extract_words()
    subs_top = min((w["top"] for w in words if w["text"] == "SUBSTITUTES"), default=page.height)
    out: list[LineupRow] = []
    for row in _row_words(words):
        for side in (0, 1):
            col = [w for w in row if (w["x0"] < MID_X) == (side == 0)]
            col = [w for w in col if (w["x0"] < LEFT_COL_MAX_X if side == 0 else w["x0"] > RIGHT_COL_MIN_X)]
            player = _player_from_tokens(col, side)
            if player is None:
                continue
            marks = {"on": None, "off": None, "red": None}
            for w in col:
                if w["text"].endswith("'"):
                    kind = _icon_kind(page, w)
                    if kind in marks and marks[kind] is None:
                        marks[kind] = _minute(w["text"])
            starter = row[0]["top"] < subs_top
            out.append(LineupRow(side, *player, starter, marks["on"], marks["off"], marks["red"]))
    return out


def minutes_played(row: LineupRow, match_end: int) -> int:
    start = 0 if row.starter else row.sub_on
    if start is None:
        return 0
    ends = [m for m in (row.sub_off, row.red) if m is not None]
    return max(0, min([match_end, *ends]) - start)


def parse_distributions(text: str) -> list[dict]:
    rows = []
    for line in text.splitlines():
        m = DIST_ROW.match(line.strip())
        if not m:
            continue
        values = m.group(3).split()
        rec = {"number": int(m.group(1)), "name": m.group(2)}
        for col, v in zip(DIST_COLUMNS, values, strict=True):
            rec[col] = None if v == "-" else int(v.rstrip("%"))
        rows.append(rec)
    return rows


@dataclass(frozen=True)
class MatchMeta:
    match_no: int
    stage: str
    home: str
    away: str
    home_goals: int
    away_goals: int
    match_end: int
    home_passes: tuple[int, int]
    away_passes: tuple[int, int]
    line_breaks: tuple[int, int]


def _page_texts(pdf: pdfplumber.PDF) -> list[str]:
    """Text of the pages we parse only: the 3 summary pages and the 'Distributions' pages near the end.

    Text extraction is the slow part, so other pages are left as empty strings.
    """
    texts = [""] * len(pdf.pages)
    for i in range(min(3, len(pdf.pages))):
        texts[i] = pdf.pages[i].extract_text() or ""
    found = 0
    for i in range(len(pdf.pages) - 1, 2, -1):
        head = pdf.pages[i].crop((0, 0, pdf.pages[i].width, 60)).extract_text() or ""
        if "In Possession - Distributions" in head:
            texts[i] = pdf.pages[i].extract_text() or ""
            found += 1
            if found == 2:
                break
    return texts


def _match_end(lineups: list[LineupRow]) -> int:
    """Extra time when any substitution happens after the 90th minute plus stoppage cushion."""
    late = [m for r in lineups for m in (r.sub_on, r.sub_off) if m is not None and m > 100]
    return 120 if late else 90


def parse_report(path: Path) -> tuple[MatchMeta, pd.DataFrame]:
    with pdfplumber.open(path) as pdf:
        texts = _page_texts(pdf)
        lineup_idx = next(i for i, t in enumerate(texts) if "Match Summary - Teams" in t)
        lineups = parse_lineups(pdf.pages[lineup_idx])

    first = [ln for ln in texts[0].splitlines() if ln.strip()]
    hm, st = HEADER.match(first[0]), STAGE.match(first[1].strip())
    stats = texts[next(i for i, t in enumerate(texts) if "Match Summary - Key Statistics" in t)].splitlines()
    tp = next(TEAM_TOTALS.match(s.strip()) for s in stats if TEAM_TOTALS.match(s.strip()))
    lb = next(TEAM_LINE_BREAKS.match(s.strip()) for s in stats if TEAM_LINE_BREAKS.match(s.strip()))
    end = _match_end(lineups)
    meta = MatchMeta(
        match_no=int(st.group(2)), stage=st.group(1), home=hm.group(1).strip(), away=hm.group(4).strip(),
        home_goals=int(hm.group(2)), away_goals=int(hm.group(3)), match_end=end,
        home_passes=(int(tp.group(1)), int(tp.group(2))), away_passes=(int(tp.group(3)), int(tp.group(4))),
        line_breaks=(int(lb.group(1)), int(lb.group(2))),
    )  # fmt: skip

    teams = (meta.home, meta.away)
    frames = []
    for side, team in enumerate(teams):
        dist_text = next(t for t in texts if f"In Possession - Distributions {team}" in t)
        dist = pd.DataFrame(parse_distributions(dist_text))
        roster = pd.DataFrame(
            [{"number": r.number, "position": r.position, "lineup_name": r.name, "starter": r.starter,
              "minutes": minutes_played(r, end)} for r in lineups if r.side == side]
        )  # fmt: skip
        merged = dist.merge(roster, on="number", how="left")
        merged.insert(0, "team", team)
        merged.insert(0, "opponent", teams[1 - side])
        merged.insert(0, "match_no", meta.match_no)
        frames.append(merged)
    return meta, pd.concat(frames, ignore_index=True)


def ingest(raw_dir: Path = RAW_DIR, db_path: Path = DB_PATH, download: bool = True) -> Path:
    paths = download_reports(raw_dir) if download else sorted(raw_dir.glob("M*.pdf"))
    metas, players = [], []
    for p in paths:
        meta, df = parse_report(p)
        metas.append(meta.__dict__)
        players.append(df)
    matches = pd.DataFrame(metas)
    for col in ("home_passes", "away_passes", "line_breaks"):
        matches[[f"{col}_a", f"{col}_b"]] = pd.DataFrame(matches.pop(col).tolist(), index=matches.index)
    player_matches = pd.concat(players, ignore_index=True)

    db_path.parent.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(str(db_path))
    try:
        con.register("m", matches)
        con.register("pm", player_matches)
        con.execute("CREATE OR REPLACE TABLE matches AS SELECT * FROM m")
        con.execute("CREATE OR REPLACE TABLE player_matches AS SELECT * FROM pm")
    finally:
        con.close()
    return db_path


if __name__ == "__main__":
    out = ingest()
    print(f"Saved FIFA WC 2026 post-match data to {out}")
