"""
Perception & Sensor Fusion
Simplified algorithms that mirror real AV perception pipelines.

Real-world: deep-learning detectors (YOLO, BEVFusion) running on Orin GPU.
Here:       deterministic rules on pixel brightness + point-cloud density.
The *interface* is identical — tests validate that interface.
"""
import numpy as np
from dataclasses import dataclass, field


# ── Data types ────────────────────────────────────────────────────────────────

@dataclass
class Detection:
    obstacle_detected: bool
    confidence: float          # 0.0 – 1.0
    source: str                # 'camera' | 'lidar' | 'fused'
    position_m: tuple = (0.0, 0.0, 0.0)   # (x, y, z) in vehicle frame

@dataclass
class FusedDetection:
    obstacle_detected: bool
    confidence: float
    sources: list = field(default_factory=list)
    position_m: tuple = (0.0, 0.0, 0.0)


# ── Camera perception ─────────────────────────────────────────────────────────

class CameraPerception:
    """
    Detect obstacles from a BGR camera frame.
    Threshold: regions with mean brightness > OBSTACLE_THRESH are classified
    as potential obstacles (simplified proxy for a real object detector).
    """
    OBSTACLE_THRESH = 150
    MIN_DENSITY     = 0.008   # at least 0.8 % of pixels must be bright

    def detect(self, frame: np.ndarray) -> Detection:
        bright_mask  = (frame > self.OBSTACLE_THRESH).any(axis=2)
        density      = bright_mask.sum() / bright_mask.size
        detected     = density > self.MIN_DENSITY
        confidence   = float(min(density / self.MIN_DENSITY * 0.7, 1.0))
        return Detection(
            obstacle_detected=detected,
            confidence=confidence,
            source="camera",
        )


# ── Lidar perception ──────────────────────────────────────────────────────────

class LidarPerception:
    """
    Detect obstacles in a Nx4 point cloud (x, y, z, intensity).
    Looks for high-intensity clusters in the forward driving corridor.
    """
    CORRIDOR_X   = (-15.0, 15.0)   # meters forward
    CORRIDOR_Y   = (- 3.0,  3.0)   # meters lateral
    HIGH_INTENS  = 0.5
    MIN_CLUSTER  = 20              # minimum points to count as obstacle

    def detect(self, pts: np.ndarray) -> Detection:
        # Filter to driving corridor
        mask = (
            (pts[:, 0] > self.CORRIDOR_X[0]) & (pts[:, 0] < self.CORRIDOR_X[1]) &
            (pts[:, 1] > self.CORRIDOR_Y[0]) & (pts[:, 1] < self.CORRIDOR_Y[1]) &
            (pts[:, 3] > self.HIGH_INTENS)
        )
        cluster = pts[mask]
        detected   = len(cluster) >= self.MIN_CLUSTER
        confidence = float(min(len(cluster) / self.MIN_CLUSTER * 0.8, 1.0))

        pos = (0.0, 0.0, 0.0)
        if detected:
            pos = (float(cluster[:, 0].mean()),
                   float(cluster[:, 1].mean()),
                   float(cluster[:, 2].mean()))

        return Detection(
            obstacle_detected=detected,
            confidence=confidence,
            source="lidar",
            position_m=pos,
        )


# ── Sensor fusion ─────────────────────────────────────────────────────────────

class SensorFusion:
    """
    Fuses camera + lidar detections.

    Agreement  → high-confidence fused detection (both see it = real)
    One sensor → medium confidence (needs investigation)
    Neither    → no obstacle
    """
    SINGLE_SENSOR_SCALE = 0.6

    def fuse(self, cam: Detection, lid: Detection) -> FusedDetection:
        sources = []

        if cam.obstacle_detected:
            sources.append("camera")
        if lid.obstacle_detected:
            sources.append("lidar")

        if cam.obstacle_detected and lid.obstacle_detected:
            # Both agree: boost confidence, use lidar position (more accurate)
            confidence = max(cam.confidence, lid.confidence)
            return FusedDetection(
                obstacle_detected=True,
                confidence=confidence,
                sources=sources,
                position_m=lid.position_m,
            )

        if sources:
            # Only one sensor detected something — lower confidence
            conf = max(cam.confidence, lid.confidence) * self.SINGLE_SENSOR_SCALE
            return FusedDetection(
                obstacle_detected=conf > 0.4,
                confidence=conf,
                sources=sources,
            )

        return FusedDetection(obstacle_detected=False, confidence=0.0, sources=[])
