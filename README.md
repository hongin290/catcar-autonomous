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
| **1차 프로젝트** *(발표 PPTX 기준)* | 기본 과제 4종 + 추가 기능 6종(소리·LCD 입모양·꼬리·전/후방 초음파·후진) · 고양이 외관 6단계 제작 · 1차 만능기판 제작(RST–GND 쇼트 실패) → 브레드보드 재구성 시연 |
| **2차 고도화** *(현재 저장소 최종본)* | `perfboard_layout.html` 기반 **2차 PCB(v5) 재제작 및 아크릴 데크 실장 성공** · **ESP32-CAM Wi-Fi SoftAP** · **YOLOv8n 장애물 회피 & RapidOCR 표지판 속도 인식 자율주행** · **macOS 네이티브 디지털 계기판 앱** · **별도 Arduino Uno LCD 입모양 분리 구동** |

---

## 목차
1. [프로젝트 개요 및 구현 기능](#1-프로젝트-개요-및-구현-기능)
2. [전체 시스템 아키텍처](#2-전체-시스템-아키텍처)
3. [디지털 계기판 & 소프트웨어 작동 화면](#3-디지털-계기판--소프트웨어-작동-화면)
4. [통신 프로토콜 (14B 제어 / 10B 텔레메트리)](#4-통신-프로토콜-14b-제어--10b-텔레메트리)
5. [하드웨어 설계 및 만능기판 배선](#5-하드웨어-설계-및-만능기판-배선)
6. [트러블슈팅 및 배운 점](#6-트러블슈팅-및-배운-점)
7. [저장소 구조 및 실행 방법](#7-저장소-구조-및-실행-방법)
8. [발표 자료 및 메타데이터](#8-발표-자료-및-메타데이터)

---

## 1. 프로젝트 개요 및 구현 기능

### 기본 과제 (4종)
- **3단 기어 변속 + 후진 (`R ↔ N ↔ 1 ↔ 2 ↔ 3`)**: T98 레이싱 휠 패들 쉬프트 (`1단 40~60%`, `2단 60~80%`, `3단 80~100%`, 후진 ESC 더블탭 아밍)
- **방향지시등 LED**: 좌/우 조향 시 `400ms` 간격 점멸 (`D12`, `D10`)
- **브레이크등 LED**: 브레이크 페달 입력 또는 초음파 자동 정지 시 점등 (`D5`)
- **PC 연동 조작**: Thrustmaster `T98 Ferrari 296 GTB` 레이싱 휠 입력을 macOS 네이티브 `IOKit.hid` 리더(`50Hz`)로 수신해 실시간 제어

### 추가 기능 (6종 — 고양이 감성 & 안전)
- **클락션 · 크루즈 알림음 · 고양이 효과음 (13종 MP3)**: 차체 DFPlayer Mini + 맥북 CoreAudio 스피커 동시 지원
- **전면 16×2 LCD 고양이 입모양 3종**:
  - 평소: **살짝 웃음** (`\____________/`)
  - 쓰다듬기(터치/버튼): **활짝 웃음** (`2.5초` / 연속 3회 골골송 `5초`)
  - 경적(R2) 또는 장애물 감지: **송곳니가 보이는 화난 입**
- **꼬리 서보 (`D11`)**: 정지 시 2초 주기 살랑살랑, 쓰다듬기 시 빠르게 흔들기, 주행 중 중앙 고정
- **전방 초음파 (`A2/A3`)**: 어댑티브 크루즈(`60cm` 비례 감속) 및 `20cm` 이내 긴급 자동 제동
- **후방 초음파 (`D7/D6`)**: `R` 기어에서 거리별 경고음 가속(`60 → 40 → 25 → 15cm`) 및 `15cm` 이내 후진 차단
- **외관 디자인**: 3D 모델링·프린팅 뼈대 + 양모펠트 고양이 털 + 클레이 귀/눈/수염 마감

### 확장 기능 — ESP32-CAM AI 자율주행 & 디지털 계기판
- **무선 영상 & 제어**: ESP32-CAM 개방형 Wi-Fi SoftAP(`CatCar-ESP32`, 비밀번호 없음) + USB 직결 자동 폴백
- **속도 표지판 인식 자율주행**: `RapidOCR` 기반 색상 무관 인쇄 숫자 카드(`10~100`) 인식 → 2프레임 확정 후 목표 모터 출력(`40~100%`) 자동 조절
- **장애물 객체 인식 & 회피**: `YOLOv8n` + 바닥 윤곽 보조 감지 + 전·후방 초음파 융합 5구역 회피 조향 및 긴급 후진 탈출
- **자동차 없는 체험 모드**: 2.5D 가상 도로 데모 시뮬레이터(4개 시나리오) + 키보드 주행(`WASD` / `Q·E` 기어)
- **카메라 90° 회전**: 하단 독 원클릭(`0° → 90° → 180° → 270°`) 회전 시 디스플레이와 YOLO/OCR 모두 정방향 반영

---

## 2. 전체 시스템 아키텍처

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

  subgraph Vehicle["CatCar 차체 (만능기판 v5)"]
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
  NANO -- "D8/D9 표정 신호" --> UNO
```

### 자율주행 비전·제어 파이프라인

```mermaid
flowchart TD
  CAM["ESP32-CAM MJPEG 수신\n(0°/90°/180°/270° 회전)"] --> SPLIT["병렬 비전 처리"]
  SPLIT --> OCR["RapidOCR 속도 표지판 인식\n(색상 무관 10~100 숫자 카드)"]
  SPLIT --> YOLO["YOLOv8n 객체 탐지\n+ 5구역 바닥 윤곽 보조"]
  OCR -- "2프레임 연속 확정" --> SPD["목표 모터 출력(%) 갱신\n10→40% · 50→68% · 100→100%"]
  YOLO --> RISK["좌·중·우 5구역 위험도 계산"]
  US["전·후방 초음파 텔레메트리"] --> RISK
  RISK --> PLAN["회피 조향 및 긴급 정지/후진 탈출"]
  SPD --> PKT["14B 제어 패킷 조립\n(Bit15 AUTO / Bit14 AUTO_REV)"]
  PLAN --> PKT
  PKT --> NANO["Arduino Nano 실시간 구동"]
```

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

## 4. 통신 프로토콜 (14B 제어 / 10B 텔레메트리)

기존 [WCL-INU/NRF24L01_T98_Arduino_Wireless_Communication](https://github.com/WCL-INU/NRF24L01_T98_Arduino_Wireless_Communication)의 14바이트 패킷 구조와 100% 호환되면서, 미사용 상위 비트로 자율주행을 확장했습니다.

### 제어 패킷 (MacBook → ESP32-CAM UDP `4210` / USB → Nano, 14 Bytes, `30Hz`)

| 오프셋 | 크기 | 타입 (LE) | 필드명 | 설명 |
| :---: | :---: | :---: | :--- | :--- |
| `0..1` | 2B | `uint8[2]` | Header | `0xAA 0x55` |
| `2..3` | 2B | `uint16` | `steer` | 조향 `0..65535` (중앙 `32768`) |
| `4..5` | 2B | `uint16` | `brake` | 브레이크 `0..65535` |
| `6..7` | 2B | `uint16` | `accel` | 수동 가속 페달 / 자율주행 시 목표 출력(`%`) |
| `8..9` | 2B | `uint16` | `buttons` | `Bit 0..12`: T98 버튼 `1..13` (`1,2,9,10` 예약) · `Bit 14`: `AUTO_REV (0x4000)` · `Bit 15`: `AUTO_MODE (0x8000)` |
| `10..11` | 2B | `uint16` | `pov` | 수동 POV / 자율주행 시 인식된 표지판 숫자 (없으면 `0xFFFF`) |
| `12..13` | 2B | `uint8[2]` | Footer | `0x55 0xAA` |

### 텔레메트리 패킷 (Nano → ESP32-CAM / USB → MacBook, 10 Bytes, `10Hz`)

| 오프셋 | 크기 | 타입 (LE) | 필드명 | 설명 |
| :---: | :---: | :---: | :--- | :--- |
| `0..1` | 2B | `uint8[2]` | Header | `0xBB 0x66` |
| `2..3` | 2B | `int16` | `front_cm` | 전방 초음파 거리 `cm` (`-1`=미감지) |
| `4..5` | 2B | `int16` | `rear_cm` | 후방 초음파 거리 `cm` (`-1`=미감지) |
| `6` | 1B | `int8` | `output_percent` | 실제 모터 출력 `-100 .. +100%` |
| `7` | 1B | `uint8` | `flags` | `Bit0`: ready · `Bit1`: blocked · `Bit2`: autoMode · `Bit3`: cruiseOn · `Bit4..6`: gear(`R/N/1/2/3`) · `Bit7`: touchWagging |
| `8..9` | 2B | `uint8[2]` | Footer | `0x66 0xBB` |

---

## 5. 하드웨어 설계 및 PCB 제작기 (1차 → 브레드보드 → 2차)

### 5-1. 3D 쉘 모델링 · 간섭 검증 · 3D 프린팅 (`v1 → v10`) 및 외관 마감
단순히 기성 바디를 씌우지 않고, **아이폰 3D 스캔 → Python(`trimesh`/`manifold3d`) & `Blender` 반복 가공(`v1 → v10`, 36개 STL) → 하체 포인트 클라우드 간섭 검증 → 다중 3D 프린터 분할·트리 서포트 보강** 과정을 거쳐 전용 고양이 쉘을 제작했습니다. ([전체 STL/GLB 파일 및 출력 가이드 → `modeling/`](modeling/README.md))

1. **하부 섀시 3D 스캔 & 실측 보정**: 아이폰으로 모터·ESC·서보 장착 하부를 스캔하고 아두이노 실장 높이(`+30mm`)를 확보했으며, 실측 검증을 통해 휠베이스를 **`260mm → 최종 258mm(WB258)`**로 확정했습니다.
2. **베이스 전환 (`BMW E24` → `미니쿠퍼 × 토토로 고양이 버스`)**: 초기 `BMW E24` 테스트 후 미니쿠퍼 쉘에 고양이 버스 컨셉을 결합한 `mini_catbus`로 최종 디자인을 확정했습니다.
3. **전자부품 맞춤형 컷아웃 (`v1 → v6`)**: 불필요한 내부 나사 고정물 3개 제거, **전면 16×2 LCD 그릴 & 전방 초음파(`HC-SR04`)**, **후면 Ø6mm 브레이크 LED 2구 · 후방 초음파 · 꼬리용 SG90/SG180 서보 마운트**, **터치 센서(`TTP223`) 여유 홀** 가공 및 귀(`ears_x2`) 분리 출력 설계.
4. **16만 포인트 간섭 검사 & 비율 최적화 (`v7 → v10`)**: 실측 보정 하체 스캔 + LCD + 초음파 PCB를 결합해 간섭 없음을 검증하고, 휠베이스(`258mm`)를 유지한 채 폭·높이를 **`380 × 205 × 147 mm`**로 다듬어 최종 `v10` 완성.
5. **프린터 3종 분할 & 보강 트리 서포트**: `MakerBot Z18`(통짜 1회, 455g/42.3h) · `Replicator+` · `Sketch Sprint`(220³mm)에 맞춰 2·3분할(절단면 **Ø2.1mm 핀 구멍 6개**, `1.75mm` 필라멘트 조립 핀) 및 **Cura 5.11 CLI + 트리 서포트 기둥 보강(`Ø4→5.6mm`, 150mm↑ `Ø7mm`, 발 `Ø10mm`)** 적용 후 `4GB FAT32(MBR)` USB로 배포·출력.
6. **외관 수작업 마감 (6단계)**: 3D 프린팅 뼈대 출력 → 사포질 → 락카칠 → 양모펠트 고양이 털 부착 → 클레이(이마 M자 무늬 · 귀 안쪽 분홍 · 수염) 완성.

| `mini_catbus_v10` 3D 모델 & 치수 비교 (`380×205×147mm`) | 하체 스캔(16만 점) · LCD · 초음파 간섭 분석 |
| :---: | :---: |
| ![v10 프리뷰](modeling/renders/mini_catbus_v10_preview.png) | ![v10 간섭 분석](modeling/renders/mini_catbus_v10_clash_spec.png) |

| 3D 모델링 초기 컨셉 | 1차 브레드보드 재구성 배선도 |
| :---: | :---: |
| ![3D 컨셉 모델링](docs/hardware/catcar_3d_concept.jpg) | ![1차 브레드보드 배선도](docs/hardware/breadboard_wiring_v1.png) |

---

### 5-2. 만능기판(PCB) 설계 원칙
- **7×9cm 단면 만능기판 1장 통합**: 아두이노 나노, DFPlayer Mini MP3, 전원 커넥터, LED·서보·센서 커넥터를 한 장에 집약 ([인터랙티브 설계도 `perfboard_layout.html`](docs/hardware/perfboard_layout.html))
- **1층 단면 배선 최적화 (`점퍼 0 · 선 교차 0 · 곁가지 최소화`)**:
  - `5V-B`(열 B), `나노 5V`(열 Q), `7.4V`(열 Y), `GND`(열 C·R·Z)를 모두 일직선 전원 버스로 관통
  - `J9(터치) · J11(LCD) · J10(앞 초음파)`를 나노 하단 `A2~A6` 바로 아래로 당겨 배선 길이 70% 단축
- **XH 2.54 커넥터를 채택한 이유**:
  - 역삽입 방지 홈이 있어 전원·신호 반전 실수 예방
  - 주행 진동과 충격에도 커넥터가 빠지지 않음
  - 모듈별로 분리해 개별 교체·단독 테스트 가능 (실물 하우징 간격 `5.75mm` 자동 DRC 검증)

---

### 5-3. PCB 제작 및 개선 과정 (1차 실패 → 브레드보드 → 2차 성공)

| 단계 | 구성 및 제작 방식 | 결과 및 핵심 이슈 |
| :---: | :--- | :--- |
| **1차 만능기판** | 7×9cm 단면 기판에 XH 2.54 커넥터·220Ω 저항·DFPlayer Mini·나노 소켓을 배치하고, 동선·리드선을 직접 자르고 구부려 단면 납땜 | **실패**: 납땜 자체는 깔끔하게 마쳤으나, **아두이노 나노를 소켓에 연결하기만 하면 원인 불명의 `RST–GND` 핀 쇼트(단락)**가 발생해 부팅 불가 |
| **브레드보드 재구성** | 1차 기판 실패 후 발표 일정에 맞춰 브레드보드로 전체 회로 재조립 (전원선 색 구분: `벅 5V / 나노 5V / 7.4V / GND`, 핀맵 동일 유지) | **중간 시연 성공**: 모든 기본·추가 기능 동작 검증. 작업 중 TTP223B 터치 센서 핀 파손 시 버튼 방식(`D9`)으로 우회해 소리·표정 기능 유지 |
| **2차 PCB (v5) & 차체 실장** | `perfboard_layout.html` 자동 DRC 최적화 설계로 2차 만능기판 신규 제작 후, RC카 섀시 위 **아크릴 상판**에 2차 PCB + Arduino Uno + XH 2.54 하네스 최종 장착 | **성공 (LCD 간헐 이슈 제외 전 기능 정상)**: 조향·ESC 3단/후진·깜빡이·브레이크등·전/후방 초음파·꼬리·터치·MP3·ESP32-CAM 통신 모두 정상 동작. 간헐적 LCD 이슈(`A5` SCL)는 별도 Uno(`D8/D9` 트리거)로 분리 해결 |

#### 1차 만능기판 (실패 — 아두이노 연결 시 `RST–GND` 쇼트 발생)

| 1차 만능기판 앞면 (XH 2.54 · 저항 · DFPlayer 배치) | 1차 만능기판 뒷면 (동선 · 리드선 단면 납땜) |
| :---: | :---: |
| ![1차 만능기판 앞면](docs/hardware/perfboard_v1_front.jpg) | ![1차 만능기판 뒷면](docs/hardware/perfboard_back_soldering.jpg) |

#### 2차 만능기판 / PCB (v5 — LCD 간헐 이슈 외 전 기능 성공 & 차체 실장)

| 2차 PCB 앞면 (`perfboard_layout.html` v5 반영) | 2차 PCB 차체 아크릴 상판 최종 실장 및 XH 2.54 하네스 |
| :---: | :---: |
| ![2차 PCB 앞면](docs/hardware/perfboard_v2_front.jpg) | ![2차 PCB 차체 실장](docs/hardware/perfboard_v2_chassis_mounted.jpg) |

- **차체 내부 2층 실장 구조**: 하단 섀시에는 VRX 구동 모터와 금색 방열판 ESC를 배치하고, 상단 투명 아크릴 데크에 **2차 PCB(Arduino Nano + DFPlayer Mini + XH 2.54 커넥터)**와 **Arduino Uno**를 폼 스페이서로 고정했습니다. 상부 고양이 쉘(전면 LED·초음파·LCD·꼬리)과는 XH 2.54 케이블 하네스로 연결해 유지보수 시 쉘을 열기 쉽게 구성했습니다.

### 전원 레일 분리 설계 (GND만 공통 통합)

| 전원 레일 | 공급원 | 연결 부하 |
| :--- | :--- | :--- |
| **BEC 7.4V** | ESC BEC (`J6`) | 전방 조향 서보(`J5`), Arduino Nano `VIN`, 전원용 Uno #1·#2 (`J17`) |
| **5V-A** | Uno #1 (`J16`) | ESP32-CAM 보조 보드 (`J14 → J14-B`) + `C4 100µF` |
| **5V-B** | Uno #2 (`J15`) | 꼬리 서보(`J7`), DFPlayer Mini, 후방 초음파(`J13`) + `C1 100µF` |
| **Nano 5V** | Nano 내장 5V | 전방 초음파(`J10`), 터치 센서(`J9`) |

### Arduino Nano & Uno 핀맵 요약

| 보드 | 핀 | 커넥터 | 연결 부품 | 비고 |
| :--- | :--- | :---: | :--- | :--- |
| Nano | `D3` / `D4` | `J5` / `J6` | 조향 서보 / ESC | `7.4V` BEC 라인 |
| Nano | `D12` / `D10` / `D5` | `J1` / `J2` / `J3` | 좌·우 깜빡이 / 브레이크등 | `220Ω` 전류 제한 저항 |
| Nano | `D11` | `J7` | 고양이 꼬리 서보 | `5V-B` |
| Nano | `A2` / `A3` | `J10` | 전방 초음파 (`TRIG` / `ECHO`) | `Nano 5V`, 20cm 정지 |
| Nano | `D7` / `D6` | `J13` | 후방 초음파 (`TRIG` / `ECHO`) | `5V-B`, 15cm 후진 차단 |
| Nano | `A6` | `J9` | 터치 센서 (TTP223) | `analogRead > 500`, 3회 골골송 |
| Nano | `A0` / `D13` | DFPlayer | MP3 모듈 (`RX` / `TX`) | `1kΩ` 보호 저항, `stopListening()` |
| Nano | `RX0` / `TX1` | `J14` | ESP32-CAM UART0 | `115200bps`, 1k/2k 3.3V 분압 |
| Nano | `D8` / `D9` | 여유 핀 | Uno LCD 표정 트리거 | Active-LOW (`D8`: 웃음, `D9`: 화남) |
| Uno | `A4` / `A5` | I2C LCD | 16×2 고양이 입모양 LCD | `0x27`/`0x3F` 자동 감지 |
| Uno | `D2` / `D3` | 표정 입력 | Nano `D8` / `D9` 연결 | `INPUT_PULLUP`, 미연결 시 살짝 웃음 |

---

## 6. 트러블슈팅 및 배운 점

1. **대학 캠퍼스 2.4GHz 혼잡 환경(`INUWiFi`, 34개 AP) ESP32-CAM 랙 해결**
   - **원인**: 링크 속도가 `6Mbps`로 하락한 환경에서 서버 이중 JPEG 인코딩, `urllib` 32KB 블로킹 읽기, 카메라 XCLK `20MHz` RF 간섭이 겹침.
   - **해결**: ESP32 `XCLK 10MHz` 하향 + `esp_wifi_set_ps(WIFI_PS_NONE)` + 채널 6 + `CIF 400×296 q=20` 약 15fps 페이싱(`<1Mbps`), Mac 측 `http.client` `Content-Length` 1프레임 파서 + 무복사 MJPEG 패스스루 + UDP `30Hz` 최적화 적용.
2. **macOS `pygame`/SDL2 조이스틱 메모리 크래시 해결**
   - **원인**: `pygame 2.6.1` SDL2 `AudioQueue` 스레드와 조이스틱 재초기화가 macOS에서 `libsystem_malloc SIGTRAP` 크래시 유발.
   - **해결**: `pygame`을 완전 제거하고 macOS `IOKit.hid`를 직접 읽는 네이티브 Swift 바이너리([t98_hid_reader.swift](mac_esp_app/t98_hid_reader.swift))를 구현해 `50Hz` 무크래시 안정 수신 달성.
3. **1차 만능기판 `RST–GND` 쇼트 실패 및 2차 PCB LCD I2C(`A5` SCL) 간헐 이슈 해결**
   - **1차 기판**: 아두이노 나노를 소켓에 꽂기만 하면 원인 불명의 `RST–GND` 쇼트가 발생해 부팅 불가 → 브레드보드로 임시 복구 후, 자동 DRC 검증을 거친 2차 PCB(v5)로 전면 재제작하여 핵심 기능 전체 성공.
   - **2차 기판 LCD 간헐 이슈**: `i2c_probe` 진단 결과 `J11` 분리 상태에서도 `SCL(A5)=0` 확인 → AVR `Wire` 타임아웃 누적(`408ms+`)으로 `LINK_TIMEOUT_MS(500ms)` 초과, 0.65초마다 `safeReset()` 발생.
   - **해결**: 나노 펌웨어에 I2C 타임아웃 보호 적용 후 `USE_LCD=false` 전환, 여유 핀 `D8/D9`로 표정 신호를 보내 별도 Arduino Uno([uno_catcar_lcd.ino](uno_catcar_lcd/uno_catcar_lcd.ino))가 전면 입모양 LCD를 독립 구동하도록 분리하여 제어 루프 `10Hz` 완전 복구.
4. **터치 센서(`J9`) 핀 순서 반전 및 `Old Bootloader(57600)` 진단**
   - **원인**: 시중 TTP223(`VCC-I/O-GND`)과 기판 `J9`(`S-5V-GND`) 핀 순서 불일치로 역전압(`0.61V↔1.10V`) 및 브라운아웃 재부팅 발생.
   - **해결**: `A6` ADC 진단 코드로 핀 역연결을 특정·교정해 `110(IDLE) ↔ 1023(TOUCHED)` 정상 동작 확인.

---

## 7. 저장소 구조 및 실행 방법

```text
catcar_autonomous/
├── nano_catcar_auto/          # Arduino Nano 차량 제어 · 센서 · 자율주행 펌웨어 (1,419 lines)
├── esp32_cam_bridge/          # ESP32-CAM SoftAP · MJPEG · UDP<->UART 브리지 (431 lines)
├── uno_catcar_lcd/            # Arduino Uno 전면 16x2 LCD 고양이 입모양 3종 (198 lines)
├── pc_controller/             # YOLOv8n 회피 · RapidOCR 표지판 · 프로토콜 · 단위 테스트
│   ├── camera_stream.py       # 무복사 MJPEG 수신 & 90°/180°/270° 회전
│   ├── sign_reader.py         # 색상 무관 속도 표지판 숫자 인식
│   ├── obstacle_avoidance.py  # 5구역 장애물 회피 플래너
│   ├── protocol.py            # 14B 제어 / 10B 텔레메트리 코덱
│   ├── config.json            # 통신 · AI · 휠 · 카메라 영구 설정
│   └── tests/test_catcar.py   # 단위 테스트 (10/10 통과)
├── mac_esp_app/               # macOS 네이티브 디지털 계기판 앱
│   ├── CatCarCockpit.swift    # AppKit + WKWebView 네이티브 앱 번들 소스
│   ├── t98_hid_reader.swift   # IOKit.hid T98 레이싱 휠 전용 리더
│   ├── cockpit_server.py      # 하이브리드 전송 · HTTP/MJPEG 서버 · AI 오케스트레이션
│   ├── cockpit.html           # OEM 디지털 계기판 UI + GPU Canvas ADAS HUD
│   ├── virtual_sim.py         # 2.5D 가상 도로 데모 시뮬레이터
│   ├── sound_engine.py        # CoreAudio 13종 고양이/차량 사운드 엔진
│   └── sounds/                # 01_ready.mp3 ~ 13_rear_beep_continuous.mp3
├── modeling/                  # 고양이 자동차 3D 쉘 모델링 최종본 (mini_catbus_v10)
│   ├── README.md              # 프린터별 STL 목록 및 출력 가이드
│   ├── stl/                   # Z18 통짜/트리, Replicator+, Sketch Sprint 분할 STL & GLB
│   └── renders/               # v10 치수 비교, 16만점 하체 간섭 분석, 트리 서포트 단면 검증
└── docs/
    ├── screenshots/           # 01~10 Retina 작동 스크린샷
    ├── hardware/              # 만능기판 실물 앞·뒷면 사진 및 인터랙티브 배선도 HTML
    └── presentation/          # 발표자료 PPTX, 소프트웨어·발표 JSON 메타데이터
```

### macOS 설치 및 실행

```bash
# 1. Python 가상환경 및 의존성 설치
cd pc_controller
bash setup_mac.sh

# 2. 단위 테스트 실행 (10/10 통과 확인)
.venv/bin/python tests/test_catcar.py

# 3. 디지털 계기판 서버 직접 실행 (브라우저 http://127.0.0.1:8765 접속)
.venv/bin/python ../mac_esp_app/cockpit_server.py
```

- **Wi-Fi 연결**: 맥북 Wi-Fi에서 **`CatCar-ESP32`** (비밀번호 없음, 채널 6)에 연결하면 카메라와 제어가 자동 연동됩니다.
- **차량 없이 체험**: 앱 하단의 **`데모 모드`** 또는 **`키보드 주행`** 버튼으로 즉시 가상 도로 자율주행·표지판 인식·장애물 회피를 테스트할 수 있습니다.

---

## 8. 발표 자료 및 메타데이터

- 🧊 3D 쉘 모델링 최종 파일 (`v10` STL / GLB & 출력 가이드): [modeling/README.md](modeling/README.md)
- 📊 1차 프로젝트 발표 슬라이드 원본: [docs/presentation/catcar_presentation.pptx](docs/presentation/catcar_presentation.pptx)
- 📐 인터랙티브 만능기판 설계도: [docs/hardware/perfboard_layout.html](docs/hardware/perfboard_layout.html)
- 🧾 소프트웨어 구조 JSON: [docs/presentation/catcar_software_summary.json](docs/presentation/catcar_software_summary.json)
- 🗂️ 발표 · 트러블슈팅 · 핀맵 JSON: [docs/presentation/catcar_presentation_data.json](docs/presentation/catcar_presentation_data.json)
- 🖼️ 작동 사진 설명서: [docs/presentation/00_사진_설명서.md](docs/presentation/00_사진_설명서.md)
