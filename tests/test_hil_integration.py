"""
TC-HIL: Full Hardware-in-the-Loop Integration Tests
Stage: HIL — exercises the entire pipeline end-to-end

In real HIL  : sensors are real hardware, CAN is a physical bus, ECU is flashed firmware.
In this demo : all components are instantiated together, simulating that closed loop.

These tests are tagged @pytest.mark.hil so CI can run them separately
(e.g., only on the HIL runner that has physical hardware access).
"""
import time
import pytest

from src.can_bus import (
    CANBus, CAN_EMERGENCY_BRAKE, CAN_THROTTLE_CMD, CAN_SYSTEM_STATUS,
)
from src.sensor_emulator import CameraEmulator, LidarEmulator, IMUEmulator, GNSSEmulator
from src.perception      import CameraPerception, LidarPerception, SensorFusion
from src.ecu_simulator   import ECUSimulator, ECUState


# ── Helper: build full stack ──────────────────────────────────────────────────

def build_stack():
    bus     = CANBus()
    ecu     = ECUSimulator(bus)
    cam_hw  = CameraEmulator()
    lid_hw  = LidarEmulator()
    imu_hw  = IMUEmulator()
    gnss_hw = GNSSEmulator()
    cam_p   = CameraPerception()
    lid_p   = LidarPerception()
    fusion  = SensorFusion()
    return bus, ecu, cam_hw, lid_hw, imu_hw, gnss_hw, cam_p, lid_p, fusion


def run_ticks(n, ecu, bus, cam_hw, lid_hw, cam_p, lid_p, fusion,
              inject_obstacle=False):
    """Simulate N control cycles of the full pipeline."""
    for _ in range(n):
        ecu.receive_heartbeat()

        # Sensor capture
        frame = cam_hw.capture_frame()
        pts   = lid_hw.generate_scan()

        if inject_obstacle:
            frame = cam_hw.inject_obstacle(frame)
            pts   = lid_hw.inject_obstacle(pts)

        # Perception
        cam_det = cam_p.detect(frame)
        lid_det = lid_p.detect(pts)
        fused   = fusion.fuse(cam_det, lid_det)

        # ECU control tick
        ecu.process_tick(
            obstacle_detected=fused.obstacle_detected,
            obstacle_confidence=fused.confidence,
        )


# ── TC-HIL-001: Normal drive scenario ────────────────────────────────────────

@pytest.mark.hil
def test_full_pipeline_normal_drive():
    """
    Scenario: Clear road, ECU commanded to 20 km/h.
    Expected: ECU stays in DRIVING, throttle messages sent, no e-brake.
    """
    bus, ecu, cam_hw, lid_hw, imu_hw, gnss_hw, cam_p, lid_p, fusion = build_stack()

    ecu.set_target_speed(20.0)
    run_ticks(10, ecu, bus, cam_hw, lid_hw, cam_p, lid_p, fusion,
              inject_obstacle=False)

    assert ecu.state == ECUState.DRIVING, f"Unexpected state: {ecu.state}"

    throttle_msgs = bus.messages_of(CAN_THROTTLE_CMD)
    assert len(throttle_msgs) > 0, "No throttle messages in normal drive"

    emerg_msgs = [m for m in bus.messages_of(CAN_EMERGENCY_BRAKE)
                  if m.data.get("active")]
    assert len(emerg_msgs) == 0, "Spurious emergency brake in clear scenario"


# ── TC-HIL-002: Obstacle scenario ─────────────────────────────────────────────

@pytest.mark.hil
def test_full_pipeline_obstacle_triggers_ebrake():
    """
    Scenario: Obstacle appears after 5 ticks of normal driving.
    Expected: ECU transitions to EMERGENCY, e-brake CAN sent.
    """
    bus, ecu, cam_hw, lid_hw, imu_hw, gnss_hw, cam_p, lid_p, fusion = build_stack()

    ecu.set_target_speed(20.0)

    # 5 normal ticks
    run_ticks(5, ecu, bus, cam_hw, lid_hw, cam_p, lid_p, fusion,
              inject_obstacle=False)
    assert ecu.state == ECUState.DRIVING

    # Obstacle appears
    run_ticks(3, ecu, bus, cam_hw, lid_hw, cam_p, lid_p, fusion,
              inject_obstacle=True)

    assert ecu.state == ECUState.EMERGENCY, (
        f"ECU should be EMERGENCY after obstacle, got {ecu.state}"
    )
    emerg = bus.receive(CAN_EMERGENCY_BRAKE)
    assert emerg is not None and emerg.data["active"] is True


# ── TC-HIL-003: Heartbeat watchdog in full pipeline ───────────────────────────

@pytest.mark.hil
def test_heartbeat_watchdog_in_full_pipeline():
    """
    Scenario: Heartbeat stops mid-drive (ECU/comms failure).
    Expected: ECU self-triggers SAFE_STOP via watchdog.
    """
    bus, ecu, cam_hw, lid_hw, imu_hw, gnss_hw, cam_p, lid_p, fusion = build_stack()

    ecu.set_target_speed(15.0)
    run_ticks(5, ecu, bus, cam_hw, lid_hw, cam_p, lid_p, fusion)
    assert ecu.state == ECUState.DRIVING

    # Kill the heartbeat
    ecu._last_heartbeat -= (ECUSimulator.HEARTBEAT_TIMEOUT_MS + 100) / 1000.0

    # One more tick — watchdog should fire
    frame   = cam_hw.capture_frame()
    pts     = lid_hw.generate_scan()
    cam_det = cam_p.detect(frame)
    lid_det = lid_p.detect(pts)
    fused   = fusion.fuse(cam_det, lid_det)
    ecu.process_tick(fused.obstacle_detected, fused.confidence)

    assert ecu.state == ECUState.SAFE_STOP


# ── TC-HIL-004: GNSS dropout does not crash pipeline ─────────────────────────

@pytest.mark.hil
def test_gnss_dropout_handled_gracefully():
    """
    Scenario: GNSS signal lost mid-drive (tunnel / canopy).
    Expected: Pipeline handles None GNSS gracefully, ECU keeps driving.
    (In full system: EKF would switch to IMU-only localisation.)
    """
    bus, ecu, cam_hw, lid_hw, imu_hw, gnss_hw, cam_p, lid_p, fusion = build_stack()
    ecu.set_target_speed(10.0)

    # Enable dropout
    gnss_hw.simulate_dropout(active=True)

    for _ in range(5):
        ecu.receive_heartbeat()
        gnss_fix = gnss_hw.read()           # will be None during dropout
        imu_data = imu_hw.read()            # IMU always available
        frame    = cam_hw.capture_frame()
        pts      = lid_hw.generate_scan()
        cam_det  = cam_p.detect(frame)
        lid_det  = lid_p.detect(pts)
        fused    = fusion.fuse(cam_det, lid_det)
        ecu.process_tick(fused.obstacle_detected, fused.confidence)

        # Pipeline must not crash; gnss_fix being None is expected
        assert gnss_fix is None or isinstance(gnss_fix, dict)

    assert ecu.state == ECUState.DRIVING, "ECU should keep driving during GNSS dropout"


# ── TC-HIL-005: IMU data sanity check ────────────────────────────────────────

@pytest.mark.hil
def test_imu_values_in_expected_range():
    """IMU must output values in physically plausible range."""
    imu = IMUEmulator()
    for _ in range(100):
        data = imu.read()
        # Gravity component (z) must be close to 9.81 m/s²
        assert 9.0 < data["accel_z"] < 10.6, (
            f"accel_z out of range: {data['accel_z']}"
        )
        # Gyro should be near zero (stationary vehicle)
        assert abs(data["gyro_x"]) < 1.0
        assert abs(data["gyro_y"]) < 1.0
        assert abs(data["gyro_z"]) < 1.0
