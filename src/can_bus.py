"""
Simulated CAN Bus
Replaces a real USB-CAN adapter (PEAK PCAN etc.) for PC-only demo.
In production: swap CANBus for python-can's Bus(interface='pcan', ...)
"""
import time


# ── Message IDs (would come from a .dbc file in production) ──────────────────
CAN_HEARTBEAT       = 0x001   # 100 Hz  – system alive signal
CAN_SYSTEM_STATUS   = 0x002   # 50 Hz   – ECU state + speed
CAN_VEHICLE_SPEED   = 0x100   # 100 Hz  – measured wheel speed
CAN_THROTTLE_CMD    = 0x200   # 50 Hz   – throttle 0-1, brake 0-1
CAN_BRAKE_CMD       = 0x201   # 50 Hz   – brake pressure bar
CAN_EMERGENCY_BRAKE = 0x300   # on-event – safety-critical stop


class CANMessage:
    def __init__(self, msg_id: int, data: dict):
        self.id        = msg_id
        self.data      = data
        self.timestamp = time.monotonic()

    def __repr__(self):
        return f"CANMsg(id=0x{self.id:03X}, data={self.data}, t={self.timestamp:.3f})"


class CANBus:
    """
    In-process simulated CAN bus.

    Real-world replacement:
        import can
        bus = can.Bus(interface='pcan', channel='PCAN_USBBUS1', bitrate=500_000)
    """

    def __init__(self):
        self._state: dict[int, CANMessage] = {}   # latest msg per ID
        self._log:   list[CANMessage]      = []   # full history (for assertions)

    def send(self, msg_id: int, data: dict) -> CANMessage:
        msg = CANMessage(msg_id, data)
        self._state[msg_id] = msg
        self._log.append(msg)
        return msg

    def receive(self, msg_id: int) -> CANMessage | None:
        return self._state.get(msg_id)

    def messages_of(self, msg_id: int) -> list[CANMessage]:
        return [m for m in self._log if m.id == msg_id]

    def clear_log(self):
        self._log.clear()
        self._state.clear()
