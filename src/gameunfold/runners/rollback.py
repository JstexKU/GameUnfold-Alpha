"""Guarded one-setting rollback of explicitly applied adaptive recommendations."""
import json
import sqlite3
import time
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path

from gameunfold.runners.launch import file_identity
from gameunfold.runners.profiles import Profile
from gameunfold.runners.proton import valid_proton
from gameunfold.runners.releases import managed_lock


def install_tracking(conn, schema):
    """Install transactional change tokens before a new adaptive write.

    Triggers also observe ordinary settings edits, including changes away and back.
    Legacy journal rows have no token and are not eligible for automatic rollback.
    """
    if schema not in ("main", "compat"):
        raise ValueError("Unexpected settings store")
    conn.execute(f"""
        CREATE TABLE IF NOT EXISTS {schema}.adaptive_revisions (
            game_key TEXT NOT NULL, setting TEXT NOT NULL, revision TEXT NOT NULL,
            PRIMARY KEY(game_key, setting)
        )
    """)
    conn.execute(f"""
        CREATE TABLE IF NOT EXISTS {schema}.adaptive_undo_tokens (
            journal_id INTEGER PRIMARY KEY, revision TEXT NOT NULL,
            rolled_back INTEGER
        )
    """)
    table = "games" if schema == "main" else "profiles"
    key = "prefix_key" if schema == "main" else "game_key"
    settings = {"runner": ("runner",), "gamemode": ("gamemode",)} if schema == "main" else {
        "profile": ("mode", "fps"),
    }
    for setting, columns in settings.items():
        changed = " OR ".join(f"OLD.{col} IS NOT NEW.{col}" for col in columns)
        for event, row, when in (
            ("INSERT", "NEW", ""),
            ("UPDATE OF " + ",".join(columns), "NEW", "WHEN " + changed),
            ("DELETE", "OLD", ""),
        ):
            name = event.split()[0].lower()
            conn.execute(f"""
                CREATE TRIGGER IF NOT EXISTS {schema}.adaptive_rev_{setting}_{name}
                AFTER {event} ON {table} {when}
                BEGIN
                    INSERT INTO adaptive_revisions VALUES (
                        {row}.{key}, '{setting}', lower(hex(randomblob(16)))
                    ) ON CONFLICT(game_key, setting)
                    DO UPDATE SET revision=excluded.revision;
                END
            """)


def revision(conn, schema, key, setting):
    row = conn.execute(
        f"SELECT revision FROM {schema}.adaptive_revisions WHERE game_key=? AND setting=?",
        (key, setting),
    ).fetchone()
    return row[0] if row else None


def record_token(conn, schema, journal, key, setting):
    token = revision(conn, schema, key, setting)
    if token is None:
        raise ValueError("Setting revision was not recorded")
    conn.execute(f"INSERT INTO {schema}.adaptive_undo_tokens VALUES(?,?,NULL)", (journal, token))


@dataclass(frozen=True)
class RollbackPlan:
    source: str
    journal: int
    game_key: str
    setting: str
    current: object
    restore: object
    revision: str
    inherited_runner: str | None = None
    runner_identities: tuple = ()


def _schema(source):
    if source == "library":
        return "main"
    if source == "profile":
        return "compat"
    raise ValueError("Unknown settings store")


def _has_table(conn, schema, name):
    return conn.execute(
        f"SELECT 1 FROM {schema}.sqlite_master WHERE type='table' AND name=?", (name,),
    ).fetchone() is not None


def _runner(value):
    if not isinstance(value, str) or not Path(value).is_absolute():
        raise ValueError("Previous Proton is unavailable")
    path = Path(value)
    if not valid_proton(path) or path.resolve(strict=True) != path:
        raise ValueError("Previous Proton is unavailable or changed")
    return str(path)


def _plan(conn, source, journal, key, default_runner):
    schema = _schema(source)
    if not all(_has_table(conn, schema, table) for table in (
        "adaptive_changes", "adaptive_undo_tokens", "adaptive_revisions",
    )):
        raise ValueError("Legacy or missing rollback evidence")
    row = conn.execute(
        f"SELECT setting,previous,proposed FROM {schema}.adaptive_changes "
        "WHERE id=? AND game_key=?", (journal, key),
    ).fetchone()
    if row is None:
        raise ValueError("Optimization history entry not found")
    setting, previous, proposed = row
    previous, proposed = json.loads(previous), json.loads(proposed)
    token = conn.execute(
        f"SELECT revision,rolled_back FROM {schema}.adaptive_undo_tokens WHERE journal_id=?",
        (journal,),
    ).fetchone()
    if token is None:
        raise ValueError("Legacy optimization has no rollback evidence")
    if token[1] is not None:
        raise ValueError("Optimization already rolled back")
    if setting not in (("runner", "gamemode") if schema == "main" else ("profile",)):
        raise ValueError("Unsupported rollback setting")
    triggers = {row[0] for row in conn.execute(
        f"SELECT name FROM {schema}.sqlite_master WHERE type='trigger'",
    )}
    if not {f"adaptive_rev_{setting}_{event}" for event in ("insert", "update", "delete")} <= triggers:
        raise ValueError("Rollback tracking incomplete; manual review required")
    if revision(conn, schema, key, setting) != token[0]:
        raise ValueError("Setting changed since optimization")
    game = conn.execute("SELECT runner,gamemode FROM games WHERE prefix_key=?", (key,)).fetchone()
    if game is None:
        raise ValueError("Game no longer exists")
    inherited = None
    identities = ()
    if schema == "main" and setting == "runner":
        current = game[0]
        if previous is None:
            inherited = _runner(default_runner)
            runner = Path(inherited)
        else:
            runner = Path(_runner(previous))
        identities = tuple((path, file_identity(path)) for path in (
            runner / "proton", runner / "files/bin/wine",
        ))
    elif schema == "main" and setting == "gamemode":
        current = bool(game[1])
        if type(previous) is not bool or type(proposed) is not bool:
            raise ValueError("Invalid GameMode history")
    elif schema == "compat" and setting == "profile":
        raw = conn.execute("SELECT mode,fps FROM compat.profiles WHERE game_key=?", (key,)).fetchone()
        current = tuple(raw) if raw else None
        if previous is not None:
            previous = tuple(previous)
            Profile(*previous)
        if proposed is not None:
            proposed = tuple(proposed)
            Profile(*proposed)
    else:
        raise ValueError("Unsupported rollback setting")
    if current != proposed:
        raise ValueError("Current value no longer matches optimization")
    return RollbackPlan(source, journal, key, setting, current, previous, token[0],
                        inherited, identities)


def preview(library, compatibility, source, journal, key, default_runner):
    """Read only: do not create databases, install triggers or change history."""
    with closing(sqlite3.connect(library.path.resolve().as_uri() + "?mode=ro", uri=True, timeout=0.25)) as conn:
        conn.execute("ATTACH DATABASE ? AS compat",
                     (compatibility.path.resolve().as_uri() + "?mode=ro",))
        conn.execute("BEGIN")
        return _plan(conn, source, journal, key, default_runner)


def restore(library, compatibility, confirmed, default_runner, root):
    """Re-read and compare the complete preview under the existing manager lock."""
    if not isinstance(confirmed, RollbackPlan):
        raise TypeError("Confirmed rollback preview required")
    schema = _schema(confirmed.source)
    uri = library.path.resolve().as_uri() + "?mode=rw"
    with managed_lock(root), closing(sqlite3.connect(uri, uri=True, timeout=0.25)) as conn, conn:
        conn.execute("ATTACH DATABASE ? AS compat",
                     (compatibility.path.resolve().as_uri() + "?mode=rw",))
        conn.execute("BEGIN IMMEDIATE")
        current = _plan(conn, confirmed.source, confirmed.journal, confirmed.game_key,
                        default_runner)
        if current != confirmed:
            raise ValueError("Rollback preview changed; review again")
        key, setting, value = current.game_key, current.setting, current.restore
        if setting == "profile":
            if value is None:
                conn.execute("DELETE FROM compat.profiles WHERE game_key=?", (key,))
            else:
                conn.execute("UPDATE compat.profiles SET mode=?,fps=? WHERE game_key=?",
                             (*value, key))
        else:
            conn.execute(f"UPDATE games SET {setting}=? WHERE prefix_key=?", (value, key))
        if revision(conn, schema, key, setting) == current.revision:
            raise ValueError("Rollback did not change revision")
        marked = conn.execute(
            f"UPDATE {schema}.adaptive_undo_tokens SET rolled_back=? "
            "WHERE journal_id=? AND revision=? AND rolled_back IS NULL",
            (int(time.time()), current.journal, current.revision),
        )
        if marked.rowcount != 1:
            raise ValueError("Rollback journal changed; review again")
        if any(file_identity(path) != token for path, token in current.runner_identities):
            raise ValueError("Previous Proton files changed; review again")
        return current
