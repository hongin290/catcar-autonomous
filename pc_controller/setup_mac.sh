#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$SCRIPT_DIR"

echo "=== CatCar macOS 환경 설치 시작 ==="
if [ ! -d ".venv" ]; then
  python3 -m venv .venv
fi

source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements-mac.txt
echo "YOLO 모델(yolov8n.pt) 사전 다운로드 중 (ESP32 Wi-Fi 오프라인 대비)..."
python -c "from ultralytics import YOLO; YOLO('yolov8n.pt')"

echo ""
echo "[완료] macOS 설치가 끝났습니다."
echo " - T98 핸들 보정: ./calibrate_mac.command"
echo " - 프로그램 실행: ./run_mac.command"
