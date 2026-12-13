"""Draw the rocket simulation and read player thruster controls."""

import argparse
import json
import math
from pathlib import Path
from typing import Sequence

import pygame

from physics import TIME_STEP, PhysicsConfig, Platform, RocketSimulation, RocketState


SCREEN_SIZE = (1280, 720)
ASSET_DIR = Path(__file__).resolve().parent / "assets"
CONFIG_DIR = Path(__file__).resolve().parent / "configs"


class SceneRenderer:
    """Load textures once and draw positions supplied by the simulation.

    Coordinates are screen pixels: x increases rightward, y downward.
    Platforms use their texture's top-left corner; the rocket uses its center.
    Rotation is counterclockwise around the rocket's image center.
    """

    def __init__(self, screen: pygame.Surface) -> None:
        self.screen = screen
        self.background = pygame.image.load(
            str(ASSET_DIR / "background.png")
        ).convert()
        self.background = pygame.transform.smoothscale(
            self.background, screen.get_size()
        )
        self.platform = pygame.image.load(
            str(ASSET_DIR / "platform.png")
        ).convert_alpha()
        self.platform = pygame.transform.smoothscale(
            self.platform,
            (self.platform.get_width() // 2, self.platform.get_height() // 2),
        )
        self.rocket = pygame.image.load(
            str(ASSET_DIR / "rocket.png")
        ).convert_alpha()
        self.rocket = pygame.transform.smoothscale(
            self.rocket,
            (self.rocket.get_width() // 2, self.rocket.get_height() // 2),
        )

    def draw(
        self,
        platforms: Sequence[Platform],
        rocket: RocketState,
        elapsed_seconds: float = 0.0,
        explosion_age: float = 0.0,
    ) -> None:
        """Draw the moving background, then platforms, then the rocket."""
        width = self.background.get_width()
        #offset = round(20 * math.sin(elapsed_seconds * 0.4))
        offset = round(elapsed_seconds*2 + 10 * math.sin(elapsed_seconds * 0.4))
        offset %= width
        for x in (offset - width, offset, offset + width):
            self.screen.blit(self.background, (x, 0))

        for platform in platforms:
            self.screen.blit(self.platform, (round(platform.x), round(platform.top)))

        center = (round(rocket.x), round(rocket.y))
        if rocket.exploded:
            if explosion_age < 0.7:
                progress = max(0.0, explosion_age) / 0.7
                radius = round(12 + 65 * progress)
                for index in range(12):
                    angle = index * math.tau / 12
                    point = (
                        round(rocket.x + math.cos(angle) * radius),
                        round(rocket.y + math.sin(angle) * radius),
                    )
                    pygame.draw.circle(
                        self.screen, (255, 110, 30), point,
                        max(1, round(10 * (1 - progress))),
                    )
                pygame.draw.circle(
                    self.screen, (255, 220, 100), center,
                    max(1, round(22 * (1 - progress))),
                )
        else:
            rotated_rocket = pygame.transform.rotate(self.rocket, rocket.angle_degrees)
            rotated_rect = rotated_rocket.get_rect(center=center)
            self.screen.blit(rotated_rocket, rotated_rect)


def main() -> None:
    """Choose manual or autopilot control; R resets and Escape closes."""
    parser = argparse.ArgumentParser(description="Fly the Rocket Efficiency simulation.")
    parser.add_argument(
        "--autopilot", action="store_true",
        help="use autopilot(rocket, target, config) from autopilot.py instead of arrow keys",
    )
    parser.add_argument(
        "--config", type=Path, metavar="FILE",
        help="autopilot JSON settings file (requires --autopilot; default: configs/default.json)",
    )
    args = parser.parse_args()
    if args.config is not None and not args.autopilot:
        parser.error("--config requires --autopilot")
    autopilot_controller = None
    autopilot_config = None
    config_path = args.config if args.config is not None else CONFIG_DIR / "default.json"
    if args.autopilot:
        # Manual play works even before the autopilot module is implemented.
        from autopilot import AutopilotConfig, autopilot as autopilot_controller

        try:
            settings = json.loads(config_path.read_text(encoding="utf-8"))
            if not isinstance(settings, dict):
                raise ValueError("the JSON file must contain an object of parameter names and values")
            autopilot_config = AutopilotConfig(**settings)
        except (OSError, ValueError, TypeError) as exc:
            parser.error(f"cannot load autopilot config '{config_path}': {exc}")

    pygame.init()
    try:
        screen = pygame.display.set_mode(SCREEN_SIZE)
        pygame.display.set_caption("Rocket Efficiency")
        renderer = SceneRenderer(screen)
        clock = pygame.time.Clock()

        width, height = SCREEN_SIZE
        platform_top = round(height * 0.75)
        platform_width = renderer.platform.get_width()
        left_center = round(width * 0.2)
        right_center = round(width * 0.8)
        platforms = (
            Platform(left_center - platform_width // 2, platform_top, platform_width),
            Platform(right_center - platform_width // 2, platform_top, platform_width),
        )
        config = PhysicsConfig()  # Tune gravity, landing speed, and engine strength here.

        def new_drop(clearance: float) -> RocketSimulation:
            rocket = RocketState(
                x=left_center, y=0,
                width=renderer.rocket.get_width(),
                height=renderer.rocket.get_height(),
                angle_degrees=0,
            )
            rocket.y = platform_top - rocket.bottom_over(platforms[0]) - clearance
            return RocketSimulation(rocket, platforms, config)

        simulation = new_drop(0)
        font = pygame.font.Font(None, 24)

        elapsed_seconds = 0.0
        accumulator = 0.0
        explosion_started = None
        left_thruster = right_thruster = False
        mode = f"Autopilot ({config_path.stem})" if args.autopilot else "Manual"
        controls = "R: reset   Esc: quit" if args.autopilot else "Arrows: thrust   R: reset   Esc: quit"
        running = True
        while running:
            frame_seconds = min(clock.tick(60) / 1000.0, 0.1)
            elapsed_seconds += frame_seconds
            for event in pygame.event.get():
                if event.type == pygame.QUIT:
                    running = False
                elif event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE:
                    running = False
                elif event.type == pygame.KEYDOWN and event.key == pygame.K_r:
                    simulation = new_drop(0)
                    accumulator = 0.0
                    explosion_started = None
                    left_thruster = right_thruster = False
                # Debug drop shortcuts: uncomment this block to enable them.
                # elif event.type == pygame.KEYDOWN and event.key in (pygame.K_r, pygame.K_h):
                #     simulation = new_drop(220 if event.key == pygame.K_h else 30)
                #     accumulator = 0.0
                #     explosion_started = None
            if not running:
                break

            keys = pygame.key.get_pressed() if not args.autopilot else None
            accumulator += frame_seconds
            while accumulator >= TIME_STEP:
                if simulation.rocket.exploded:
                    left_thruster = right_thruster = False
                elif autopilot_controller is not None:
                    left_thruster, right_thruster = autopilot_controller(
                        simulation.rocket, platforms[1], autopilot_config
                    )
                else:
                    left_thruster = keys[pygame.K_RIGHT]
                    right_thruster = keys[pygame.K_LEFT]
                simulation.step(left_thruster=left_thruster, right_thruster=right_thruster)
                accumulator -= TIME_STEP
            if simulation.rocket.exploded and explosion_started is None:
                explosion_started = elapsed_seconds

            explosion_age = elapsed_seconds - explosion_started if explosion_started is not None else 0.0
            renderer.draw(platforms, simulation.rocket, elapsed_seconds, explosion_age)
            status = "Flying"
            if simulation.rocket.exploded:
                status = "Exploded"
            elif simulation.rocket.grounded:
                status = "Landed"
            label = font.render(
                f"{mode}: {status}   |   Left engine: {'ON' if left_thruster else 'off'}"
                f"   Right engine: {'ON' if right_thruster else 'off'}"
                f"   |   {controls}",
                True, (230, 230, 230),
            )
            screen.blit(label, (20, 20))
            fuel_label = font.render(
                f"Fuel used: {simulation.rocket.fuel_used}", True, (230, 230, 230)
            )
            screen.blit(fuel_label, (20, 48))
            pygame.display.flip()
    finally:
        pygame.quit()


if __name__ == "__main__":
    main()
