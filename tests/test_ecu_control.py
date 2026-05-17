"""
TC-CTRL: ECU control loop and CAN output tests
Stage: SIL + HIL — validates CAN message timing and content

In real HIL: the Restbus simulator reads the physical CAN bus.
Here:        CANBus in-process log plays the same role.
"""
import time
import pytest
from src.can_bus import (
    CANBus,
    CAN_THROTTLE_CMD, CAN_EMERGENCY_BRAKE, CAN_SYSTEM_STATUS,
)
from src.ecu_simulator import ECUSimulator, ECUState


# ── Fixtures ──────────────────────────────────────────────────────────────────

@pytest.fixture
def setup():
    bus = CANBus()
    ecu = ECUSimulator(bus)
    return ecu, bus


# ── TC-CTRL-001: Velocity command → throttle CAN output ───────────────────────

def test_throttle_sent_when_driving(setup):
    """
    ECU receives target speed → must send CAN_THROTTLE_CMD
    with throttle > 0 and brake == 0.
    """
    ecu, bus = setup
    ecu.receive_heartbeat()
    ecu.set_target_speed(30.0)
    ecu.process_tick()

    msg = bus.receive(CAN_THROTTLE_CMD)
    assert msg is not None, "No throttle CAN message sent"
    assert msg.data["throttle"] > 0.0, "Throttle must be > 0 when driving"
    assert msg.data["brake"]    == 0.0, "Brake must be 0 when not stopping"

def test_throttle_capped_at_max(setup):
    """Throttle must never exceed THROTTLE_MAX safety limit."""
    ecu, bus = setup
    ecu.receive_heartbeat()
    ecu.set_target_speed(200.0)   # absurdly large — should be capped
    for _ in range(5):
        ecu.receive_heartbeat()
        ecu.process_tick()

    msgs = bus.messages_of(CAN_THROTTLE_CMD)
    for m in msgs:
        assert m.data["throttle"] <= ECUSimulator.THROTTLE_MAX, (
            f"Safety violation: throttle={m.data['throttle']}"
        )

def test_speed_converges_toward_target(setup):
    """After N ticks, reported speed must approach target."""
    ecu, bus = setup
    ecu.set_target_speed(10.0)
    for _ in range(20):
        ecu.receive_heartbeat()
        ecu.process_tick()
    assert ecu.current_speed_kmh > 0.0, "Speed never increased"
    assert ecu.current_speed_kmh <= 10.0 + 0.1, "Speed overshot target"


# ── TC-CTRL-002: Obstacle → emergency brake ───────────────────────────────────

def test_emergency_brake_on_obstacle(setup):
    """
    Obstacle detected with confidence 0.9 →
    CAN_EMERGENCY_BRAKE must be sent within the same tick,
    active=True, pressure >= 100 bar.
    """
    ecu, bus = setup
    ecu.receive_heartbeat()
    ecu.set_target_speed(20.0)
    ecu.process_tick()                        # first tick: driving

    ecu.receive_heartbeat()
    state = ecu.process_tick(obstacle_detected=True, obstacle_confidence=0.9)

    assert state == ECUState.EMERGENCY, f"Expected EMERGENCY, got {state}"

    emerg = bus.receive(CAN_EMERGENCY_BRAKE)
    assert emerg is not None,             "No CAN_EMERGENCY_BRAKE message sent"
    assert emerg.data["active"]  is True, "Emergency brake not activated"
    assert emerg.data["pressure_bar"] >= 100, (
        f"Brake pressure too low: {emerg.data['pressure_bar']} bar"
    )

    throttle = bus.receive(CAN_THROTTLE_CMD)
    assert throttle.data["throttle"] == 0.0, "Throttle must cut to 0 on e-brake"

def test_low_confidence_does_not_trigger_ebrake(setup):
    """Confidence below threshold must NOT trigger emergency brake."""
    ecu, bus = setup
    ecu.receive_heartbeat()
    ecu.set_target_speed(20.0)
    ecu.receive_heartbeat()
    state = ecu.process_tick(obstacle_detected=True, obstacle_confidence=0.2)
    assert state == ECUState.DRIVING, "Should not e-brake on low confidence"


# ── TC-CTRL-003: Heartbeat watchdog ───────────────────────────────────────────

def test_watchdog_triggers_safe_stop(setup):
    """
    If heartbeat stops, ECU must transition to SAFE_STOP
    and send controlled brake within HEARTBEAT_TIMEOUT_MS.
    """
    ecu, bus = setup
    ecu.receive_heartbeat()
    ecu.set_target_speed(20.0)
    ecu.process_tick()   # driving normally

    # Simulate heartbeat loss by back-dating last heartbeat
    ecu._last_heartbeat -= (ECUSimulator.HEARTBEAT_TIMEOUT_MS + 50) / 1000.0

    state = ecu.process_tick()   # next tick without HB

    assert state == ECUState.SAFE_STOP, f"Expected SAFE_STOP, got {state}"

    emerg = bus.receive(CAN_EMERGENCY_BRAKE)
    assert emerg is not None, "Safe stop CAN message not sent"
    assert emerg.data["pressure_bar"] == ECUSimulator.SAFE_STOP_PRESSURE

def test_system_status_published_every_tick(setup):
    """CAN_SYSTEM_STATUS must appear on every tick."""
    ecu, bus = setup
    ecu.receive_heartbeat()
    ecu.set_target_speed(5.0)
    N = 5
    for _ in range(N):
        ecu.receive_heartbeat()
        ecu.process_tick()

    status_msgs = bus.messages_of(CAN_SYSTEM_STATUS)
    assert len(status_msgs) >= N, (
        f"Expected {N} status messages, got {len(status_msgs)}"
    )
