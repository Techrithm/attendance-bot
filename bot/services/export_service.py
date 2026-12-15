from datetime import datetime
from pathlib import Path
from typing import Optional

import matplotlib

# Use non-interactive backend so Matplotlib works safely in bot threads and servers
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd

from bot.services.analytics_service import get_subject_wise_analytics
from database.db import get_connection

EXPORTS_DIR = Path(__file__).resolve().parents[2] / "exports"
EXPORTS_DIR.mkdir(parents=True, exist_ok=True)


def _fetch_attendance_dataframe(user_id: int) -> pd.DataFrame:
    """Load all attendance records for a user into a formatted Pandas DataFrame."""
    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT
                lecture_date,
                subject_name,
                subject_code,
                status,
                marked_by,
                marked_at
            FROM attendance
            WHERE user_id = ?
            ORDER BY lecture_date DESC, id DESC;
            """,
            (user_id,),
        ).fetchall()

    if not rows:
        return pd.DataFrame()

    df = pd.DataFrame([dict(row) for row in rows])
    df.columns = [
        "Date",
        "Subject",
        "Subject Code",
        "Status",
        "Marked By",
        "Recorded At",
    ]
    return df


def export_attendance_csv(user_id: int) -> Optional[Path]:
    """Export the user's attendance log to a temporary CSV file."""
    df = _fetch_attendance_dataframe(user_id)
    if df.empty:
        return None

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    file_path = EXPORTS_DIR / f"attendance_{user_id}_{timestamp}.csv"
    df.to_csv(file_path, index=False)
    return file_path


def export_attendance_excel(
    user_id: int, target_pct: float
) -> Optional[Path]:
    """Export a two-sheet Excel workbook (Attendance Log + Subject Summary)."""
    log_df = _fetch_attendance_dataframe(user_id)
    if log_df.empty:
        return None

    subjects = get_subject_wise_analytics(user_id, target_pct)
    summary_rows = [
        {
            "Subject": sub["subject_name"],
            "Subject Code": sub["subject_code"],
            "Present": sub["present"],
            "Absent": sub["absent"],
            "Cancelled": sub["cancelled"],
            "Conducted": sub["conducted"],
            "Attendance %": round(sub["percentage"], 2),
            "Status": "Below Target" if sub["below_target"] else "On Track",
        }
        for sub in subjects
    ]
    summary_df = pd.DataFrame(summary_rows)

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    file_path = EXPORTS_DIR / f"attendance_{user_id}_{timestamp}.xlsx"

    with pd.ExcelWriter(file_path, engine="openpyxl") as writer:
        log_df.to_excel(writer, sheet_name="Attendance Log", index=False)
        summary_df.to_excel(writer, sheet_name="Subject Summary", index=False)

    return file_path


def generate_attendance_chart(
    user_id: int, target_pct: float
) -> Optional[Path]:
    """Generate a subject-wise attendance bar chart PNG against the target line."""
    subjects = get_subject_wise_analytics(user_id, target_pct)
    conducted_subjects = [sub for sub in subjects if sub["conducted"] > 0]

    if not conducted_subjects:
        return None

    labels = [
        f"{sub['subject_name']}\n({sub['subject_code']})"
        for sub in conducted_subjects
    ]
    percentages = [round(sub["percentage"], 1) for sub in conducted_subjects]
    colors = [
        "#e74c3c" if sub["below_target"] else "#2ecc71"
        for sub in conducted_subjects
    ]

    fig, ax = plt.subplots(figsize=(max(6, len(labels) * 1.6), 5))
    bars = ax.bar(labels, percentages, color=colors, width=0.55)

    ax.axhline(
        y=target_pct,
        color="#2c3e50",
        linestyle="--",
        linewidth=1.5,
        label=f"Target ({target_pct:.0f}%)",
    )

    # Print exact percentage above each bar
    for bar, pct in zip(bars, percentages):
        ax.text(
            bar.get_x() + bar.get_width() / 2,
            bar.get_height() + 2,
            f"{pct:.1f}%",
            ha="center",
            va="bottom",
            fontsize=9,
            fontweight="bold",
        )

    ax.set_ylim(0, 112)
    ax.set_ylabel("Attendance (%)")
    ax.set_title("Subject-Wise Attendance Summary")
    ax.legend(loc="upper right")
    ax.grid(axis="y", linestyle=":", alpha=0.5)
    plt.tight_layout()

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    file_path = EXPORTS_DIR / f"chart_{user_id}_{timestamp}.png"
    fig.savefig(file_path, dpi=150)
    plt.close(fig)
    return file_path


def cleanup_file(file_path: Optional[Path]) -> None:
    """Delete a temporary export or chart file after sending it."""
    if file_path and file_path.exists():
        try:
            file_path.unlink()
        except OSError:
            pass