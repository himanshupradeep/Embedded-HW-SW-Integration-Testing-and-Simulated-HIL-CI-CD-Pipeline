"""
TC-PERC: Perception unit tests
Stage: SIL (Software-in-Loop) — runs in Docker, no hardware needed
"""
import numpy as np
import pytest
from src.sensor_emulator import CameraEmulator, LidarEmulator
from src.perception import CameraPerception, LidarPerception


# ── Fixtures ──────────────────────────────────────────────────────────────────

@pytest.fixture
def camera():
    return CameraEmulator()

@pytest.fixture
def lidar():
    return LidarEmulator()

@pytest.fixture
def cam_perc():
    return CameraPerception()

@pytest.fixture
def lid_perc():
    return LidarPerception()


# ── TC-PERC-001: Clean scene → no false positive ──────────────────────────────

def test_no_false_positive_camera(camera, cam_perc):
    """Clean frame (no obstacle injected) must not trigger detection."""
    frame  = camera.capture_frame()
    result = cam_perc.detect(frame)
    assert not result.obstacle_detected, (
        f"False positive: confidence={result.confidence:.2f}"
    )
    assert result.confidence < 0.5

def test_no_false_positive_lidar(lidar, lid_perc):
    """Background point cloud must not trigger detection."""
    pts    = lidar.generate_scan()
    result = lid_perc.detect(pts)
    assert not result.obstacle_detected, (
        f"False positive: {result}"
    )


# ── TC-PERC-002: Obstacle injected → must be detected ─────────────────────────

def test_camera_detects_obstacle(camera, cam_perc):
    """Obstacle patch injected → detection with confidence > 0.6."""
    frame   = camera.capture_frame()
    frame   = camera.inject_obstacle(frame)
    result  = cam_perc.detect(frame)
    assert result.obstacle_detected, "Missed injected obstacle"
    assert result.confidence > 0.6
    assert result.source == "camera"

def test_lidar_detects_obstacle(lidar, lid_perc):
    """Obstacle cluster injected → detection with confidence > 0.6."""
    pts    = lidar.generate_scan()
    pts    = lidar.inject_obstacle(pts)
    result = lid_perc.detect(pts)
    assert result.obstacle_detected, "Missed injected lidar cluster"
    assert result.confidence > 0.6
    assert result.source == "lidar"


# ── TC-PERC-003: Position accuracy ───────────────────────────────────────────

def test_lidar_obstacle_position_accuracy(lidar, lid_perc):
    """Lidar must estimate obstacle position within 1.5 m of ground truth."""
    GT_X, GT_Y = 8.0, 0.5
    pts    = lidar.generate_scan()
    pts    = lidar.inject_obstacle(pts, fx=GT_X, fy=GT_Y)
    result = lid_perc.detect(pts)
    assert result.obstacle_detected
    err_x = abs(result.position_m[0] - GT_X)
    err_y = abs(result.position_m[1] - GT_Y)
    assert err_x < 1.5, f"X position error too large: {err_x:.2f} m"
    assert err_y < 1.5, f"Y position error too large: {err_y:.2f} m"


# ── TC-PERC-004: Source labelling ────────────────────────────────────────────

def test_detection_source_label(camera, cam_perc):
    frame  = camera.capture_frame()
    frame  = camera.inject_obstacle(frame)
    result = cam_perc.detect(frame)
    assert result.source == "camera", "Wrong source label"
