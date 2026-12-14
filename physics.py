"""Rectangle rocket physics in pixels and seconds, independent of Pygame.

Position is the center of mass, y increases downward, and positive angles
are counterclockwise. Platforms collide only at their top surfaces.
"""

from dataclasses import dataclass, replace
import math


TIME_STEP = 1 / 120
MAX_TIP_ANGLE = 80.0


@dataclass
class PhysicsConfig:
    gravity: float = 600.0  # pixels / second squared
    max_landing_speed: float = 220.0  # pixels / second downward
    horizontal_to_angular_multiplier: float = 0.5  # degrees / pixel at landing
    landing_angular_damping: float = 8.0  # angular drag coefficient, 1 / second
    upright_strength: float = 240.0  # A in -A * sin(4 * angle), degrees / second squared
    thruster_acceleration: float = 800.0  # pixels / second squared, per engine
    thruster_angular_acceleration: float = 150.0  # degrees / second squared

    def __post_init__(self) -> None:
        landing_values = (
            self.gravity, self.max_landing_speed,
            self.horizontal_to_angular_multiplier,
            self.landing_angular_damping, self.upright_strength,
        )
        if any(not math.isfinite(value) or value < 0 for value in landing_values):
            raise ValueError("Gravity, landing limits, and landing response coefficients must be finite and nonnegative.")
        if self.thruster_acceleration < 0 or self.thruster_angular_acceleration < 0:
            raise ValueError("Thruster accelerations must be nonnegative.")


@dataclass(frozen=True)
class Platform:
    x: float
    top: float
    width: float


@dataclass
class RocketState:
    x: float
    y: float
    width: float = 64.0
    height: float = 128.0
    angle_degrees: float = 0.0
    vertical_speed: float = 0.0
    grounded: bool = False
    exploded: bool = False
    horizontal_speed: float = 0.0
    angular_speed: float = 0.0  # degrees / second, counterclockwise
    fuel_used: int = 0

    def corners(self) -> tuple[tuple[float, float], ...]:
        angle = math.radians(self.angle_degrees)
        cosine, sine = math.cos(angle), math.sin(angle)
        return tuple(
            (self.x + x * cosine + y * sine, self.y - x * sine + y * cosine)
            for x, y in (
                (-self.width / 2, -self.height / 2),
                (self.width / 2, -self.height / 2),
                (self.width / 2, self.height / 2),
                (-self.width / 2, self.height / 2),
            )
        )

    def bottom_over(self, platform: Platform) -> float | None:
        """Lowest point on the rocket's bottom edge over the platform.

        Only the edge joining the two local bottom corners can land or
        remain supported. Nose and side overlaps do not count as contact.
        """
        bottom_edge = self.corners()[2:]
        left, right = platform.x, platform.x + platform.width
        heights = [y for x, y in bottom_edge if left <= x <= right]
        (x1, y1), (x2, y2) = bottom_edge
        if x1 != x2:
            for boundary in (left, right):
                fraction = (boundary - x1) / (x2 - x1)
                if 0 <= fraction <= 1:
                    heights.append(y1 + fraction * (y2 - y1))
        return max(heights) if heights else None


class RocketSimulation:
    def __init__(
        self,
        rocket: RocketState,
        platforms: tuple[Platform, ...],
        config: PhysicsConfig | None = None,
    ) -> None:
        self.rocket = rocket
        self.platforms = platforms
        self.config = config if config is not None else PhysicsConfig()
        self._support: Platform | None = None

    @property
    def support_platform(self) -> Platform | None:
        """The platform currently supporting the rocket, or None in flight."""
        return self._support if self.rocket.grounded else None

    def _explode(self) -> None:
        self.rocket.exploded = True
        self.rocket.grounded = False
        self.rocket.vertical_speed = 0.0
        self.rocket.horizontal_speed = 0.0
        self.rocket.angular_speed = 0.0
        self._support = None

    def _settle(self, dt: float) -> None:
        """Apply -A*sin(4*angle) and angular drag only on a platform.

        Upright is stable; +/-45 degrees are unstable zero-torque points.
        Past them the rocket tips toward +/-90 degrees and explodes.
        Small RK4 integration steps handle the nonlinear restoring force.
        """
        rocket = self.rocket
        new_angle = (rocket.angle_degrees + 180) % 360 - 180
        new_speed = rocket.angular_speed
        tipped = abs(new_angle) >= MAX_TIP_ANGLE

        def acceleration(angle: float, speed: float) -> float:
            sine = math.sin(math.radians(4 * angle))
            if abs(sine) < 1e-12:
                sine = 0.0  # Keep exact zero-torque equilibria stationary.
            return -self.config.upright_strength * sine - self.config.landing_angular_damping * speed

        steps = max(1, math.ceil(dt / (TIME_STEP / 2)))
        h = dt / steps
        for _ in range(steps):
            if tipped:
                break
            k1_angle = new_speed
            k1_speed = acceleration(new_angle, new_speed)
            k2_angle = new_speed + h * k1_speed / 2
            k2_speed = acceleration(new_angle + h * k1_angle / 2, k2_angle)
            k3_angle = new_speed + h * k2_speed / 2
            k3_speed = acceleration(new_angle + h * k2_angle / 2, k3_angle)
            k4_angle = new_speed + h * k3_speed
            k4_speed = acceleration(new_angle + h * k3_angle, k4_angle)
            new_angle += h * (k1_angle + 2 * k2_angle + 2 * k3_angle + k4_angle) / 6
            new_speed += h * (k1_speed + 2 * k2_speed + 2 * k3_speed + k4_speed) / 6
            tipped = abs(new_angle) >= MAX_TIP_ANGLE
        if tipped:
            new_angle = math.copysign(90.0, new_angle)
        if abs(new_angle) < 1e-7 and abs(new_speed) < 1e-7:
            new_angle = new_speed = 0.0
        rocket.angle_degrees = (new_angle + 180) % 360 - 180
        rocket.angular_speed = new_speed
        bottom = rocket.bottom_over(self._support) if self._support else None
        if bottom is None:
            rocket.grounded = False
            self._support = None
        else:
            # Move the center while rotating to keep the rectangle on top.
            rocket.y += self._support.top - bottom
            rocket.vertical_speed = 0.0
            rocket.horizontal_speed = 0.0
        if tipped:
            self._explode()

    def step(
        self,
        dt: float = TIME_STEP,
        *,
        left_thruster: bool = False,
        right_thruster: bool = False,
    ) -> None:
        """Advance gravity and engine forces, then resolve platform contact.

        Each engine adds the same forward acceleration (force / mass).
        Their angular accelerations (torque / moment of inertia) oppose:
        the left engine turns clockwise, the right counterclockwise.
        With both firing, existing spin persists but no new spin is added.
        Each active engine consumes one fuel per step, regardless of internal
        collision subdivisions. Exploded rockets consume no fuel.
        """
        if not math.isfinite(dt) or dt < 0:
            raise ValueError("dt must be finite and nonnegative")
        rocket = self.rocket
        if dt == 0 or rocket.exploded:
            return
        active_thrusters = int(left_thruster) + int(right_thruster)
        rocket.fuel_used += active_thrusters
        thrust = active_thrusters * self.config.thruster_acceleration
        angular_acceleration = (
            int(right_thruster) - int(left_thruster)
        ) * self.config.thruster_angular_acceleration

        # Short steps limit changes in heading and horizontal overlap. Extra
        # subdivision at high speeds keeps narrow platform crossings visible.
        travel = math.hypot(rocket.horizontal_speed, rocket.vertical_speed) * dt
        travel += 0.5 * (self.config.gravity + thrust) * dt * dt
        feature_size = min(rocket.width, rocket.height, *(p.width for p in self.platforms)) / 4
        rotation = abs(rocket.angular_speed) * dt + 0.5 * abs(angular_acceleration) * dt * dt
        steps = max(1, math.ceil(dt / TIME_STEP), math.ceil(travel / feature_size), math.ceil(rotation / 2))
        for _ in range(steps):
            self._advance(dt / steps, thrust, angular_acceleration)
            if rocket.exploded:
                break

    def _advance(self, dt: float, thrust: float, angular_acceleration: float) -> None:
        rocket = self.rocket
        upward_thrust = thrust * math.cos(math.radians(rocket.angle_degrees))
        if rocket.grounded:
            if upward_thrust > self.config.gravity:
                rocket.grounded = False
                self._support = None
            else:
                # The supported rocket rests until thrust can lift it.
                self._settle(dt)
                if rocket.grounded or rocket.exploded:
                    return

        midpoint_angle = math.radians(
            rocket.angle_degrees + rocket.angular_speed * dt / 2
            + angular_acceleration * dt * dt / 8
        )
        ax = -thrust * math.sin(midpoint_angle)
        ay = self.config.gravity - thrust * math.cos(midpoint_angle)

        def pose_at(time: float) -> RocketState:
            return replace(
                rocket,
                x=rocket.x + rocket.horizontal_speed * time + 0.5 * ax * time * time,
                y=rocket.y + rocket.vertical_speed * time + 0.5 * ay * time * time,
                angle_degrees=(rocket.angle_degrees + rocket.angular_speed * time
                               + 0.5 * angular_acceleration * time * time),
                horizontal_speed=rocket.horizontal_speed + ax * time,
                vertical_speed=rocket.vertical_speed + ay * time,
                angular_speed=rocket.angular_speed + angular_acceleration * time,
            )

        predicted = pose_at(dt)
        contacts = []
        for platform in self.platforms:
            bottom = rocket.bottom_over(platform)
            if bottom is None:
                # An entering rocket must approach from above, not the side.
                bottom = max(y for _, y in rocket.corners())
            new_bottom = predicted.bottom_over(platform)
            if bottom > platform.top + 1e-7 or new_bottom is None or new_bottom < platform.top:
                continue
            # Find first top contact along this short translation/rotation.
            low, high = 0.0, dt
            for _ in range(36):
                middle = (low + high) / 2
                middle_bottom = pose_at(middle).bottom_over(platform)
                if middle_bottom is not None and middle_bottom >= platform.top:
                    high = middle
                else:
                    low = middle
            contacts.append((high, platform))

        if contacts:
            impact_time, platform = min(contacts, key=lambda contact: contact[0])
            impact = pose_at(impact_time)
            impact_speed = max(0.0, impact.vertical_speed)
            rocket.x, rocket.y = impact.x, impact.y
            rocket.angle_degrees = impact.angle_degrees
            rocket.y += platform.top - rocket.bottom_over(platform)
            rocket.vertical_speed = 0.0
            rocket.horizontal_speed = 0.0
            if impact_speed > self.config.max_landing_speed:
                self._explode()
            else:
                # Catching the bottom while moving right tips clockwise.
                # Convert the horizontal motion once; preserve incoming spin.
                rocket.angular_speed = (
                    impact.angular_speed
                    - impact.horizontal_speed * self.config.horizontal_to_angular_multiplier
                )
                rocket.grounded = True
                self._support = platform
                self._settle(max(0.0, dt - impact_time))
        else:
            rocket.x, rocket.y = predicted.x, predicted.y
            rocket.angle_degrees = (predicted.angle_degrees + 180) % 360 - 180
            rocket.horizontal_speed = predicted.horizontal_speed
            rocket.vertical_speed = predicted.vertical_speed
            rocket.angular_speed = predicted.angular_speed
