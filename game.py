#!/usr/bin/env python3
"""
Missile Command Clone — game.py
================================
A complete, playable Missile Command game built with Pygame primitives.

Features:
  • 6 cities to defend along the bottom of the screen
  • 3 missile bases (left, center, right) with limited ammo
  • Enemy missiles fall from the top, targeting cities or bases
  • Player clicks to fire interceptors that explode at the cursor
  • WAVE_CONFIG dict drives all spawn parameters (hot-swappable)
  • HUD shows score, cities remaining, ammo per base, wave number
  • SESSION_LOG records every player action
  • --mode flag: 'random' (static config) or 'adaptive' (LLM updates)

Run:
  python game.py --mode random
  python game.py --mode adaptive
"""

import argparse
import math
import random
import sys
import time
import threading
import pygame

# ---------------------------------------------------------------------------
# WAVE_CONFIG — the single source of truth for enemy wave parameters.
# The game loop reads this dict every frame so it can be hot-swapped.
# ---------------------------------------------------------------------------
WAVE_CONFIG = {
    "spawn_rate": 2.0,          # seconds between enemy spawns
    "speed_min": 60,            # pixels per second (minimum)
    "speed_max": 120,           # pixels per second (maximum)
    "split_chance": 0.15,       # probability a missile splits into 2
    "split_altitude": 0.4,      # fraction of screen height where split occurs
    "target_weights": {         # relative probability: city vs base
        "city": 3,
        "base": 1,
    },
}

# Lock for thread-safe access to WAVE_CONFIG
_config_lock = threading.Lock()

# ---------------------------------------------------------------------------
# SESSION_LOG — records every player action as dicts.
# ---------------------------------------------------------------------------
SESSION_LOG: list[dict] = []

# Track wave configs used during the session
WAVE_CONFIGS_USED: list[dict] = []

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------
SCREEN_W, SCREEN_H = 960, 720
FPS = 60

# Colors
COL_BG           = (5, 5, 20)
COL_GROUND       = (40, 100, 40)
COL_CITY         = (0, 180, 255)
COL_CITY_DEAD    = (60, 60, 60)
COL_BASE         = (200, 180, 50)
COL_BASE_EMPTY   = (100, 90, 25)
COL_AMMO_TEXT    = (255, 220, 100)
COL_ENEMY        = (255, 50, 50)
COL_ENEMY_TRAIL  = (255, 120, 80)
COL_PLAYER_TRAIL = (100, 200, 255)
COL_EXPLOSION    = (255, 200, 50)
COL_HUD_TEXT     = (220, 220, 220)
COL_HUD_ACCENT   = (100, 255, 150)
COL_CROSSHAIR    = (255, 255, 255)
COL_GAME_OVER    = (255, 60, 60)
COL_SCORE_TEXT   = (255, 220, 100)
COL_STAR         = (180, 180, 220)

GROUND_H = 60
CITY_W, CITY_H = 40, 28
BASE_W, BASE_H = 30, 22
BASE_AMMO = 10

EXPLOSION_DURATION = 0.5    # seconds
EXPLOSION_RADIUS   = 45     # pixels
PLAYER_MISSILE_SPEED = 600  # pixels per second

SCORE_PER_HIT      = 25
SCORE_PER_CITY     = 100    # bonus at wave end (not implemented as waves here)
SCORE_PER_AMMO     = 5

# ---------------------------------------------------------------------------
# Helper classes
# ---------------------------------------------------------------------------

class City:
    """A city the player must protect."""
    def __init__(self, x: int, y: int):
        self.x = x
        self.y = y
        self.alive = True

    def draw(self, surf: pygame.Surface):
        if self.alive:
            # Simple building shape
            cx, cy = self.x, self.y
            # Main block
            pygame.draw.rect(surf, COL_CITY,
                             (cx - CITY_W // 2, cy - CITY_H, CITY_W, CITY_H))
            # Roof accent
            pygame.draw.rect(surf, (0, 140, 220),
                             (cx - CITY_W // 2 + 4, cy - CITY_H - 6, CITY_W - 8, 6))
            # Windows
            for wy in range(cy - CITY_H + 5, cy - 4, 8):
                for wx in range(cx - CITY_W // 2 + 6, cx + CITY_W // 2 - 4, 10):
                    pygame.draw.rect(surf, (200, 230, 255), (wx, wy, 4, 4))
        else:
            # Rubble
            cx, cy = self.x, self.y
            pygame.draw.rect(surf, COL_CITY_DEAD,
                             (cx - CITY_W // 2, cy - 6, CITY_W, 6))
            for i in range(4):
                rx = cx - CITY_W // 2 + random.Random(self.x + i).randint(0, CITY_W - 8)
                pygame.draw.rect(surf, (80, 80, 80), (rx, cy - 10, 8, 10))


class MissileBase:
    """A missile base with limited ammo."""
    def __init__(self, x: int, y: int, ammo: int = BASE_AMMO):
        self.x = x
        self.y = y
        self.ammo = ammo
        self.alive = True

    def draw(self, surf: pygame.Surface):
        col = COL_BASE if self.ammo > 0 else COL_BASE_EMPTY
        if not self.alive:
            col = COL_CITY_DEAD
        # Triangle base shape
        pts = [
            (self.x, self.y - BASE_H),
            (self.x - BASE_W // 2, self.y),
            (self.x + BASE_W // 2, self.y),
        ]
        pygame.draw.polygon(surf, col, pts)
        # Outline
        pygame.draw.polygon(surf, (255, 255, 200), pts, 2)

    def can_fire(self):
        return self.alive and self.ammo > 0


class EnemyMissile:
    """An enemy missile falling from the sky."""
    def __init__(self, sx: float, sy: float, tx: float, ty: float,
                 speed: float, can_split: bool, split_alt: float):
        self.sx, self.sy = sx, sy        # start
        self.tx, self.ty = tx, ty        # target
        self.x, self.y = float(sx), float(sy)
        self.speed = speed
        self.can_split = can_split
        self.split_alt = split_alt       # y coordinate where split happens
        self.has_split = False
        self.alive = True
        self.trail: list[tuple[float, float]] = [(self.x, self.y)]
        # Compute direction
        dx = tx - sx
        dy = ty - sy
        dist = math.hypot(dx, dy)
        if dist == 0:
            dist = 1
        self.vx = (dx / dist) * speed
        self.vy = (dy / dist) * speed

    def update(self, dt: float) -> list['EnemyMissile']:
        """Move the missile. Returns list of split children (may be empty)."""
        if not self.alive:
            return []
        self.x += self.vx * dt
        self.y += self.vy * dt
        self.trail.append((self.x, self.y))
        # Limit trail length
        if len(self.trail) > 60:
            self.trail.pop(0)

        children = []
        # Check split
        if self.can_split and not self.has_split and self.y >= self.split_alt:
            self.has_split = True
            # Spawn a second missile heading to a nearby target
            offset = random.randint(-120, 120)
            new_tx = max(40, min(SCREEN_W - 40, self.tx + offset))
            child = EnemyMissile(self.x, self.y, new_tx, self.ty,
                                 self.speed * random.uniform(0.9, 1.1),
                                 False, 0)
            children.append(child)

        return children

    def draw(self, surf: pygame.Surface):
        if not self.alive:
            return
        # Trail
        if len(self.trail) >= 2:
            for i in range(len(self.trail) - 1):
                alpha = i / len(self.trail)
                r = int(255 * alpha)
                g = int(120 * alpha)
                b = int(80 * alpha)
                pygame.draw.line(surf, (r, g, b),
                                 (int(self.trail[i][0]), int(self.trail[i][1])),
                                 (int(self.trail[i+1][0]), int(self.trail[i+1][1])), 1)
        # Warhead
        pygame.draw.circle(surf, COL_ENEMY, (int(self.x), int(self.y)), 3)

    def reached_ground(self) -> bool:
        return self.y >= SCREEN_H - GROUND_H


class PlayerMissile:
    """An interceptor fired by the player toward the cursor."""
    def __init__(self, sx: float, sy: float, tx: float, ty: float, base_idx: int):
        self.sx, self.sy = sx, sy
        self.tx, self.ty = tx, ty
        self.base_idx = base_idx
        self.x, self.y = float(sx), float(sy)
        self.alive = True
        self.trail: list[tuple[float, float]] = [(self.x, self.y)]
        dx = tx - sx
        dy = ty - sy
        dist = math.hypot(dx, dy)
        if dist == 0:
            dist = 1
        self.vx = (dx / dist) * PLAYER_MISSILE_SPEED
        self.vy = (dy / dist) * PLAYER_MISSILE_SPEED
        self.total_dist = dist
        self.traveled = 0.0

    def update(self, dt: float):
        if not self.alive:
            return
        step = PLAYER_MISSILE_SPEED * dt
        self.x += self.vx * dt
        self.y += self.vy * dt
        self.traveled += step
        self.trail.append((self.x, self.y))
        if len(self.trail) > 40:
            self.trail.pop(0)

    def reached_target(self) -> bool:
        return self.traveled >= self.total_dist

    def draw(self, surf: pygame.Surface):
        if not self.alive:
            return
        if len(self.trail) >= 2:
            for i in range(len(self.trail) - 1):
                alpha = i / len(self.trail)
                r = int(100 * alpha)
                g = int(200 * alpha)
                b = int(255 * alpha)
                pygame.draw.line(surf, (r, g, b),
                                 (int(self.trail[i][0]), int(self.trail[i][1])),
                                 (int(self.trail[i+1][0]), int(self.trail[i+1][1])), 2)
        pygame.draw.circle(surf, COL_PLAYER_TRAIL, (int(self.x), int(self.y)), 3)


class Explosion:
    """An expanding explosion circle that destroys enemy missiles."""
    def __init__(self, x: float, y: float, is_enemy: bool = False):
        self.x, self.y = x, y
        self.timer = 0.0
        self.alive = True
        self.is_enemy = is_enemy
        self.max_radius = EXPLOSION_RADIUS if not is_enemy else EXPLOSION_RADIUS * 0.6

    def update(self, dt: float):
        self.timer += dt
        if self.timer >= EXPLOSION_DURATION:
            self.alive = False

    def radius(self) -> float:
        # Expand then contract
        t = self.timer / EXPLOSION_DURATION
        if t < 0.5:
            return self.max_radius * (t / 0.5)
        else:
            return self.max_radius * (1.0 - (t - 0.5) / 0.5)

    def draw(self, surf: pygame.Surface):
        if not self.alive:
            return
        r = self.radius()
        t = self.timer / EXPLOSION_DURATION
        if self.is_enemy:
            col_inner = (255, 100, 30)
            col_outer = (200, 60, 10)
        else:
            col_inner = COL_EXPLOSION
            col_outer = (255, 140, 20)
        pygame.draw.circle(surf, col_outer, (int(self.x), int(self.y)), int(r))
        pygame.draw.circle(surf, col_inner, (int(self.x), int(self.y)), int(r * 0.6))
        # White hot center early on
        if t < 0.3:
            pygame.draw.circle(surf, (255, 255, 220),
                               (int(self.x), int(self.y)), int(r * 0.25))


# ---------------------------------------------------------------------------
# Star field (background decoration)
# ---------------------------------------------------------------------------
def generate_stars(n: int = 80) -> list[tuple[int, int, int]]:
    rng = random.Random(42)
    return [(rng.randint(0, SCREEN_W), rng.randint(0, SCREEN_H - GROUND_H - 60),
             rng.randint(1, 3)) for _ in range(n)]


# ---------------------------------------------------------------------------
# Pick the nearest base with ammo
# ---------------------------------------------------------------------------
def nearest_base_with_ammo(bases: list[MissileBase], mx: int) -> int | None:
    best_idx = None
    best_dist = float('inf')
    for i, b in enumerate(bases):
        if b.can_fire():
            d = abs(b.x - mx)
            if d < best_dist:
                best_dist = d
                best_idx = i
    return best_idx


# ---------------------------------------------------------------------------
# Pick an enemy target based on WAVE_CONFIG["target_weights"]
# ---------------------------------------------------------------------------
def pick_target(cities: list[City], bases: list[MissileBase],
                weights: dict) -> tuple[float, float] | None:
    candidates: list[tuple[float, float, float]] = []  # (x, y, weight)
    city_w = weights.get("city", 3)
    base_w = weights.get("base", 1)
    for c in cities:
        if c.alive:
            candidates.append((c.x, c.y, city_w))
    for b in bases:
        if b.alive:
            candidates.append((b.x, b.y, base_w))
    if not candidates:
        return None
    total = sum(w for _, _, w in candidates)
    r = random.uniform(0, total)
    cumulative = 0
    for x, y, w in candidates:
        cumulative += w
        if r <= cumulative:
            return (x, y)
    return (candidates[-1][0], candidates[-1][1])


# ---------------------------------------------------------------------------
# Log a player event
# ---------------------------------------------------------------------------
def log_event(event: str, pos: tuple[float, float]):
    SESSION_LOG.append({
        "t": time.time(),
        "event": event,
        "pos": (round(pos[0], 1), round(pos[1], 1)),
    })


# ---------------------------------------------------------------------------
# LLM update thread
# ---------------------------------------------------------------------------
def llm_update_loop(mode: str, stop_event: threading.Event):
    """Background thread that calls the LLM every 8 seconds in adaptive mode."""
    global WAVE_CONFIG
    if mode != "adaptive":
        return
    try:
        from llm_adversary import get_next_wave
    except ImportError:
        print("[LLM] Could not import llm_adversary — staying in random mode.",
              file=sys.stderr)
        return

    while not stop_event.is_set():
        stop_event.wait(8.0)
        if stop_event.is_set():
            break
        try:
            recent = SESSION_LOG[-15:] if len(SESSION_LOG) > 0 else []
            with _config_lock:
                current = dict(WAVE_CONFIG)
            result = get_next_wave(recent, current)
            if result is not None:
                with _config_lock:
                    WAVE_CONFIG = result
                    WAVE_CONFIGS_USED.append(dict(result))
                print(f"[LLM] Updated WAVE_CONFIG: spawn_rate={result['spawn_rate']:.2f}, "
                      f"speed={result['speed_min']}-{result['speed_max']}, "
                      f"split_chance={result['split_chance']:.2f}")
            else:
                print("[LLM] get_next_wave returned None — keeping current config.",
                      file=sys.stderr)
        except Exception as e:
            print(f"[LLM] Error in update loop: {e}", file=sys.stderr)


# ---------------------------------------------------------------------------
# Draw HUD
# ---------------------------------------------------------------------------
def draw_hud(surf: pygame.Surface, font: pygame.font.Font, small_font: pygame.font.Font,
             score: int, cities: list[City], bases: list[MissileBase],
             wave_num: int, mode: str):
    y = 8
    # Score
    txt = font.render(f"SCORE: {score}", True, COL_SCORE_TEXT)
    surf.blit(txt, (12, y))

    # Wave
    txt = font.render(f"WAVE {wave_num}", True, COL_HUD_ACCENT)
    surf.blit(txt, (SCREEN_W // 2 - txt.get_width() // 2, y))

    # Mode indicator
    mode_col = (100, 255, 200) if mode == "adaptive" else (180, 180, 180)
    txt = small_font.render(f"MODE: {mode.upper()}", True, mode_col)
    surf.blit(txt, (SCREEN_W - txt.get_width() - 12, y))

    # Cities remaining
    alive_count = sum(1 for c in cities if c.alive)
    txt = small_font.render(f"CITIES: {alive_count}/6", True, COL_HUD_TEXT)
    surf.blit(txt, (SCREEN_W - txt.get_width() - 12, y + 22))

    # Ammo per base
    labels = ["L", "C", "R"]
    ax = 12
    ay = y + 28
    txt = small_font.render("AMMO:", True, COL_AMMO_TEXT)
    surf.blit(txt, (ax, ay))
    ax += txt.get_width() + 6
    for i, b in enumerate(bases):
        col = COL_AMMO_TEXT if b.can_fire() else (100, 100, 100)
        txt = small_font.render(f"{labels[i]}:{b.ammo}", True, col)
        surf.blit(txt, (ax, ay))
        ax += txt.get_width() + 12


# ---------------------------------------------------------------------------
# Draw crosshair
# ---------------------------------------------------------------------------
def draw_crosshair(surf: pygame.Surface, mx: int, my: int):
    size = 12
    pygame.draw.line(surf, COL_CROSSHAIR, (mx - size, my), (mx + size, my), 1)
    pygame.draw.line(surf, COL_CROSSHAIR, (mx, my - size), (mx, my + size), 1)
    pygame.draw.circle(surf, COL_CROSSHAIR, (mx, my), 6, 1)


# ---------------------------------------------------------------------------
# Draw ground
# ---------------------------------------------------------------------------
def draw_ground(surf: pygame.Surface):
    ground_top = SCREEN_H - GROUND_H
    pygame.draw.rect(surf, COL_GROUND, (0, ground_top, SCREEN_W, GROUND_H))
    # Gradient at top of ground
    for i in range(10):
        alpha = 1 - i / 10
        col = (int(40 * alpha), int(100 * alpha), int(40 * alpha))
        pygame.draw.line(surf, col, (0, ground_top + i), (SCREEN_W, ground_top + i))


# ---------------------------------------------------------------------------
# Game over screen
# ---------------------------------------------------------------------------
def draw_game_over(surf: pygame.Surface, font: pygame.font.Font,
                   big_font: pygame.font.Font, score: int):
    # Overlay
    overlay = pygame.Surface((SCREEN_W, SCREEN_H), pygame.SRCALPHA)
    overlay.fill((0, 0, 0, 160))
    surf.blit(overlay, (0, 0))

    txt = big_font.render("GAME OVER", True, COL_GAME_OVER)
    surf.blit(txt, (SCREEN_W // 2 - txt.get_width() // 2,
                     SCREEN_H // 2 - 60))
    txt = font.render(f"Final Score: {score}", True, COL_SCORE_TEXT)
    surf.blit(txt, (SCREEN_W // 2 - txt.get_width() // 2,
                     SCREEN_H // 2 + 10))
    txt = font.render("Press ESCAPE or close window to exit", True, COL_HUD_TEXT)
    surf.blit(txt, (SCREEN_W // 2 - txt.get_width() // 2,
                     SCREEN_H // 2 + 50))


# ---------------------------------------------------------------------------
# MAIN
# ---------------------------------------------------------------------------
def main():
    global WAVE_CONFIG

    # ---- CLI ----
    parser = argparse.ArgumentParser(description="Missile Command — Pygame Clone")
    parser.add_argument("--mode", choices=["random", "adaptive"], default="random",
                        help="'random' uses default WAVE_CONFIG; 'adaptive' updates via LLM.")
    args = parser.parse_args()
    mode = args.mode

    # ---- Pygame init ----
    pygame.init()
    screen = pygame.display.set_mode((SCREEN_W, SCREEN_H))
    pygame.display.set_caption("MISSILE COMMAND")
    clock = pygame.time.Clock()
    pygame.mouse.set_visible(False)

    font = pygame.font.SysFont("consolas", 18, bold=True)
    small_font = pygame.font.SysFont("consolas", 14)
    big_font = pygame.font.SysFont("consolas", 48, bold=True)

    # ---- Create cities ----
    ground_top = SCREEN_H - GROUND_H
    city_positions = [
        SCREEN_W * 0.12,
        SCREEN_W * 0.22,
        SCREEN_W * 0.32,
        SCREEN_W * 0.68,
        SCREEN_W * 0.78,
        SCREEN_W * 0.88,
    ]
    cities = [City(int(x), ground_top) for x in city_positions]

    # ---- Create bases ----
    base_positions = [
        SCREEN_W * 0.05,   # left
        SCREEN_W * 0.50,   # center
        SCREEN_W * 0.95,   # right
    ]
    bases = [MissileBase(int(x), ground_top, BASE_AMMO) for x in base_positions]

    # ---- Game state ----
    enemy_missiles: list[EnemyMissile] = []
    player_missiles: list[PlayerMissile] = []
    explosions: list[Explosion] = []
    stars = generate_stars()

    score = 0
    wave_num = 1
    game_over = False
    game_start_time = time.time()
    spawn_timer = 0.0
    shots_fired = 0
    hits = 0

    # Record initial config
    WAVE_CONFIGS_USED.append(dict(WAVE_CONFIG))

    # ---- Start LLM thread ----
    stop_event = threading.Event()
    llm_thread = threading.Thread(target=llm_update_loop, args=(mode, stop_event),
                                  daemon=True)
    llm_thread.start()

    # ---- Main loop ----
    running = True
    while running:
        dt = clock.tick(FPS) / 1000.0

        # -- Events --
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                running = False
            elif event.type == pygame.KEYDOWN:
                if event.key == pygame.K_ESCAPE:
                    running = False
            elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                if not game_over:
                    mx, my = event.pos
                    # Clamp target above ground
                    my = min(my, ground_top - 20)
                    # Find nearest base with ammo
                    bi = nearest_base_with_ammo(bases, mx)
                    if bi is not None:
                        b = bases[bi]
                        b.ammo -= 1
                        pm = PlayerMissile(b.x, b.y - BASE_H, mx, my, bi)
                        player_missiles.append(pm)
                        shots_fired += 1
                        log_event("shot_fired", (mx, my))

        if game_over:
            # Just draw and wait
            screen.fill(COL_BG)
            for sx, sy, sr in stars:
                pygame.draw.circle(screen, COL_STAR, (sx, sy), sr)
            draw_ground(screen)
            for c in cities:
                c.draw(screen)
            for b in bases:
                b.draw(screen)
            draw_hud(screen, font, small_font, score, cities, bases, wave_num, mode)
            draw_game_over(screen, font, big_font, score)
            mx, my = pygame.mouse.get_pos()
            draw_crosshair(screen, mx, my)
            pygame.display.flip()
            continue

        # -- Read current config (thread-safe) --
        with _config_lock:
            cfg = dict(WAVE_CONFIG)

        # -- Spawn enemies --
        spawn_timer += dt
        if spawn_timer >= cfg["spawn_rate"]:
            spawn_timer -= cfg["spawn_rate"]
            target = pick_target(cities, bases, cfg["target_weights"])
            if target is not None:
                tx, ty = target
                sx = random.randint(30, SCREEN_W - 30)
                sy = random.randint(-40, -10)
                speed = random.uniform(cfg["speed_min"], cfg["speed_max"])
                can_split = random.random() < cfg["split_chance"]
                split_y = SCREEN_H * cfg["split_altitude"]
                em = EnemyMissile(sx, sy, tx, ty, speed, can_split, split_y)
                enemy_missiles.append(em)

        # -- Update enemy missiles --
        new_enemies: list[EnemyMissile] = []
        for em in enemy_missiles:
            if not em.alive:
                continue
            children = em.update(dt)
            new_enemies.extend(children)

            # Check if reached ground
            if em.reached_ground():
                em.alive = False
                exp = Explosion(em.x, em.y, is_enemy=True)
                explosions.append(exp)
                # Check what it hit
                for c in cities:
                    if c.alive and abs(c.x - em.x) < CITY_W:
                        c.alive = False
                        log_event("city_lost", (c.x, c.y))
                for b in bases:
                    if b.alive and abs(b.x - em.x) < BASE_W:
                        b.alive = False
                        b.ammo = 0

        enemy_missiles.extend(new_enemies)

        # -- Update player missiles --
        for pm in player_missiles:
            if not pm.alive:
                continue
            pm.update(dt)
            if pm.reached_target():
                pm.alive = False
                exp = Explosion(pm.tx, pm.ty)
                explosions.append(exp)

        # -- Update explosions & check collisions --
        for exp in explosions:
            exp.update(dt)
            if exp.is_enemy:
                continue
            r = exp.radius()
            for em in enemy_missiles:
                if not em.alive:
                    continue
                dist = math.hypot(em.x - exp.x, em.y - exp.y)
                if dist <= r:
                    em.alive = False
                    score += SCORE_PER_HIT
                    hits += 1
                    log_event("hit", (em.x, em.y))

        # -- Clean up dead objects --
        enemy_missiles = [e for e in enemy_missiles if e.alive]
        player_missiles = [p for p in player_missiles if p.alive]
        explosions = [e for e in explosions if e.alive]

        # -- Log misses (player explosions that didn't hit anything are tracked
        #    implicitly — we log "miss" when an explosion finishes with no hit
        #    already logged). We simplify: miss is logged if a shot ends and
        #    the hit count didn't increase. This is handled by comparing. --

        # -- Check game over --
        alive_cities = sum(1 for c in cities if c.alive)
        if alive_cities == 0:
            game_over = True
            # Log any remaining misses
            missed = shots_fired - hits
            for _ in range(max(0, missed - sum(1 for e in SESSION_LOG if e["event"] == "miss"))):
                log_event("miss", (0, 0))
            # Save session
            try:
                from session_logger import save_session
                total_time = time.time() - game_start_time
                cities_lost = sum(1 for c in cities if not c.alive)
                fname = save_session(SESSION_LOG, mode, total_time, cities_lost,
                                     shots_fired, hits, WAVE_CONFIGS_USED)
                print(f"[Session] Saved to {fname}")
            except Exception as e:
                print(f"[Session] Failed to save: {e}", file=sys.stderr)

        # -- Wave number (simple: increment every 30 seconds) --
        elapsed = time.time() - game_start_time
        wave_num = int(elapsed // 30) + 1

        # -- DRAW --
        screen.fill(COL_BG)

        # Stars
        for sx, sy, sr in stars:
            pygame.draw.circle(screen, COL_STAR, (sx, sy), sr)

        # Ground
        draw_ground(screen)

        # Cities
        for c in cities:
            c.draw(screen)

        # Bases
        for b in bases:
            b.draw(screen)

        # Enemy missiles
        for em in enemy_missiles:
            em.draw(screen)

        # Player missiles
        for pm in player_missiles:
            pm.draw(screen)

        # Explosions
        for exp in explosions:
            exp.draw(screen)

        # HUD
        draw_hud(screen, font, small_font, score, cities, bases, wave_num, mode)

        # Crosshair
        mx, my = pygame.mouse.get_pos()
        draw_crosshair(screen, mx, my)

        pygame.display.flip()

    # ---- Cleanup ----
    stop_event.set()
    llm_thread.join(timeout=2.0)

    # If game ended but wasn't game-over (user quit early), still save
    if not game_over:
        try:
            from session_logger import save_session
            total_time = time.time() - game_start_time
            cities_lost = sum(1 for c in cities if not c.alive)
            fname = save_session(SESSION_LOG, mode, total_time, cities_lost,
                                 shots_fired, hits, WAVE_CONFIGS_USED)
            print(f"[Session] Saved to {fname}")
        except Exception as e:
            print(f"[Session] Failed to save: {e}", file=sys.stderr)

    pygame.quit()
    print(f"\nFinal Score: {score}")
    print(f"Shots fired: {shots_fired}  |  Hits: {hits}  |  "
          f"Hit rate: {hits / max(1, shots_fired) * 100:.1f}%")
    print(f"Cities survived: {sum(1 for c in cities if c.alive)}/6")


if __name__ == "__main__":
    main()
