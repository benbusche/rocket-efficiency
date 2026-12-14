"""Shared level setup and controller loading; no display dependencies."""

import importlib
import json
from pathlib import Path
import random

from physics import PhysicsConfig, Platform, RocketSimulation, RocketState


SCREEN_SIZE = (1280, 720)
ROCKET_SIZE = (64, 128)
PLATFORM_SIZE = (128, 360)
CONFIG_DIR = Path(__file__).resolve().parent / "configs"


def pick_random_seed(previous_seed: int | None = None) -> int:
    """Pick a nonzero seed different from the previous one."""
    seed = random.randint(1, 2**32 - 1)
    while seed == previous_seed:
        seed = random.randint(1, 2**32 - 1)
    return seed


def generate_platforms(seed: int, platform_width: int = PLATFORM_SIZE[0]) -> tuple[Platform, Platform]:
    """Use the same dimensions and random draw order in every launch mode."""
    width, height = SCREEN_SIZE
    if seed == 0:
        left_top = right_top = round(height * 0.75)
        left_center = round(width * 0.2)
        right_center = round(width * 0.8)
    else:
        layout_random = random.Random(seed)
        left_top = round(height * layout_random.uniform(0.5, 0.9))
        right_top = round(height * layout_random.uniform(0.5, 0.9))
        left_center = round(width * layout_random.uniform(0.1, 0.3))
        right_center = round(width * layout_random.uniform(0.6, 0.9))
    return (
        Platform(left_center - platform_width // 2, left_top, platform_width),
        Platform(right_center - platform_width // 2, right_top, platform_width),
    )


def create_simulation(
    platforms: tuple[Platform, ...],
    config: PhysicsConfig | None = None,
    clearance: float = 0.0,
) -> RocketSimulation:
    """Start a fresh upright rocket on the left platform, with zero fuel used."""
    left = platforms[0]
    width, height = ROCKET_SIZE
    rocket = RocketState(
        x=left.x + left.width / 2,
        y=left.top - height / 2 - clearance,
        width=width,
        height=height,
    )
    return RocketSimulation(rocket, platforms, config)


def load_autopilot(config_path: Path, module_name: str = "autopilot"):
    """Load an importable controller module and validate its JSON settings."""
    module = importlib.import_module(module_name)
    controller = module.autopilot
    if not callable(controller):
        raise TypeError(f"{module_name}.autopilot must be callable")
    settings = json.loads(config_path.read_text(encoding="utf-8"))
    if not isinstance(settings, dict):
        raise ValueError("the JSON file must contain an object of parameter names and values")
    return controller, module.AutopilotConfig(**settings)
