"""Run autopilots without Pygame, save each result to SQLite, and inspect data."""

import argparse
from contextlib import closing
import copy
import csv
from dataclasses import asdict, dataclass
import json
import math
from pathlib import Path
import sqlite3

from physics import TIME_STEP, PhysicsConfig
from scenario import CONFIG_DIR, create_simulation, generate_platforms, load_autopilot


DATA_DIR = Path(__file__).resolve().parent / "data"


def resolve_data_path(path: Path) -> Path:
    """Keep bare output filenames in local data; respect explicit paths."""
    return DATA_DIR / path if not path.is_absolute() and path.parent == Path('.') else path


@dataclass(frozen=True)
class TrialResult:
    seed: int
    outcome: str
    fuel_used: int
    steps: int


def run_trial(
    controller,
    controller_config,
    seed: int,
    max_fuel: int = 2000,
    max_seconds: float = 60.0,
    physics_config: PhysicsConfig | None = None,
) -> TrialResult:
    # Stop immediately on landing, crash, excess fuel, or timeout.
    if max_fuel < 0 or not math.isfinite(max_seconds) or max_seconds <= 0:
        raise ValueError("max_fuel must be nonnegative and max_seconds finite and positive")
    platforms = generate_platforms(seed)
    simulation = create_simulation(platforms, physics_config)
    trial_config = copy.deepcopy(controller_config)
    target = platforms[1]
    max_steps = math.ceil(max_seconds / TIME_STEP)
    for step in range(1, max_steps + 1):
        left, right = controller(simulation.rocket, target, trial_config)
        simulation.step(left_thruster=left, right_thruster=right)
        rocket = simulation.rocket
        if rocket.exploded:
            outcome = "crashed"
        elif rocket.fuel_used > max_fuel:
            outcome = "fuel_limit"
        elif simulation.support_platform is target and abs(rocket.angle_degrees) < 15 and abs(rocket.angle_degrees) < 5:
            outcome = "landed"
        else:
            continue
        return TrialResult(seed, outcome, rocket.fuel_used, step)
    return TrialResult(seed, "timeout", simulation.rocket.fuel_used, max_steps)


def create_schema(connection: sqlite3.Connection) -> None:
    connection.executescript("""
        CREATE TABLE IF NOT EXISTS batches (
            id INTEGER PRIMARY KEY,
            created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
            controller TEXT NOT NULL,
            config_path TEXT NOT NULL,
            config_json TEXT NOT NULL,
            physics_json TEXT NOT NULL,
            time_step REAL NOT NULL,
            start_seed INTEGER NOT NULL,
            requested_trials INTEGER NOT NULL,
            max_fuel INTEGER NOT NULL,
            max_seconds REAL NOT NULL
        );
        CREATE TABLE IF NOT EXISTS trials (
            id INTEGER PRIMARY KEY,
            batch_id INTEGER NOT NULL REFERENCES batches(id),
            trial_number INTEGER NOT NULL,
            seed INTEGER NOT NULL,
            outcome TEXT NOT NULL CHECK (outcome IN ('landed', 'crashed', 'fuel_limit', 'timeout')),
            fuel_used INTEGER NOT NULL,
            steps INTEGER NOT NULL,
            UNIQUE (batch_id, trial_number)
        );
    """)


def run_batch(
    connection: sqlite3.Connection,
    controller,
    controller_config,
    *,
    controller_name: str,
    config_path: Path,
    trials: int,
    start_seed: int,
    max_fuel: int,
    max_seconds: float,
    physics_config: PhysicsConfig | None = None,
) -> int:
    """Commit after every trial so completed results survive an interruption."""
    physics_config = physics_config if physics_config is not None else PhysicsConfig()
    if trials < 1:
        raise ValueError("trials must be positive")
    cursor = connection.execute(
        """INSERT INTO batches
           (controller, config_path, config_json, physics_json, time_step,
            start_seed, requested_trials, max_fuel, max_seconds)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (controller_name, str(config_path.resolve()),
         json.dumps(asdict(controller_config), sort_keys=True),
         json.dumps(asdict(physics_config), sort_keys=True), TIME_STEP,
         start_seed, trials, max_fuel, max_seconds),
    )
    batch_id = cursor.lastrowid
    assert batch_id is not None
    connection.commit()
    print(f"Batch {batch_id}: {controller_name}, seeds {start_seed}..{start_seed + trials - 1}")
    for index in range(trials):
        result = run_trial(
            controller, controller_config, start_seed + index,
            max_fuel, max_seconds, physics_config,
        )
        connection.execute(
            """INSERT INTO trials (batch_id, trial_number, seed, outcome, fuel_used, steps)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (batch_id, index + 1, result.seed, result.outcome, result.fuel_used, result.steps),
        )
        connection.commit()
        print(f"  {index + 1}/{trials}  seed={result.seed}  {result.outcome}  fuel={result.fuel_used}")
    return batch_id


def show_results(connection: sqlite3.Connection, batch_id: int | None, limit: int) -> int:
    """List recent batches and summarize one batch (latest if not specified)."""
    print("\nRecent batches:")
    for row in connection.execute(
        """SELECT b.id, b.controller, b.config_path, b.requested_trials, COUNT(t.id) AS completed
           FROM batches b LEFT JOIN trials t ON t.batch_id = b.id
           GROUP BY b.id ORDER BY b.id DESC LIMIT 10"""
    ):
        print(f"  {row['id']}: {row['controller']} / {Path(row['config_path']).name}"
              f"  {row['completed']}/{row['requested_trials']} completed")
    if batch_id is None:
        batch = connection.execute("SELECT * FROM batches ORDER BY id DESC LIMIT 1").fetchone()
    else:
        batch = connection.execute("SELECT * FROM batches WHERE id = ?", (batch_id,)).fetchone()
    if batch is None:
        raise ValueError("No matching batch found")
    batch_id = batch["id"]
    counts = dict(connection.execute(
        "SELECT outcome, COUNT(*) FROM trials WHERE batch_id = ? GROUP BY outcome", (batch_id,)
    ).fetchall())
    total = sum(counts.values())
    landed = counts.get("landed", 0)
    rate = 100 * landed / total if total else 0
    print(f"\nBatch {batch_id}: {total}/{batch['requested_trials']} completed; landing rate {rate:.1f}%")
    print("  " + "  ".join(f"{name}={counts.get(name, 0)}" for name in ("landed", "crashed", "fuel_limit", "timeout")))
    fuel = connection.execute(
        "SELECT MIN(fuel_used), AVG(fuel_used), MAX(fuel_used) FROM trials WHERE batch_id = ? AND outcome = 'landed'",
        (batch_id,),
    ).fetchone()
    if fuel[0] is not None:
        print(f"  Landing fuel: min={fuel[0]}, mean={fuel[1]:.1f}, max={fuel[2]}")
    print(f"\nLatest {limit} trials in this batch:")
    print(f"{'Trial':>6} {'Seed':>12} {'Outcome':>12} {'Fuel':>7} {'Sim seconds':>12}")
    for row in connection.execute(
        "SELECT trial_number, seed, outcome, fuel_used, steps FROM trials WHERE batch_id = ? ORDER BY trial_number DESC LIMIT ?",
        (batch_id, limit),
    ):
        seconds = row['steps'] * batch['time_step']
        print(f"{row['trial_number']:>6} {row['seed']:>12} {row['outcome']:>12} {row['fuel_used']:>7} {seconds:>12.3f}")
    return batch_id


def export_csv(connection: sqlite3.Connection, batch_id: int, path: Path) -> None:
    path = resolve_data_path(path)
    rows = connection.execute(
        """SELECT t.batch_id, t.trial_number, t.seed, t.outcome, t.fuel_used, t.steps,
                  t.steps * b.time_step AS simulated_seconds,
                  b.controller, b.config_json, b.physics_json
           FROM trials t JOIN batches b ON b.id = t.batch_id
           WHERE t.batch_id = ? ORDER BY t.trial_number""", (batch_id,),
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as output:
        writer = csv.writer(output)
        writer.writerow(column[0] for column in rows.description)
        writer.writerows(rows)
    print(f"CSV saved to {path}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--trials", type=int, default=100, help="number of trials (default: 100)")
    parser.add_argument("--controller", default="autopilot", help="importable module with autopilot() and AutopilotConfig")
    parser.add_argument("--config", type=Path, default=CONFIG_DIR / "default.json")
    parser.add_argument("--start-seed", type=int, default=1, help="first seed; trials use consecutive seeds (default: 1)")
    parser.add_argument("--max-fuel", type=int, default=2000, help="stop when fuel used exceeds this value")
    parser.add_argument("--max-seconds", type=float, default=60, help="maximum simulated seconds per trial (default: 60)")
    parser.add_argument(
        "--db", type=Path, default=Path("results.sqlite3"),
        help="SQLite path; bare filenames use the project's data/ folder (default: data/results.sqlite3)",
    )
    parser.add_argument("--show", action="store_true", help="inspect saved results without running trials")
    parser.add_argument("--batch", type=int, help="batch to inspect with --show (default: latest)")
    parser.add_argument("--limit", type=int, default=20, help="number of saved trials to display")
    parser.add_argument("--csv", type=Path, help="export to CSV; bare filenames use the project's data/ folder")
    args = parser.parse_args()
    args.db = resolve_data_path(args.db)
    if args.trials < 1 or args.limit < 1 or args.max_fuel < 0 or not math.isfinite(args.max_seconds) or args.max_seconds <= 0:
        parser.error("trials/limit/max-seconds must be positive; max-fuel must be nonnegative")
    if args.batch is not None and not args.show:
        parser.error("--batch requires --show")
    if args.show and not args.db.is_file():
        parser.error(f"database not found: {args.db}")
    try:
        if not args.show:
            controller, controller_config = load_autopilot(args.config, args.controller)
            args.db.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(args.db)) as connection:
            connection.row_factory = sqlite3.Row
            connection.execute("PRAGMA foreign_keys = ON")
            if args.show:
                batch_id = args.batch
            else:
                create_schema(connection)
                batch_id = run_batch(
                    connection, controller, controller_config,
                    controller_name=args.controller, config_path=args.config,
                    trials=args.trials, start_seed=args.start_seed,
                    max_fuel=args.max_fuel, max_seconds=args.max_seconds,
                )
            batch_id = show_results(connection, batch_id, args.limit)
            if args.csv:
                export_csv(connection, batch_id, args.csv)
    except KeyboardInterrupt:
        print(f"\nStopped. Completed trials are saved in {args.db}.")
        return 130
    except (OSError, ValueError, TypeError, ImportError, AttributeError, sqlite3.Error) as exc:
        parser.error(str(exc))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
