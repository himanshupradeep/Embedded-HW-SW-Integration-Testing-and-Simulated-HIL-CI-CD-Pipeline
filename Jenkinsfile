// ─────────────────────────────────────────────────────────────────────────────
// FERNRIDE HIL Demo — Jenkinsfile
// Declarative pipeline that mirrors run_pipeline.py stages.
// In a real setup: Jenkins pulls this file from Git automatically.
// ─────────────────────────────────────────────────────────────────────────────

pipeline {

    // Where to run each stage
    agent none   // each stage picks its own agent (see below)

    options {
        timeout(time: 60, unit: 'MINUTES')
        buildDiscarder(logRotator(numToKeepStr: '20'))
        disableConcurrentBuilds()               // one pipeline at a time per branch
    }

    environment {
        PYTHON         = "python3"
        REPORT_BUCKET  = "s3://fernride-ci-reports"
        HIL_RIG_LABEL  = "hil-rig-orin"        // Jenkins agent label for HIL runners
    }

    stages {

        // ── Stage 1: Lint & static analysis (runs on any cloud agent) ─────────
        stage('Lint') {
            agent { docker { image 'python:3.11-slim' } }
            steps {
                sh 'pip install ruff --quiet'
                sh 'ruff check src/ tests/'                // fast Python linter
                sh 'python -m py_compile src/*.py'         // syntax check
            }
            post {
                failure { echo 'Lint failed — fix style errors before merging' }
            }
        }

        // ── Stage 2: Unit tests (pure software, Docker) ───────────────────────
        stage('Unit Tests') {
            agent { docker { image 'python:3.11-slim' } }
            steps {
                sh 'pip install numpy pytest --quiet'
                sh '''
                    pytest tests/test_perception.py \
                           tests/test_ecu_control.py \
                           tests/test_sensor_fusion.py \
                           -v --tb=short \
                           --junitxml=results/unit_tests.xml
                '''
            }
            post {
                always {
                    junit 'results/unit_tests.xml'   // Jenkins shows test trend graph
                }
            }
        }

        // ── Stage 3: SIL — full stack, emulated sensors, Docker ───────────────
        stage('SIL Integration') {
            agent { docker { image 'python:3.11-slim' } }
            steps {
                sh 'pip install numpy pytest --quiet'
                sh '''
                    pytest tests/test_hil_integration.py \
                           -m hil \
                           -v --tb=short \
                           --junitxml=results/sil_tests.xml
                '''
            }
            post {
                always { junit 'results/sil_tests.xml' }
            }
        }

        // ── Stage 4: HIL — runs ONLY on physical hardware agent ───────────────
        // This agent is a machine in the lab physically connected to:
        //   - NVIDIA Orin devkit (via SSH / serial)
        //   - USB-CAN adapter (PEAK PCAN)
        //   - Smart PDU for power cycling
        stage('HIL') {
            agent { label "${HIL_RIG_LABEL}" }   // requires a registered HIL runner
            steps {
                // 1. Flash new build to the Orin
                sh 'scripts/flash_target.sh --serial DEMO-001 --image build/ecu.bin'

                // 2. Wait for boot
                sh 'scripts/wait_for_target.sh --timeout 30'

                // 3. Start Restbus simulator in background
                sh 'python3 src/can_bus.py --mode restbus &'

                // 4. Inject sensor replay
                sh 'python3 scripts/replay_bag.py data/yard_test.mcap --speed 1.0 &'

                // 5. Run HIL test suite against real hardware
                sh '''
                    pytest tests/test_hil_integration.py \
                           -m hil \
                           -v --tb=long \
                           --junitxml=results/hil_tests.xml
                '''
            }
            post {
                always {
                    junit 'results/hil_tests.xml'
                    // Power off target regardless of result
                    sh 'scripts/power_off_target.sh --serial DEMO-001'
                    archiveArtifacts artifacts: 'logs/**/*.log', allowEmptyArchive: true
                }
            }
        }

        // ── Stage 5: Report & publish ─────────────────────────────────────────
        stage('Report') {
            agent { docker { image 'python:3.11-slim' } }
            steps {
                sh 'python3 run_pipeline.py --stage report'
                sh "aws s3 cp ci_report.html ${REPORT_BUCKET}/${BUILD_NUMBER}/"
            }
            post {
                success {
                    // Post link to GitHub PR
                    githubNotify status: 'SUCCESS',
                                 description: 'All HIL tests passed',
                                 context: 'ci/hil-pipeline'
                }
                failure {
                    githubNotify status: 'FAILURE',
                                 description: 'Pipeline failed — see Jenkins logs',
                                 context: 'ci/hil-pipeline'
                    // Alert on Slack
                    slackSend channel: '#ci-alerts',
                              color: 'danger',
                              message: "HIL Pipeline FAILED: ${env.JOB_NAME} #${env.BUILD_NUMBER}"
                }
            }
        }
    }

    // ── Global post actions ───────────────────────────────────────────────────
    post {
        always {
            echo "Pipeline complete. Duration: ${currentBuild.durationString}"
        }
        success {
            echo "✓ Green — PR can be merged"
        }
        failure {
            echo "✗ Red — merge blocked until fixed"
        }
    }
}
