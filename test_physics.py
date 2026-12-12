"""Run with: python -m unittest -v"""

import math
import unittest

from physics import PhysicsConfig, Platform, RocketSimulation, RocketState


class RocketPhysicsTests(unittest.TestCase):
    platform = Platform(192, 540, 128)

    def drop(self, clearance, angle=0, config=None):
        rocket = RocketState(256, 0, angle_degrees=angle)
        rocket.y = self.platform.top - rocket.bottom_over(self.platform) - clearance
        return RocketSimulation(rocket, (self.platform,), config)

    def test_gravity_and_timestep_agree(self):
        whole = RocketSimulation(RocketState(0, 0), (), PhysicsConfig(gravity=100))
        divided = RocketSimulation(RocketState(0, 0), (), PhysicsConfig(gravity=100))
        whole.step(1)
        for _ in range(120):
            divided.step()
        self.assertAlmostEqual(whole.rocket.y, 50)
        self.assertAlmostEqual(divided.rocket.y, whole.rocket.y)
        self.assertAlmostEqual(divided.rocket.vertical_speed, 100)

    def test_gentle_angled_landing_settles_without_sinking(self):
        for angle in (30, -30, 44, -44):
            with self.subTest(angle=angle):
                simulation = self.drop(30, angle)
                for _ in range(2400):
                    simulation.step()
                    if simulation.rocket.grounded:
                        self.assertAlmostEqual(
                            simulation.rocket.bottom_over(self.platform), self.platform.top
                        )
                self.assertTrue(simulation.rocket.grounded)
                self.assertFalse(simulation.rocket.exploded)
                self.assertEqual(simulation.rocket.angle_degrees, 0)
                self.assertEqual(simulation.rocket.vertical_speed, 0)
                self.assertAlmostEqual(simulation.rocket.y, 476)

    def test_high_drop_explodes_and_stops(self):
        simulation = self.drop(220)
        for _ in range(240):
            simulation.step()
        self.assertTrue(simulation.rocket.exploded)
        self.assertFalse(simulation.rocket.grounded)
        position = simulation.rocket.y
        simulation.step(1)
        self.assertEqual(simulation.rocket.y, position)

    def test_threshold_is_strict_and_uses_speed_at_contact(self):
        for speed, exploded in ((220, False), (220.01, True)):
            with self.subTest(speed=speed):
                simulation = self.drop(1, config=PhysicsConfig(gravity=0))
                simulation.rocket.vertical_speed = speed
                simulation.step(1)
                self.assertEqual(simulation.rocket.exploded, exploded)
                self.assertAlmostEqual(simulation.rocket.bottom_over(self.platform), 540)
        # A long step would accelerate past the limit after landing, but
        # contact occurs after only one pixel of fall and must remain safe.
        simulation = self.drop(1)
        simulation.step(1)
        self.assertTrue(simulation.rocket.grounded)
        self.assertFalse(simulation.rocket.exploded)

    def test_fast_fall_cannot_tunnel_through_platform(self):
        simulation = self.drop(100)
        simulation.rocket.vertical_speed = 10000
        simulation.step(0.1)
        self.assertTrue(simulation.rocket.exploded)
        self.assertAlmostEqual(simulation.rocket.bottom_over(self.platform), 540)

    def test_underside_is_not_a_landing(self):
        simulation = self.drop(-150, config=PhysicsConfig(gravity=0))
        simulation.rocket.vertical_speed = -200
        simulation.step(1)
        self.assertFalse(simulation.rocket.grounded)
        self.assertFalse(simulation.rocket.exploded)
        self.assertEqual(simulation.rocket.vertical_speed, -200)

    def test_missed_platform_keeps_falling(self):
        simulation = self.drop(10)
        simulation.rocket.x = 600
        simulation.step(1)
        self.assertFalse(simulation.rocket.grounded)
        self.assertFalse(simulation.rocket.exploded)
        self.assertEqual(simulation.rocket.vertical_speed, 600)

    def test_topmost_crossed_platform_is_hit_first(self):
        lower, upper = Platform(0, 300, 128), Platform(0, 200, 128)
        rocket = RocketState(64, 0)
        simulation = RocketSimulation(rocket, (lower, upper), PhysicsConfig(max_landing_speed=1000))
        simulation.step(1)
        self.assertTrue(rocket.grounded)
        self.assertAlmostEqual(rocket.y, upper.top - rocket.height / 2)

    def test_partial_overlap_uses_rotated_edges(self):
        rocket = RocketState(0, 0, width=2, height=4, angle_degrees=45)
        platform = Platform(1.9, 1.2, 0.1)
        bottom = rocket.bottom_over(platform)
        self.assertIsNotNone(bottom)
        self.assertLess(bottom, platform.top)
        self.assertGreater(max(y for _, y in rocket.corners()), 2)
        simulation = RocketSimulation(
            rocket, (platform,), PhysicsConfig(gravity=0, upright_strength=0.01)
        )
        rocket.vertical_speed = 1
        simulation.step(0.1)
        self.assertFalse(rocket.grounded)
        simulation.step(0.5)
        self.assertTrue(rocket.grounded)

    def test_nose_and_side_overlaps_cannot_land(self):
        for angle, platform_x in ((45, -65), (45, -5), (-45, 55), (-45, -5)):
            with self.subTest(angle=angle, platform_x=platform_x):
                platform = Platform(platform_x, 0, 10)
                rocket = RocketState(0, -100, angle_degrees=angle, vertical_speed=100)
                self.assertLess(min(x for x, _ in rocket.corners()), platform.x + platform.width)
                self.assertGreater(max(x for x, _ in rocket.corners()), platform.x)
                self.assertIsNone(rocket.bottom_over(platform))
                simulation = RocketSimulation(rocket, (platform,), PhysicsConfig(gravity=0))
                simulation.step(2)
                self.assertFalse(rocket.grounded)
                self.assertFalse(rocket.exploded)
                self.assertAlmostEqual(rocket.y, 100)
                self.assertAlmostEqual(rocket.vertical_speed, 100)

    def test_partial_bottom_edge_can_land_without_both_feet_over_platform(self):
        for angle, platform_x, width in ((45, 20, 10), (-45, -30, 10), (45, 40, 5), (-45, -45, 5)):
            with self.subTest(angle=angle, platform_x=platform_x):
                platform = Platform(platform_x, 0, width)
                rocket = RocketState(0, -100, angle_degrees=angle, vertical_speed=100)
                self.assertIsNotNone(rocket.bottom_over(platform))
                simulation = RocketSimulation(rocket, (platform,), PhysicsConfig(gravity=0))
                simulation.step(1)
                self.assertTrue(rocket.grounded)
                self.assertFalse(rocket.exploded)
                self.assertAlmostEqual(rocket.bottom_over(platform), 0)

    def test_support_is_lost_when_only_nose_overlaps(self):
        platform = Platform(-65, 0, 10)
        rocket = RocketState(-60, -64)
        simulation = RocketSimulation(rocket, (platform,))
        simulation.step()
        self.assertTrue(rocket.grounded)
        rocket.x = 0
        rocket.angle_degrees = 45
        simulation.step()
        self.assertFalse(rocket.grounded)
        self.assertFalse(rocket.exploded)
        self.assertGreater(rocket.vertical_speed, 0)

    def test_zero_gravity_and_already_touching(self):
        simulation = self.drop(0, angle=30, config=PhysicsConfig(gravity=0))
        simulation.step(1)
        self.assertTrue(simulation.rocket.grounded)
        self.assertGreater(simulation.rocket.angle_degrees, 0)
        self.assertLess(simulation.rocket.angle_degrees, 30)
        simulation.step(9)
        self.assertEqual(simulation.rocket.angle_degrees, 0)

    def test_landing_adds_signed_horizontal_impulse_to_existing_spin_once(self):
        for horizontal_speed in (-100, 100):
            with self.subTest(horizontal_speed=horizontal_speed):
                config = PhysicsConfig(
                    gravity=0, horizontal_to_angular_multiplier=2,
                    landing_angular_damping=0, upright_strength=0,
                )
                simulation = self.drop(0, config=config)
                simulation.rocket.vertical_speed = 20
                simulation.rocket.horizontal_speed = horizontal_speed
                simulation.rocket.angular_speed = 30
                simulation.step()
                expected_spin = 30 - horizontal_speed * 2
                self.assertTrue(simulation.rocket.grounded)
                self.assertEqual(simulation.rocket.horizontal_speed, 0)
                self.assertAlmostEqual(simulation.rocket.angular_speed, expected_spin)
                simulation.step()
                self.assertAlmostEqual(simulation.rocket.angular_speed, expected_spin)

    def test_landing_multiplier_is_configurable(self):
        for multiplier in (0, 0.5, 3):
            with self.subTest(multiplier=multiplier):
                simulation = self.drop(0, config=PhysicsConfig(
                    gravity=0, horizontal_to_angular_multiplier=multiplier,
                    landing_angular_damping=0, upright_strength=0,
                ))
                simulation.rocket.vertical_speed = 20
                simulation.rocket.horizontal_speed = 100
                simulation.step()
                self.assertAlmostEqual(simulation.rocket.angular_speed, -100 * multiplier)

    def test_grounded_spin_is_heavily_damped(self):
        simulation = self.drop(0, config=PhysicsConfig(upright_strength=0))
        simulation.step()
        simulation.rocket.angular_speed = 100
        simulation.step(0.5)
        self.assertAlmostEqual(simulation.rocket.angular_speed, 100 * math.exp(-8 * 0.5), places=6)
        self.assertAlmostEqual(simulation.rocket.angle_degrees, 100 / 8 * (1 - math.exp(-4)), places=6)

    def test_restoring_acceleration_obeys_negative_sine_of_four_times_angle(self):
        for angle in (-67.5, -45, -22.5, 0, 22.5, 45, 67.5):
            with self.subTest(angle=angle):
                simulation = self.drop(0, angle, PhysicsConfig(landing_angular_damping=0))
                dt = 0.00001
                simulation.step(dt)
                expected = -simulation.config.upright_strength * math.sin(math.radians(4 * angle))
                self.assertAlmostEqual(simulation.rocket.angular_speed / dt, expected, places=5)

    def test_45_degrees_has_no_restoring_torque_at_rest(self):
        for angle in (-45, 45):
            simulation = self.drop(0, angle)
            simulation.step(3)
            self.assertTrue(simulation.rocket.grounded)
            self.assertFalse(simulation.rocket.exploded)
            self.assertEqual(simulation.rocket.angle_degrees, angle)
            self.assertEqual(simulation.rocket.angular_speed, 0)

    def test_beyond_45_degrees_falls_outward_and_eventually_explodes(self):
        for angle in (-46, 46):
            with self.subTest(angle=angle):
                simulation = self.drop(0, angle)
                simulation.step(0.1)
                self.assertGreater(abs(simulation.rocket.angle_degrees), abs(angle))
                self.assertFalse(simulation.rocket.exploded)
                simulation.step(20)
                self.assertTrue(simulation.rocket.exploded)
                self.assertEqual(abs(simulation.rocket.angle_degrees), 90)
                self.assertFalse(simulation.rocket.grounded)
                self.assertEqual(simulation.rocket.angular_speed, 0)

    def test_sideways_landing_explodes_but_sideways_flight_is_allowed(self):
        for angle in (-175, -90, 90, 175):
            with self.subTest(angle=angle):
                simulation = self.drop(0, angle)
                simulation.step()
                self.assertTrue(simulation.rocket.exploded)
                position = (simulation.rocket.x, simulation.rocket.y, simulation.rocket.angle_degrees)
                simulation.step(1, left_thruster=True)
                self.assertEqual((simulation.rocket.x, simulation.rocket.y, simulation.rocket.angle_degrees), position)
                self.assertEqual(simulation.rocket.fuel_used, 0)
        simulation = RocketSimulation(RocketState(0, 0, angle_degrees=90), ())
        simulation.step(0.1)
        self.assertFalse(simulation.rocket.exploded)

    def test_fast_rotation_cannot_skip_past_tip_explosion_angle(self):
        for sign in (-1, 1):
            simulation = self.drop(0)
            simulation.step()
            simulation.rocket.angle_degrees = sign * 89
            simulation.rocket.angular_speed = sign * 3000
            simulation.step(0.1)
            self.assertTrue(simulation.rocket.exploded)
            self.assertEqual(simulation.rocket.angle_degrees, sign * 90)

    def test_fast_horizontal_landing_tips_then_explodes(self):
        simulation = self.drop(0, config=PhysicsConfig(horizontal_to_angular_multiplier=2))
        simulation.rocket.vertical_speed = 20
        simulation.rocket.horizontal_speed = 600
        angles = []
        for _ in range(120):
            simulation.step()
            if simulation.rocket.exploded:
                break
            self.assertAlmostEqual(simulation.rocket.bottom_over(self.platform), 540)
            angles.append(simulation.rocket.angle_degrees)
        self.assertLess(min(angles), -45)
        self.assertTrue(simulation.rocket.exploded)
        self.assertEqual(simulation.rocket.angle_degrees, -90)
        self.assertEqual(simulation.rocket.angular_speed, 0)

    def test_damped_response_is_consistent_across_timesteps(self):
        for damping in (2, 8, 20):
            with self.subTest(damping=damping):
                simulations = [self.drop(0, config=PhysicsConfig(
                    landing_angular_damping=damping
                )) for _ in range(2)]
                for simulation in simulations:
                    simulation.step()
                    simulation.rocket.angle_degrees = 20
                    simulation.rocket.angular_speed = 80
                simulations[0].step(0.5)
                for _ in range(100):
                    simulations[1].step(0.005)
                self.assertAlmostEqual(simulations[0].rocket.angle_degrees, simulations[1].rocket.angle_degrees, delta=0.0001)
                self.assertAlmostEqual(simulations[0].rocket.angular_speed, simulations[1].rocket.angular_speed, delta=0.0001)

    def test_fuel_counts_each_active_engine_once_per_step(self):
        for left, right in ((False, False), (True, False), (False, True), (True, True)):
            with self.subTest(left=left, right=right):
                simulation = RocketSimulation(RocketState(0, 0), ())
                for _ in range(10):
                    simulation.step(left_thruster=left, right_thruster=right)
                self.assertEqual(simulation.rocket.fuel_used, 10 * (int(left) + int(right)))
        # Additional collision subdivisions must not increase fuel consumption.
        simulation = RocketSimulation(RocketState(0, 0, vertical_speed=10000), ())
        simulation.step(0.1, left_thruster=True, right_thruster=True)
        self.assertEqual(simulation.rocket.fuel_used, 2)

    def test_no_fuel_used_when_no_time_passes_or_after_explosion(self):
        simulation = self.drop(0)
        simulation.step(0, left_thruster=True, right_thruster=True)
        self.assertEqual(simulation.rocket.fuel_used, 0)
        simulation.rocket.exploded = True
        simulation.step(left_thruster=True, right_thruster=True)
        self.assertEqual(simulation.rocket.fuel_used, 0)

    def test_invalid_dt(self):
        simulation = self.drop(30)
        for dt in (-1, math.inf, math.nan):
            with self.assertRaises(ValueError):
                simulation.step(dt)

    def test_single_engines_have_equal_power_and_opposite_torque(self):
        left = RocketSimulation(RocketState(0, 0), (), PhysicsConfig(gravity=0))
        right = RocketSimulation(RocketState(0, 0), (), PhysicsConfig(gravity=0))
        left.step(0.25, left_thruster=True)
        right.step(0.25, right_thruster=True)
        self.assertAlmostEqual(left.rocket.vertical_speed, right.rocket.vertical_speed)
        self.assertAlmostEqual(left.rocket.horizontal_speed, -right.rocket.horizontal_speed)
        self.assertAlmostEqual(left.rocket.angle_degrees, -right.rocket.angle_degrees)
        self.assertAlmostEqual(left.rocket.angular_speed, -left.config.thruster_angular_acceleration * 0.25)
        self.assertAlmostEqual(right.rocket.angular_speed, right.config.thruster_angular_acceleration * 0.25)

    def test_both_engines_double_thrust_and_cancel_torque(self):
        simulation = RocketSimulation(RocketState(0, 0), (), PhysicsConfig(gravity=0))
        simulation.step(0.25, left_thruster=True, right_thruster=True)
        self.assertAlmostEqual(simulation.rocket.vertical_speed, -2 * simulation.config.thruster_acceleration * 0.25)
        self.assertAlmostEqual(simulation.rocket.horizontal_speed, 0)
        self.assertEqual(simulation.rocket.angle_degrees, 0)
        self.assertEqual(simulation.rocket.angular_speed, 0)

    def test_thrust_follows_rocket_heading(self):
        simulation = RocketSimulation(
            RocketState(0, 0, angle_degrees=90), (), PhysicsConfig(gravity=0)
        )
        simulation.step(0.25, left_thruster=True, right_thruster=True)
        self.assertAlmostEqual(simulation.rocket.horizontal_speed, -2 * simulation.config.thruster_acceleration * 0.25)
        self.assertAlmostEqual(simulation.rocket.vertical_speed, 0)

    def test_released_engine_preserves_velocity_and_spin(self):
        simulation = RocketSimulation(RocketState(0, 0), (), PhysicsConfig(gravity=0))
        simulation.step(0.25, right_thruster=True)
        vx, vy, spin = (
            simulation.rocket.horizontal_speed,
            simulation.rocket.vertical_speed,
            simulation.rocket.angular_speed,
        )
        angle = simulation.rocket.angle_degrees
        simulation.step(0.25)
        self.assertAlmostEqual(simulation.rocket.horizontal_speed, vx)
        self.assertAlmostEqual(simulation.rocket.vertical_speed, vy)
        self.assertAlmostEqual(simulation.rocket.angular_speed, spin)
        self.assertAlmostEqual(simulation.rocket.angle_degrees, angle + spin * 0.25)
        simulation.step(0.25, left_thruster=True, right_thruster=True)
        self.assertAlmostEqual(simulation.rocket.angular_speed, spin)

    def test_each_control_combination_can_take_off_from_rest(self):
        for left, right in ((True, False), (False, True), (True, True)):
            with self.subTest(left=left, right=right):
                simulation = self.drop(0)
                simulation.step()
                self.assertTrue(simulation.rocket.grounded)
                for _ in range(12):
                    simulation.step(left_thruster=left, right_thruster=right)
                self.assertFalse(simulation.rocket.grounded)
                self.assertFalse(simulation.rocket.exploded)
                self.assertLess(simulation.rocket.vertical_speed, 0)
                self.assertLess(simulation.rocket.bottom_over(self.platform), 540)

    def test_horizontal_motion_can_land_or_miss(self):
        rocket = RocketState(128, 50, horizontal_speed=2000, vertical_speed=2000)
        simulation = RocketSimulation(rocket, (Platform(192, 200, 128),))
        simulation.step(0.1)
        self.assertTrue(rocket.exploded)
        self.assertGreater(rocket.x, 192)
        self.assertAlmostEqual(rocket.y + rocket.height / 2, 200)
        simulation = self.drop(80)
        simulation.rocket.horizontal_speed = 2000
        simulation.step(0.5)
        self.assertFalse(simulation.rocket.grounded)
        self.assertFalse(simulation.rocket.exploded)

    def test_upward_thrust_can_brake_before_landing(self):
        simulation = self.drop(80)
        simulation.rocket.vertical_speed = 300
        simulation.step(0.5, left_thruster=True, right_thruster=True)
        self.assertFalse(simulation.rocket.grounded)
        self.assertFalse(simulation.rocket.exploded)
        self.assertLess(simulation.rocket.vertical_speed, 0)
        self.assertLess(simulation.rocket.bottom_over(self.platform), 540)


if __name__ == "__main__":
    unittest.main()
