"""Publication-ready mplsoccer visualizations backed by verified metrics."""

from __future__ import annotations

from pathlib import Path

import duckdb
import matplotlib
import matplotlib.pyplot as plt
import pandas as pd
from matplotlib import patches
from mplsoccer import Pitch

from football_analytics.kroos_metrics import (
    compute_midfield_buildup_profile,
    is_open_play_pass,
    is_progressive_pass,
    is_switch_of_play,
)

matplotlib.use("Agg")

DEFAULT_DB = Path(__file__).resolve().parents[2] / "data" / "processed" / "euro2024_germany.duckdb"
DEFAULT_OUT = Path(__file__).resolve().parents[2] / "outputs" / "kroos_zone_euro2024.png"

BG_COLOR = "#0F1419"
PITCH_COLOR = "#161D24"
LINE_COLOR = "#4A5568"
TEXT_PRIMARY = "#F7FAFC"
TEXT_SECONDARY = "#A0AEC0"
ACCENT_GOLD = "#F6C945"
ACCENT_CYAN = "#38BDF8"
ZONE_FILL = "#F6C945"


def plot_kroos_zone_from_events(
    events: pd.DataFrame,
    output_path: Path = DEFAULT_OUT,
    player_name: str = "Toni Kroos",
) -> Path:
    """Render a 2-panel pitch visual of progressive passes and >35m switches."""
    profile = compute_midfield_buildup_profile(events, player_name)
    if not profile.verification.passed:
        raise ValueError(f"Metric verification failed: {profile.verification.errors}")

    completed = events[
        (events["type"] == "Pass")
        & (events["player"] == player_name)
        & events["pass_outcome"].isna()
        & events["x"].notna()
        & events["y"].notna()
        & events["pass_end_x"].notna()
        & events["pass_end_y"].notna()
    ].copy()
    if "pass_type" in completed.columns:
        completed = completed[completed["pass_type"].map(is_open_play_pass)]

    prog_mask = [
        is_progressive_pass(r.x, r.y, r.pass_end_x, r.pass_end_y)
        for r in completed.itertuples(index=False)
    ]
    switch_mask = [
        is_switch_of_play(r.x, r.y, r.pass_end_x, r.pass_end_y)
        for r in completed.itertuples(index=False)
    ]
    prog_df = completed[prog_mask]
    switch_df = completed[switch_mask]

    pitch = Pitch(
        pitch_type="statsbomb",
        pitch_color=PITCH_COLOR,
        line_color=LINE_COLOR,
        linewidth=1.2,
    )

    fig, axes = plt.subplots(1, 2, figsize=(16, 7.6), facecolor=BG_COLOR)
    fig.subplots_adjust(left=0.03, right=0.97, top=0.80, bottom=0.11, wspace=0.06)

    for ax in axes:
        pitch.draw(ax=ax)
        ax.set_facecolor(BG_COLOR)
        kroos_box = patches.Rectangle(
            (30, 12),
            50,
            22,
            linewidth=1.5,
            edgecolor=ZONE_FILL,
            facecolor=ZONE_FILL,
            alpha=0.14,
            linestyle="--",
            zorder=2,
        )
        ax.add_patch(kroos_box)

    # Panel 1: Completed Progressive Passes
    pitch.arrows(
        prog_df["x"],
        prog_df["y"],
        prog_df["pass_end_x"],
        prog_df["pass_end_y"],
        width=1.6,
        headwidth=4.5,
        headlength=4.5,
        color=ACCENT_CYAN,
        alpha=0.72,
        ax=axes[0],
        zorder=3,
    )
    axes[0].text(
        31.5,
        14.2,
        f"LEFT HALF-SPACE ('KROOS ZONE')\n{profile.left_half_space_pass_share:.1%} of all passes",
        color=ACCENT_GOLD,
        fontsize=8.5,
        fontweight="bold",
        va="top",
        bbox={"facecolor": BG_COLOR, "edgecolor": ACCENT_GOLD, "alpha": 0.88, "boxstyle": "round,pad=0.35"},
        zorder=5,
    )
    axes[0].set_title(
        f"Open-Play Progressive Passes (n = {profile.progressive_passes})",
        color=TEXT_PRIMARY,
        fontsize=13,
        fontweight="bold",
        pad=10,
    )

    # Panel 2: Switches of Play (>35m lateral)
    pitch.arrows(
        switch_df["x"],
        switch_df["y"],
        switch_df["pass_end_x"],
        switch_df["pass_end_y"],
        width=2.2,
        headwidth=5.5,
        headlength=5.5,
        color=ACCENT_GOLD,
        alpha=0.90,
        ax=axes[1],
        zorder=3,
    )
    axes[1].set_title(
        f"Open-Play Switches > 35m (n = {profile.switches_of_play})",
        color=TEXT_PRIMARY,
        fontsize=13,
        fontweight="bold",
        pad=10,
    )

    fig.suptitle(
        "The Kroos Zone — Deep Buildup Progression & Tempo Control (Euro 2024)",
        color=TEXT_PRIMARY,
        fontsize=17,
        fontweight="bold",
        y=0.94,
    )
    fig.text(
        0.5,
        0.875,
        (
            f"{player_name} | 5 Matches | {profile.passes_completed}/{profile.passes_attempted} Passes "
            f"({profile.completion_rate:.1%}) | Under Pressure: {profile.under_pressure_completion_rate:.1%} "
            f"({profile.under_pressure_passes} att) | Pass Length: {profile.mean_pass_length_m:.1f}m ± {profile.std_pass_length_m:.1f}m"
        ),
        color=TEXT_SECONDARY,
        fontsize=10.5,
        ha="center",
    )
    fig.text(
        0.5,
        0.04,
        "Data: StatsBomb Open Data (UEFA Euro 2024) | Direction of attack: Left -> Right | Verified by football-analytics engine",
        color=TEXT_SECONDARY,
        fontsize=9,
        ha="center",
    )

    output_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(output_path, dpi=220, facecolor=BG_COLOR)
    plt.close(fig)
    return output_path


def generate_kroos_zone_chart(
    db_path: Path = DEFAULT_DB, output_path: Path = DEFAULT_OUT
) -> Path:
    con = duckdb.connect(str(db_path), read_only=True)
    try:
        events = con.execute("SELECT * FROM events").df()
    finally:
        con.close()
    return plot_kroos_zone_from_events(events, output_path=output_path)


if __name__ == "__main__":
    saved = generate_kroos_zone_chart()
    print(f"Saved chart to {saved}")
