"""LLM Adversary Module for Missile Command.

Uses the Anthropic Claude API to adaptively generate wave configurations
based on the player's recent behaviour, making the game progressively
more challenging without being unfair.
"""

import json
import sys
from typing import Any, Dict, List, Optional

try:
    import anthropic
except ImportError:
    print(
        "[llm_adversary] WARNING: 'anthropic' package not installed. "
        "LLM features will be unavailable. Install with: pip install anthropic",
        file=sys.stderr,
    )
    anthropic = None  # type: ignore[assignment]

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

_MODEL = "claude-haiku"

_SYSTEM_PROMPT = (
    "You are an adaptive game AI for Missile Command. "
    "Analyse the player's recent behaviour and return a JSON object with "
    "updated wave parameters to make the game more challenging without being "
    "unfair. Only return valid JSON, no explanation."
)

# Safe parameter ranges (inclusive)
_RANGES: Dict[str, tuple] = {
    "spawn_rate": (0.3, 5.0),
    "speed_min": (30, 300),
    "speed_max": (50, 500),
    "split_chance": (0.0, 0.7),
    "split_altitude": (0.2, 0.8),
}

_REQUIRED_KEYS = [
    "spawn_rate",
    "speed_min",
    "speed_max",
    "split_chance",
    "split_altitude",
    "target_weights",
]


# ---------------------------------------------------------------------------
# Validation helpers
# ---------------------------------------------------------------------------


def _clamp(value: float, lo: float, hi: float) -> float:
    """Clamp *value* between *lo* and *hi* inclusive."""
    return max(lo, min(hi, value))


def _validate_config(raw: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Validate and sanitise the raw config dict returned by the LLM.

    Returns a clean config dict on success, or ``None`` if the data is
    fundamentally invalid (e.g. missing keys, wrong types).
    """
    # --- Check all required keys exist ---
    for key in _REQUIRED_KEYS:
        if key not in raw:
            print(
                f"[llm_adversary] Validation failed: missing key '{key}'",
                file=sys.stderr,
            )
            return None

    config: Dict[str, Any] = {}

    # --- Validate and clamp numeric ranges ---
    try:
        for key, (lo, hi) in _RANGES.items():
            config[key] = _clamp(float(raw[key]), lo, hi)
    except (TypeError, ValueError) as exc:
        print(
            f"[llm_adversary] Validation failed for '{key}': {exc}",
            file=sys.stderr,
        )
        return None

    # --- Ensure speed_max >= speed_min ---
    if config["speed_max"] < config["speed_min"]:
        config["speed_max"] = config["speed_min"]

    # --- Validate target_weights ---
    tw = raw.get("target_weights")
    if not isinstance(tw, dict):
        print(
            "[llm_adversary] Validation failed: 'target_weights' is not a dict",
            file=sys.stderr,
        )
        return None

    if "city" not in tw or "base" not in tw:
        print(
            "[llm_adversary] Validation failed: 'target_weights' must contain "
            "'city' and 'base' keys",
            file=sys.stderr,
        )
        return None

    try:
        city_w = float(tw["city"])
        base_w = float(tw["base"])
    except (TypeError, ValueError) as exc:
        print(
            f"[llm_adversary] Validation failed for target_weights values: {exc}",
            file=sys.stderr,
        )
        return None

    if city_w <= 0 or base_w <= 0:
        print(
            "[llm_adversary] Validation failed: target_weights values must be > 0",
            file=sys.stderr,
        )
        return None

    config["target_weights"] = {"city": city_w, "base": base_w}

    return config


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


def get_next_wave(
    session_log: List[Dict[str, Any]],
    current_config: Dict[str, Any],
) -> Optional[Dict[str, Any]]:
    """Query the LLM for an updated wave configuration.

    Parameters
    ----------
    session_log:
        Full session log list. Only the last 15 entries are sent to the LLM.
    current_config:
        The current ``WAVE_CONFIG`` dictionary.

    Returns
    -------
    dict or None
        A validated ``WAVE_CONFIG`` dict on success, or ``None`` if the call
        fails for any reason (network error, invalid response, missing
        package, etc.).  This function **never** raises.
    """
    if anthropic is None:
        print(
            "[llm_adversary] Cannot call LLM: 'anthropic' package is not installed.",
            file=sys.stderr,
        )
        return None

    # Take the last 15 entries only
    recent_log = session_log[-15:] if len(session_log) > 15 else list(session_log)

    user_message = (
        "Here is the player's recent session log (last 15 entries):\n"
        f"{json.dumps(recent_log, indent=2)}\n\n"
        "Here is the current wave configuration:\n"
        f"{json.dumps(current_config, indent=2)}\n\n"
        "Return an updated wave configuration as a JSON object."
    )

    try:
        client = anthropic.Anthropic()
        response = client.messages.create(
            model=_MODEL,
            max_tokens=1024,
            system=_SYSTEM_PROMPT,
            messages=[
                {"role": "user", "content": user_message},
            ],
        )

        # Extract text content from the response
        response_text = response.content[0].text.strip()

        # Attempt to parse JSON from the response.  The LLM *should* return
        # pure JSON, but sometimes wraps it in markdown fences.
        if response_text.startswith("```"):
            # Strip markdown code fences
            lines = response_text.splitlines()
            # Remove first and last fence lines
            lines = [
                line
                for line in lines
                if not line.strip().startswith("```")
            ]
            response_text = "\n".join(lines)

        raw_config = json.loads(response_text)

    except json.JSONDecodeError as exc:
        print(
            f"[llm_adversary] Failed to parse LLM response as JSON: {exc}",
            file=sys.stderr,
        )
        return None
    except Exception as exc:  # noqa: BLE001 – intentionally broad
        print(
            f"[llm_adversary] LLM API call failed: {type(exc).__name__}: {exc}",
            file=sys.stderr,
        )
        return None

    validated = _validate_config(raw_config)
    if validated is None:
        print(
            "[llm_adversary] LLM returned config that failed validation.",
            file=sys.stderr,
        )
        return None

    return validated
