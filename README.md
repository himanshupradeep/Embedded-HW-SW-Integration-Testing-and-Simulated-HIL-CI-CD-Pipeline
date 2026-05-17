# Embedded HW/SW Integration Testing — Simulated HIL CI/CD Pipeline

> A Python-based demonstration of how Hardware-in-the-Loop (HIL) testing integrates
> into a CI/CD pipeline during embedded system development, simulated entirely on a PC,
> no physical hardware required.

<img width="1994" height="1231" alt="image" src="https://github.com/user-attachments/assets/57cb7c70-0dbe-4a30-af83-dd87bbb60d29" />

(Images rights to the original owner)

---

## Why Embedded Testing in CI/CD Matters

In traditional embedded development, hardware testing happens late — after software is written, after the ECU is built, and often only when a full vehicle or test rig is available. By that point, a bug that could have been caught in five minutes costs five days of engineer time, blocked hardware, and delayed releases.

**Integrating embedded tests directly into the CI/CD pipeline changes this completely.**

Every time a developer pushes a commit — whether it's a change to a sensor fusion algorithm, a CAN message handler, or a safety watchdog — the pipeline automatically:

- compiles and lints the code,
- runs pure software unit tests in milliseconds,
- replays recorded sensor data through the full stack (SIL),
- and validates the real hardware target against physical interfaces (HIL).

If anything breaks, the developer knows within minutes, on their own branch, before anyone else is affected. This is the core principle behind shift-left testing in safety-critical embedded systems — finding defects as early and as cheaply as possible, rather than discovering them during a vehicle test day that costs thousands of euros per hour.

For autonomous vehicle development specifically, this approach is non-negotiable. The software stack spans perception, sensor fusion, localization, planning, and control — with outputs that go directly onto vehicle CAN buses driving real actuators. Continuous, automated HIL testing is what allows a team to ship fast without sacrificing functional safety.

---

## Pipeline Architecture — Testing Layers

The diagram below shows the standard testing hierarchy for embedded ECU systems, which this project implements end-to-end:

<img width="939" height="529" alt="image" src="https://github.com/user-attachments/assets/3a7e8c8f-5a13-439f-bbd3-a127a4ba47c0" />

(Images rights to the original owner)

Each layer of the system corresponds to a specific type of test, executed at a different stage of the CI pipeline:

| Layer | What Is Tested | CI Stage |
|---|---|---|
| **Software Units** (individual C modules / classes) | Logic, edge cases, input validation | Unit Tests |
| **Software Integration** (units working together) | Inter-module communication, data flow | Software Integration Tests |
| **HW/SW Integration** (drivers + microcontroller) | Driver interfaces, timing, hardware registers | HIL Test (minimal) |
| **ECU in the system** (ECU + Power, Sensors, Actuators) | CAN bus behaviour, actuator commands, watchdogs | Hardware-in-the-Loop Test |
| **Full system** (ECU + Motor, Pump, Hydraulics) | End-to-end vehicle behaviour, safety scenarios | System Test |

This project simulates all five layers in Python, with each layer as a distinct CI stage. The simulation components are designed to be drop-in replaceable with real hardware — swap `CANBus` for `python-can` on a PEAK PCAN adapter, swap `CameraEmulator` for a V4L2 capture device, and the test logic remains unchanged.

---

## Project Structure

```
hil_demo/
│
├── src/
│   ├── can_bus.py           # Simulated CAN bus + message IDs (replaces PEAK PCAN)
│   ├── sensor_emulator.py   # Camera, Lidar, IMU, GNSS emulators
│   ├── perception.py        # Camera + Lidar detection algorithms + sensor fusion
│   └── ecu_simulator.py     # ECU logic: P-controller, watchdog, emergency brake
│
├── tests/
│   ├── test_perception.py       # Unit: camera & lidar detection tests
│   ├── test_ecu_control.py      # Unit: CAN output validation tests
│   ├── test_sensor_fusion.py    # Unit: camera+lidar fusion logic tests
│   └── test_hil_integration.py  # HIL: full stack end-to-end scenario tests
│
├── run_pipeline.py   # Local CI pipeline runner (mimics Jenkins stage by stage)
├── Jenkinsfile       # Real Jenkins declarative pipeline definition
├── pytest.ini        # Pytest config with HIL marker
└── requirements.txt  # numpy, pytest
```

---

## Pipeline Stages

The pipeline runs 6 stages in sequence. Any failing stage blocks the next — just like a real CI gate before merging to main.

```
[0] CHECKOUT   →  [1] INSTALL   →  [2] LINT
                                        ↓
                             [3] UNIT TESTS (SIL)
                                        ↓
                          [4] SIL INTEGRATION TESTS
                                        ↓
                   [5] HIL SIMULATION (or real hardware)
                                        ↓
                             [6] REPORT + PUBLISH
```

### Stage Details

**Stage 0 — Checkout**
Simulates `git clone`, logs commit hash and branch. In Jenkins this maps to the SCM checkout step.

**Stage 1 — Install**
Installs Python dependencies. In real CI: pulls a pinned Docker image with all dependencies pre-baked for reproducibility.

**Stage 2 — Lint**
Checks line length, forbidden patterns (wildcard imports, tabs). In real CI: `ruff` / `clang-tidy` / `cppcheck`.

**Stage 3 — Unit Tests**
Pure Python tests — no sensors, no bus, no hardware. Tests individual modules in isolation. Runs in any Docker container.

```bash
pytest tests/test_perception.py tests/test_ecu_control.py tests/test_sensor_fusion.py -v
```

**Stage 4 — SIL Integration**
Full stack test with emulated sensors. Camera frames as numpy arrays, lidar as point clouds, CAN bus in-process. No physical hardware needed.

```bash
pytest tests/test_hil_integration.py -m hil -v
```

**Stage 5 — HIL Simulation**
Demonstrates the real HIL flow: reserve rig → flash firmware → power on → connect CAN → start Restbus → inject sensor replay → validate outputs → release rig. On a real HIL runner this connects to an NVIDIA Orin devkit over USB-CAN.

**Stage 6 — Report**
Generates an HTML report. In real CI: uploaded to S3, linked to the GitHub PR, and posted to Slack `#ci-alerts`.

---

## Test Cases

### Perception (Camera + Lidar)

| Test | What It Validates |
|---|---|
| `test_no_false_positive_camera` | Clean scene must not trigger detection |
| `test_camera_detects_obstacle` | Injected obstacle patch detected with confidence > 0.6 |
| `test_lidar_detects_obstacle` | High-intensity cluster detected in driving corridor |
| `test_lidar_obstacle_position_accuracy` | Position estimate within 1.5 m of ground truth |

### Sensor Fusion

| Test | What It Validates |
|---|---|
| `test_fused_detection_when_both_sensors_see_obstacle` | Agreement → high-confidence fused detection |
| `test_no_detection_when_scene_is_clear` | No false positive when both sensors are clear |
| `test_single_sensor_camera_only` | Single-sensor detection has lower confidence than dual |

### ECU Control & CAN Output

| Test | What It Validates |
|---|---|
| `test_throttle_sent_when_driving` | CAN throttle message sent, brake = 0 |
| `test_throttle_capped_at_max` | Throttle never exceeds 0.80 (safety limit) |
| `test_emergency_brake_on_obstacle` | E-brake CAN sent within same tick, pressure ≥ 100 bar |
| `test_low_confidence_does_not_trigger_ebrake` | Below-threshold confidence must not trigger e-brake |
| `test_watchdog_triggers_safe_stop` | Heartbeat loss → SAFE_STOP state + CAN command |

### Full HIL Integration

| Test | Scenario |
|---|---|
| `test_full_pipeline_normal_drive` | Clear road, 20 km/h — ECU stays DRIVING, no e-brake |
| `test_full_pipeline_obstacle_triggers_ebrake` | Obstacle after 5 normal ticks → EMERGENCY state |
| `test_heartbeat_watchdog_in_full_pipeline` | Heartbeat cut mid-drive → SAFE_STOP |
| `test_gnss_dropout_handled_gracefully` | GNSS signal lost → pipeline handles None gracefully |
| `test_imu_values_in_expected_range` | IMU gravity axis 9.0–10.6 m/s², gyro near zero |

---

## Screenshots

### Pipeline Running — All Stages Green

<img width="1393" height="1041" alt="image" src="https://github.com/user-attachments/assets/c76dd7a5-38f4-4df8-b707-2c97fe330057" />


### Unit Test Results

<img width="1905" height="1144" alt="image" src="https://github.com/user-attachments/assets/c3dcdd29-4eb3-4f4e-bc34-d48bb7233763" />


### Generated CI Report

<img width="1172" height="661" alt="image" src="https://github.com/user-attachments/assets/2f1b38cf-4683-40ad-be93-f6a8c7280683" />


---

## How to Run

```bash

# 1. Install dependencies
pip install -r requirements.txt

# 2. Run the full pipeline (mimics Jenkins, with colored output)
python run_pipeline.py

# 3. Run only a single stage
python run_pipeline.py --stage unit
python run_pipeline.py --stage sil
python run_pipeline.py --stage hil

# 4. Run tests directly with pytest
pytest tests/ -v

# 5. Run only HIL-tagged tests
pytest tests/test_hil_integration.py -m hil -v
```

---

## Real-World Mapping

Every component in this demo has a direct real-world counterpart. Swapping the simulation layer for real hardware requires no changes to test logic.

| This Demo | Real HIL Setup |
|---|---|
| `CANBus` (in-process dict) | `python-can` + PEAK PCAN USB-CAN adapter @ 500 kbit/s |
| `CameraEmulator` (numpy array) | MIPI CSI-2 camera → NVIDIA Orin ISP → V4L2 capture |
| `LidarEmulator` (random point cloud) | Velodyne / Ouster UDP point cloud stream |
| `IMUEmulator` | SPI/I2C IMU register reads (BMI088, ICM-42688) |
| `GNSSEmulator` | u-blox NMEA serial / RTK-GNSS correction stream |
| `ECUSimulator` | Firmware flashed to NVIDIA Orin AGX / custom MCU |
| `run_pipeline.py` | Jenkins declarative pipeline (`Jenkinsfile` included) |
| HTML report | S3-hosted report, linked to GitHub PR via `githubNotify` |

---

## Key Concepts Demonstrated

- **Restbus Simulation** — The `CANBus` class simulates all ECUs on the bus except the one under test, sending heartbeats, vehicle speed, and system status at realistic rates. This is the standard pattern for bench-testing a single ECU in isolation.
- **Watchdog Testing** — `test_watchdog_triggers_safe_stop` validates that the ECU enters a controlled `SAFE_STOP` state within the required 200 ms window when heartbeat is lost — a critical ISO 26262 safety requirement.
- **Sensor Fusion** — Camera and lidar outputs are fused with confidence weighting. Dual-sensor agreement boosts confidence; single-sensor detection applies a penalty. This mirrors real BEVFusion / late-fusion architectures.
- **Staged CI Gating** — Each stage only runs if the previous passed. HIL tests run last, protecting expensive hardware lab time from being consumed by builds with known software defects.
- **HIL Marker Pattern** — `@pytest.mark.hil` tags tests that require hardware. In real CI, these run on a dedicated Jenkins agent labeled `hil-rig-orin`, while unit tests run on cheap cloud agents.

---

## Tech Stack

![Python](https://img.shields.io/badge/Python-3.11+-blue?logo=python)
![pytest](https://img.shields.io/badge/pytest-7.4+-green?logo=pytest)
![numpy](https://img.shields.io/badge/numpy-1.24+-orange?logo=numpy)
![Jenkins](https://img.shields.io/badge/Jenkins-Declarative_Pipeline-red?logo=jenkins)

---

## Author

Built as a demonstration of HW/SW integration testing methodology for autonomous vehicle embedded systems development.
*This project intentionally uses no external hardware dependencies so the entire pipeline can be run and evaluated on any development machine.*
