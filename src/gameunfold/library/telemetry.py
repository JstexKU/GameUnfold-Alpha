"""Local session measurements, isolated from community compatibility data."""
import json
import sqlite3
from contextlib import closing
from dataclasses import asdict
from pathlib import Path

from gameunfold.runners.adaptive import EVIDENCE_VERSION
from gameunfold.runners.adaptive_series import summarize
from gameunfold.runners.benchmark import compare
from gameunfold.runners.telemetry import collect


class Telemetry:
    def __init__(self, path):
        self.path = Path(path)

    def connect(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(self.path)
        conn.row_factory = sqlite3.Row
        try:
            with conn:
                conn.execute("""
                CREATE TABLE IF NOT EXISTS sessions (
                    game_key TEXT NOT NULL, launch TEXT PRIMARY KEY,
                    started INTEGER NOT NULL, configuration TEXT NOT NULL,
                    outcome TEXT NOT NULL, measurements TEXT NOT NULL
                )
                """)
                conn.execute("CREATE INDEX IF NOT EXISTS telemetry_game ON sessions(game_key,started)")
                conn.execute("""
                    CREATE TABLE IF NOT EXISTS benchmarks (
                        id INTEGER PRIMARY KEY, game_key TEXT NOT NULL,
                        scene TEXT NOT NULL, result TEXT NOT NULL
                    )
                """)
                conn.execute("CREATE INDEX IF NOT EXISTS benchmark_game ON benchmarks(game_key,id)")
        except BaseException:
            conn.close()
            raise
        return conn

    def record(self, key, log, started, configuration, outcome):
        folder = Path(log).with_suffix(".mangohud")
        try:
            measurements = collect(folder)
        except (OSError, ValueError) as error:
            measurements = {"records": [], "errors": [{"file": "", "error": str(error)[:400]}],
                            "limited": True}
        with closing(self.connect()) as conn, conn:
            conn.execute(
                "INSERT INTO sessions VALUES(?,?,?,?,?,?) ON CONFLICT(launch) DO NOTHING",
                (key, str(log), started, json.dumps(configuration, ensure_ascii=False),
                 outcome, json.dumps(measurements, ensure_ascii=False, allow_nan=False)),
            )
            conn.execute(
                "DELETE FROM sessions WHERE game_key=? AND launch NOT IN "
                "(SELECT launch FROM sessions WHERE game_key=? "
                "ORDER BY started DESC,launch DESC LIMIT 30)", (key, key),
            )

    def history(self, key):
        with closing(self.connect()) as conn:
            return [dict(row) for row in conn.execute(
                "SELECT launch,started,configuration,outcome FROM sessions WHERE game_key=? "
                "ORDER BY started DESC,launch DESC LIMIT 30", (key,),
            )]

    def session(self, key, launch):
        with closing(self.connect()) as conn:
            row = conn.execute(
                "SELECT * FROM sessions WHERE game_key=? AND launch=?", (key, launch),
            ).fetchone()
            if row is None:
                raise ValueError("Telemetry session not found")
            result = dict(row)
            for field in ("configuration", "measurements"):
                result[field] = json.loads(result[field])
            return result


    def save_comparison(self, key, a_launch, a_index, b_launch, b_index, scene, confirmed):
        a = self.session(key, a_launch)
        b = self.session(key, b_launch)
        comparison = compare(a, a_index, b, b_index, scene, confirmed)
        result = asdict(comparison)
        result["comparable"] = comparison.comparable
        result["adaptive_evidence_version"] = EVIDENCE_VERSION
        for name, session, index in (("a", a, a_index), ("b", b, b_index)):
            record = session["measurements"]["records"][index]
            result[name] = {
                "launch": session["launch"], "started": session["started"],
                "configuration": session["configuration"], "outcome": session["outcome"],
                "file": record["file"], "samples": record["samples"],
                "duration_s": record["duration_s"],
            }
        with closing(self.connect()) as conn, conn:
            conn.execute(
                "INSERT INTO benchmarks(game_key,scene,result) VALUES(?,?,?)",
                (key, comparison.scene, json.dumps(result, ensure_ascii=False, allow_nan=False)),
            )
            conn.execute(
                "DELETE FROM benchmarks WHERE game_key=? AND id NOT IN "
                "(SELECT id FROM benchmarks WHERE game_key=? ORDER BY id DESC LIMIT 30)",
                (key, key),
            )
        return result

    def comparisons(self, key):
        with closing(self.connect()) as conn:
            return [dict(row) for row in conn.execute(
                "SELECT id,scene FROM benchmarks WHERE game_key=? ORDER BY id DESC LIMIT 30",
                (key,),
            )]

    def comparison(self, key, number):
        with closing(self.connect()) as conn:
            row = conn.execute(
                "SELECT result FROM benchmarks WHERE game_key=? AND id=?", (key, number),
            ).fetchone()
            if row is None:
                raise ValueError("Benchmark comparison not found")
            return json.loads(row[0])

    def adaptive_history(self, key, reference):
        """Read retained snapshots for this game only; no additional persistent state."""
        with closing(self.connect()) as conn:
            rows = conn.execute(
                "SELECT result FROM benchmarks WHERE game_key=? ORDER BY id DESC LIMIT 30",
                (key,),
            )
            history = []
            for row in rows:
                try:
                    history.append(json.loads(row[0]))
                except (TypeError, ValueError):
                    history.append(None)
        return summarize(reference, history)
