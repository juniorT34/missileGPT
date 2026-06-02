"""Session Logger for Missile Command.

Persists game session data (scores, hit rates, wave configurations, and the
full event log) to timestamped JSON files for later review and comparison.
"""

import json
import os
from datetime import datetime
from typing import Any, Dict, List


def save_session(
    session_log: List[Dict[str, Any]],
    mode: str,
    total_time: float,
    cities_lost: int,
    shots_fired: int,
    hits: int,
    wave_configs_used: List[Dict[str, Any]],
) -> str:
    """Save a completed game session to a JSON file.

    The file is written to the current working directory with a name of the
    form ``session_YYYYMMDD_HHMMSS.json``.

    Parameters
    ----------
    session_log:
        The full list of session-log entries recorded during the game.
    mode:
        Game mode identifier (e.g. ``"classic"``, ``"adaptive"``).
    total_time:
        Total elapsed play time in seconds.
    cities_lost:
        Number of cities destroyed during the session.
    shots_fired:
        Total number of shots the player fired.
    hits:
        Number of shots that successfully hit a target.
    wave_configs_used:
        Ordered list of wave-configuration dicts used during the session.

    Returns
    -------
    str
        The filename (basename) of the saved JSON file.
    """
    hit_rate: float = hits / shots_fired if shots_fired > 0 else 0.0

    session_data: Dict[str, Any] = {
        "mode": mode,
        "total_time": total_time,
        "cities_lost": cities_lost,
        "shots_fired": shots_fired,
        "hits": hits,
        "hit_rate": hit_rate,
        "wave_configs_used": wave_configs_used,
        "session_log": session_log,
    }

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    filename = f"session_{timestamp}.json"
    filepath = os.path.join(os.getcwd(), filename)

    with open(filepath, "w", encoding="utf-8") as fh:
        json.dump(session_data, fh, indent=2, ensure_ascii=False)

    return filename
