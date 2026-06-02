"""Session Comparator for Missile Command.

A command-line tool that reads two session JSON files produced by
``session_logger.py`` and prints a formatted side-by-side comparison table.

Usage::

    python compare.py session_20260601_140000.json session_20260601_143000.json
"""

import argparse
import json
import sys
from typing import Any, Dict


# ---------------------------------------------------------------------------
# Formatting helpers
# ---------------------------------------------------------------------------


def _format_time(seconds: float) -> str:
    """Return *seconds* as a human-friendly ``Xm Ys`` string."""
    minutes = int(seconds) // 60
    secs = int(seconds) % 60
    if minutes > 0:
        return f"{minutes}m {secs:02d}s"
    return f"{secs}s"


def _format_pct(value: float) -> str:
    """Return *value* (0-1 range) as a percentage string."""
    return f"{value * 100:.1f}%"


def _load_session(path: str) -> Dict[str, Any]:
    """Load and return a session JSON file.

    Raises
    ------
    SystemExit
        If the file cannot be found or contains invalid JSON.
    """
    try:
        with open(path, "r", encoding="utf-8") as fh:
            return json.load(fh)
    except FileNotFoundError:
        print(f"Error: file not found: {path}", file=sys.stderr)
        sys.exit(1)
    except json.JSONDecodeError as exc:
        print(f"Error: invalid JSON in {path}: {exc}", file=sys.stderr)
        sys.exit(1)


# ---------------------------------------------------------------------------
# Table rendering
# ---------------------------------------------------------------------------

_TOTAL_CITIES = 6


def _extract_metrics(data: Dict[str, Any]) -> Dict[str, str]:
    """Pull display-ready metric strings from a session dict."""
    mode = str(data.get("mode", "N/A"))
    total_time = _format_time(float(data.get("total_time", 0)))
    hit_rate = _format_pct(float(data.get("hit_rate", 0)))
    cities_lost = int(data.get("cities_lost", 0))
    cities_survived = str(_TOTAL_CITIES - cities_lost)
    waves = str(len(data.get("wave_configs_used", [])))
    shots = str(int(data.get("shots_fired", 0)))

    # Total score is optional – may not be present in every session file.
    score_raw = data.get("total_score") or data.get("score")
    score = str(int(score_raw)) if score_raw is not None else "N/A"

    return {
        "Mode": mode,
        "Session time": total_time,
        "Hit rate": hit_rate,
        "Cities survived": cities_survived,
        "Waves completed": waves,
        "Total shots fired": shots,
        "Total score": score,
    }


def _print_table(
    metrics1: Dict[str, str],
    metrics2: Dict[str, str],
    label1: str,
    label2: str,
) -> None:
    """Print a nicely formatted ASCII comparison table."""
    # Determine column widths
    metric_names = list(metrics1.keys())
    col_metric = max(len(name) for name in metric_names)
    col_val1 = max(max(len(v) for v in metrics1.values()), len(label1))
    col_val2 = max(max(len(v) for v in metrics2.values()), len(label2))

    # Ensure minimum widths for readability
    col_metric = max(col_metric, 18)
    col_val1 = max(col_val1, 14)
    col_val2 = max(col_val2, 14)

    sep = f"+-{'-' * col_metric}-+-{'-' * col_val1}-+-{'-' * col_val2}-+"

    header = (
        f"| {'Metric':<{col_metric}} "
        f"| {label1:<{col_val1}} "
        f"| {label2:<{col_val2}} |"
    )

    print(sep)
    print(header)
    print(sep)

    for name in metric_names:
        v1 = metrics1[name]
        v2 = metrics2[name]
        row = (
            f"| {name:<{col_metric}} "
            f"| {v1:<{col_val1}} "
            f"| {v2:<{col_val2}} |"
        )
        print(row)

    print(sep)


# ---------------------------------------------------------------------------
# CLI entry point
# ---------------------------------------------------------------------------


def main() -> None:
    """Parse arguments and print the comparison table."""
    parser = argparse.ArgumentParser(
        description="Compare two Missile Command session JSON files.",
    )
    parser.add_argument(
        "file1",
        help="Path to the first session JSON file.",
    )
    parser.add_argument(
        "file2",
        help="Path to the second session JSON file.",
    )
    args = parser.parse_args()

    data1 = _load_session(args.file1)
    data2 = _load_session(args.file2)

    metrics1 = _extract_metrics(data1)
    metrics2 = _extract_metrics(data2)

    _print_table(metrics1, metrics2, label1=args.file1, label2=args.file2)


if __name__ == "__main__":
    main()
