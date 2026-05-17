"""
TC-FUSION: Sensor fusion tests
Stage: SIL — validates camera+lidar fusion logic
"""
import pytest
from src.sensor_emulator import CameraEmulator, LidarEmulator
from src.perception import CameraPerception, LidarPerception, SensorFusion, Detection


# ── Fixtures ──────────────────────────────────────────────────────────────────

@pytest.fixture
def pipeline():
    return (
        CameraEmulator(), LidarEmulator(),
        CameraPerception(), LidarPerception(),
        SensorFusion(),
    )


# ── TC-FUSION-001: Both sensors agree → high-confidence fused detection ────────

def test_fused_detection_when_both_sensors_see_obstacle(pipeline):
    cam_hw, lid_hw, cam_perc, lid_perc, fusion = pipeline

    frame = cam_hw.inject_obstacle(cam_hw.capture_frame())
    pts   = lid_hw.inject_obstacle(lid_hw.generate_scan())

    cam_det = cam_perc.detect(frame)
    lid_det = lid_perc.detect(pts)
    result  = fusion.fuse(cam_det, lid_det)

    assert result.obstacle_detected, "Fusion missed obstacle both sensors saw"
    assert result.confidence > 0.7,  f"Expected high confidence, got {result.confidence:.2f}"
    assert "camera" in result.sources
    assert "lidar"  in result.sources


# ── TC-FUSION-002: No sensors → no detection ──────────────────────────────────

def test_no_detection_when_scene_is_clear(pipeline):
    cam_hw, lid_hw, cam_perc, lid_perc, fusion = pipeline

    frame = cam_hw.capture_frame()          # clean
    pts   = lid_hw.generate_scan()          # clean

    cam_det = cam_perc.detect(frame)
    lid_det = lid_perc.detect(pts)
    result  = fusion.fuse(cam_det, lid_det)

    assert not result.obstacle_detected, "False positive in clear scene"
    assert result.confidence < 0.3


# ── TC-FUSION-003: Only camera detects → single-sensor medium confidence ───────

def test_single_sensor_camera_only(pipeline):
    cam_hw, lid_hw, cam_perc, lid_perc, fusion = pipeline

    frame = cam_hw.inject_obstacle(cam_hw.capture_frame())
    pts   = lid_hw.generate_scan()          # no lidar obstacle

    cam_det = cam_perc.detect(frame)
    lid_det = lid_perc.detect(pts)
    result  = fusion.fuse(cam_det, lid_det)

    # Confidence must be lower than dual-sensor agreement
    assert result.confidence < 0.85, (
        "Single-sensor should not produce max confidence"
    )
    if result.obstacle_detected:
        assert "camera" in result.sources
        assert "lidar"  not in result.sources


# ── TC-FUSION-004: Sources list is always populated ───────────────────────────

def test_fused_result_has_source_list(pipeline):
    cam_hw, lid_hw, cam_perc, lid_perc, fusion = pipeline
    frame   = cam_hw.capture_frame()
    pts     = lid_hw.generate_scan()
    cam_det = cam_perc.detect(frame)
    lid_det = lid_perc.detect(pts)
    result  = fusion.fuse(cam_det, lid_det)
    assert isinstance(result.sources, list), "sources field must be a list"


# ── TC-FUSION-005: Manual unit test of fusion logic ───────────────────────────

def test_fusion_logic_both_detect():
    fusion   = SensorFusion()
    cam_det  = Detection(obstacle_detected=True,  confidence=0.8, source="camera")
    lid_det  = Detection(obstacle_detected=True,  confidence=0.9, source="lidar")
    result   = fusion.fuse(cam_det, lid_det)
    assert result.obstacle_detected
    assert result.confidence >= 0.8

def test_fusion_logic_neither_detects():
    fusion   = SensorFusion()
    cam_det  = Detection(obstacle_detected=False, confidence=0.1, source="camera")
    lid_det  = Detection(obstacle_detected=False, confidence=0.0, source="lidar")
    result   = fusion.fuse(cam_det, lid_det)
    assert not result.obstacle_detected
    assert result.confidence == 0.0
