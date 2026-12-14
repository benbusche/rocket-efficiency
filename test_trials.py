"""Headless trial outcomes, shared scenarios, and durable SQLite records."""

from contextlib import closing, redirect_stdout
import csv
from dataclasses import asdict
import io
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

from autopilot import AutopilotConfig
from physics import TIME_STEP, PhysicsConfig, Platform
import run_trials
from scenario import create_simulation, generate_platforms, load_autopilot


def no_thrust(rocket, target, config):
    return False, False


def both_thrusters(rocket, target, config):
    return True, True


class TrialTests(unittest.TestCase):
    def setUp(self):
        self.config = AutopilotConfig()

    def position_over_target(self, speed):
        def factory(platforms, config):
            simulation = create_simulation(platforms, config)
            rocket, target = simulation.rocket, platforms[1]
            rocket.x = target.x + target.width / 2
            rocket.y = target.top - rocket.height / 2 - 0.1
            rocket.vertical_speed = speed
            return simulation
        return factory

    def test_seeded_layouts_preserve_old_positions(self):
        self.assertEqual(generate_platforms(0), (Platform(192, 540, 128), Platform(960, 540, 128)))
        self.assertEqual(generate_platforms(42), (Platform(134, 544, 128), Platform(790, 367, 128)))
        for seed in range(20):
            first = create_simulation(generate_platforms(seed))
            second = create_simulation(generate_platforms(seed))
            self.assertEqual(first.platforms, second.platforms)
            self.assertEqual(first.rocket, second.rocket)
            self.assertEqual(first.rocket.bottom_over(first.platforms[0]), first.platforms[0].top)

    def test_bare_output_names_use_local_data_folder(self):
        with tempfile.TemporaryDirectory() as folder:
            data = Path(folder) / 'data'
            with patch.object(run_trials, 'DATA_DIR', data):
                self.assertEqual(run_trials.resolve_data_path(Path('results.sqlite3')), data / 'results.sqlite3')
                self.assertEqual(run_trials.resolve_data_path(Path('results.csv')), data / 'results.csv')
                explicit = Path('exports/results.csv')
                self.assertEqual(run_trials.resolve_data_path(explicit), explicit)
                absolute = Path(folder) / 'elsewhere.csv'
                self.assertEqual(run_trials.resolve_data_path(absolute), absolute)

    def test_default_cli_database_and_csv_are_created_in_data_folder(self):
        with tempfile.TemporaryDirectory() as folder:
            data = Path(folder) / 'data'
            argv = ['run_trials.py', '--trials', '1', '--max-fuel', '0', '--max-seconds', '0.02', '--csv', 'results.csv']
            with patch.object(run_trials, 'DATA_DIR', data), patch.object(sys, 'argv', argv), redirect_stdout(io.StringIO()):
                self.assertEqual(run_trials.main(), 0)
            self.assertTrue((data / 'results.sqlite3').is_file())
            self.assertTrue((data / 'results.csv').is_file())
            with patch.object(run_trials, 'DATA_DIR', data), patch.object(sys, 'argv', ['run_trials.py', '--show']), redirect_stdout(io.StringIO()):
                self.assertEqual(run_trials.main(), 0)

    def test_sitting_on_start_platform_times_out_instead_of_succeeding(self):
        result = run_trials.run_trial(no_thrust, self.config, 0, max_seconds=3 * TIME_STEP)
        self.assertEqual(result.outcome, "timeout")
        self.assertEqual(result.steps, 3)
        self.assertEqual(result.fuel_used, 0)

    def test_fuel_limit_is_strict_and_stops_without_waiting(self):
        result = run_trials.run_trial(both_thrusters, self.config, 0, max_fuel=2)
        self.assertEqual(result.outcome, "fuel_limit")
        self.assertEqual(result.steps, 2)
        self.assertEqual(result.fuel_used, 4)

    def test_target_landing_stops_at_first_contact(self):
        calls = []
        def controller(rocket, target, config):
            calls.append(rocket)
            return False, False
        with patch('run_trials.create_simulation', side_effect=self.position_over_target(20)):
            result = run_trials.run_trial(controller, self.config, 0)
        self.assertEqual(result.outcome, "landed")
        self.assertEqual(result.steps, 1)
        self.assertEqual(len(calls), 1)
        self.assertEqual(result.fuel_used, 0)

    def test_hard_impact_records_crash(self):
        with patch('run_trials.create_simulation', side_effect=self.position_over_target(300)):
            result = run_trials.run_trial(no_thrust, self.config, 0)
        self.assertEqual(result.outcome, "crashed")
        self.assertEqual(result.steps, 1)

    def test_failures_take_priority_over_landing(self):
        with patch('run_trials.create_simulation', side_effect=self.position_over_target(20)):
            result = run_trials.run_trial(both_thrusters, self.config, 0, max_fuel=0)
        self.assertEqual(result.outcome, "fuel_limit")
        with patch('run_trials.create_simulation', side_effect=self.position_over_target(300)):
            result = run_trials.run_trial(both_thrusters, self.config, 0, max_fuel=0)
        self.assertEqual(result.outcome, "crashed")

    def test_controller_cannot_mutate_next_trial_config(self):
        seen = []
        def controller(rocket, target, config):
            seen.append(config.kp_v)
            config.kp_v = 999
            return True, True
        for _ in range(2):
            run_trials.run_trial(controller, self.config, 0, max_fuel=0)
        self.assertEqual(seen, [self.config.kp_v, self.config.kp_v])
        self.assertNotEqual(self.config.kp_v, 999)

    def test_different_controller_module_can_be_selected(self):
        module = types.ModuleType('test_controller_module')
        module.autopilot = no_thrust
        module.AutopilotConfig = AutopilotConfig
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'config.json'
            path.write_text('{"hover_height": 123}', encoding='utf-8')
            with patch.dict(sys.modules, {'test_controller_module': module}):
                controller, config = load_autopilot(path, module.__name__)
        self.assertIs(controller, no_thrust)
        self.assertEqual(config.hover_height, 123)

    def test_batch_saves_each_seed_and_snapshots_and_exports_csv(self):
        with tempfile.TemporaryDirectory() as folder:
            with closing(sqlite3.connect(Path(folder) / 'results.sqlite3')) as connection:
                connection.row_factory = sqlite3.Row
                run_trials.create_schema(connection)
                with redirect_stdout(io.StringIO()):
                    batch_id = run_trials.run_batch(
                        connection, both_thrusters, self.config,
                        controller_name='fixture', config_path=Path('config.json'),
                        trials=3, start_seed=42, max_fuel=2, max_seconds=1,
                    )
                    selected = run_trials.show_results(connection, None, 20)
                    output = Path(folder) / 'results.csv'
                    run_trials.export_csv(connection, batch_id, output)
                self.assertEqual(selected, batch_id)
                rows = connection.execute('SELECT * FROM trials ORDER BY trial_number').fetchall()
                self.assertEqual([row['seed'] for row in rows], [42, 43, 44])
                self.assertEqual([row['fuel_used'] for row in rows], [4, 4, 4])
                self.assertTrue(all(row['outcome'] == 'fuel_limit' for row in rows))
                batch = connection.execute('SELECT * FROM batches').fetchone()
                self.assertEqual(json.loads(batch['config_json']), asdict(self.config))
                self.assertEqual(json.loads(batch['physics_json']), asdict(PhysicsConfig()))
                with output.open(newline='', encoding='utf-8') as source:
                    exported = list(csv.DictReader(source))
                self.assertEqual(len(exported), 3)
                self.assertEqual(exported[0]['seed'], '42')
                self.assertEqual(exported[0]['controller'], 'fixture')

    def test_interruption_keeps_completed_trial_committed(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'results.sqlite3'
            with closing(sqlite3.connect(path)) as connection:
                run_trials.create_schema(connection)
                with patch('run_trials.run_trial', side_effect=[run_trials.TrialResult(1, 'landed', 123, 50), KeyboardInterrupt]), redirect_stdout(io.StringIO()):
                    with self.assertRaises(KeyboardInterrupt):
                        run_trials.run_batch(
                            connection, no_thrust, self.config,
                            controller_name='fixture', config_path=Path('config.json'),
                            trials=3, start_seed=1, max_fuel=2000, max_seconds=1,
                        )
                # An independent reader sees the row before the batch finishes.
                with closing(sqlite3.connect(path)) as reader:
                    row = reader.execute('SELECT seed, fuel_used FROM trials').fetchone()
                    self.assertEqual(row, (1, 123))

    def test_runner_never_imports_pygame_or_rendering(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'headless.sqlite3'
            script = (
                "import sys; sys.modules['pygame'] = None; sys.modules['rendering'] = None; "
                "import run_trials; "
                f"sys.argv = ['run_trials.py', '--trials', '1', '--max-seconds', '0.02', '--db', {str(path)!r}]; "
                "raise SystemExit(run_trials.main())"
            )
            completed = subprocess.run(
                [sys.executable, '-B', '-c', script], cwd=Path(__file__).resolve().parent,
                capture_output=True, text=True, timeout=30,
            )
            self.assertEqual(completed.returncode, 0, completed.stderr)
            with closing(sqlite3.connect(path)) as connection:
                self.assertEqual(connection.execute('SELECT COUNT(*) FROM trials').fetchone()[0], 1)


if __name__ == '__main__':
    unittest.main()
