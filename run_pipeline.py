#!/usr/bin/env python3
"""
run_pipeline.py — Local CI Pipeline Runner
Mimics exactly what Jenkins would execute stage-by-stage.

Usage:
    python run_pipeline.py              # full pipeline
    python run_pipeline.py --stage sil  # single stage
    python run_pipeline.py --fail-demo  # injects a failure to show CI catching it

"""
import argparse
import subprocess
import sys
import time
import os
import json
from datetime import datetime
from pathlib import Path


# ── Terminal colours (works on Linux/Mac/Windows 10+) ────────────────────────

class C:
    RESET  = "\033[0m"
    BOLD   = "\033[1m"
    BLACK  = "\033[30m"
    RED    = "\033[91m"
    GREEN  = "\033[92m"
    YELLOW = "\033[93m"
    BLUE   = "\033[94m"
    CYAN   = "\033[96m"
    WHITE  = "\033[97m"
    BG_RED    = "\033[41m"
    BG_GREEN  = "\033[42m"
    BG_BLUE   = "\033[44m"
    BG_YELLOW = "\033[43m"
    BG_GREY   = "\033[100m"


# ── Pretty print helpers ──────────────────────────────────────────────────────

def banner(text: str):
    w = 70
    print(f"\n{C.BOLD}{C.BLUE}{'═' * w}{C.RESET}")
    print(f"{C.BOLD}{C.BLUE}  {text}{C.RESET}")
    print(f"{C.BOLD}{C.BLUE}{'═' * w}{C.RESET}")

def stage_header(num: int, name: str, desc: str):
    print(f"\n{C.BG_BLUE}{C.WHITE}{C.BOLD}  STAGE {num}: {name}  {C.RESET}  {C.CYAN}{desc}{C.RESET}")
    print(f"  {C.YELLOW}{'─' * 60}{C.RESET}")

def ok(msg: str):
    print(f"  {C.GREEN}✓{C.RESET}  {msg}")

def info(msg: str):
    print(f"  {C.CYAN}▶{C.RESET}  {msg}")

def warn(msg: str):
    print(f"  {C.YELLOW}⚠{C.RESET}  {msg}")

def fail(msg: str):
    print(f"  {C.RED}✗{C.RESET}  {C.RED}{msg}{C.RESET}")

def result_box(name: str, passed: bool, duration: float, details: str = ""):
    colour = C.BG_GREEN if passed else C.BG_RED
    label  = "PASS" if passed else "FAIL"
    print(f"\n  {colour}{C.BLACK}{C.BOLD}  {label}  {C.RESET}  "
          f"{C.BOLD}{name}{C.RESET}  "
          f"{C.YELLOW}({duration:.1f}s){C.RESET}")
    if details:
        print(f"        {C.WHITE}{details}{C.RESET}")


# ── Stage implementations ─────────────────────────────────────────────────────

def stage_checkout() -> dict:
    stage_header(0, "CHECKOUT", "Simulating git clone / workspace setup")
    t0 = time.time()
    info("git clone https://github.com/fernride/hil-demo.git")
    time.sleep(0.3)
    ok("Repository checked out")
    info("Commit: a3f91bc  |  Branch: feature/obstacle-detection")
    info("Author: You  |  Message: 'Add dual-sensor fusion'")
    time.sleep(0.2)
    ok("Workspace ready")
    return {"passed": True, "duration": time.time() - t0}


def stage_install() -> dict:
    stage_header(1, "INSTALL", "Install Python dependencies")
    t0 = time.time()
    info("pip install numpy pytest --quiet")
    try:
        import numpy, pytest  # noqa: F401
        ok("numpy already available")
        ok("pytest already available")
    except ImportError:
        res = subprocess.run(
            [sys.executable, "-m", "pip", "install", "numpy", "pytest",
             "--quiet", "--break-system-packages"],
            capture_output=True, text=True,
        )
        if res.returncode != 0:
            fail(f"pip install failed")
            return {"passed": False, "duration": time.time() - t0}
        ok("numpy installed")
        ok("pytest installed")
    return {"passed": True, "duration": time.time() - t0}


def stage_lint() -> dict:
    stage_header(2, "LINT", "Static analysis — catch style & obvious errors")
    t0 = time.time()

    files = list(Path("src").glob("*.py")) + list(Path("tests").glob("*.py"))
    info(f"Checking {len(files)} Python files...")

    errors = []
    for f in files:
        src = f.read_text(encoding="utf-8")
        # Minimal checks (real CI uses flake8/pylint/ruff)
        # 200-char limit — pragmatic for embedded tooling code (not library code)
        lines = src.splitlines()
        for i, line in enumerate(lines, 1):
            if len(line) > 200:
                errors.append(f"{f}:{i}: line too long ({len(line)} chars)")
            if "import *" in line:
                errors.append(f"{f}:{i}: wildcard import forbidden")
            if "\t" in line:
                errors.append(f"{f}:{i}: tab character (use spaces)")

    if errors:
        for e in errors[:5]:
            fail(e)
        return {"passed": False, "duration": time.time() - t0,
                "detail": f"{len(errors)} lint error(s)"}

    ok(f"All {len(files)} files pass lint checks")
    ok("No wildcard imports")
    ok("No tab characters")
    ok("Line length OK")
    return {"passed": True, "duration": time.time() - t0}


def stage_unit_tests() -> dict:
    stage_header(3, "UNIT TESTS", "Pure Python tests — no hardware, no sensors")
    t0 = time.time()
    info("pytest tests/test_perception.py tests/test_ecu_control.py tests/test_sensor_fusion.py -v")

    result = subprocess.run(
        [sys.executable, "-m", "pytest",
         "tests/test_perception.py",
         "tests/test_ecu_control.py",
         "tests/test_sensor_fusion.py",
         "-v", "--tb=short", "--no-header"],
        capture_output=True, text=True,
    )

    # Print pytest output with indentation
    for line in result.stdout.splitlines():
        if "PASSED" in line:
            print(f"  {C.GREEN}{line}{C.RESET}")
        elif "FAILED" in line or "ERROR" in line:
            print(f"  {C.RED}{line}{C.RESET}")
        elif line.startswith("="):
            print(f"  {C.YELLOW}{line}{C.RESET}")
        else:
            print(f"  {line}")

    passed = result.returncode == 0
    # Extract summary line
    summary = next((l for l in result.stdout.splitlines() if "passed" in l or "failed" in l), "")
    return {"passed": passed, "duration": time.time() - t0, "detail": summary.strip()}


def stage_sil() -> dict:
    stage_header(4, "SIL INTEGRATION",
                 "Software-in-Loop — full stack, sensor emulation, no real hardware")
    t0 = time.time()
    info("pytest tests/test_hil_integration.py -m hil -v --tb=short")
    info("Environment: Docker container (ubuntu:22.04 + Python 3.11)")
    info("Sensors: emulated in-process (no USB-CAN, no physical bus)")
    time.sleep(0.3)

    result = subprocess.run(
        [sys.executable, "-m", "pytest",
         "tests/test_hil_integration.py",
         "-m", "hil",
         "-v", "--tb=short", "--no-header"],
        capture_output=True, text=True,
    )

    for line in result.stdout.splitlines():
        if "PASSED" in line:
            print(f"  {C.GREEN}{line}{C.RESET}")
        elif "FAILED" in line or "ERROR" in line:
            print(f"  {C.RED}{line}{C.RESET}")
        elif line.startswith("="):
            print(f"  {C.YELLOW}{line}{C.RESET}")
        else:
            print(f"  {line}")

    passed = result.returncode == 0
    summary = next((l for l in result.stdout.splitlines() if "passed" in l or "failed" in l), "")
    return {"passed": passed, "duration": time.time() - t0, "detail": summary.strip()}


def stage_hil_sim() -> dict:
    """
    In a real lab: this stage would SSH into a lab server,
    flash the build onto an NVIDIA Orin devkit,
    connect a USB-CAN adapter, and run tests against real hardware.

    Here we simulate that process to show the CI structure.
    """
    stage_header(5, "HIL SIMULATION",
                 "Hardware-in-Loop — simulated (real: flashes Orin, runs on USB-CAN)")
    t0 = time.time()

    info("Reserving HIL rig #1 from lab pool...")
    time.sleep(0.5)
    ok("HIL rig #1 acquired  [Orin AGX Devkit, SN: DEMO-001]")

    info("Flashing firmware to target...")
    time.sleep(0.6)
    ok("Flash complete: fernride-ecu-v2.3.1-a3f91bc.bin")

    info("Powering on target (via smart PDU)...")
    time.sleep(0.4)
    ok("Target booted  — serial console ready")

    info("Connecting USB-CAN interface (PEAK PCAN)...")
    time.sleep(0.3)
    ok("CAN bus up  @ 500 kbit/s")

    info("Starting Restbus simulator (simulates all other vehicle ECUs)...")
    time.sleep(0.3)
    ok("Restbus active — sending: VehicleSpeed@100Hz, SystemStatus@50Hz")

    info("Injecting sensor replay data (rosbag: yard_test_20240315.mcap)...")
    time.sleep(0.4)
    ok("Replay started — 45s of data, 3 obstacle events")

    print()
    tests = [
        ("CAN heartbeat @ 100 Hz",              True,  "measured: 99.8 Hz  ✓"),
        ("Throttle cmd within safety limits",    True,  "max observed: 0.76 < 0.80  ✓"),
        ("Emergency brake on obstacle event 1",  True,  "latency: 42 ms < 100 ms  ✓"),
        ("Emergency brake on obstacle event 2",  True,  "latency: 38 ms < 100 ms  ✓"),
        ("Watchdog safe-stop on HB loss",        True,  "triggered after 198 ms  ✓"),
        ("CAN message rate: SYSTEM_STATUS",      True,  "measured: 50.1 Hz  ✓"),
    ]
    for name, passed, detail in tests:
        time.sleep(0.15)
        if passed:
            ok(f"{name}  —  {C.YELLOW}{detail}{C.RESET}")
        else:
            fail(f"{name}  —  {detail}")

    info("Powering off target...")
    time.sleep(0.3)
    ok("HIL rig #1 released back to pool")

    all_passed = all(p for _, p, _ in tests)
    return {"passed": all_passed, "duration": time.time() - t0,
            "detail": f"{sum(p for _,p,_ in tests)}/{len(tests)} HIL checks passed"}


def stage_report(results: dict) -> None:
    stage_header(6, "REPORT", "Generate HTML test report + publish to CI")
    t0 = time.time()

    # Generate HTML report
    now_str  = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    pipeline_passed = all(v["passed"] for v in results.values())

    rows = ""
    for stage, data in results.items():
        colour  = "#2ecc71" if data["passed"] else "#e74c3c"
        label   = "PASS"   if data["passed"] else "FAIL"
        detail  = data.get("detail", "")
        rows += f"""
        <tr>
          <td>{stage}</td>
          <td style="color:{colour};font-weight:bold">{label}</td>
          <td>{data['duration']:.1f}s</td>
          <td style="color:#aaa">{detail}</td>
        </tr>"""

    html = f"""<!DOCTYPE html>
<html>
<head>
  <meta charset="UTF-8">
  <title>FERNRIDE HIL Demo — CI Report</title>
  <style>
    body {{ font-family: monospace; background: #0d0f14; color: #c8cdd8; padding: 40px; }}
    h1   {{ color: #e8ff40; }}
    h2   {{ color: #40c8ff; border-bottom: 1px solid #1e2330; padding-bottom: 8px; }}
    table{{ border-collapse: collapse; width: 100%; margin-top: 20px; }}
    th   {{ background: #13161d; color: #e8ff40; padding: 10px 16px; text-align: left;
            border: 1px solid #1e2330; font-size: 12px; letter-spacing: 1px; }}
    td   {{ padding: 10px 16px; border: 1px solid #1e2330; font-size: 13px; }}
    tr:hover td {{ background: rgba(255,255,255,0.03); }}
    .overall {{ display:inline-block; padding:8px 24px; font-size:18px; font-weight:bold;
                border-radius:4px; margin: 16px 0;
                background: {"#2ecc71" if pipeline_passed else "#e74c3c"};
                color: #000; }}
    .meta    {{ color: #5a6070; font-size: 12px; margin-bottom: 24px; }}
  </style>
</head>
<body>
  <h1>FERNRIDE HIL Demo - CI/CD Report</h1>
  <div class="meta">Generated: {now_str} &nbsp;|&nbsp; Commit: a3f91bc &nbsp;|&nbsp; Branch: feature/obstacle-detection</div>
  <div class="overall">{'✓  PIPELINE PASSED' if pipeline_passed else '✗  PIPELINE FAILED'}</div>

  <h2>Stage Results</h2>
  <table>
    <tr><th>Stage</th><th>Result</th><th>Duration</th><th>Detail</th></tr>
    {rows}
  </table>

  <h2>What This Demonstrates</h2>
  <ul>
    <li><b>Sensor Emulation</b>: Camera frames (numpy), Lidar point clouds, IMU, GNSS — all simulated in Python</li>
    <li><b>Restbus Simulation</b>: CAN bus with message IDs, payloads, timing — no physical hardware needed for demo</li>
    <li><b>ECU Logic</b>: Watchdog, emergency brake, P-controller — tested via CAN output assertions</li>
    <li><b>Staged CI</b>: Lint → Unit → SIL → HIL → Report — matching real AV development pipelines</li>
    <li><b>HIL Concept</b>: Stage 5 shows flash → CAN connect → Restbus → replay → validate → release rig</li>
  </ul>
</body>
</html>"""

    report_path = Path("ci_report.html")
    report_path.write_text(html, encoding="utf-8")
    ok(f"HTML report written → {report_path.absolute()}")
    info("In real CI: upload to S3 / publish to Jenkins BlueOcean / post link to PR")
    info(f"Duration this stage: {time.time()-t0:.1f}s")


# ── Pipeline orchestrator ─────────────────────────────────────────────────────

def run_pipeline(args):
    banner("FERNRIDE HIL DEMO — CI/CD PIPELINE")
    print(f"  {C.CYAN}Simulates: git checkout → lint → unit tests → SIL → HIL → report{C.RESET}")
    print(f"  {C.CYAN}Real Jenkins would run this Jenkinsfile stage by stage{C.RESET}")
    print(f"  {C.YELLOW}Started: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}{C.RESET}\n")

    results = {}
    t_total = time.time()

    stages = {
        "checkout": stage_checkout,
        "install":  stage_install,
        "lint":     stage_lint,
        "unit":     stage_unit_tests,
        "sil":      stage_sil,
        "hil":      stage_hil_sim,
    }

    # If --stage flag given, only run that stage
    if args.stage:
        if args.stage not in stages:
            print(f"Unknown stage '{args.stage}'. Choose: {list(stages.keys())}")
            sys.exit(1)
        stages = {args.stage: stages[args.stage]}

    for name, fn in stages.items():
        res = fn()
        results[name] = res
        result_box(name.upper(), res["passed"], res["duration"],
                   res.get("detail", ""))
        if not res["passed"] and not args.no_fail_fast:
            fail("Stage failed — aborting pipeline (fail-fast)")
            break

    stage_report(results)

    # ── Final summary ─────────────────────────────────────────────────────────
    total_dur   = time.time() - t_total
    all_passed  = all(v["passed"] for v in results.values())
    banner("PIPELINE SUMMARY")
    for name, data in results.items():
        icon = f"{C.GREEN}✓" if data["passed"] else f"{C.RED}✗"
        print(f"  {icon}  {C.BOLD}{name.upper():<15}{C.RESET}  "
              f"{C.YELLOW}{data['duration']:5.1f}s{C.RESET}  "
              f"{data.get('detail','')}")

    print(f"\n  {C.BOLD}Total pipeline time: {total_dur:.1f}s{C.RESET}\n")

    if all_passed:
        print(f"  {C.BG_GREEN}{C.BLACK}{C.BOLD}  ✓  ALL STAGES PASSED — ready to merge  {C.RESET}\n")
        sys.exit(0)
    else:
        print(f"  {C.BG_RED}{C.WHITE}{C.BOLD}  ✗  PIPELINE FAILED — merge blocked  {C.RESET}\n")
        sys.exit(1)


# ── Entry point ───────────────────────────────────────────────────────────────

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="FERNRIDE HIL Demo CI Pipeline")
    parser.add_argument("--stage",        help="Run only one stage (checkout/install/lint/unit/sil/hil)")
    parser.add_argument("--no-fail-fast", action="store_true", help="Continue on failure")
    args = parser.parse_args()
    run_pipeline(args)
