# 🐱 냥냥 달리는 고양이 자동차 (CatCar Autonomous)

> **인천대학교 임베디드시스템공학과 — [INU RC카 설계 경진대회](https://ideaboom.net/competition/comp-summary/view?comp_seq=122) 출품작 (팀 냥발자들)**
>
> **팀원**: 윤나혁 · 고동현 · 김주호 · 박민준 · 박강민 · 김보현 · 최보희 · 최홍인

![Platform](https://img.shields.io/badge/Platform-macOS%20(Apple%20Silicon)-111827?style=flat-square&logo=apple)
![MCU](https://img.shields.io/badge/MCU-Arduino%20Nano%20%7C%20ESP32--CAM%20%7C%20Uno-00979D?style=flat-square&logo=arduino)
![AI](https://img.shields.io/badge/AI-YOLOv8n%20%2B%20RapidOCR-10B981?style=flat-square)
![UI](https://img.shields.io/badge/Cockpit-Swift%20WKWebView%20%2B%20Canvas-F59E0B?style=flat-square)
![Tests](https://img.shields.io/badge/Unit%20Tests-10%2F10%20Passed-22C55E?style=flat-square)

**Thrustmaster T98 Ferrari 296 GTB 레이싱 휠**로 제어하는 RC카에 **소리·표정·꼬리로 반응하는 고양이 외관과 감성 인터랙션**을 1차로 구현하고, 이후 **2차 고도화 단계에서 2차 PCB(v5) 재제작 · ESP32-CAM Wi-Fi 영상 스트리밍 · 표지판 속도 인식 & 장애물 회피 AI 자율주행 · macOS 디지털 계기판 앱**까지 통합 완성한 프로젝트입니다.

| 완성 실물 외관 (앞 · 뒤 & 꼬리) | 전면 16×2 LCD 고양이 입모양 3종 |
| :---: | :---: |
| ![고양이 자동차 외관](docs/hardware/catcar_exterior_front_rear.jpg) | ![LCD 고양이 입모양 3종](docs/hardware/lcd_mouth_expressions.jpg) |

| 표지판 속도 인식 자율주행 (2차 고도화) | 실시간 장애물 회피 주행 (2차 고도화) |
| :---: | :---: |
| ![표지판 속도 인식](docs/screenshots/02_자율주행_표지판_속도인식.png) | ![장애물 회피 주행](docs/screenshots/03_자율주행_장애물_회피주행.png) |

---

## 🎬 시연 영상 (YouTube)

[![CatCar 시연 영상 보러가기](https://img.youtube.com/vi/oYrp5v6zxoM/hqdefault.jpg)](https://youtu.be/oYrp5v6zxoM)

> 📺 **[▶ CatCar 전체 시연 영상 보러가기 (YouTube, 4분 41초)](https://youtu.be/oYrp5v6zxoM)**

---

## 개발 단계 요약 (1차 → 2차 고도화)

| 구분 | 핵심 목표 및 산출물 |
| :--- | :--- |
| **1차 프로젝트** *(발표 PPTX 기준)* | 기본 과제 4종 + 추가 기능 6종(소리·LCD 입모양·꼬리·전/후방 초음파·후진) · 고양이 외관 6단계 제작 · 1차 만능기판 제작(`RST–GND` 쇼트 실패) → 브레드보드 재구성 시연 |
| **2차 고도화** *(현재 저장소 최종본)* | `perfboard_layout.html` 기반 **2차 PCB(v5) 재제작 및 아크릴 데크 실장 성공** · **ESP32-CAM Wi-Fi SoftAP** · **YOLOv8n 장애물 회피 & RapidOCR 표지판 속도 인식 자율주행** · **macOS 네이티브 디지털 계기판 앱** · **Arduino Uno 보조 보드(5V 전원 공급 / LCD 분리 구동)** |

---

## 목차
1. [핵심 구현 기능](#1-핵심-구현-기능)
2. [소프트웨어 동작 원리](#2-소프트웨어-동작-원리)
3. [디지털 계기판 & 소프트웨어 작동 화면](#3-디지털-계기판--소프트웨어-작동-화면)
4. [하드웨어 구성 · PCB 제작기 · 3D 쉘 모델링](#4-하드웨어-구성--pcb-제작기--3d-쉘-모델링)
5. [하드웨어 트러블슈팅 요약](#5-하드웨어-트러블슈팅-요약)
6. [저장소 구조 · 실행 방법 · 제출 산출물](#6-저장소-구조--실행-방법--제출-산출물)

---

## 1. 핵심 구현 기능

- **레이싱 휠 주행 제어 & 등화 (`T98 Ferrari 296 GTB` 연동)**
  - 가속 페달의 비례 속도 제어, 브레이크 페달의 즉각적인 감속·정지, **3단 전진과 중립·후진(`R ↔ N ↔ 1 ↔ 2 ↔ 3`)** 변속을 지원합니다.
  - 좌·우 조향에 맞춰 방향지시등이 점멸하고, 제동 및 장애물 정지 시 후방 브레이크등이 자동 점등됩니다.
- **고양이 외관 & 감성 상호작용**
  - 3D 스캔과 `v1→v10` 맞춤 모델링으로 출력한 고양이 버스 쉘에 양모펠트·클레이로 외관을 마감했습니다.
  - 차체를 쓰다듬거나 경적을 울리면 전면 `16×2 LCD` 고양이 입모양 3종(평소 살짝 웃음 · 쓰다듬기 활짝 웃음 · 경적/장애물 송곳니 화난 입), 후면 꼬리 서보, 13종 고양이 울음·골골송·경적 사운드(차체 스피커 + 맥북 동시 출력)가 함께 반응합니다.
- **전·후방 초음파 안전 보조**
  - 전방 초음파로 크루즈 감속 및 근접(`20cm`) 긴급 제동을 수행하며, 후진(`R`) 시에는 후방 초음파가 거리별 3단계 경고음을 울리고 근접(`15cm`) 시 후진을 자동 차단합니다.
- **AI 자율주행 & macOS 디지털 계기판**
  - ESP32-CAM Wi-Fi 영상으로 속도 표지판(`10~100`)을 인식해 속도를 자동 조절하고, 카메라(`YOLOv8n` + 바닥 윤곽)와 초음파를 결합해 장애물을 스스로 회피합니다.
  - macOS 네이티브 디지털 계기판 앱에서 실시간 주행 정보를 확인하며, 차량 없이도 2.5D 가상 도로 데모와 키보드로 전 기능을 시연할 수 있습니다.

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
    UNO["Arduino Uno\n5V 전원 공급 / LCD 분리 구동"]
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

### 2-2. 속도 표지판 인식 & 자동 속도 제어 (`sign_reader.py`)
- **색상 무관 숫자 카드 인식**: 빨간 테두리 원형 표지판뿐 아니라 흑백/단색 인쇄 숫자 카드(`10, 20, 30, …, 100`)도 인식하도록 **RapidOCR(ONNX Runtime)**을 메인으로 사용하고, 오프라인 환경에서도 OpenCV 폰트 템플릿 매처가 자동 폴백합니다.
- **오탐 방지 시간축 투표 (Temporal Voting)**: 주행 중 흔들림으로 인한 단일 프레임 오인식을 막기 위해, 최근 4프레임 중 **동일 숫자가 2회 이상 확정(`confirm_hits=2`)**될 때만 목표 속도를 갱신합니다.
- **출력 매핑 및 부드러운 램프 가속**: 확정된 표지판 숫자는 선형 보간으로 차체 모터 출력(`10→40%`, `30→52%`, `50→68%`, `80→92%`, `100→100%`)에 자동 매핑됩니다. 아두이노 나노는 **가속 시 부드럽게 램프 상승**, **감속·정지 시 즉시 반응**해 차체가 튀지 않도록 제어합니다.

---

### 2-3. 장애물 감지 및 자동 회피 주행 (`obstacle_avoidance.py`)

카메라 영상과 차체 초음파 센서를 함께 사용해 전방 장애물을 감지하고, 비어 있는 방향으로 스스로 피해 갑니다.

1. **장애물 감지 (카메라 + 초음파)**
   - **카메라(`YOLOv8n` + 바닥 윤곽)**: 전방 화면의 물체와 박스·벽면 윤곽을 함께 감지해 어느 쪽이 막혔는지 파악합니다. *(인식된 속도 표지판은 장애물에서 제외)*
   - **초음파 센서**: 가까운 장애물을 실시간 감지해 일정 거리(`58cm`) 이내면 감속하고, 근접(`22cm`) 시 즉시 회피·정지합니다.
2. **빈 방향 선택 및 회피 조향**
   - 전방을 좌·중·우 구역으로 나누어 위험도를 비교한 뒤, **더 여유로운 방향으로 부드럽게 조향**해 피해 갑니다.
3. **상황별 주행 동작**
   - **직진 / 감속**: 앞이 비어 있으면 표지판 속도로 직진, 장애물이 가까워지면 자동 감속
   - **좌·우 회피**: 정면이 막히면 여유 있는 방향으로 우회
   - **후진 탈출 / 정지**: 앞이 완전히 막혔을 때 뒤 공간이 열려 있으면 잠깐 후진해 방향을 틀고, 뒤까지 막혀 있으면 즉시 정지

---

### 2-4. 운전자 우선 안전 개입 & 무차량 데모 검증
- **즉시 수동 복귀 (Override)**: 자율주행 중 **브레이크 페달을 밟거나** T98 3번 버튼 / `Space` 키를 누르면 즉시 수동 제어로 전환됩니다.
- **차량 없이 동일한 AI 검증**: **2.5D 가상 도로 데모 시뮬레이터(4개 시나리오)**와 **키보드 주행(`WASD` + `Q/E`)**으로 차체 없이도 표지판 속도 제어·장애물 회피·고양이 상호작용 로직을 그대로 동작·검증할 수 있습니다. *(세부 프로토콜은 [catcar_software_summary.json](docs/presentation/catcar_software_summary.json) 참조)*

---

## 3. 디지털 계기판 & 소프트웨어 작동 화면

| 메인 대시보드 대기 화면 | 고양이 쓰다듬기 상호작용 (`=^.^= PURR~`) |
| :---: | :---: |
| ![메인 대기화면](docs/screenshots/01_메인_대시보드_대기화면.png) | ![고양이 상호작용](docs/screenshots/04_고양이_상호작용_쓰다듬기.png) |

| 후진(`R`) 후방 초음파 경고 & 자동 정지 | 키보드 주행 모드 (`WASD` + `Q/E`) |
| :---: | :---: |
| ![후방 초음파 경고](docs/screenshots/05_후진_후방초음파_장애물경고.png) | ![키보드 주행](docs/screenshots/06_키보드_주행모드.png) |

| 설정 ① 주행·데모 시뮬레이션 | 설정 ② 자율주행·AI 튜닝 |
| :---: | :---: |
| ![설정 주행 데모](docs/screenshots/07_설정_주행_데모_시뮬레이션.png) | ![설정 자율주행 AI](docs/screenshots/08_설정_자율주행_AI튜닝.png) |

| 설정 ③ 연결·카메라 (90° 회전 · CIF) | 설정 ④ T98 핸들·사운드 테스트 |
| :---: | :---: |
| ![설정 연결 카메라](docs/screenshots/09_설정_연결_카메라_90도회전.png) | ![설정 핸들 사운드](docs/screenshots/10_설정_핸들_사운드.png) |

---

## 4. 하드웨어 구성 · PCB 제작기 · 3D 쉘 모델링

### 4-1. 차체 구조 및 주요 하드웨어 부품 구성

- **차체 내부 (섀시 · 제어 보드)**: 휠베이스 `258mm` VRX RC카 섀시(**VRX DC 구동 모터**, **금색 방열판 ESC**, **전방 조향 서보**, **7.4V 리튬 배터리**) 위 아크릴 상판에 **2차 통합 PCB(v5)**를 올리고, 일반 핀 소켓 대신 **XH 2.54 커넥터**로 전선을 단단히 고정했습니다. 가운데 **Arduino Nano**가 모든 센서 신호를 받아 차량 전체를 제어하며, 옆 파란색 **Arduino Uno**는 시연 차체에서 안정적인 **5V 전원 공급용**(및 별도 `uno_catcar_lcd` LCD 분리 구동)으로 활용했습니다.
- **차체 덮개(3D 고양이 쉘) 부위별 센서·모듈 배치**:
  - **전면 (앞쪽)**: 고양이 표정을 보여 주는 **16×2 I2C LCD**, 앞 물체 거리를 재는 **전방 초음파 센서**, 그리고 위쪽에 **ESP32-CAM 카메라 모듈**을 장착했습니다. 초음파만으로는 앞 물체가 사람인지 어떤 표지판인지 판단하기 어렵기 때문에, **카메라 영상을 Wi-Fi로 컴퓨터에 전송해 사람·표지판을 함께 인식**하도록 구성했습니다.
  - **지붕 (상단)**: 고양이를 쓰다듬듯 손을 대면 반응하는 **정전식 터치 센서(`TTP223B`)**를 배치했습니다. *(작동 시 지붕 위 초록색 LED 점등 확인 가능)*
  - **측면 (차 옆쪽)**: 쓰다듬기 울음소리·경적음을 바로 들려주는 **2030 소형 스피커(`1.5W`)**를 장착했습니다.
  - **후면 (뒤쪽)**: 뒤쪽 거리를 측정하는 **후방 초음파 센서**, 고양이 꼬리를 움직이는 **꼬리 서보 모터**, **좌·우 방향지시등 및 후방 브레이크등 LED**를 배치했습니다.
- **실차 하드웨어 연동 동작**: 지붕을 쓰다듬으면 측면 스피커에서 고양이 울음소리가 나오고 꼬리가 빠르게 움직이며, 핸들·페달 조작 시 좌·우 방향지시등, 브레이크등, `N → 1 → 2 → 3단` 변속, 전방 거리 연동 크루즈(앞차 거리에 따라 바퀴 속도 자동 조절), 핸들 `L2` 버튼 경적이 즉각 연동됩니다.

| 분류 | 부품명 및 규격 | 수량 | 역할 및 특징 |
| :--- | :--- | :---: | :--- |
| **메인 제어 MCU** | **Arduino Nano (ATmega328P, USB-C)** | 1개 *(예비 2)* | `7×9cm` 기판에 `1×15` 소켓 착탈식으로 실장. 조향/ESC · 초음파 · 터치 · LED · 꼬리 · MP3까지 차체 전체를 `10Hz` 실시간 제어 |
| **무선 비전·통신** | **ESP32-CAM (OV2640, 4M PSRAM)** | 1개 | 자체 Wi-Fi SoftAP(`CatCar-ESP32`)로 전방 영상을 컴퓨터에 전송해 사람·표지판을 인식하고, 제어 패킷(`UDP`)을 `UART`로 나노에 중계 |
| **전원·표정 보드** | **Arduino Uno + 16×2 I2C LCD** | 각 1개 | 시연 차체에서 안정적인 `5V` 전원 공급원으로 사용하며, 2차 기판 LCD 배선 이슈 격리 시 전면 고양이 입모양 3종 독립 구동 |
| **감성 터치 입력** | **TTP223B (Blue) 정전식 터치 센서** | 1개 *(예비 2)* | 지붕에 매립해 양모펠트 외관 아래에서도 쓰다듬기 손길 감지 (기존 SMD 핀 파손 후 스루홀 타입으로 교체) |
| **거리 감지 센서** | **HC-SR04 초음파 센서** | 2개 (전·후방) | 전방(크루즈 거리 연동 속도 조절 · `20cm` 긴급제동 · AI 회피 보조) 및 후방(후진 거리별 경고음 · `15cm` 차단) |
| **차체 사운드** | **DFPlayer Mini MP3 + 2030 소형 스피커 (`1.5W`)** | 각 1개 | MicroSD의 13종 고양이·경고 MP3를 하드웨어 재생해 차체 측면 스피커로 출력 *(맥북 CoreAudio 동시 지원)* |
| **구동·액추에이터** | **VRX DC 모터 · ESC · 조향 서보 · 꼬리 서보 · LED 3종** | 1세트 | 3단 전진/후진 구동, 전방 조향, 후면 고양이 꼬리 반응, 좌·우 방향지시등 및 후방 브레이크등 점등 |
| **전원 안정화** | **7.4V 배터리 · Mini360 DC-DC 강하 모듈 · 100µF 커패시터** | 1세트 | `7.4V → 5V` 강압 및 4분할 전원 공급으로 모터·서보·ESP32 기동 시 전압 강하(리셋) 차단 |
| **기판·배선 기구** | **양면 에폭시 만능기판(`7×9cm`) · `1×15` 소켓 · `1×40` 핀헤더 · XH 2.54 커넥터 · 40P MF 점퍼 케이블(`10/20cm`)** | 1세트 | 주요 MCU는 `1×15` 소켓 착탈식, 외부 센서·모터 배선은 역삽입·진동 이탈 방지용 `XH 2.54` 커넥터로 단단히 고정 |
| **운전자 조종기** | **Thrustmaster T98 Ferrari 296 GTB 레이싱 휠 & 페달** | 1세트 | 실제 차량과 동일한 조향 휠 · 가속/브레이크 페달 · 기어/깜빡이/`L2` 경적/자율주행 버튼 조작 |

| 전·후방 `HC-SR04` 초음파 센서 실물 장착 (XH 커넥터) | 후면 고양이 꼬리 서보 & `냐발자` 외관 클로즈업 |
| :---: | :---: |
| ![전후방 초음파 센서 실물 장착](docs/hardware/ultrasonic_front_rear_mounted.jpg) | ![후면 꼬리 및 냐발자 클로즈업](docs/hardware/catcar_rear_tail_closeup.jpg) |

---

### 4-2. 전원 분리 설계 & PCB 제작기 (1차 실패 → 브레드보드 → 2차 성공)

`7×9cm` 양면 에폭시 만능기판 1장에 **점퍼 0 · 선 교차 0**의 단면 1층 배선 구조와 **착탈식 소켓(`1×15`) + XH 2.54 커넥터**(역삽입·진동 이탈 방지, 모듈별 개별 교체)를 적용해 제작했습니다. 또한 대전류 모터·서보의 노이즈가 MCU와 Wi-Fi를 리셋시키지 않도록 **4개 전원 레일을 분리(GND만 공통)**했습니다.

- **전원 4분할 구조**: **구동계(`BEC 7.4V` — 조향 서보 · ESC · 보드 VIN)** / **비전(`5V-A` — ESP32-CAM + `100µF`)** / **음향·꼬리(`5V-B` — 꼬리 서보 · DFPlayer · 후방 초음파 + `100µF`)** / **저전력 센서(`나노 5V` — 전방 초음파 · TTP223B)**

| 단계 | 제작 내용 | 결과 및 해결 |
| :---: | :--- | :--- |
| **1차 만능기판** | `7×9cm` 만능기판에 XH 2.54 커넥터·소켓을 배치하고 동선·리드선을 직접 자르고 구부려 1층 배선 납땜 완료 | **실패**: 아두이노 나노를 꽂기만 하면 원인 불명의 `RST–GND` 쇼트가 발생해 부팅 불가 |
| **브레드보드** | 1차 기판 실패 후 발표 시연을 위해 전원선 색 구분으로 회로 재구성 | **중간 시연 성공**: 기본·추가 기능 검증 (기존 SMD 타입 터치 센서 핀이 부러져 버튼 방식으로 임시 우회) |
| **2차 PCB (v5)** | 자동 DRC 최적화 설계([perfboard_layout.html](docs/hardware/perfboard_layout.html))로 **신규 2차 PCB 재제작** 후 RC카 아크릴 상판에 실장 | **성공**: LCD 간헐 미동작 외 전 기능 정상 동작 (LCD는 별도 Arduino Uno로 분리, 터치 센서는 스루홀 `TTP223B` 신규 구매·교체로 해결) |

| 1차 만능기판 앞면 (XH 2.54 배치) | 1차 만능기판 뒷면 (동선 단면 납땜) |
| :---: | :---: |
| ![1차 만능기판 앞면](docs/hardware/perfboard_v1_front.jpg) | ![1차 만능기판 뒷면](docs/hardware/perfboard_back_soldering.jpg) |

| 1차 브레드보드 재구성 배선도 | 1차 브레드보드 실물 조립 |
| :---: | :---: |
| ![1차 브레드보드 배선도](docs/hardware/breadboard_wiring_v1.png) | ![1차 브레드보드 실물 조립](docs/hardware/breadboard_actual_build.jpg) |

| 2차 PCB 메인 보드 설계도 — 부품면 (`7×9cm`, 점퍼 0 · 교차 0) | 2차 PCB 메인 보드 설계도 — 납땜면 (좌우 반전 배선) |
| :---: | :---: |
| ![2차 PCB 설계도 앞면](docs/hardware/perfboard_v2_schematic_front.png) | ![2차 PCB 설계도 납땜면](docs/hardware/perfboard_v2_schematic_back.png) |

| 2차 PCB ESP32-CAM 보조 보드 설계도 — 부품면 (`1kΩ/2kΩ` 분압 · `100µF`) | 2차 PCB ESP32-CAM 보조 보드 설계도 — 납땜면 (좌우 반전 배선) |
| :---: | :---: |
| ![ESP32-CAM 보조 보드 앞면](docs/hardware/perfboard_v2_esp_front.png) | ![ESP32-CAM 보조 보드 납땜면](docs/hardware/perfboard_v2_esp_back.png) |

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

| 3D 모델링 초기 컨셉 | 고양이 버스 3D 쉘 모델링 단독 렌더 |
| :---: | :---: |
| ![3D 컨셉 모델링](docs/hardware/catcar_3d_concept.jpg) | ![고양이 버스 3D 쉘 렌더](docs/hardware/catbus_3d_shell_render.jpg) |

| `mini_catbus_v10` 3D 모델 & 치수 비교 (`380×205×147mm`) | 하체 스캔(16만 점) · LCD · 초음파 간섭 분석 |
| :---: | :---: |
| ![v10 프리뷰](modeling/renders/mini_catbus_v10_preview.png) | ![v10 간섭 분석](modeling/renders/mini_catbus_v10_clash_spec.png) |

| 3D 프린팅 후 사포질 · 락카칠 도색 과정 |
| :---: |
| ![외관 락카칠 도색 과정](docs/hardware/shell_spray_painting.jpg) |

---

## 5. 하드웨어 트러블슈팅 요약

1. **1차 만능기판 `RST–GND` 쇼트 실패 → 2차 PCB(v5) 재제작**: 1차 기판은 나노 보드를 장착하기만 하면 원인 불명의 `RST–GND` 쇼트가 발생해 사용할 수 없었습니다. 브레드보드로 1차 시연을 마친 뒤, 배선 충돌을 자동 검증한 설계([perfboard_layout.html](docs/hardware/perfboard_layout.html))를 기반으로 **2차 PCB를 처음부터 새로 제작**해 아크릴 상판에 안정적으로 실장했습니다.
2. **기존 SMD 타입 터치 센서 핀 파손 → 스루홀 `TTP223B (Blue)` 신규 구매·교체**: 처음 사용한 소형 터치 센서는 핀이 **SMD(표면 실장) 타입**이라 배선·조립 중 외력을 버티지 못하고 핀이 통째로 부러져 설치할 수 없었습니다. 1차 시연에서는 버튼으로 임시 우회했고, 이후 **스루홀 관통 핀헤더 구조의 `TTP223B (Blue)` 모듈을 새로 구매·교체**하고 커넥터(`J9`) 핀 순서 교정 및 나노 `Old Bootloader(57600)` 업로드로 완전히 해결했습니다.
3. **2차 PCB 전면 LCD I2C(`A5`) 간헐 미동작 → 별도 Arduino Uno 분리 구동**: 2차 기판에서 LCD를 제외한 모든 기능은 정상 동작했으나 LCD만 간헐적으로 통신이 끊어져, 전면 LCD를 별도 Arduino Uno([uno_catcar_lcd.ino](uno_catcar_lcd/uno_catcar_lcd.ino))로 분리 구동할 수 있도록 격리해 제어 안정성을 확보했습니다.

> [!IMPORTANT]
> **핵심 개선: 기존 SMD 터치 센서 vs 신규 교체 `TTP223B (Blue)` 구조 차이**
>
> 기존 소형 모듈의 **표면 납땜(SMD) 핀 파손 문제**를 근본적으로 해결하기 위해, **기판 관통 스루홀(Through-hole) 핀헤더 · 4모서리 고정 홀 · 대형 동심원 패드 · 초록색 상태 LED**를 갖춘 **`TTP223B (Blue)`**로 교체했습니다.

| 비교 항목 | 기존 소형 터치 센서 *(파손)* | 신규 교체 `TTP223B (Blue)` *(최종 해결)* |
| :--- | :--- | :--- |
| **핀 고정 구조 (핵심)** | **SMD 표면 납땜** — 기판 구멍 없이 표면 동박에 얹어 납땜되어 전선 장력·진동에 핀과 동박이 통째로 탈락 | **스루홀(Through-hole) 관통 납땜 + 90° 직각 헤더** — 핀이 기판을 관통해 양면 고정되어 당김·진동에도 파손 방지 |
| **차체 고정 방식** | 고정 홀 없음 — 글루건 접착에 의존해 탈부착·정비 시 외력이 핀에 직접 전달 | **모서리 4개 마운팅 홀 (`24×24mm`)** — 지붕 내부에 안정적 고정 및 손쉬운 교체 가능 |
| **터치 감지 면적** | 소형 패드 — 두꺼운 양모펠트 외관 아래에서 인식 범위가 좁음 | **대형 동심원 정전식 패드** — 양모펠트 털 위에서 고양이를 쓰다듬어도 넓고 안정적으로 인식 |
| **동작 상태 확인** | 외부에서 인식 여부 육안 확인 어려움 | **내장 초록색 상태 LED** — 덮개를 열지 않고도 지붕 위 불빛으로 터치 인식 즉시 확인 |

| 기존 SMD 터치 센서 (`SMD 표면 패드 파손`) |
| :---: |
| ![기존 SMD 터치 센서 파손](docs/hardware/touch_sensor_smd_broken_annotated.jpg) |

| 신규 교체 `TTP223B (Blue)` (`스루홀 관통 핀헤더`) |
| :---: |
| <img src="docs/hardware/touch_sensor_ttp223b_annotated.jpg" width="340" alt="신규 교체 TTP223B 스루홀 핀헤더"> |

---

## 6. 저장소 구조 · 실행 방법 · 제출 산출물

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

### 경진대회 제출 산출물 바로가기
- 📊 **발표 슬라이드**: [docs/presentation/catcar_presentation.pptx](docs/presentation/catcar_presentation.pptx) · [발표 정리 JSON](docs/presentation/catcar_presentation_data.json)
- 📺 **데모 동영상 (YouTube)**: [▶ CatCar 시연 영상 보러가기 (4분 41초)](https://youtu.be/oYrp5v6zxoM)
- 🧊 **3D 외관 설계 파일 (`v10` STL / GLB)**: [modeling/README.md](modeling/README.md)
- 📐 **회로 · PCB 설계도 & 재료 목록(BOM)**: [docs/hardware/perfboard_layout.html](docs/hardware/perfboard_layout.html) · [4-1. 하드웨어 부품 구성](#4-1-차체-구조-및-주요-하드웨어-부품-구성)
- 🧾 **소프트웨어 상세 명세 JSON**: [docs/presentation/catcar_software_summary.json](docs/presentation/catcar_software_summary.json)
