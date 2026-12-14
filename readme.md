# Rocket Efficiency

Pilot a two-thruster rocket from one platform to another. Try to use as little fuel as possible. My high score is 218.

Or, let the autopilot fly, using two PD control systems for the height and angle. K value s are configurable through JSON files.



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

## Controls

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

## Features

The rocket will explode if it has too much vertical speed coming into the platform. Too much horizontal speed will cause the rocket to tip over on landing. Below 45 degrees, the landing response helps it upright; beyond 45 degrees, it tips outward and explodes at the configured tip limit. Go for a smooth landing.

The **Fuel used** counter at the top tracks each attempt. Each active thruster uses 1 fuel per simulation step (120 steps per second); both together use 2. Land on the right platform and compare your fuel total. Lower is better.

## Development

- `physics.py`: simulation, collision detection, and tuning parameters (`PhysicsConfig` and `MAX_TIP_ANGLE`).
- `rendering.py`: Pygame display and keyboard controls.
- `assets/`: PNG textures and editable GIMP `.xcf` source files.

Run the physics tests with `python -m unittest -v`.

## Roadmap

Next step: train a machine learning model to play the game. Add variable platform positions to prevent overfitting.
