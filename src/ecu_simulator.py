"""
ECU Simulator — the "Embedded System Under Test"

In a real vehicle this would be firmware running on an MCU or the Orin safety island.
Here it's a Python class with the same *external interface*:
  - Receives heartbeat (watchdog)
  - Receives target speed commands
  - Receives perception results
  - Outputs CAN messages (throttle, brake, emergency, status)

Tests validate the external CAN outputs, not the internals — just like real HIL.
"""
import time
from src.can_bus import (
    CANBus,
    CAN_HEARTBEAT, CAN_SYSTEM_STATUS,
    CAN_THROTTLE_CMD, CAN_EMERGENCY_BRAKE,
)


class ECUState:
    IDLE      = "IDLE"
    DRIVING   = "DRIVING"
    EMERGENCY = "EMERGENCY"
    SAFE_STOP = "SAFE_STOP"


class ECUSimulator:
    """
    Simplified longitudinal control ECU with:
      - P-controller for speed tracking
      - Emergency brake on obstacle detection
      - Watchdog safe-stop on heartbeat loss
    """

    HEARTBEAT_TIMEOUT_MS  = 200    # ms before watchdog fires
    OBSTACLE_CONF_THRESH  = 0.50   # minimum confidence to trigger e-brake
    THROTTLE_MAX          = 0.80   # safety cap on throttle output
    EMERG_BRAKE_PRESSURE  = 120    # bar
    SAFE_STOP_PRESSURE    =  60    # bar
    KP                    = 0.05   # proportional gain

    def __init__(self, can_bus: CANBus):
        self.bus                 = can_bus
        self.state               = ECUState.IDLE
        self.target_speed_kmh    = 0.0
        self.current_speed_kmh   = 0.0
        self._last_heartbeat     = time.monotonic()
        self._tick_count         = 0

    # ── Public interface (matches real ECU CAN / ROS message interface) ───────

    def receive_heartbeat(self):
        """Call this each time a heartbeat CAN frame arrives (100 Hz)."""
        self._last_heartbeat = time.monotonic()

    def set_target_speed(self, speed_kmh: float):
        """Mission planner sends desired velocity."""
        self.target_speed_kmh = max(0.0, speed_kmh)
        if self.state == ECUState.IDLE and speed_kmh > 0:
            self.state = ECUState.DRIVING

    # ── Main processing loop (50 Hz in real system) ───────────────────────────

    def process_tick(self,
                     obstacle_detected: bool = False,
                     obstacle_confidence: float = 0.0) -> str:
        """
        One control cycle.  Returns current state string.
        Call at ~50 Hz (or as fast as needed in tests).
        """
        self._tick_count += 1
        now = time.monotonic()

        # 1. Watchdog check — must come before any other logic
        hb_age_ms = (now - self._last_heartbeat) * 1000.0
        if hb_age_ms > self.HEARTBEAT_TIMEOUT_MS and self.state == ECUState.DRIVING:
            self.state = ECUState.SAFE_STOP
            self._send_safe_stop()
            self._send_status()
            return self.state

        # 2. State machine
        if self.state == ECUState.DRIVING:
            if obstacle_detected and obstacle_confidence >= self.OBSTACLE_CONF_THRESH:
                self.state = ECUState.EMERGENCY
                self._send_emergency_brake()
            else:
                self._send_throttle()

        # 3. Always publish system status
        self._send_status()
        return self.state

    # ── Private helpers ───────────────────────────────────────────────────────

    def _send_throttle(self):
        error    = self.target_speed_kmh - self.current_speed_kmh
        throttle = max(0.0, min(self.THROTTLE_MAX, error * self.KP))
        self.bus.send(CAN_THROTTLE_CMD, {
            "throttle": round(throttle, 3),
            "brake":    0.0,
        })
        # Simulate vehicle dynamics: speed approaches target
        self.current_speed_kmh = min(
            self.current_speed_kmh + throttle * 2.0,
            self.target_speed_kmh,
        )

    def _send_emergency_brake(self):
        self.bus.send(CAN_EMERGENCY_BRAKE, {
            "active":       True,
            "pressure_bar": self.EMERG_BRAKE_PRESSURE,
        })
        self.bus.send(CAN_THROTTLE_CMD, {"throttle": 0.0, "brake": 1.0})
        self.current_speed_kmh = 0.0

    def _send_safe_stop(self):
        self.bus.send(CAN_EMERGENCY_BRAKE, {
            "active":       False,     # controlled stop, not panic stop
            "pressure_bar": self.SAFE_STOP_PRESSURE,
        })
        self.bus.send(CAN_THROTTLE_CMD, {"throttle": 0.0, "brake": 0.5})
        self.current_speed_kmh = 0.0

    def _send_status(self):
        self.bus.send(CAN_SYSTEM_STATUS, {
            "state":    self.state,
            "speed_kmh": round(self.current_speed_kmh, 2),
            "tick":     self._tick_count,
        })
