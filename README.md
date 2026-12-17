# 🐱 냥냥 달리는 고양이 자동차 (CatCar Autonomous)

> **창의설계입문 RC카 프로젝트 — 팀 냥발자들**
>
> **팀원**: 윤나혁 · 고동현 · 김주호 · 박민준 · 박강민 · 김보현 · 최보희 · 최홍인

![Platform](https://img.shields.io/badge/Platform-macOS%20(Apple%20Silicon)-111827?style=flat-square&logo=apple)
![MCU](https://img.shields.io/badge/MCU-Arduino%20Nano%20%7C%20ESP32--CAM%20%7C%20Uno-00979D?style=flat-square&logo=arduino)
![AI](https://img.shields.io/badge/AI-YOLOv8n%20%2B%20RapidOCR-10B981?style=flat-square)
![UI](https://img.shields.io/badge/Cockpit-Swift%20WKWebView%20%2B%20Canvas-F59E0B?style=flat-square)
![Tests](https://img.shields.io/badge/Unit%20Tests-10%2F10%20Passed-22C55E?style=flat-square)

**RC카에 소리·표정·꼬리를 더해 반응하는 고양이 자동차**를 1차로 제작하고, 이후 **2차 고도화 단계에서 2차 PCB(v5) 재제작 · ESP32-CAM Wi-Fi 영상 스트리밍 · 표지판 속도 인식 & 장애물 회피 AI 자율주행 · macOS 디지털 계기판 앱**까지 통합 완성한 프로젝트입니다.

| 완성 실물 외관 (앞 · 뒤 & 꼬리) | 전면 16×2 LCD 고양이 입모양 3종 |
| :---: | :---: |
| ![고양이 자동차 외관](docs/hardware/catcar_exterior_front_rear.jpg) | ![LCD 고양이 입모양 3종](docs/hardware/lcd_mouth_expressions.jpg) |

| 표지판 속도 인식 자율주행 (2차 고도화) | 전방 5구역 장애물 회피 주행 (2차 고도화) |
| :---: | :---: |
| ![표지판 속도 인식](docs/screenshots/02_자율주행_표지판_속도인식.png) | ![장애물 회피 주행](docs/screenshots/03_자율주행_장애물_회피주행.png) |

---

## 🎬 시연 영상 (YouTube)

> 📺 **실제 주행 · 표지판 인식 · 장애물 회피 · 고양이 상호작용 시연 영상** *(YouTube 업로드 후 링크 연결 예정)*
> - [▶ CatCar 시연 영상 보러가기 (YouTube 링크 예정)](#--시연-영상-youtube)

---

## 개발 단계 요약 (1차 → 2차 고도화)

| 구분 | 핵심 목표 및 산출물 |
| :--- | :--- |
| **1차 프로젝트** *(발표 PPTX 기준)* | 기본 과제 4종 + 추가 기능 6종(소리·LCD 입모양·꼬리·전/후방 초음파·후진) · 고양이 외관 6단계 제작 · 1차 만능기판 제작(`RST–GND` 쇼트 실패) → 브레드보드 재구성 시연 |
| **2차 고도화** *(현재 저장소 최종본)* | `perfboard_layout.html` 기반 **2차 PCB(v5) 재제작 및 아크릴 데크 실장 성공** · **ESP32-CAM Wi-Fi SoftAP** · **YOLOv8n 장애물 회피 & RapidOCR 표지판 속도 인식 자율주행** · **macOS 네이티브 디지털 계기판 앱** · **별도 Arduino Uno LCD 입모양 분리 구동** |

---

## 목차
1. [핵심 구현 기능](#1-핵심-구현-기능)
2. [소프트웨어 동작 원리](#2-소프트웨어-동작-원리)
3. [디지털 계기판 & 소프트웨어 작동 화면](#3-디지털-계기판--소프트웨어-작동-화면)
4. [하드웨어 구성 · PCB 제작기 · 3D 쉘 모델링](#4-하드웨어-구성--pcb-제작기--3d-쉘-모델링)
5. [주요 트러블슈팅 요약](#5-주요-트러블슈팅-요약)
6. [저장소 구조 · 실행 방법 · 발표 자료](#6-저장소-구조--실행-방법--발표-자료)

---

## 1. 핵심 구현 기능

- **기본 주행 (4종)**: T98 레이싱 휠(`IOKit.hid` 50Hz) 연동 · 3단 변속 및 후진(`R ↔ N ↔ 1 ↔ 2 ↔ 3`) · 좌/우 깜빡이 LED · 브레이크등 LED
- **고양이 감성 & 안전 (6종)**: 13종 고양이/경고 MP3 효과음(차체 + 맥북 스피커 동시 지원) · 전면 LCD 고양이 입모양 3종(평소 살짝 웃음 / 쓰다듬기 활짝 웃음 / 경적·장애물 송곳니 화난 입) · 꼬리 서보 반응 · 전방 크루즈/긴급제동 · 후방 거리별 경고음/후진 차단 · 양모펠트 고양이 외관
- **2차 AI 자율주행 & 계기판**: ESP32-CAM Wi-Fi 실시간 영상 · 속도 표지판(`10~100`) 인식 자동 속도 제어 · `YOLOv8n` + 바닥 윤곽 + 초음파 3중 융합 장애물 회피 · 카메라 `90°` 원클릭 회전 · 차량 없이 테스트 가능한 2.5D 가상 도로 데모 & 키보드 주행

---

## 2. 소프트웨어 동작 원리

```mermaid
flowchart LR
  subgraph Input["운전자 입력"]
    T98["T98 레이싱 휠\n(Swift IOKit HID 50Hz)"]
    KB["키보드 / 데모 시뮬레이터\n(WASD + Q/E)"]
  end

  subgraph Mac["MacBook — CatCar ESP32.app"]
    UI["디지털 계기판 UI\n(Swift WKWebView + Canvas)"]
    AI["AI 자율주행 엔진\n(YOLOv8n + RapidOCR)"]
    AUDIO["사운드 엔진\n(CoreAudio 13종 MP3)"]
    TRANS["하이브리드 전송\n(Wi-Fi UDP 우선 / USB 자동)"]
  end

  subgraph Vehicle["CatCar 차체 (2차 PCB v5)"]
    ESP["ESP32-CAM\nSoftAP CatCar-ESP32\nMJPEG :81 / UDP 4210"]
    NANO["Arduino Nano\n조향·ESC·초음파·터치·꼬리"]
    UNO["Arduino Uno\n전면 16x2 LCD 고양이 입모양"]
  end

  T98 --> TRANS
  KB --> TRANS
  ESP -- "MJPEG (CIF 15fps)" --> AI
  ESP -- "무복사 스트림" --> UI
  AI -- "표지판 속도·회피 조향" --> TRANS
  TRANS -- "14B 제어 패킷 (30Hz)" --> ESP
  ESP <-->|"UART0 115200bps"| NANO
  NANO -- "10B 텔레메트리 (10Hz)" --> TRANS
  TRANS --> UI
  TRANS --> AUDIO
  NANO -- "표정 트리거 신호" --> UNO
```

### 2-1. 수동 주행 · 고양이 상호작용 · 계기판 연동 흐름 (`cockpit_server.py`)
1. **운전자 입력 수집 (`50Hz`)**: T98 레이싱 휠(네이티브 Swift `IOKit.hid`), 키보드(`WASD` + `Q/E`), 또는 2.5D 가상 데모에서 조향·가속·브레이크·기어(`R/N/1/2/3`)·좌우 깜빡이·경적·크루즈·자율주행 토글 입력을 읽습니다.
2. **제어 패킷 송신 (`30Hz`, 하이브리드 전송)**: 모든 제어 명령은 기존 [WCL-INU T98 14바이트 프로토콜](https://github.com/WCL-INU/NRF24L01_T98_Arduino_Wireless_Communication)과 100% 호환되는 프레임(상위 2비트만 `AUTO` / `AUTO_REV`로 확장)으로 패키징되어 **ESP32 Wi-Fi UDP 우선 전송, 미연결 시 USB 시리얼 자동 전환**으로 아두이노 나노에 전달됩니다.
3. **실시간 차체 피드백 & 감성 반응 (`10Hz`)**: 아두이노 나노가 전·후방 초음파 거리, 기어, 브레이크, 정전식 터치 상태를 맥북으로 10Hz 보고하면 다음이 동시에 동작합니다.
   - **디지털 계기판 HUD**: 속도계·기어 단수·깜빡이·전/후방 초음파 거리 바·자율주행 AI 오버레이를 Canvas로 실시간 갱신
   - **고양이 감정 표현**: 차체 쓰다듬기(터치) 시 꼬리 서보 빠른 흔들기 + 전면 LCD 활짝 웃음 + 맥북 `CoreAudio` 골골송(`=^.^= PURR~`); 경적·장애물 근접 시 전면 LCD 송곳니 화난 입 + 경고음 재생
   - **주행 안전 보조**: 크루즈 중 전방 근접 시 자동 정지, 후진(`R`) 중 후방 거리별 3단계 경고음 및 근접 시 후진 차단

---

### 2-2. 저지연 카메라 수신 & 90° 회전 파이프라인 (`camera_stream.py`)
- **무복사(Zero-Copy) 스트리밍**: ESP32-CAM의 MJPEG 스트림(`CIF 400×296`, ~15fps)을 `http.client` + `TCP_NODELAY`로 정확한 `Content-Length` 1프레임씩 읽어 계기판 화면에 재인코딩 없이 즉시 전달합니다. AI 추론이 요청할 때만 지연 디코딩(lazy decode)하여 CPU 부하를 낮춥니다.
- **90° 회전 일괄 정합**: 차체에 카메라가 옆으로 장착되어도 하단 독 **`회전 0°`** 버튼(`0° → 90° → 180° → 270°`)을 누르면 **계기판 영상·YOLO 장애물 탐지·OCR 표지판 인식이 모두 회전된 정방향 프레임 기준**으로 동일하게 동작합니다.

---

### 2-3. 속도 표지판 인식 & 자동 속도 제어 (`sign_reader.py`)
- **색상 무관 숫자 카드 인식**: 빨간 테두리 원형 표지판뿐 아니라 흑백/단색 인쇄 숫자 카드(`10, 20, 30, …, 100`)도 인식하도록 **RapidOCR(ONNX Runtime)**을 메인으로 사용하고, 오프라인 환경에서도 OpenCV 폰트 템플릿 매처가 자동 폴백합니다.
- **오탐 방지 시간축 투표 (Temporal Voting)**: 주행 중 흔들림으로 인한 단일 프레임 오인식을 막기 위해, 최근 4프레임 중 **동일 숫자가 2회 이상 확정(`confirm_hits=2`)**될 때만 목표 속도를 갱신합니다.
- **출력 매핑 및 부드러운 램프 가속**: 확정된 표지판 숫자는 선형 보간으로 차체 모터 출력(`10→40%`, `30→52%`, `50→68%`, `80→92%`, `100→100%`)에 자동 매핑됩니다. 아두이노 나노는 **가속 시 부드럽게 램프 상승**, **감속·정지 시 즉시 반응**해 차체가 튀지 않도록 제어합니다.

---

### 2-4. 3중 장애물 인식 · 5구역 회피 조향 · 자동 후진 탈출 (`obstacle_avoidance.py`)

```mermaid
flowchart TD
  CAM["ESP32-CAM 정방향 프레임"] --> SPLIT["비동기 병렬 추론"]
  SPLIT --> OCR["RapidOCR 표지판 인식\n(2프레임 연속 확정)"]
  SPLIT --> YOLO["1층: YOLOv8n 객체 탐지\n(표지판 IoU>0.45 오탐 제외)"]
  SPLIT --> FLOOR["2층: 바닥 윤곽 5구역 밀도\n(박스·콘·벽면 보조 감지)"]
  US["3층: 나노 전·후방 초음파\n(10Hz 텔레메트리)"] --> FUSE["5구역 위험도 융합\n[극좌 · 좌 · 중앙 · 우 · 극우]"]
  YOLO --> FUSE
  FLOOR --> FUSE
  OCR --> SPD["목표 모터 출력(%) 갱신"]
  FUSE --> FSM["6단계 자율주행 상태 결정\nCRUISE / SLOW / AVOID / ESCAPE / STOP"]
  SPD --> CMD["14B 제어 패킷 전송 (30Hz)"]
  FSM --> CMD
```

1. **3중 감지 레이어 융합**:
   - **1층 `YOLOv8n` 객체 탐지**: 비동기 워커 스레드(Apple Silicon `MPS`/CPU 자동 선택)로 장애물 박스와 화면 하단 접근도(위험도 `0.0~1.0`)를 계산합니다. 이때 **인식된 속도 표지판과 겹치는 박스(`IoU > 0.45`)는 장애물에서 자동 제외**해 표지판을 피하려다 경로를 이탈하지 않게 합니다.
   - **2층 바닥 윤곽 보조 감지**: YOLO 학습 클래스에 없는 종이박스·벽면·장애물을 놓치지 않도록 화면 하단 주행 영역(`y: 54~94%`)의 Canny 엣지 밀도를 5구역별로 합산합니다.
   - **3층 초음파 거리 융합**: 아두이노 나노의 전방 초음파가 `58cm` 이내면 거리에 비례해 감속하고, `22cm` 이내면 즉시 비상 회피/정지를 발동합니다.
2. **5구역 위험도 판단 & 안정 회피 조향**:
   - 전방을 `[극좌, 좌, 중앙, 우, 극우]` 5구역으로 분할해 좌·중·우 위험도를 산출하고, 더 여유로운 방향으로 조향합니다.
   - **히스테리시스(`0.08`) + 지수 이동 평균(`alpha=0.32`)**을 적용해 장애물 앞에서 핸들이 좌우로 떨리지 않고 한 방향으로 매끄럽게 피해 갑니다.
3. **6가지 자율주행 상태 머신**:
   - **`CRUISE` (순항)**: 전방 안전 → 표지판 목표 출력으로 직진
   - **`SLOW` (감속)**: 전방 근접 물체 감지 → 출력 감속(`55~75%`)
   - **`AVOID_LEFT` / `AVOID_RIGHT` (좌·우 회피)**: 중앙 위험도 `0.30` 이상 시 여유 방향으로 회피 조향
   - **`REVERSE_ESCAPE` (자동 후진 탈출)**: 전방 `22cm` 이내 또는 좌·중·우 모두 막혔을 때, **후방 초음파가 `25cm` 이상 열려 있으면** 열린 공간 쪽으로 차머리가 틀어지도록 반대 조향하며 `0.7초`간 후진 후 재진입
   - **`STOP` (긴급 정지)**: 전·후방 모두 막힌 경우 즉시 브레이크등 점등 및 중립 정지

---

### 2-5. 운전자 우선 안전 개입 & 무차량 데모 검증
- **즉시 수동 복귀 (Override)**: 자율주행 중 **브레이크 페달을 밟거나** T98 3번 버튼 / `Space` 키를 누르면 즉시 수동 제어로 전환됩니다.
- **차량 없이 동일한 AI 검증**: **2.5D 가상 도로 데모 시뮬레이터(4개 시나리오)**와 **키보드 주행(`WASD` + `Q/E`)**으로 차체 없이도 표지판 속도 제어·5구역 장애물 회피·고양이 상호작용 로직을 그대로 동작·검증할 수 있습니다. *(세부 프로토콜은 [catcar_software_summary.json](docs/presentation/catcar_software_summary.json) 참조)*

---

## 3. 디지털 계기판 & 소프트웨어 작동 화면

| 01. 메인 대시보드 대기 화면 | 04. 고양이 쓰다듬기 상호작용 (`=^.^= PURR~`) |
| :---: | :---: |
| ![메인 대기화면](docs/screenshots/01_메인_대시보드_대기화면.png) | ![고양이 상호작용](docs/screenshots/04_고양이_상호작용_쓰다듬기.png) |

| 05. 후진(`R`) 후방 초음파 경고 & 자동 정지 | 06. 키보드 주행 모드 (`WASD` + `Q/E`) |
| :---: | :---: |
| ![후방 초음파 경고](docs/screenshots/05_후진_후방초음파_장애물경고.png) | ![키보드 주행](docs/screenshots/06_키보드_주행모드.png) |

| 07. 설정 ① 주행·데모 시뮬레이션 | 08. 설정 ② 자율주행·AI 튜닝 |
| :---: | :---: |
| ![설정 주행 데모](docs/screenshots/07_설정_주행_데모_시뮬레이션.png) | ![설정 자율주행 AI](docs/screenshots/08_설정_자율주행_AI튜닝.png) |

| 09. 설정 ③ 연결·카메라 (90° 회전 · CIF) | 10. 설정 ④ T98 핸들·사운드 테스트 |
| :---: | :---: |
| ![설정 연결 카메라](docs/screenshots/09_설정_연결_카메라_90도회전.png) | ![설정 핸들 사운드](docs/screenshots/10_설정_핸들_사운드.png) |

---

## 4. 하드웨어 구성 · PCB 제작기 · 3D 쉘 모델링

### 4-1. 차체 구조 및 주요 하드웨어 부품 구성

CatCar는 주행 진동·발열·전원 노이즈를 분리하고 정비성을 높이기 위해 **2층 실장 구조**로 설계했습니다.
- **하부 구동 섀시 (VRX RC카 플랫폼)**: 휠베이스 `258mm` 차체에 **VRX DC 구동 모터**, **금색 방열판 ESC(전자변속기)**, **전방 조향 서보**, **7.4V 리튬 배터리**를 하부에 배치해 저중심 주행 안정성을 확보했습니다.
- **상부 제어 데크 (아크릴 상판)**: 섀시 위에 아크릴 데크를 올려 **2차 통합 PCB(v5)**, **Arduino Nano**, **ESP32-CAM**, **Arduino Uno(LCD 전용)**, **XH 2.54 모듈형 하네스**를 2층으로 분리 장착했습니다.
- **외관 인터랙션 모듈 (3D 고양이 쉘 매립)**: 전면 **16×2 I2C LCD(입모양)** · **전방 초음파**, 상단 **TTP223B 터치 센서**, 후면 **꼬리 서보** · **후방 초음파** · **깜빡이/브레이크 LED** · **2030 소형 스피커(1.5W)**를 쉘 내부 컷아웃에 맞춤 고정했습니다.

| 분류 | 부품명 | 역할 및 선정 이유 |
| :--- | :--- | :--- |
| **메인 제어 MCU** | **Arduino Nano (ATmega328P, USB-C)** | 소형 폼팩터로 `7×9cm` 기판에 직접 실장. 조향/ESC PWM · 전/후방 초음파 · 터치 · LED · 꼬리 서보 · MP3까지 차체 전체를 `10Hz` 실시간 제어 (`1×15` 소켓 착탈식) |
| **무선 비전·통신** | **ESP32-CAM (OV2640, 4M PSRAM)** | `4M PSRAM` 탑재 카메라 일체형 Wi-Fi MCU. 자체 SoftAP(`CatCar-ESP32`)로 전방 영상을 `MJPEG` 송출하고 맥북 제어 패킷(`UDP`)을 `UART`로 나노에 양방향 중계 |
| **표정 보조 MCU** | **Arduino Uno + 16×2 I2C LCD** | 2차 기판의 I2C 간헐 이슈를 완전 격리하기 위해 전면 LCD 입모양 3종(평소/활짝 웃음/송곳니 화난 입)을 독립 구동 |
| **감성 터치 입력** | **TTP223 / TTP223B 정전식 터치 센서** | 물리 스위치 없이 양모펠트 외관 아래에서도 손길을 감지해 쓰다듬기 1회(야옹) · 연속 3회(골골송 + 꼬리 + 활짝 웃음) 반응 구현 |
| **거리 감지 센서** | **HC-SR04 초음파 센서 (전·후방 ×2)** | 전방(크루즈 감속 · 20cm 긴급제동 · AI 장애물 회피 3층 융합)과 후방(후진 거리별 경고음 · 15cm 차단 · 자동 후진 탈출 공간 확인) 담당 |
| **차체 사운드** | **DFPlayer Mini MP3 + 2030 스피커 (1.5W)** | MicroSD의 13종 고양이·경고 MP3를 하드웨어 디코딩해 차체 소형 `20×30mm 1.5W` 스피커로 출력 *(2차에서는 맥북 CoreAudio와 동시 연동)* |
| **구동·표시 계통** | **VRX 모터 · ESC · 조향/꼬리 서보 · LED 3종** | 3단 전진 및 후진 구동, 후면 고양이 꼬리 감정 표현, 좌·우 깜빡이 및 브레이크등 점등 |
| **전원 안정화** | **Mini360 DC-DC 스텝다운 + 100µF 커패시터** | `7.4V` 배터리 전원을 고효율 `5V`로 강압하고, 모터·서보·ESP32 기동 시 순간 전압 강하(brown-out)로 인한 리셋 방지 |
| **기판·기구 배선** | **양면 에폭시 만능기판(7×9cm) · 1×15 핀헤더 소켓 · XH 2.54 커넥터 · 점퍼 케이블** | 주요 MCU/모듈은 `1×15` 소켓 착탈식으로, 외부 센서·서보는 역삽입·진동 이탈 방지용 `XH 2.54` 커넥터로 구성해 정비성과 내구성 확보 |
| **조종기** | **Thrustmaster T98 레이싱 휠 & 페달** | 실제 차량과 동일한 핸들 조향 · 가속/브레이크 페달 · 기어/깜빡이/경적/자율주행 버튼 조작 |

<details>
<summary><b>📦 추가 구매 전자 부품 내역 (알파마이크로 주문 기준, 총 30,740원)</b></summary>

| 부품명 | 규격 / 옵션 | 수량 | 금액 | 용도 |
| :--- | :--- | :---: | :---: | :--- |
| 아두이노 ESP32-CAM | OV2640 카메라 · 4M PSRAM | 1개 | 11,440원 | Wi-Fi SoftAP · MJPEG 스트리밍 · UDP↔UART 브리지 |
| 아두이노 나노 보드 | NANO USB-C · ATmega328P (납땜 완료) | 3개 | 9,690원 | 메인 차체 제어 MCU (1차 쇼트 대비 예비 포함) |
| PCB 만능기판 | 양면 에폭시 빵판 `7×9cm` | 6개 | 3,660원 | 1차·2차 통합 PCB 제작 및 여분 |
| 핀헤더 소켓 | Single `1×15` Straight (`2.54mm`) | 10개 | 1,600원 | 나노·ESP32·DFPlayer 착탈식 소켓 실장 |
| 점퍼 케이블 | `40P` MF (`10cm` 1개 + `20cm` 1개) | 2세트 | 1,230원 | 상·하부 데크 및 Uno/센서 모듈 배선 |
| MINI MP3 플레이어 모듈 | DFPlayer Mini | 1개 | 1,090원 | 13종 고양이·경고 MP3 하드웨어 재생 |
| 정전식 터치 센서 | TTP223 (1개) + TTP223B Blue (2개) | 3개 | 950원 | 고양이 머리 쓰다듬기 감지 (예비 포함) |
| Mini360 DC-DC 스텝다운 | 강하형 레귤레이터 모듈 | 1개 | 470원 | `7.4V → 5V` 독립 전원 강압 |
| 2030 소형 스피커 | `1.5W` (`20×30mm`) | 1개 | 430원 | 차체 고양이 사운드 출력 |
| 핀헤더 | Single `1×40Pin` Straight (`2.54mm`) | 2개 | 180원 | 커넥터·테스트 포인트 구성 |

*※ 기본 RC카 섀시(VRX 모터·ESC·7.4V 배터리·조향 서보), Arduino Uno, 16×2 I2C LCD, HC-SR04×2, 꼬리 서보, LED/저항/커패시터, XH 2.54 커넥터, T98 레이싱 휠은 기존 키트 및 실습실 보유 부품 활용.*

</details>

---

### 4-2. 전원 분리 설계 & PCB 제작기 (1차 실패 → 브레드보드 → 2차 성공)

`7×9cm` 양면 에폭시 만능기판 1장에 **점퍼 0 · 선 교차 0**의 단면 1층 배선 구조와 **착탈식 소켓(`1×15`) + XH 2.54 커넥터**(역삽입·진동 이탈 방지, 모듈별 개별 교체)를 적용해 제작했습니다. 또한 대전류 모터·서보의 노이즈가 MCU와 Wi-Fi를 리셋시키지 않도록 **4개 전원 레일을 분리(GND만 공통)**했습니다.

- **전원 4분할 구조**: **구동계(`BEC 7.4V` — 조향 서보 · ESC · 보드 VIN)** / **비전(`5V-A` — ESP32-CAM + `100µF`)** / **음향·꼬리(`5V-B` — 꼬리 서보 · DFPlayer · 후방 초음파 + `100µF`)** / **저전력 센서(`나노 5V` — 전방 초음파 · TTP223B)**

| 단계 | 제작 내용 | 결과 및 해결 |
| :---: | :--- | :--- |
| **1차 만능기판** | `7×9cm` 만능기판에 XH 2.54 커넥터·소켓을 배치하고 동선·리드선을 직접 자르고 구부려 1층 배선 납땜 완료 | **실패**: 아두이노 나노를 꽂기만 하면 원인 불명의 `RST–GND` 쇼트 발생 |
| **브레드보드** | 1차 실패 후 발표 시연을 위해 전원선 색 구분으로 회로 재구성 | **중간 시연 성공**: 기본·추가 기능 검증 (터치 핀 파손 시 버튼 우회 경험) |
| **2차 PCB (v5)** | 자동 DRC 최적화 설계([perfboard_layout.html](docs/hardware/perfboard_layout.html))로 재제작 후 RC카 아크릴 상판에 실장 | **성공**: LCD 간헐 미동작 외 전 기능 정상 동작 (LCD는 별도 Arduino Uno로 분리 해결) |

| 1차 만능기판 앞면 (XH 2.54 배치) | 1차 만능기판 뒷면 (동선 단면 납땜) |
| :---: | :---: |
| ![1차 만능기판 앞면](docs/hardware/perfboard_v1_front.jpg) | ![1차 만능기판 뒷면](docs/hardware/perfboard_back_soldering.jpg) |

| 2차 PCB 앞면 (`v5` 최적화 설계 반영) | 2차 PCB 차체 아크릴 상판 최종 실장 |
| :---: | :---: |
| ![2차 PCB 앞면](docs/hardware/perfboard_v2_front.jpg) | ![2차 PCB 차체 실장](docs/hardware/perfboard_v2_chassis_mounted.jpg) |

> 상세 커넥터 좌표와 인터랙티브 배선도는 [perfboard_layout.html](docs/hardware/perfboard_layout.html) 및 [catcar_presentation_data.json](docs/presentation/catcar_presentation_data.json)에서 확인할 수 있습니다.

---

### 4-3. 3D 쉘 모델링 · 간섭 검증 · 3D 프린팅 (`v1 → v10`) 및 외관 마감
**아이폰 3D 스캔 → Python(`trimesh`/`manifold3d`) & `Blender` 반복 가공(`v1 → v10`, 36개 STL) → 16만 포인트 클라우드 간섭 검증 → 다중 3D 프린터 분할·트리 서포트 보강** 과정을 거쳐 전용 고양이 쉘을 제작했습니다. ([전체 STL/GLB 파일 및 출력 가이드 → `modeling/`](modeling/README.md))

- **섀시 실측 보정 & 디자인 전환**: 아이폰 스캔에 자 실측치를 반영해 휠베이스 **`258mm(WB258)`** · 아두이노 여유 높이 `+30mm`를 확정하고, `BMW E24` 테스트를 거쳐 **미니쿠퍼 × 토토로 고양이 버스(`mini_catbus`)**로 최종 확정.
- **부품 맞춤형 컷아웃 & 간섭 검증**: 전면 LCD·전방 초음파, 후면 Ø6mm LED 2구·후방 초음파·꼬리 서보 마운트, 터치 홀, 분리형 귀(`ears_x2`)를 가공하고 163,247 포인트 클라우드 하체 스캔으로 간섭 검증 완료 (`최종 치수 380×205×147mm`).
- **다중 프린터 분할 & 외관 마감**: `Z18` 통짜(보강 트리 서포트, 455g/42.3h) · `Replicator+` · `Sketch Sprint` 2·3분할(절단면 `Ø2.1mm` 필라멘트 조립 핀 6개)로 출력 후, 사포질 → 락카칠 → 양모펠트 털 부착 → 클레이(M자 무늬·귀·수염)로 마감.

| `mini_catbus_v10` 3D 모델 & 치수 비교 (`380×205×147mm`) | 하체 스캔(16만 점) · LCD · 초음파 간섭 분석 |
| :---: | :---: |
| ![v10 프리뷰](modeling/renders/mini_catbus_v10_preview.png) | ![v10 간섭 분석](modeling/renders/mini_catbus_v10_clash_spec.png) |

| 3D 모델링 초기 컨셉 | 1차 브레드보드 재구성 배선도 |
| :---: | :---: |
| ![3D 컨셉 모델링](docs/hardware/catcar_3d_concept.jpg) | ![1차 브레드보드 배선도](docs/hardware/breadboard_wiring_v1.png) |

---

## 5. 주요 트러블슈팅 요약

- **Wi-Fi 영상 지연**: ESP32-CAM `CIF 15fps`·채널 6 고정 및 무복사 MJPEG 수신으로 안정화.
- **macOS 핸들 입력 오류**: `pygame` 대신 네이티브 Swift `IOKit.hid` 리더([t98_hid_reader.swift](mac_esp_app/t98_hid_reader.swift))로 교체해 해결.
- **1·2차 PCB 및 LCD 분리**: 1차 `RST–GND` 쇼트 후 2차 PCB(v5) 재제작 성공; 2차 LCD 간헐 이슈는 별도 Arduino Uno([uno_catcar_lcd.ino](uno_catcar_lcd/uno_catcar_lcd.ino))로 분리 해결.
- **터치 핀 역연결 & 부트로더**: `A6` ADC 진단으로 터치 커넥터 핀 순서를 교정하고, 나노 `Old Bootloader(57600)` 업로드 및 단위 테스트(`10/10`) 통과.

---

## 6. 저장소 구조 · 실행 방법 · 발표 자료

```text
catcar_autonomous/
├── nano_catcar_auto/          # Arduino Nano 차량 제어 · 센서 · 자율주행 펌웨어
├── esp32_cam_bridge/          # ESP32-CAM SoftAP · MJPEG · UDP<->UART 브리지
├── uno_catcar_lcd/            # Arduino Uno 전면 16x2 LCD 고양이 입모양 3종
├── pc_controller/             # YOLOv8n 회피 · RapidOCR 표지판 · 스트림 · 단위 테스트(10/10)
├── mac_esp_app/               # macOS Swift 계기판 앱 · T98 HID 리더 · 가상 시뮬레이터 · 13종 MP3
├── modeling/                  # 고양이 자동차 3D 쉘 최종 STL/GLB (mini_catbus_v10) & 검증 렌더
└── docs/                      # 작동 스크린샷 10장 · 만능기판 실물 사진/배선도 · 1차 PPTX · JSON
```

### macOS 설치 및 실행

```bash
cd pc_controller
bash setup_mac.sh                          # Python 가상환경 & 의존성 설치
.venv/bin/python tests/test_catcar.py      # 단위 테스트 실행 (10/10 통과)
.venv/bin/python ../mac_esp_app/cockpit_server.py  # 계기판 서버 실행 (http://127.0.0.1:8765)
```

- **실차 연결**: 맥북 Wi-Fi에서 **`CatCar-ESP32`** (비밀번호 없음)에 연결하면 카메라와 제어가 자동 연동됩니다.
- **차량 없이 체험**: 하단 **`데모 모드`** 또는 **`키보드 주행`**으로 표지판 인식·장애물 회피 자율주행을 바로 테스트할 수 있습니다.

### 발표 자료 및 참고 문서
- 🧊 3D 쉘 모델링 최종 파일 (`v10` STL / GLB): [modeling/README.md](modeling/README.md)
- 📐 인터랙티브 만능기판 설계도: [docs/hardware/perfboard_layout.html](docs/hardware/perfboard_layout.html)
- 📊 1차 프로젝트 발표 슬라이드 원본: [docs/presentation/catcar_presentation.pptx](docs/presentation/catcar_presentation.pptx)
- 🧾 소프트웨어 · 발표 상세 JSON: [catcar_software_summary.json](docs/presentation/catcar_software_summary.json) · [catcar_presentation_data.json](docs/presentation/catcar_presentation_data.json)
