# Rocket Efficiency

Pilot a two-thruster rocket from one platform to another. Try to use as little fuel as possible. My high score is 218.

Or, let the autopilot fly, using two PD control systems for the height and angle. K value s are configurable through JSON files. Just include `--autopilot` as an argument after `python rendering.py`.

Interested in data? Simulate thousands of autopilot flights on randomized seeds quickly with `run_trials.py`. The default config averaged 374.2 fuel usage with 98.4% success rate over the first 1000 seeds. More info below.


https://github.com/user-attachments/assets/22a8429e-b23e-4a0a-a2db-23398cdd1c7a



## Run

Requires Python 3.10 or newer and Pygame Community Edition (`pygame-ce`). Developed with Python 3.14 and pygame-ce 2.5.8.

Clone or download this repository, then open a terminal in the project folder.

After setup, activate the virtual environment and run `python rendering.py` to play:

On Windows (PowerShell):

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python rendering.py
```

On macOS or Linux:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python rendering.py
```

## Manual Controls

- **Left arrow:** fire the right thruster to turn left.
- **Right arrow:** fire the left thruster to turn right.
- **Both arrows:** fire both thrusters for more thrust with no added torque. Existing spin continues until you counteract it.
- **R:** reset the rocket to the first platform and clear fuel used.
- **Escape:** quit.

Hold the keys to keep firing. Thrust follows the direction the rocket faces.

## Autopilot configs

Use `--autopilot` to let `autopilot.py` control the rocket. Select a JSON file with `--config`:

```powershell
python rendering.py --autopilot
python rendering.py --autopilot --config configs/gentle.json
python rendering.py --autopilot --config configs/fast.json
```

Without `--config`, autopilot mode loads `configs/default.json`, which contains a balanced set controller values. The gentle and fast files are untuned, but both land. Copy a file to make another preset. Keys must match fields in `AutopilotConfig`; omitted fields keep the class defaults. Settings are loaded once at startup, so restart to apply edits. The HUD shows the selected config name.

`--config` requires `--autopilot`. Run `python rendering.py` for manual control.

## Large Trials

Rather than rendering the simulation with rendering.py, run `python run_trials.py` to simulate many trials. Data is automatically shown and exported as into a SQLite database. This mode has many arguments to change how the simulation is run and exported, see them all by running `python run_trials.py --help`. ``--csv`` requires a file path to be specified, for example, `python run_trials.py --show --batch 1 --csv batch1.csv` will create batch1.csv in the data folder by default.

Running the default config on seeds 1-1000 yields 98.4% landing rate, with only 16 crashes. See one of them by running `python rendering.py --autopilot --seed 15`. The average fuel use was an impressive 374.2, with a min of 309 and a max of 887 (seed 618 shows a weakness in takeoff which caused excess fuel usage).

The fast config was more successful, with a 99.0% landing rate. The 1% consisted of 7 crashes and 3 fuel exhaustions. However, the average fuel use was much higher at 834.1, but with a very impressive minimum of 221. See the magic with `python rendering.py --autopilot --config .\configs\fast.json --seed 62`.

The gentle config was a little too wasteful, with 359/1000 trials resulting in fuel exhaustion with the default 2000 fuel maximum. Of the 635 successful landings, the minimum fuel usage was 700 and the average was 926.3.


## Development

- `physics.py`: simulation, collision detection, and tuning parameters (`PhysicsConfig` and `MAX_TIP_ANGLE`).
- `rendering.py`: Pygame display and keyboard controls.
- `autopilot.py`: Autopilot controller. Simply takes a simulation state and returns inputs based on PD control.
- `scenario.py`: Shared functions for setting up the simulation, including randomizing platform positions loading the autopilot config.
- `run_trials.py`: Run large batches of trials without rendering for data analysis and performance evaluation.
- `assets/`: PNG textures and editable GIMP `.xcf` source files.

Run the physics tests with `python -m unittest -v`.

## Roadmap

Next step: train a machine learning model to play the game. Add variable platform positions to prevent overfitting.
