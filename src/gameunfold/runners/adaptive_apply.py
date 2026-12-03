"""Explicit adaptive settings changes, with an atomic per-store undo record."""
import json
import platform
import sqlite3
import time
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path

from gameunfold.runners.adaptive_preview import preview
from gameunfold.runners.adaptive_series import summarize
from gameunfold.runners.fingerprint import driver_identity
from gameunfold.runners.launch import file_identity
from gameunfold.runners.overlay import Overlay
from gameunfold.runners.profiles import Profile
from gameunfold.runners.releases import managed_lock
from gameunfold.runners.rollback import install_tracking, record_token


@dataclass(frozen=True)
class Prepared:
    changes: tuple
    identities: tuple
    driver: str
    module: str
    kernel: str


def required_paths(game, reference, series):
    if series.candidate not in ("A", "B"):
        raise ValueError("No eligible candidate")
    paths = {Path(game.executable)}
    for side in ("a", "b"):
        runner = Path(reference[side]["configuration"]["runner"])
        if not runner.is_absolute() or runner.resolve(strict=True) != runner:
            raise ValueError("Recorded runner path changed")
        paths.update((runner / "proton", runner / "files/bin/wine"))
    if any(not path.is_absolute() for path in paths):
        raise ValueError("Non-absolute launch file")
    return paths


def prepare(reference, series, confirmed, game, default, profile, overlay, preference, cancelled):
    """Repeat the expensive validation after explicit confirmation, off the GUI thread."""
    if confirmed.reason != "ready" or len(confirmed.changes) != 1:
        raise ValueError("No confirmed preview")
    target = reference[series.candidate.lower()]["configuration"]
    paths = required_paths(game, reference, series)
    runner = Path(game.runner or default)
    paths.update((runner / "proton", runner / "files/bin/wine"))
    identities = tuple((path, file_identity(path)) for path in sorted(paths))
    checked = preview(reference, series, game, default, profile, overlay, preference, cancelled)
    if checked != confirmed or cancelled():
        raise ValueError("Recommendation changed or verification cancelled")
    if any(file_identity(path) != token for path, token in identities):
        raise ValueError("Launch files changed during verification")
    return Prepared(checked.changes, identities, target["gpu_driver"],
                    target["gpu_module_identity"], target["kernel"])


def _log(conn, schema, game_key, setting, before, after, series, scene):
    # Only fixed internal schema names are passed; all user data is bound.
    conn.execute(f"""
        CREATE TABLE IF NOT EXISTS {schema}.adaptive_changes (
            id INTEGER PRIMARY KEY, game_key TEXT NOT NULL, changed INTEGER NOT NULL,
            setting TEXT NOT NULL, previous TEXT NOT NULL, proposed TEXT NOT NULL,
            scene TEXT NOT NULL, pairs INTEGER NOT NULL
        )
    """)
    cursor = conn.execute(
        f"INSERT INTO {schema}.adaptive_changes "
        "(game_key,changed,setting,previous,proposed,scene,pairs) VALUES(?,?,?,?,?,?,?)",
        (game_key, int(time.time()), setting, json.dumps(before), json.dumps(after),
         scene, series.independent),
    )
    return cursor.lastrowid


def commit(library, compatibility, telemetry, game, profile, overlay, reference, series,
           prepared, root):
    """Short commit after worker verification; guard all recorded settings and history.

    Only one attached database is changed per transaction, including its journal.
    The application runner lock excludes cooperating launches and settings writers.
    """
    if not isinstance(prepared, Prepared) or len(prepared.changes) != 1:
        raise ValueError("Verified change required")
    setting, before, after = prepared.changes[0]
    if series.reason != "repeatable" or series.setting != setting:
        raise ValueError("Recommendation no longer eligible")
    target = reference[series.candidate.lower()]["configuration"]
    baseline = reference["b" if series.candidate == "A" else "a"]["configuration"]
    if (setting not in ("runner", "gamemode", "profile") or target[setting] != after
            or baseline[setting] != before):
        raise ValueError("Unexpected candidate or baseline")
    if (prepared.driver, prepared.module, prepared.kernel) != (
        target["gpu_driver"], target["gpu_module_identity"], target["kernel"],
    ):
        raise ValueError("Verification context differs from evidence")
    with managed_lock(root):
        required = required_paths(game, reference, series)
        if not required <= {path for path, _ in prepared.identities}:
            raise ValueError("Incomplete launch file verification")
        if (any(file_identity(path) != token for path, token in prepared.identities)
                or platform.release() != prepared.kernel
                or driver_identity(prepared.driver) != prepared.module):
            raise ValueError("Launch files or kernel evidence changed; review again")
        library.prepare()
        with closing(compatibility.connect()), closing(telemetry.connect()):
            pass
        with closing(sqlite3.connect(library.path)) as conn, conn:
            conn.execute("ATTACH DATABASE ? AS compat", (str(compatibility.path),))
            conn.execute("ATTACH DATABASE ? AS telemetry", (str(telemetry.path),))
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute(
                "SELECT executable,runner,gamemode,mangohud,prefix_root,gpu,arguments "
                "FROM games WHERE id=? AND prefix_key=?", (game.id, game.prefix_key),
            ).fetchone()
            expected = (game.executable, game.runner, int(game.gamemode), int(game.mangohud),
                        game.prefix_root, game.gpu, game.arguments)
            if row != expected:
                raise ValueError("Game launch configuration changed")
            old_profile = conn.execute(
                "SELECT mode,fps FROM compat.profiles WHERE game_key=?", (game.prefix_key,),
            ).fetchone()
            if (Profile(*old_profile) if old_profile else Profile()) != profile:
                raise ValueError("Performance profile changed")
            old_overlay = conn.execute(
                "SELECT settings FROM compat.overlays WHERE game_key=?", (game.prefix_key,),
            ).fetchone()
            data = json.loads(old_overlay[0]) if old_overlay else None
            actual = Overlay(**{**data, "metrics": tuple(data["metrics"])}) if data else Overlay()
            if actual != overlay:
                raise ValueError("Recording settings changed")
            history = []
            for (raw,) in conn.execute(
                "SELECT result FROM telemetry.benchmarks WHERE game_key=? ORDER BY id DESC LIMIT 30",
                (game.prefix_key,),
            ):
                try:
                    history.append(json.loads(raw))
                except (TypeError, ValueError):
                    history.append(None)
            normalized = json.loads(json.dumps(reference, allow_nan=False))
            if normalized not in history or summarize(normalized, history) != series:
                raise ValueError("Benchmark history changed; review again")
            schema = "compat" if setting == "profile" else "main"
            install_tracking(conn, schema)
            if setting == "profile":
                new_profile = Profile(after, target["fps_limit"])
                if before != profile.mode:
                    raise ValueError("Profile baseline changed")
                journal = _log(conn, "compat", game.prefix_key, setting, old_profile,
                               (new_profile.mode, new_profile.fps), series, reference["scene"])
                conn.execute(
                    "INSERT INTO compat.profiles VALUES(?,?,?) ON CONFLICT(game_key) "
                    "DO UPDATE SET mode=excluded.mode,fps=excluded.fps",
                    (game.prefix_key, new_profile.mode, new_profile.fps),
                )
            else:
                if setting == "runner":
                    old_value = game.runner
                else:
                    if type(after) is not bool or before != game.gamemode or profile.mode != "custom":
                        raise ValueError("GameMode baseline changed")
                    old_value = game.gamemode
                journal = _log(conn, "main", game.prefix_key, setting, old_value, after,
                               series, reference["scene"])
                conn.execute(f"UPDATE games SET {setting}=? WHERE id=? AND prefix_key=?",
                             (after, game.id, game.prefix_key))
            record_token(conn, schema, journal, game.prefix_key, setting)
            # Check again after acquiring the database write reservation and before commit.
            if (any(file_identity(path) != token for path, token in prepared.identities)
                    or platform.release() != prepared.kernel
                    or driver_identity(prepared.driver) != prepared.module):
                raise ValueError("Launch files or kernel evidence changed; review again")
            return journal


def history(library, compatibility, key):
    """Return recent applied changes; never prune records needed for future rollback."""
    records = []
    for source, path in (("library", library.path), ("profile", compatibility.path)):
        if not path.is_file():
            continue
        with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as conn:
            conn.row_factory = sqlite3.Row
            if not conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='adaptive_changes'"
            ).fetchone():
                continue
            tracked = all(conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,),
            ).fetchone() for name in ("adaptive_undo_tokens", "adaptive_revisions"))
            for row in conn.execute(
                "SELECT * FROM adaptive_changes WHERE game_key=? ORDER BY id DESC LIMIT 100", (key,),
            ):
                item = dict(row)
                item.update(source=source, previous=json.loads(item["previous"]),
                            proposed=json.loads(item["proposed"]))
                item.update(rollback_status="legacy", rolled_back=None)
                if tracked:
                    token = conn.execute(
                        "SELECT revision,rolled_back FROM adaptive_undo_tokens WHERE journal_id=?",
                        (item["id"],),
                    ).fetchone()
                    if token is not None:
                        current = conn.execute(
                            "SELECT revision FROM adaptive_revisions WHERE game_key=? AND setting=?",
                            (key, item["setting"]),
                        ).fetchone()
                        item["rolled_back"] = token[1]
                        item["rollback_status"] = (
                            "restored" if token[1] is not None else
                            "review" if current and current[0] == token[0] else "superseded"
                        )
                records.append(item)
    return sorted(records, key=lambda item: (item["changed"], item["source"], item["id"]),
                  reverse=True)[:100]
