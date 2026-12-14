"""Draw the rocket simulation and read player thruster controls."""

import argparse
import math
from pathlib import Path
from typing import Sequence

import pygame

from physics import TIME_STEP, PhysicsConfig, Platform, RocketSimulation, RocketState
from scenario import (
    CONFIG_DIR, PLATFORM_SIZE, ROCKET_SIZE, SCREEN_SIZE,
    create_simulation, generate_platforms, load_autopilot, pick_random_seed,
)


ASSET_DIR = Path(__file__).resolve().parent / "assets"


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
            PLATFORM_SIZE,
        )
        self.rocket = pygame.image.load(
            str(ASSET_DIR / "rocket.png")
        ).convert_alpha()
        self.rocket = pygame.transform.smoothscale(
            self.rocket,
            ROCKET_SIZE,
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
    """Fly manually or by autopilot; R resets, N changes layout, Escape closes."""
    parser = argparse.ArgumentParser(description="Fly the Rocket Efficiency simulation.")
    parser.add_argument(
        "--autopilot", action="store_true",
        help="use autopilot(rocket, target, config) from autopilot.py instead of arrow keys",
    )
    parser.add_argument(
        "--config", type=Path, metavar="FILE",
        help="autopilot JSON settings file (requires --autopilot; default: configs/default.json)",
    )
    parser.add_argument(
        "--seed", type=int, default=None,
        help="platform layout seed; omitted means random, 0 uses the original positions",
    )
    args = parser.parse_args()
    if args.config is not None and not args.autopilot:
        parser.error("--config requires --autopilot")
    if args.seed is None:
        args.seed = pick_random_seed()
    autopilot_controller = None
    autopilot_config = None
    config_path = args.config if args.config is not None else CONFIG_DIR / "default.json"
    if args.autopilot:
        try:
            autopilot_controller, autopilot_config = load_autopilot(config_path)
        except (OSError, ValueError, TypeError, ImportError, AttributeError) as exc:
            parser.error(f"cannot load autopilot config '{config_path}': {exc}")

    pygame.init()
    try:
        screen = pygame.display.set_mode(SCREEN_SIZE)
        pygame.display.set_caption("Rocket Efficiency")
        renderer = SceneRenderer(screen)
        clock = pygame.time.Clock()

        platform_width = renderer.platform.get_width()
        platforms = generate_platforms(args.seed, platform_width)
        config = PhysicsConfig()  # Tune gravity, landing speed, and engine strength here.

        def new_drop(clearance: float) -> RocketSimulation:
            return create_simulation(platforms, config, clearance)

        simulation = new_drop(0)
        font = pygame.font.Font(None, 24)

        elapsed_seconds = 0.0
        accumulator = 0.0
        explosion_started = None
        left_thruster = right_thruster = False
        mode = f"Autopilot ({config_path.stem})" if args.autopilot else "Manual"
        controls = "R: reset   N: new layout   Esc: quit"
        if not args.autopilot:
            controls = "Arrows: thrust   " + controls
        running = True
        while running:
            frame_seconds = min(clock.tick(60) / 1000.0, 0.1)
            elapsed_seconds += frame_seconds
            for event in pygame.event.get():
                if event.type == pygame.QUIT:
                    running = False
                elif event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE:
                    running = False
                elif event.type == pygame.KEYDOWN and event.key in (pygame.K_r, pygame.K_n):
                    if event.key == pygame.K_n:
                        args.seed = pick_random_seed(args.seed)
                        platforms = generate_platforms(args.seed, platform_width)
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
                f"Fuel used: {simulation.rocket.fuel_used}   |   Seed: {args.seed}",
                True, (230, 230, 230),
            )
            screen.blit(fuel_label, (20, 48))
            pygame.display.flip()
    finally:
        pygame.quit()


if __name__ == "__main__":
    main()
