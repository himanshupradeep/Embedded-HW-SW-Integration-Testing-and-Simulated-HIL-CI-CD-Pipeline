"""
Sensor Emulators
Replaces real hardware (camera MIPI, lidar UDP, IMU serial, GNSS).
All outputs are numpy arrays / dicts matching real sensor interfaces.

Real-world replacements:
  Camera : read from MIPI CSI-2 via V4L2 / GStreamer
  Lidar  : receive UDP point-cloud from Velodyne / Ouster
  IMU    : read /dev/ttyUSB0 NMEA or SPI register
  GNSS   : read NMEA sentences or u-blox binary protocol
"""
import time
import random
import numpy as np


# ── Camera ────────────────────────────────────────────────────────────────────

class CameraEmulator:
    """
    Simulates an 8 MP camera returning BGR frames as numpy uint8 arrays.
    ISP pipeline is bypassed here; on real Orin the ISP processes RAW → BGR.
    """

    def __init__(self, width: int = 640, height: int = 480):
        self.width  = width
        self.height = height

    def capture_frame(self) -> np.ndarray:
        """Return a 'clean' frame (dark road, some ambient noise)."""
        frame = np.random.randint(10, 60, (self.height, self.width, 3), dtype=np.uint8)
        # Add lane markings as dim dashed stripes (below obstacle-detection threshold)
        frame[self.height // 2 - 1 : self.height // 2 + 1, ::30] = [120, 110, 80]
        return frame

    def inject_obstacle(self, frame: np.ndarray,
                        x: int = 280, y: int = 180,
                        w: int = 80,  h: int = 60) -> np.ndarray:
        """Paint a bright rectangle simulating a vehicle obstacle."""
        out = frame.copy()
        out[y:y+h, x:x+w] = [220, 180, 140]   # vehicle-ish color
        return out


# ── Lidar ─────────────────────────────────────────────────────────────────────

class LidarEmulator:
    """
    Simulates a spinning lidar returning a point cloud:
    Nx4 float32 array → [x, y, z, intensity]
    """

    def generate_scan(self, n_points: int = 800) -> np.ndarray:
        """Background road surface + random clutter."""
        pts = np.zeros((n_points, 4), dtype=np.float32)
        pts[:, 0] = np.random.uniform(-30,  30, n_points)   # forward/back
        pts[:, 1] = np.random.uniform( -5,   5, n_points)   # lateral
        pts[:, 2] = np.random.uniform(-0.2, 0.2, n_points)  # ground plane
        pts[:, 3] = np.random.uniform(0.0, 0.3, n_points)   # low intensity
        return pts

    def inject_obstacle(self, pts: np.ndarray,
                        fx: float = 8.0, fy: float = 0.0) -> np.ndarray:
        """Add a cluster of high-intensity points at (fx, fy) = obstacle."""
        n_cluster = 60
        cluster = np.column_stack([
            np.random.normal(fx,  0.3, n_cluster),
            np.random.normal(fy,  0.4, n_cluster),
            np.random.uniform(0.0, 1.5, n_cluster),   # vertical extent
            np.random.uniform(0.6, 0.9, n_cluster),   # high intensity
        ]).astype(np.float32)
        return np.vstack([pts, cluster])


# ── IMU ───────────────────────────────────────────────────────────────────────

class IMUEmulator:
    """
    6-DOF IMU: 3-axis accelerometer + 3-axis gyroscope.
    Returns SI units (m/s², rad/s).
    """

    def __init__(self, noise_std: float = 0.02):
        self.noise = noise_std

    def read(self) -> dict:
        n = self.noise
        return {
            "accel_x": random.gauss(0.0,  n),
            "accel_y": random.gauss(0.0,  n),
            "accel_z": random.gauss(9.81, n),
            "gyro_x":  random.gauss(0.0,  n / 10),
            "gyro_y":  random.gauss(0.0,  n / 10),
            "gyro_z":  random.gauss(0.0,  n / 10),
            "timestamp_ms": time.monotonic() * 1000,
        }


# ── GNSS ──────────────────────────────────────────────────────────────────────

class GNSSEmulator:
    """
    GNSS receiver emulator (WGS84 lat/lon + HDOP).
    Supports dropout simulation for tunnel/canopy testing.
    """

    def __init__(self):
        # Neuburg an der Donau, Bavaria
        self.lat  = 48.7313
        self.lon  = 11.1744
        self._dropout = False

    def read(self) -> dict | None:
        if self._dropout:
            return None          # signal lost
        return {
            "lat":          self.lat + random.gauss(0, 1e-6),
            "lon":          self.lon + random.gauss(0, 1e-6),
            "hdop":         random.uniform(0.6, 1.2),
            "fix":          True,
            "timestamp_ms": time.monotonic() * 1000,
        }

    def simulate_dropout(self, active: bool = True):
        self._dropout = active
