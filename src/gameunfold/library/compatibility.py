"""Local compatibility observations and opt-in ProtonDB summary cache."""
import json
import re
import sqlite3
import time
from contextlib import closing
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import HTTPRedirectHandler, Request, build_opener

from gameunfold.runners.overlay import Overlay
from gameunfold.runners.profiles import Profile

BASE = "https://www.protondb.com/api/v1/reports/summaries/"
TIERS = {"platinum", "gold", "silver", "bronze", "borked", "native", "pending"}
MAX_RESPONSE = 64 * 1024
TTL = 24 * 60 * 60


def appid(value):
    value = str(value).strip()
    if not re.fullmatch(r"[0-9]{1,10}", value) or not 1 <= int(value) <= 4294967295:
        raise ValueError("Enter a valid Steam AppID")
    return int(value)


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def parse_summary(raw):
    if len(raw) > MAX_RESPONSE:
        raise ValueError("ProtonDB response too large")
    data = json.loads(raw)
    if not isinstance(data, dict):
        raise ValueError("Invalid ProtonDB response")  # noqa: TRY004 — malformed external JSON
    tier = data.get("tier")
    trending = data.get("trendingTier")
    total = data.get("total")
    if (not isinstance(tier, str) or tier not in TIERS
            or type(total) is not int or not 0 <= total <= 100_000_000):
        raise ValueError("Unrecognized ProtonDB summary")
    return {"tier": tier, "trending": trending if isinstance(trending, str)
            and trending in TIERS else None, "total": total}


def fetch_summary(value, opener=None):
    value = appid(value)
    opener = opener or build_opener(NoRedirect())
    request = Request(
        BASE + str(value) + ".json",
        headers={"User-Agent": "GameUnfold/0.0.19", "Accept": "application/json"},
    )
    try:
        with opener.open(request, timeout=8) as response:
            return parse_summary(response.read(MAX_RESPONSE + 1))
    except HTTPError as error:
        if error.code == 404:
            return None
        raise


class Compatibility:
    def __init__(self, path):
        self.path = Path(path)

    def connect(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(self.path)
        connection.row_factory = sqlite3.Row
        connection.executescript("""
            CREATE TABLE IF NOT EXISTS mapping (
                game_key TEXT PRIMARY KEY, appid INTEGER NOT NULL
            );
            CREATE TABLE IF NOT EXISTS summaries (
                appid INTEGER PRIMARY KEY, tier TEXT, trending TEXT,
                total INTEGER, fetched INTEGER NOT NULL
            );
            CREATE TABLE IF NOT EXISTS observations (
                id INTEGER PRIMARY KEY, game_key TEXT NOT NULL,
                runner TEXT NOT NULL, executable TEXT NOT NULL,
                gpu TEXT NOT NULL, arguments TEXT NOT NULL,
                gamemode INTEGER NOT NULL, mangohud INTEGER NOT NULL,
                outcome TEXT NOT NULL, exit_code INTEGER, started INTEGER NOT NULL,
                seconds INTEGER NOT NULL, verdict TEXT NOT NULL DEFAULT 'unconfirmed'
            );
            CREATE INDEX IF NOT EXISTS observation_game ON observations(game_key,id);
        """)
        with connection:
            connection.execute("BEGIN IMMEDIATE")
            columns = {row[1] for row in connection.execute("PRAGMA table_info(observations)")}
            if "profile" not in columns:
                connection.execute(
                    "ALTER TABLE observations ADD COLUMN profile TEXT NOT NULL DEFAULT ''"
                )
            connection.execute("CREATE TABLE IF NOT EXISTS profiles "
                               "(game_key TEXT PRIMARY KEY, mode TEXT NOT NULL, fps INTEGER)")
            connection.execute("CREATE TABLE IF NOT EXISTS overlays "
                               "(game_key TEXT PRIMARY KEY, settings TEXT NOT NULL)")
        return connection

    def overlay(self, key):
        with closing(self.connect()) as conn:
            row = conn.execute("SELECT settings FROM overlays WHERE game_key=?", (key,)).fetchone()
            if row is None:
                return Overlay()
            data = json.loads(row[0])
            return Overlay(data["enabled"], data["position"], data["font_size"],
                           tuple(data["metrics"]), data["record"])

    def set_overlay(self, key, overlay):
        with closing(self.connect()) as conn, conn:
            conn.execute(
                "INSERT INTO overlays VALUES(?,?) ON CONFLICT(game_key) "
                "DO UPDATE SET settings=excluded.settings",
                (key, json.dumps({
                    "enabled": overlay.enabled, "position": overlay.position,
                    "font_size": overlay.font_size, "metrics": overlay.metrics,
                    "record": overlay.record,
                })),
            )

    def profile(self, key):
        with closing(self.connect()) as conn:
            row = conn.execute("SELECT mode,fps FROM profiles WHERE game_key=?", (key,)).fetchone()
            return Profile(*row) if row else Profile()

    def set_profile(self, key, profile):
        with closing(self.connect()) as conn, conn:
            conn.execute(
                "INSERT INTO profiles VALUES(?,?,?) ON CONFLICT(game_key) "
                "DO UPDATE SET mode=excluded.mode,fps=excluded.fps",
                (key, profile.mode, profile.fps),
            )

    def mappings(self):
        """Read all existing links without initializing or modifying a database."""
        if not self.path.is_file():
            return {}
        with closing(sqlite3.connect(self.path.resolve().as_uri() + "?mode=ro", uri=True)) as conn:
            return dict(conn.execute("SELECT game_key,appid FROM mapping"))

    def mapping(self, key):
        with closing(self.connect()) as conn:
            row = conn.execute("SELECT appid FROM mapping WHERE game_key=?", (key,)).fetchone()
            return row[0] if row else None

    def set_mapping(self, key, value):
        with closing(self.connect()) as conn, conn:
            if value is None:
                conn.execute("DELETE FROM mapping WHERE game_key=?", (key,))
            else:
                conn.execute(
                    "INSERT INTO mapping VALUES(?,?) ON CONFLICT(game_key) "
                    "DO UPDATE SET appid=excluded.appid", (key, appid(value)),
                )

    def confirm_mapping(self, library, game, expected, value):
        """Compare-and-set the shared AppID; never change launch or cover settings."""
        value = appid(value)
        with closing(self.connect()) as conn, conn:
            conn.execute("ATTACH DATABASE ? AS library", (str(library.path),))
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute(
                "SELECT title,executable FROM library.games WHERE id=? AND prefix_key=?",
                (game.id, game.prefix_key),
            ).fetchone()
            if row is None or tuple(row) != (game.title, game.executable):
                raise ValueError("Game changed; review again")
            current = conn.execute("SELECT appid FROM mapping WHERE game_key=?",
                                   (game.prefix_key,)).fetchone()
            if (current[0] if current else None) != expected:
                raise ValueError("Steam AppID changed; review again")
            conn.execute(
                "INSERT INTO mapping VALUES(?,?) ON CONFLICT(game_key) "
                "DO UPDATE SET appid=excluded.appid", (game.prefix_key, value),
            )

    def cached(self, value):
        with closing(self.connect()) as conn:
            row = conn.execute("SELECT * FROM summaries WHERE appid=?", (appid(value),)).fetchone()
            return dict(row) if row else None

    def refresh(self, value, *, fetch=fetch_summary, now=None, force=False):
        value = appid(value)
        now = int(time.time()) if now is None else now
        old = self.cached(value)
        if old and not force and 0 <= now - old["fetched"] < TTL:
            return old
        # Errors do not overwrite the previous cache.
        result = fetch(value)
        with closing(self.connect()) as conn, conn:
            conn.execute(
                "INSERT INTO summaries VALUES(?,?,?,?,?) ON CONFLICT(appid) DO UPDATE SET "
                "tier=excluded.tier,trending=excluded.trending,total=excluded.total,"
                "fetched=excluded.fetched",
                (value, result["tier"] if result else None,
                 result["trending"] if result else None, result["total"] if result else None, now),
            )
        return self.cached(value)

    def record(self, key, runner, executable, gpu, arguments, gamemode, mangohud,
               outcome, code, started, seconds, profile=""):
        if outcome not in {"exit_zero", "failure", "cancelled", "unknown"}:
            raise ValueError("Invalid observation outcome")
        with closing(self.connect()) as conn, conn:
            conn.execute(
                "INSERT INTO observations(game_key,runner,executable,gpu,arguments,gamemode,"
                "mangohud,outcome,exit_code,started,seconds,profile) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                (key, str(runner), str(executable), gpu, json.dumps(list(arguments)),
                 int(gamemode), int(mangohud), outcome, code, started, seconds, profile),
            )
            conn.execute(
                "DELETE FROM observations WHERE game_key=? AND id NOT IN "
                "(SELECT id FROM observations WHERE game_key=? ORDER BY id DESC LIMIT 50)",
                (key, key),
            )

    def observations(self, key):
        with closing(self.connect()) as conn:
            return [dict(row) for row in conn.execute(
                "SELECT * FROM observations WHERE game_key=? ORDER BY id DESC LIMIT 50", (key,),
            )]

    def mark(self, key, observation, verdict):
        if verdict not in {"works", "fails", "unconfirmed"}:
            raise ValueError("Invalid compatibility verdict")
        with closing(self.connect()) as conn, conn:
            cursor = conn.execute(
                "UPDATE observations SET verdict=? WHERE game_key=? AND id=?",
                (verdict, key, observation),
            )
            if cursor.rowcount != 1:
                raise ValueError("Launch observation no longer exists")
