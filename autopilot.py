# I am become the machine learning
# Binary decision tree to pilot the rocket

from physics import RocketState, Platform
from dataclasses import dataclass
import math

@dataclass
class AutopilotConfig:

    hover_height: float = 100

    min_torque: float = 1

    kp_v: float = -2
    kd_v: float = 1

    kp_a: float = 10
    kd_a: float = 5
    pos_kp_a: float = 0.5
    pos_kd_a: float = 1

  
    def __post_init__(self):
        values = (
            self.hover_height, self.min_torque, self.kp_v, self.kd_v, self.kp_a, self.kd_a, self.pos_kp_a, self.pos_kd_a
        )

        if any(not math.isfinite(value) for value in values):
            raise ValueError("Autopilot settings must be finite.")
 


def autopilot(
    rocket: RocketState,
    target: Platform,
    config: AutopilotConfig | None = None,
) -> tuple[bool, bool]:
    if config is None:
        config = AutopilotConfig()

    left = (True,False)
    right = (False, True)
    both = (True, True)
    none = (False, False)


    horizontal_dist = target.x + (target.width / 2) - rocket.x   #negative when to the left of the platform

    if rocket.grounded and horizontal_dist < (target.width / 2):
            return none
    
    target_height = target.top - config.hover_height
    if abs(horizontal_dist) < (target.width / 2):
        target_height = target.top

    vertical_dist = target_height - rocket.y   #positive when above the platform


    requested_torque = (
        - config.kp_a * rocket.angle_degrees
        - config.kd_a * rocket.angular_speed
        - config.pos_kp_a * horizontal_dist
        + config.pos_kd_a * rocket.horizontal_speed
    )

    if requested_torque > config.min_torque:
        return right
    if requested_torque < -(config.min_torque):
        return left
    


    requested_acceleration = (
        config.kp_v * vertical_dist
        + config.kd_v * rocket.vertical_speed
    )

    if requested_acceleration > 0:
        return both

    
    return none

