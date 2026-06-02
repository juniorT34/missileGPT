# 🚀 MissileGPT

A classic **Missile Command** clone built with Pygame — featuring an adaptive AI adversary powered by Claude that learns from your playstyle and adjusts difficulty in real-time.

![Python](https://img.shields.io/badge/Python-3.11+-blue)
![Pygame](https://img.shields.io/badge/Pygame-2.6-green)
![Anthropic](https://img.shields.io/badge/Claude-Haiku-orange)

---

## Overview

Defend 6 cities from waves of incoming enemy missiles using 3 missile bases with limited ammo. Click anywhere on screen to launch an interceptor — it flies to the cursor position and detonates, destroying nearby threats.

**What makes it different:** In `adaptive` mode, an LLM (Claude Haiku) analyses your last 15 actions every 8 seconds and dynamically tunes spawn rate, missile speed, split probability, and targeting weights to keep the challenge just right.

---

## Quick Start

```bash
# 1. Create & activate the virtual environment
python -m venv venv
.\venv\Scripts\activate        # Windows
# source venv/bin/activate     # macOS/Linux

# 2. Install dependencies
pip install -r requirements.txt

# 3. Play (static difficulty)
python game.py --mode random

# 4. Play (LLM-adaptive difficulty)
set ANTHROPIC_API_KEY=sk-ant-...
python game.py --mode adaptive
```

---

## Game Controls

| Input | Action |
|-------|--------|
| **Left Click** | Fire interceptor to cursor position |
| **ESC** | Quit |

The nearest base with remaining ammo fires automatically. Missiles explode on arrival and destroy any enemy warheads caught in the blast radius.

---

## Modes

| Mode | Flag | Behaviour |
|------|------|-----------|
| **Random** | `--mode random` | Default `WAVE_CONFIG` stays constant throughout the session. |
| **Adaptive** | `--mode adaptive` | Every 8 seconds a background thread sends your recent actions to Claude Haiku, which returns tuned wave parameters. The game hot-swaps them without interruption. |

If the LLM call fails or returns invalid JSON, the current config is kept and the error is logged — the game **never crashes** due to an API issue.

---

## Project Structure

```
missileGPT/
├── game.py             # All game logic, rendering, HUD, and main loop
├── llm_adversary.py    # LLM integration — sends session data, parses response
├── session_logger.py   # Writes session stats to a JSON file on game over
├── compare.py          # CLI tool to compare two session JSON files
├── requirements.txt    # Python dependencies
└── README.md
```

### `WAVE_CONFIG` (hot-swappable)

All enemy spawn parameters live in a single dict read every frame:

| Key | Type | Description |
|-----|------|-------------|
| `spawn_rate` | float | Seconds between enemy spawns |
| `speed_min` | int | Minimum missile speed (px/s) |
| `speed_max` | int | Maximum missile speed (px/s) |
| `split_chance` | float | Probability a missile splits into 2 mid-flight |
| `split_altitude` | float | Screen-height fraction where splits occur |
| `target_weights` | dict | Relative probability of targeting a `city` vs `base` |

### `SESSION_LOG`

Every player action is recorded as a dict:

```json
{ "t": 1717362000.0, "event": "shot_fired", "pos": [480, 300] }
```

Events: `shot_fired`, `hit`, `miss`, `city_lost`

---

## Comparing Sessions

After playing one game in each mode, compare the results:

```bash
python compare.py session_random.json session_adaptive.json
```

Outputs a side-by-side table with session time, hit rate, cities survived, and waves completed.

---

## Architecture

```
┌────────────┐   every 8s    ┌──────────────────┐
│  game.py   │ ─────────────▶│ llm_adversary.py │
│ (main loop)│   SESSION_LOG │  (Claude Haiku)  │
│            │◀──────────────│  get_next_wave() │
│ WAVE_CONFIG│  updated dict │                  │
└─────┬──────┘               └──────────────────┘
      │ on game over
      ▼
┌──────────────────┐         ┌──────────────┐
│ session_logger.py│         │  compare.py  │
│  (writes JSON)   │────────▶│ (reads JSONs)│
└──────────────────┘         └──────────────┘
```

---

## License

MIT
