#include <Servo.h>
#include <SoftwareSerial.h>
#include <Wire.h>
#include <LiquidCrystal_I2C.h>

// ===== 핀 세트 선택 =====
// false: 예전 배선 (LED 2/3/4, 조향 D5, ESC D6)  -> 후방 초음파는 자동으로 꺼짐 (D6 겹침)
// true : 만능기판 v5 (LED 12/10/5, 조향 D3, ESC D4)
const bool USE_PERFBOARD_PINS = true;

// ===== 기능 켜기/끄기 =====
// 기판에 안 꽂은 부품은 false로
// (연결 안 된 LCD를 켜면 프로그램이 멈출 수 있고,
//  연결 안 된 초음파를 켜면 자동 정지가 잘못 걸릴 수 있음)
const bool USE_BLINK = true;              // 깜빡이 점멸 (false면 계속 켜짐)
const bool USE_CRUISE = true;             // 크루즈 (앞 초음파 없으면 정속 주행만)
const bool USE_HORN = true;               // 경적 버튼
const bool USE_TAIL = true;               // 꼬리 서보 (J7)
const bool USE_MP3 = true;                // MP3 소리
const bool USE_TOUCH = true;              // 터치 센서 (J9)
const bool USE_ULTRASONIC = true;         // 앞 초음파 (J10)
const bool OBSTACLE_STOP = true;          // 앞 장애물 자동 정지
const bool USE_REAR_ULTRASONIC = true;    // 뒤 초음파 (J13)
const bool REAR_STOP = true;              // 뒤 장애물 자동 정지 (후진만 막음)
const bool USE_LCD = false;               // LCD는 별도 우노로 분리 (나노 A5 쇼트 우회, D8/D9로 표정 신호 출력)
const byte LCD_HAPPY_PIN = 8;             // 여유 핀 D8 -> 우노 D2 (LOW=활짝 웃음)
const byte LCD_ANGRY_PIN = 9;             // 여유 핀 D9 -> 우노 D3 (LOW=송곳니 화난 입)
const bool USE_TELEMETRY = true;          // ESP32-CAM -> 맥북 초음파/상태 텔레메트리 전송

// 후방 초음파는 만능기판에서만 (예전 배선에선 D6이 ESC라서)
const bool REAR_ENABLED = USE_REAR_ULTRASONIC && USE_PERFBOARD_PINS;

// ===== 핀 =====
const byte LEFT_LED  = USE_PERFBOARD_PINS ? 12 : 2;
const byte RIGHT_LED = USE_PERFBOARD_PINS ? 10 : 3;
const byte BRAKE_LED = USE_PERFBOARD_PINS ? 5  : 4;
const byte SERVO_PIN = USE_PERFBOARD_PINS ? 3  : 5;   // 조향 서보 (J5)
const byte ESC_PIN   = USE_PERFBOARD_PINS ? 4  : 6;   // ESC (J6)

// 앞 초음파 (J10, 나노 5V)
const byte US_TRIG = A2;
const byte US_ECHO = A3;

// 뒤 초음파 (J13, 벅 5V)
const byte US2_TRIG = 7;
const byte US2_ECHO = 6;

// 아래는 만능기판에서만 사용
const byte TAIL_PIN = 11;     // 꼬리 서보 (J7)
const byte MP3_RX_PIN = A0;   // 나노 RX <- 모듈 TX
const byte MP3_TX_PIN = 13;   // 나노 TX -> 1k -> 모듈 RX
const byte TOUCH_PIN = A6;    // 아날로그 전용
const byte RANDOM_SEED_PIN = A1;  // 안 쓰는 핀 (무작위 소리 선택용)
// LCD I2C: A4(SDA) / A5(SCL)
// ESP32-CAM 통신 J14: RX0 / TX1 (115200 baud)

// ===== 입력 방향 =====
const bool STEER_REVERSED = true;
const bool INDICATOR_REVERSED = false;

// 실제 수신값 기준:
// 놓음=0, 밟음=65535 -> false
// 놓음=65535, 밟음=0 -> true
const bool ACCEL_REVERSED = false;
const bool BRAKE_REVERSED = false;

// ===== 핸들 버튼 번호 =====
const byte DOWN_BUTTON = 1;     // 왼쪽 패들: 기어 다운
const byte UP_BUTTON = 2;       // 오른쪽 패들: 기어 업
const byte CRUISE_BUTTON = 9;   // L2: 크루즈 켜기/끄기
const byte HORN_BUTTON = 10;    // R2: 경적 (빵빵)

// ===== 자율주행 프로토콜 비트 (14바이트 T98 패킷 미사용 상위 비트 활용) =====
// T98 버튼은 1~13번(비트 0~12)만 사용하므로 비트 14~15는 충돌 없이 확장 가능
const uint16_t AUTO_MODE_MASK = 0x8000;  // 비트 15: 맥북 자율주행 모드 활성
const uint16_t AUTO_REV_MASK  = 0x4000;  // 비트 14: 자율주행 장애물 탈출 후진 요청

// 자율주행 출력 제한 및 가속 램프
const int AUTO_MIN_PERCENT = 35;         // 이 미만이면 중립 (ESC 안 움직이는 구간)
const int AUTO_MAX_PERCENT = 100;
const long AUTO_RAMP_PER_SEC = 700;      // 자율주행 가속 1초 최대 70%p (감속은 즉시)

// ===== 조향 / ESC =====
const int STEER_MIN = 60;
const int STEER_CENTER = 90;
const int STEER_MAX = 120;

const int ESC_NEUTRAL = 1500;

// 전진 100% 명령 = 1650us
// 후진 100% 명령 = 1350us
const int FORWARD_SPAN_US = 150;
const int REVERSE_SPAN_US = 150;

// 후진 출력 범위 (REVERSE_SPAN_US 대비 %)
// 아직 소리만 나고 안 움직이면 MIN을 먼저 올릴 것
const int REVERSE_MIN_PERCENT = 20;
const int REVERSE_MAX_PERCENT = 60;

// ===== 후진 진입 (ESC 더블탭) =====
const bool REVERSE_NEEDS_ARMING = true;
const int REVERSE_ARM_PERCENT = 30;          // 진입 신호 세기 (30% = 1455us)
const unsigned long REVERSE_BRAKE_MS = 100;  // 진입 신호 유지
const unsigned long REVERSE_PAUSE_MS = 150;  // 중립 유지

// 1단: 40~60%
// 2단: 60~80%
// 3단: 80~100%
const int GEAR_MIN_PERCENT[3] = {40, 60, 80};
const int GEAR_MAX_PERCENT[3] = {60, 80, 100};

const uint16_t PEDAL_DEADZONE = 2000;
const uint16_t BRAKE_THRESHOLD = 3000;

// ===== 크루즈 =====
const int CRUISE_STOP_CM = 20;           // 이 안이면 정지
const int CRUISE_FOLLOW_CM = 60;         // 이 안이면 거리에 비례해 감속
const long CRUISE_MIN_LEVEL = 250;       // 25% 미만이면 중립 (안 움직이는 구간)
const long CRUISE_RAMP_PER_SEC = 600;    // 가속할 때 1초에 최대 60%p (감속은 즉시)

// ===== 시간 =====
const unsigned long START_WAIT_MS = 3000;
const unsigned long LINK_TIMEOUT_MS = 500;
const unsigned long BYTE_TIMEOUT_MS = 100;
const unsigned long RELEASE_HOLD_MS = 500;
const unsigned long SHIFT_GAP_MS = 200;
const unsigned long TELEMETRY_INTERVAL_MS = 100;

// ===== 깜빡이 =====
const unsigned long BLINK_MS = 400;   // 켜짐/꺼짐 각각

// ===== 꼬리 =====
const int TAIL_CENTER = 90;
const int TAIL_SWING = 25;                       // 좌우 흔드는 각도
const unsigned long TAIL_SLOW_PERIOD_MS = 2000;  // 서 있을 때
const unsigned long TAIL_FAST_PERIOD_MS = 400;   // 쓰다듬었을 때

// ===== 터치 (쓰다듬기) =====
const int TOUCH_THRESHOLD = 500;            // analogRead(A6) > 500 이면 터치
const unsigned long TOUCH_READ_MS = 30;
const unsigned long TOUCH_COOLDOWN_MS = 600;   // 다시 반응하기까지 최소 간격
const unsigned long PET_WINDOW_MS = 3000;      // 이 시간 안에 연속으로 쓰다듬으면 횟수 누적
const byte PET_COUNT_FOR_PURR = 3;             // 이만큼 연속이면 골골송
const unsigned long TOUCH_WAG_MS = 2500;       // 한 번 쓰다듬기: 꼬리 흔드는 시간
const unsigned long PURR_WAG_MS = 5000;        // 골골송: 꼬리 흔드는 시간

// ===== 초음파 =====
// 두 센서를 동시에 쏘면 서로 간섭하므로
// R에서는 뒤만, 그 외에는 앞만 측정
const unsigned long US_INTERVAL_MS = 60;
const unsigned long US_TIMEOUT_US = 6000;  // 약 100cm까지 측정

const int OBSTACLE_STOP_CM = 20;           // 앞: 이 안으로 들어오면 정지
const int OBSTACLE_CLEAR_CM = 30;          // 앞: 이 밖으로 나가면 해제

const int REAR_STOP_CM = 15;               // 뒤: 이 안이면 후진 정지
const int REAR_CLEAR_CM = 25;              // 뒤: 이 밖이면 해제

// 후방 감지 삐 간격
const int REAR_BEEP_FAR_CM = 60;           // 이상이면 기본 간격
const int REAR_BEEP_MID_CM = 40;
const int REAR_BEEP_NEAR_CM = 25;
const unsigned long REVERSE_BEEP_MS = 1000;      // 기본 (멀거나 없음)
const unsigned long REAR_BEEP_MID_MS = 500;      // 40~60cm
const unsigned long REAR_BEEP_NEAR_MS = 250;     // 25~40cm
const unsigned long REAR_BEEP_CLOSE_MS = 120;    // 25cm 미만

// ===== MP3 (SD카드 /mp3/0001.mp3 ...) =====
const byte MP3_VOLUME = 18;          // 0~30, 벅 모듈 1A라 20 이하 권장
const uint16_t TRACK_READY = 1;      // 야옹~
const uint16_t TRACK_TOUCH = 2;      // 냐옹
const uint16_t TRACK_REVERSE = 3;    // 삐 (짧게)
const uint16_t TRACK_OBSTACLE = 4;   // 화난 야옹
const uint16_t TRACK_CRUISE_ON = 5;  // 띠링 ↑
const uint16_t TRACK_CRUISE_OFF = 6; // 띠링 ↓
const uint16_t TRACK_HORN = 7;       // 빵빵
const uint16_t TRACK_PURR = 8;       // 골골골
const uint16_t TRACK_MRRP = 9;       // 야옹 + 골골

// ===== LCD =====
const unsigned long LCD_INTERVAL_MS = 250;

// ===== 객체 =====
Servo steering;
Servo esc;
Servo tail;
SoftwareSerial mp3Serial(MP3_RX_PIN, MP3_TX_PIN);
LiquidCrystal_I2C lcd(0x27, 16, 2);   // 화면이 안 나오면 0x3F

// ===== 상태 =====
// -1=R, 0=N, 1/2/3=전진
int gear = 0;
int previousGear = 0;
int indicatorDirection = 0;
int outputPercent = 0;   // +전진 / -후진 / 0 정지

bool havePacket = false;
bool ready = false;
bool releaseTiming = false;
bool buttonsInitialized = false;
bool previousUp = false;
bool previousDown = false;
bool previousCruiseButton = false;
bool previousHornButton = false;

unsigned long bootTime = 0;
unsigned long lastPacketTime = 0;
unsigned long lastByteTime = 0;
unsigned long releaseStartTime = 0;
unsigned long lastShiftTime = 0;
unsigned long blinkStartTime = 0;
unsigned long lastReverseBeepTime = 0;
unsigned long lastControlTime = 0;
unsigned long lastTelemetryTime = 0;

// 후진 진입 상태
enum ReverseState { REV_IDLE, REV_BRAKE, REV_PAUSE, REV_ARMED };
ReverseState reverseState = REV_IDLE;
unsigned long reverseStepTime = 0;
bool forwardSinceReverse = true;

// 크루즈
bool cruiseOn = false;
long cruiseSetLevel = 0;   // 설정 속도 (0~1000)
long cruiseLevel = 0;      // 지금 크루즈 출력 (0~1000, 부드럽게 따라감)
bool cruiseStopping = false;

// 자율주행 상태
bool autoMode = false;
bool previousAutoMode = false;
long autoLevel = 0;        // 0~1000
int autoSignSpeed = -1;    // 표지판 속도 표시용 (-1=미인식)

// 꼬리 / 터치
int lastTailAngle = -1;
bool touchWagging = false;
unsigned long touchWagStart = 0;
unsigned long touchWagDuration = 0;
bool previousTouched = false;
unsigned long lastTouchTime = 0;
unsigned long lastTouchReadTime = 0;
byte petCount = 0;

// 초음파
int frontCm = -1;         // -1 = 측정 안 됨 / 멀음
int rearCm = -1;
bool frontNear = false;
bool rearNear = false;
bool wasBlocked = false;
unsigned long lastUsTime = 0;

// LCD (고양이 입모양 3종: 평소 살짝 웃음 / 터치 활짝 웃음 / 경적·장애물 송곳니 화난 입)
enum MouthState { MOUTH_NONE, MOUTH_SMILE, MOUTH_HAPPY, MOUTH_ANGRY };
MouthState currentMouth = MOUTH_NONE;
unsigned long lastLcdTime = 0;
unsigned long lastLcdRetryTime = 0;
bool lcdAvailable = false;
unsigned long hornFaceUntil = 0;
const unsigned long HORN_FACE_MS = 2000;

// 리셋 직후 PCF8574가 SDA를 붙잡고 있을 때 풀어주는 표준 I2C 버스 복구 (SCL 9클럭)
void recoverI2cBus() {
  pinMode(A4, INPUT_PULLUP);
  pinMode(A5, INPUT_PULLUP);
  delayMicroseconds(10);
  if (digitalRead(A4) == LOW) {
    pinMode(A5, OUTPUT);
    for (byte i = 0; i < 9; i++) {
      digitalWrite(A5, LOW);
      delayMicroseconds(10);
      digitalWrite(A5, HIGH);
      delayMicroseconds(10);
    }
    pinMode(A4, OUTPUT);
    digitalWrite(A4, LOW);
    delayMicroseconds(10);
    digitalWrite(A5, HIGH);
    delayMicroseconds(10);
    digitalWrite(A4, HIGH);
    delayMicroseconds(10);
    pinMode(A4, INPUT_PULLUP);
    pinMode(A5, INPUT_PULLUP);
  }
}

// 1) 평소 · 살짝 웃음 (\____________/)
byte CH_SMILE_TL[8] = {
  B00000, B10000, B11000, B01100, B00110, B00110, B00011, B00001
};
byte CH_SMILE_TR[8] = {
  B00000, B00001, B00011, B00110, B01100, B01100, B11000, B10000
};
byte CH_SMILE_BL[8] = {
  B11000, B01100, B01100, B00110, B00111, B00011, B00000, B00000
};
byte CH_SMILE_MID[8] = {
  B00000, B00000, B00000, B00000, B11111, B11111, B00000, B00000
};
byte CH_SMILE_BR[8] = {
  B00011, B00110, B00110, B01100, B11100, B11000, B00000, B00000
};

// 2) 터치(쓰다듬기) · 활짝 웃음 (┌────────────┐ / \__________/)
byte CH_HAPPY_TL[8] = {
  B00000, B01111, B11111, B11000, B01100, B00110, B00011, B00001
};
byte CH_HAPPY_TOP[8] = {
  B00000, B11111, B11111, B00000, B00000, B00000, B00000, B00000
};
byte CH_HAPPY_TR[8] = {
  B00000, B11110, B11111, B00011, B00110, B01100, B11000, B10000
};
byte CH_HAPPY_BL[8] = {
  B10000, B11000, B01100, B00110, B00111, B00000, B00000, B00000
};
byte CH_HAPPY_BOT[8] = {
  B00000, B00000, B00000, B00000, B11111, B00000, B00000, B00000
};
byte CH_HAPPY_BR[8] = {
  B00001, B00011, B00110, B01100, B11100, B00000, B00000, B00000
};

// 3) 경적 · 장애물 · 송곳니가 보이는 화난 입
byte CH_ANGRY_TL[8] = {
  B00000, B00000, B00111, B01111, B01100, B11000, B11000, B10000
};
byte CH_ANGRY_TOP[8] = {
  B00000, B00000, B11111, B11111, B00000, B00000, B00000, B00000
};
byte CH_ANGRY_FANG_T[8] = {
  B00000, B00000, B11111, B11111, B01110, B01110, B01110, B01110
};
byte CH_ANGRY_TR[8] = {
  B00000, B00000, B11100, B11110, B00110, B00011, B00011, B00001
};
byte CH_ANGRY_BL[8] = {
  B00001, B00011, B00110, B00110, B01100, B01100, B11000, B00000
};
byte CH_ANGRY_FANG_B[8] = {
  B01110, B01110, B00100, B00100, B00000, B00000, B00000, B00000
};
byte CH_ANGRY_BR[8] = {
  B10000, B11000, B01100, B01100, B00110, B00110, B00011, B00000
};

// MP3 명령 대기열
const byte MP3_QUEUE_SIZE = 4;
uint8_t mp3Cmd[MP3_QUEUE_SIZE];
uint16_t mp3Param[MP3_QUEUE_SIZE];
byte mp3Head = 0;
byte mp3Count = 0;
bool mp3VolumeSet = false;

// AA 55 + payload 10바이트 + 55 AA
// payload: 조향, 브레이크, 가속, 버튼, POV
const byte PACKET_SIZE = 14;
uint8_t packet[PACKET_SIZE];
byte packetCount = 0;

// ===== 공통 =====
uint16_t readUint16LE(const uint8_t* p) {
  return (uint16_t)p[0] | ((uint16_t)p[1] << 8);
}

uint16_t normalizePedal(uint16_t raw, bool reversed) {
  return reversed ? (uint16_t)(65535UL - raw) : raw;
}

bool pressed(uint16_t buttons, byte number) {
  return (buttons & (1U << (number - 1))) != 0;
}

void neutral() {
  esc.writeMicroseconds(ESC_NEUTRAL);
}

// ===== 텔레메트리 (Nano -> ESP32-CAM -> MacBook, 10바이트) =====
// BB 66 | frontCm(int16 LE) | rearCm(int16 LE) | outputPercent(int8) | flags(uint8) | 66 BB
void sendTelemetry(unsigned long now) {
  if (!USE_TELEMETRY) {
    return;
  }
  if (now - lastTelemetryTime < TELEMETRY_INTERVAL_MS) {
    return;
  }
  lastTelemetryTime = now;

  int16_t f = (int16_t)frontCm;
  int16_t r = (int16_t)rearCm;
  int8_t out = (int8_t)constrain(outputPercent, -100, 100);

  uint8_t gearCode = (uint8_t)constrain(gear + 1, 0, 4);  // 0=R,1=N,2=1,3=2,4=3
  uint8_t flags = 0;
  if (ready)        flags |= (1U << 0);
  if (wasBlocked)   flags |= (1U << 1);
  if (autoMode)     flags |= (1U << 2);
  if (cruiseOn)     flags |= (1U << 3);
  flags |= (uint8_t)((gearCode & 0x07) << 4);
  if (touchWagging) flags |= (1U << 7);

  uint8_t frame[10] = {
    0xBB, 0x66,
    (uint8_t)(f & 0xFF), (uint8_t)((f >> 8) & 0xFF),
    (uint8_t)(r & 0xFF), (uint8_t)((r >> 8) & 0xFF),
    (uint8_t)out,
    flags,
    0x66, 0xBB
  };
  Serial.write(frame, sizeof(frame));
}

// ===== MP3 =====
void mp3Queue(uint8_t cmd, uint16_t param) {
  if (!USE_MP3 || mp3Count >= MP3_QUEUE_SIZE) {
    return;
  }
  byte i = (mp3Head + mp3Count) % MP3_QUEUE_SIZE;
  mp3Cmd[i] = cmd;
  mp3Param[i] = param;
  mp3Count++;
}

void mp3Play(uint16_t track) {
  mp3Queue(0x12, track);   // /mp3/NNNN.mp3 재생
}

void mp3SendOne() {
  if (!USE_MP3 || mp3Count == 0) {
    return;
  }

  uint8_t b[10] = {
    0x7E, 0xFF, 0x06, mp3Cmd[mp3Head], 0x00,
    (uint8_t)(mp3Param[mp3Head] >> 8),
    (uint8_t)(mp3Param[mp3Head] & 0xFF),
    0, 0, 0xEF
  };

  uint16_t sum = 0;
  for (byte i = 1; i <= 6; i++) {
    sum += b[i];
  }
  sum = (uint16_t)(0 - sum);
  b[7] = (uint8_t)(sum >> 8);
  b[8] = (uint8_t)(sum & 0xFF);

  mp3Serial.write(b, 10);

  mp3Head = (mp3Head + 1) % MP3_QUEUE_SIZE;
  mp3Count--;
}

// ===== 리셋 / 연결 =====
void safeReset() {
  neutral();
  steering.write(STEER_CENTER);

  digitalWrite(LEFT_LED, LOW);
  digitalWrite(RIGHT_LED, LOW);
  digitalWrite(BRAKE_LED, LOW);

  gear = 0;
  previousGear = 0;
  indicatorDirection = 0;
  outputPercent = 0;
  ready = false;
  releaseTiming = false;
  buttonsInitialized = false;
  reverseState = REV_IDLE;
  wasBlocked = false;
  cruiseOn = false;
  cruiseLevel = 0;
  cruiseStopping = false;
  autoMode = false;
  previousAutoMode = false;
  autoLevel = 0;
  autoSignSpeed = -1;
  mp3Count = 0;   // 끊긴 동안 쌓인 소리는 버림
  // 쓰다듬기 꼬리 흔들기는 연결과 상관없이 유지
}

void checkConnection() {
  if (!havePacket ||
      millis() - lastPacketTime > LINK_TIMEOUT_MS) {
    safeReset();
  }
}

void onReady() {
  if (!mp3VolumeSet) {
    mp3Queue(0x06, MP3_VOLUME);
    mp3VolumeSet = true;
  }
  mp3Play(TRACK_READY);
}

// ===== 후진 진입 시퀀스 =====
void runReverseArming(unsigned long now) {
  int armUs = ESC_NEUTRAL -
    (int)((long)REVERSE_SPAN_US * REVERSE_ARM_PERCENT / 100L);

  switch (reverseState) {
    case REV_IDLE:
      reverseState = REV_BRAKE;
      reverseStepTime = now;
      esc.writeMicroseconds(armUs);
      break;

    case REV_BRAKE:
      if (now - reverseStepTime >= REVERSE_BRAKE_MS) {
        reverseState = REV_PAUSE;
        reverseStepTime = now;
        neutral();
      } else {
        esc.writeMicroseconds(armUs);
      }
      break;

    case REV_PAUSE:
      neutral();
      if (now - reverseStepTime >= REVERSE_PAUSE_MS) {
        reverseState = REV_ARMED;
        forwardSinceReverse = false;
      }
      break;

    default:
      break;
  }
}

// ===== 조향 / 깜빡이 =====
void updateSteering(uint16_t raw) {
  long offset = (long)raw - 32768L;

  if (INDICATOR_REVERSED) {
    offset = -offset;
  }

  int oldDirection = indicatorDirection;

  if (offset < -5000L) {
    indicatorDirection = -1;
  } else if (offset > 5000L) {
    indicatorDirection = 1;
  } else {
    if (indicatorDirection == -1 && offset > -3000L) {
      indicatorDirection = 0;
    }

    if (indicatorDirection == 1 && offset < 3000L) {
      indicatorDirection = 0;
    }
  }

  if (indicatorDirection != oldDirection) {
    blinkStartTime = millis();
  }

  long value = STEER_REVERSED ? 65535L - raw : raw;

  steering.write((int)map(
    value, 0L, 65535L, STEER_MIN, STEER_MAX
  ));
}

void updateIndicators(unsigned long now) {
  bool phaseOn = true;

  if (USE_BLINK) {
    phaseOn = ((now - blinkStartTime) / BLINK_MS) % 2 == 0;
  }

  digitalWrite(
    LEFT_LED,
    (indicatorDirection == -1 && phaseOn) ? HIGH : LOW
  );

  digitalWrite(
    RIGHT_LED,
    (indicatorDirection == 1 && phaseOn) ? HIGH : LOW
  );
}

// ===== 꼬리 =====
int wagAngle(unsigned long now, unsigned long period) {
  unsigned long t = now % period;
  unsigned long half = period / 2;
  unsigned long pos = (t < half) ? t : (period - t);

  return TAIL_CENTER - TAIL_SWING +
    (int)((2L * TAIL_SWING * (long)pos) / (long)half);
}

void updateTail(unsigned long now) {
  if (!USE_TAIL) {
    return;
  }

  int angle = TAIL_CENTER;

  if (touchWagging && now - touchWagStart < touchWagDuration) {
    angle = wagAngle(now, TAIL_FAST_PERIOD_MS);
  } else {
    touchWagging = false;

    if (ready && outputPercent == 0) {
      angle = wagAngle(now, TAIL_SLOW_PERIOD_MS);
    }
  }

  if (angle != lastTailAngle) {
    tail.write(angle);
    lastTailAngle = angle;
  }
}

// ===== 터치 (쓰다듬기) =====
void updateTouch(unsigned long now) {
  if (!USE_TOUCH) {
    return;
  }

  if (now - lastTouchReadTime < TOUCH_READ_MS) {
    return;
  }
  lastTouchReadTime = now;

  bool touched = analogRead(TOUCH_PIN) > TOUCH_THRESHOLD;

  if (touched && !previousTouched &&
      now - lastTouchTime >= TOUCH_COOLDOWN_MS) {

    if (now - lastTouchTime <= PET_WINDOW_MS) {
      petCount++;
    } else {
      petCount = 1;
    }
    lastTouchTime = now;

    touchWagging = true;
    touchWagStart = now;

    if (petCount >= PET_COUNT_FOR_PURR) {
      touchWagDuration = PURR_WAG_MS;
      if (ready) {
        mp3Play(TRACK_PURR);
      }
      petCount = 0;
    } else {
      touchWagDuration = TOUCH_WAG_MS;
      if (ready) {
        mp3Play(random(2) == 0 ? TRACK_TOUCH : TRACK_MRRP);
      }
    }
  }

  previousTouched = touched;
}

// ===== 초음파 =====
int measureCm(byte trigPin, byte echoPin) {
  digitalWrite(trigPin, LOW);
  delayMicroseconds(2);
  digitalWrite(trigPin, HIGH);
  delayMicroseconds(10);
  digitalWrite(trigPin, LOW);

  unsigned long echo = pulseIn(echoPin, HIGH, US_TIMEOUT_US);
  return (echo == 0) ? -1 : (int)(echo / 58UL);
}

void updateUltrasonic(unsigned long now) {
  if (!USE_ULTRASONIC && !REAR_ENABLED) {
    return;
  }

  if (now - lastUsTime < US_INTERVAL_MS) {
    return;
  }
  lastUsTime = now;

  if (gear == -1 && REAR_ENABLED) {
    rearCm = measureCm(US2_TRIG, US2_ECHO);

    if (rearCm > 0 && rearCm <= REAR_STOP_CM) {
      rearNear = true;
    } else if (rearCm < 0 || rearCm >= REAR_CLEAR_CM) {
      rearNear = false;
    }

    frontCm = -1;
    frontNear = false;
  } else if (USE_ULTRASONIC) {
    frontCm = measureCm(US_TRIG, US_ECHO);

    if (frontCm > 0 && frontCm <= OBSTACLE_STOP_CM) {
      frontNear = true;
    } else if (frontCm < 0 || frontCm >= OBSTACLE_CLEAR_CM) {
      frontNear = false;
    }

    rearCm = -1;
    rearNear = false;
  } else {
    rearCm = -1;
    rearNear = false;
  }
}

unsigned long reverseBeepInterval() {
  if (!REAR_ENABLED || rearCm < 0 || rearCm >= REAR_BEEP_FAR_CM) {
    return REVERSE_BEEP_MS;
  }
  if (rearCm >= REAR_BEEP_MID_CM) {
    return REAR_BEEP_MID_MS;
  }
  if (rearCm >= REAR_BEEP_NEAR_CM) {
    return REAR_BEEP_NEAR_MS;
  }
  return REAR_BEEP_CLOSE_MS;
}

// ===== LCD (고양이 입모양 3종: 평소 살짝 웃음 / 터치 활짝 웃음 / 경적·장애물 화난 입) =====
void drawMouth(MouthState target) {
  if (!USE_LCD || !lcdAvailable || target == currentMouth) {
    return;
  }

  // 쓰기 직전 I2C 응답 확인 (불량 시 2ms 이내 즉시 중단 -> LINK_TIMEOUT 방지)
  Wire.clearWireTimeoutFlag();
  Wire.beginTransmission(0x27);
  if (Wire.endTransmission() != 0 || Wire.getWireTimeoutFlag()) {
    lcdAvailable = false;
    return;
  }

  uint8_t row0[16];
  uint8_t row1[16];
  for (byte i = 0; i < 16; i++) {
    row0[i] = ' ';
    row1[i] = ' ';
  }

  if (target == MOUTH_SMILE) {
    lcd.createChar(0, CH_SMILE_TL);
    lcd.createChar(1, CH_SMILE_TR);
    lcd.createChar(2, CH_SMILE_BL);
    lcd.createChar(3, CH_SMILE_MID);
    lcd.createChar(4, CH_SMILE_BR);

    row0[1] = 0;
    row0[14] = 1;
    row1[2] = 2;
    for (byte i = 3; i <= 12; i++) row1[i] = 3;
    row1[13] = 4;
  } else if (target == MOUTH_HAPPY) {
    lcd.createChar(0, CH_HAPPY_TL);
    lcd.createChar(1, CH_HAPPY_TOP);
    lcd.createChar(2, CH_HAPPY_TR);
    lcd.createChar(3, CH_HAPPY_BL);
    lcd.createChar(4, CH_HAPPY_BOT);
    lcd.createChar(5, CH_HAPPY_BR);

    row0[1] = 0;
    for (byte i = 2; i <= 13; i++) row0[i] = 1;
    row0[14] = 2;
    row1[2] = 3;
    for (byte i = 3; i <= 12; i++) row1[i] = 4;
    row1[13] = 5;
  } else if (target == MOUTH_ANGRY) {
    lcd.createChar(0, CH_ANGRY_TL);
    lcd.createChar(1, CH_ANGRY_TOP);
    lcd.createChar(2, CH_ANGRY_FANG_T);
    lcd.createChar(3, CH_ANGRY_TR);
    lcd.createChar(4, CH_ANGRY_BL);
    lcd.createChar(5, CH_ANGRY_FANG_B);
    lcd.createChar(6, CH_ANGRY_BR);

    row0[2] = 0;
    for (byte i = 3; i <= 12; i++) row0[i] = 1;
    row0[4] = 2;
    row0[11] = 2;
    row0[13] = 3;

    row1[1] = 4;
    row1[4] = 5;
    row1[11] = 5;
    row1[14] = 6;
  }

  lcd.setCursor(0, 0);
  for (byte i = 0; i < 16; i++) lcd.write(row0[i]);
  if (Wire.getWireTimeoutFlag()) {
    lcdAvailable = false;
    return;
  }

  lcd.setCursor(0, 1);
  for (byte i = 0; i < 16; i++) lcd.write(row1[i]);
  if (Wire.getWireTimeoutFlag()) {
    lcdAvailable = false;
    return;
  }

  currentMouth = target;
}

bool initLcdSafe() {
  recoverI2cBus();
  Wire.begin();
  Wire.setWireTimeout(15000, true);
  Wire.clearWireTimeoutFlag();
  Wire.beginTransmission(0x27);
  if (Wire.endTransmission() != 0 || Wire.getWireTimeoutFlag()) {
    lcdAvailable = false;
    return false;
  }
  lcdAvailable = true;
  lcd.init();
  Wire.setWireTimeout(15000, true);
  lcd.backlight();
  lcd.clear();
  currentMouth = MOUTH_NONE;
  drawMouth(MOUTH_SMILE);
  return lcdAvailable;
}

void updateLcd(unsigned long now) {
  // 별도 우노 LCD용 표정 신호 출력 (Active-LOW: 우노 D2=활짝 웃음, D3=화난 입)
  bool angry = (now < hornFaceUntil) || wasBlocked;
  bool happy = !angry && touchWagging;
  digitalWrite(LCD_HAPPY_PIN, happy ? LOW : HIGH);
  digitalWrite(LCD_ANGRY_PIN, angry ? LOW : HIGH);

  if (!USE_LCD) {
    return;
  }

  if (!lcdAvailable) {
    // 연결 복구 시 자동 재초기화 (2초 간격)
    if (now - lastLcdRetryTime >= 2000UL) {
      lastLcdRetryTime = now;
      initLcdSafe();
    }
    return;
  }

  if (now - lastLcdTime < 60) {
    return;
  }
  lastLcdTime = now;

  MouthState target = MOUTH_SMILE;
  if (now < hornFaceUntil || wasBlocked) {
    target = MOUTH_ANGRY;
  } else if (touchWagging) {
    target = MOUTH_HAPPY;
  }

  drawMouth(target);
}

// ===== 자율주행 구동 제어 =====
void applyAutoControls(
  unsigned long now,
  unsigned long dt,
  uint16_t rawAccel,
  bool brakePressed,
  bool autoReverse,
  uint16_t rawPov
) {
  cruiseOn = false;
  cruiseLevel = 0;
  cruiseStopping = false;

  // 표지판 숫자 (LCD 표시용)
  if (rawPov != 0xFFFF && rawPov <= 999) {
    autoSignSpeed = (int)rawPov;
  } else {
    autoSignSpeed = -1;
  }

  // 초음파 방향 맞추기 (후진 탈출 시 뒤, 그 외엔 앞)
  gear = autoReverse ? -1 : 1;

  if (gear != -1) {
    reverseState = REV_IDLE;
  } else {
    if (previousGear != -1 ||
        now - lastReverseBeepTime >= reverseBeepInterval()) {
      mp3Play(TRACK_REVERSE);
      lastReverseBeepTime = now;
    }
  }
  previousGear = gear;

  bool blockForward = OBSTACLE_STOP && USE_ULTRASONIC &&
    frontNear && !autoReverse;
  bool blockReverse = REAR_STOP && REAR_ENABLED &&
    rearNear && autoReverse;
  bool blocked = blockForward || blockReverse;

  if (blocked && !wasBlocked) {
    mp3Play(TRACK_OBSTACLE);
  }
  wasBlocked = blocked;

  if (brakePressed || blocked) {
    if (reverseState != REV_ARMED) {
      reverseState = REV_IDLE;
    }
    autoLevel = 0;
    digitalWrite(BRAKE_LED, HIGH);
    neutral();
    outputPercent = 0;
    return;
  }

  digitalWrite(BRAKE_LED, LOW);

  // 목표 출력: rawAccel (0~65535) -> 0~1000 (0.0%~100.0%)
  long target = map((long)rawAccel, 0L, 65535L, 0L, 1000L);
  target = constrain(target, 0L, (long)AUTO_MAX_PERCENT * 10L);

  if (autoReverse) {
    autoLevel = 0;
    if (REVERSE_NEEDS_ARMING && reverseState != REV_ARMED) {
      if (!forwardSinceReverse) {
        reverseState = REV_ARMED;
      } else {
        if (target > 0 || reverseState != REV_IDLE) {
          runReverseArming(now);
        } else {
          neutral();
        }
        outputPercent = 0;
        return;
      }
    }

    if (target < (long)REVERSE_MIN_PERCENT * 10L) {
      neutral();
      outputPercent = 0;
      return;
    }

    long revLevel = constrain(
      target,
      (long)REVERSE_MIN_PERCENT * 10L,
      (long)REVERSE_MAX_PERCENT * 10L
    );
    int escUs = ESC_NEUTRAL - (int)(revLevel * REVERSE_SPAN_US / 1000L);
    escUs = constrain(escUs, ESC_NEUTRAL - REVERSE_SPAN_US, ESC_NEUTRAL);
    esc.writeMicroseconds(escUs);
    outputPercent = -(int)(revLevel / 10L);
    return;
  }

  // 전진: 가속은 부드럽게 램프, 감속은 즉시 반응
  if (autoLevel < target) {
    long step = AUTO_RAMP_PER_SEC * (long)dt / 1000L;
    if (step < 1) step = 1;
    autoLevel += step;
    if (autoLevel > target) autoLevel = target;
  } else {
    autoLevel = target;
  }

  if (autoLevel < (long)AUTO_MIN_PERCENT * 10L) {
    digitalWrite(BRAKE_LED, (target == 0) ? HIGH : LOW);
    neutral();
    outputPercent = 0;
    return;
  }

  int escUs = ESC_NEUTRAL + (int)(autoLevel * FORWARD_SPAN_US / 1000L);
  escUs = constrain(escUs, ESC_NEUTRAL, ESC_NEUTRAL + FORWARD_SPAN_US);
  esc.writeMicroseconds(escUs);
  outputPercent = (int)(autoLevel / 10L);
  forwardSinceReverse = true;
}

// ===== 주행 제어 =====
void applyControls(
  uint16_t rawSteer,
  uint16_t rawBrake,
  uint16_t rawAccel,
  uint16_t buttons,
  uint16_t rawPov
) {
  unsigned long now = millis();

  unsigned long dt = now - lastControlTime;
  lastControlTime = now;

  if (now - bootTime < START_WAIT_MS) {
    safeReset();
    return;
  }

  updateSteering(rawSteer);

  uint16_t accelerator =
    normalizePedal(rawAccel, ACCEL_REVERSED);

  uint16_t brake =
    normalizePedal(rawBrake, BRAKE_REVERSED);

  bool brakePressed = brake > BRAKE_THRESHOLD;

  bool reqAuto = (buttons & AUTO_MODE_MASK) != 0;
  bool reqAutoRev = (buttons & AUTO_REV_MASK) != 0;

  bool up = pressed(buttons, UP_BUTTON);
  bool down = pressed(buttons, DOWN_BUTTON);
  bool cruiseButton = pressed(buttons, CRUISE_BUTTON);
  bool hornButton = pressed(buttons, HORN_BUTTON);
  bool upEdge = false;
  bool downEdge = false;
  bool cruiseEdge = false;
  bool hornEdge = false;

  if (!buttonsInitialized) {
    previousUp = up;
    previousDown = down;
    previousCruiseButton = cruiseButton;
    previousHornButton = hornButton;
    buttonsInitialized = true;
  } else {
    upEdge = up && !previousUp;
    downEdge = down && !previousDown;
    cruiseEdge = cruiseButton && !previousCruiseButton;
    hornEdge = hornButton && !previousHornButton;

    previousUp = up;
    previousDown = down;
    previousCruiseButton = cruiseButton;
    previousHornButton = hornButton;
  }

  // 시작/재연결 때만 두 페달을 놓고 0.5초 대기
  if (!ready) {
    autoMode = false;
    previousAutoMode = false;
    neutral();
    gear = 0;
    outputPercent = 0;
    digitalWrite(BRAKE_LED, brakePressed ? HIGH : LOW);

    if (accelerator <= PEDAL_DEADZONE &&
        brake <= PEDAL_DEADZONE) {
      if (!releaseTiming) {
        releaseTiming = true;
        releaseStartTime = now;
      }

      if (now - releaseStartTime >= RELEASE_HOLD_MS) {
        ready = true;
        lastShiftTime = now;
        onReady();
      }
    } else {
      releaseTiming = false;
    }

    return;
  }

  // 경적은 수동/자율 모두 동작
  if (USE_HORN && hornEdge) {
    mp3Play(TRACK_HORN);
    hornFaceUntil = now + HORN_FACE_MS;
  }

  // 자율주행 모드 진입/해제 처리
  autoMode = reqAuto;
  if (autoMode != previousAutoMode) {
    if (autoMode) {
      autoLevel = (outputPercent > 0) ? (long)outputPercent * 10L : 0;
      mp3Play(TRACK_CRUISE_ON);
    } else {
      autoLevel = 0;
      autoSignSpeed = -1;
      gear = 0;  // 수동 복귀 시 안전하게 중립(N)으로 시작
      neutral();
      outputPercent = 0;
      mp3Play(TRACK_CRUISE_OFF);
    }
    previousAutoMode = autoMode;
  }

  if (autoMode) {
    applyAutoControls(now, dt, rawAccel, brakePressed, reqAutoRev, rawPov);
    return;
  }

  // ===== 이하 기존 수동 주행 로직 (100% 유지) =====

  // 클러치 조건 없이 패들로 한 단씩 변속
  // R <-> N <-> 1 <-> 2 <-> 3
  if (now - lastShiftTime >= SHIFT_GAP_MS) {
    if (upEdge && !down) {
      if (gear < 3) {
        gear++;
      }
      lastShiftTime = now;
    } else if (downEdge && !up) {
      if (gear > -1) {
        gear--;
      }
      lastShiftTime = now;
    }
  }

  // 크루즈 켜기/끄기 (켜는 건 전진 기어에서만)
  if (USE_CRUISE && cruiseEdge) {
    if (cruiseOn) {
      cruiseOn = false;
      cruiseStopping = false;
      mp3Play(TRACK_CRUISE_OFF);
    } else if (gear >= 1) {
      cruiseOn = true;
      if (outputPercent > 0) {
        cruiseSetLevel = outputPercent * 10L;
        cruiseLevel = cruiseSetLevel;
      } else {
        cruiseSetLevel = GEAR_MIN_PERCENT[gear - 1] * 10L;
        cruiseLevel = 0;
      }
      mp3Play(TRACK_CRUISE_ON);
    }
  }

  if (gear != -1) {
    reverseState = REV_IDLE;
  }

  if (gear == -1) {
    if (previousGear != -1 ||
        now - lastReverseBeepTime >= reverseBeepInterval()) {
      mp3Play(TRACK_REVERSE);
      lastReverseBeepTime = now;
    }
  }
  previousGear = gear;

  bool blockForward = OBSTACLE_STOP && USE_ULTRASONIC &&
    frontNear && gear >= 1;

  bool blockReverse = REAR_STOP && REAR_ENABLED &&
    rearNear && gear == -1;

  bool blocked = blockForward || blockReverse;

  if (blocked && !wasBlocked) {
    mp3Play(TRACK_OBSTACLE);
  }
  wasBlocked = blocked;

  if (brakePressed || gear == 0 || blocked) {
    if (reverseState != REV_ARMED) {
      reverseState = REV_IDLE;
    }
    cruiseLevel = 0;
    cruiseStopping = false;

    digitalWrite(
      BRAKE_LED,
      (brakePressed || blocked) ? HIGH : LOW
    );
    neutral();
    outputPercent = 0;
    return;
  }

  digitalWrite(BRAKE_LED, LOW);

  long pedalLevel = 0;

  if (accelerator > PEDAL_DEADZONE) {
    pedalLevel = map(
      (long)accelerator,
      (long)PEDAL_DEADZONE, 65535L,
      0L, 1000L
    );
  }

  long outputLevel;
  int escUs;

  if (gear == -1) {
    cruiseLevel = 0;
    cruiseStopping = false;

    if (REVERSE_NEEDS_ARMING && reverseState != REV_ARMED) {
      if (!forwardSinceReverse) {
        reverseState = REV_ARMED;
      } else {
        if (pedalLevel > 0 || reverseState != REV_IDLE) {
          runReverseArming(now);
        } else {
          neutral();
        }
        outputPercent = 0;
        return;
      }
    }

    if (pedalLevel == 0) {
      neutral();
      outputPercent = 0;
      return;
    }

    long reverseMin = REVERSE_MIN_PERCENT * 10L;
    long reverseMax = REVERSE_MAX_PERCENT * 10L;

    outputLevel = reverseMin +
      pedalLevel * (reverseMax - reverseMin) / 1000L;

    escUs = ESC_NEUTRAL -
      (int)(outputLevel * REVERSE_SPAN_US / 1000L);

    outputPercent = -(int)(outputLevel / 10L);
  } else {
    byte index = gear - 1;

    long minimumLevel = GEAR_MIN_PERCENT[index] * 10L;
    long maximumLevel = GEAR_MAX_PERCENT[index] * 10L;

    long normalLevel = minimumLevel +
      pedalLevel * (maximumLevel - minimumLevel) / 1000L;

    if (USE_CRUISE && cruiseOn) {
      long target = cruiseSetLevel;
      if (target > maximumLevel) {
        target = maximumLevel;
      }

      if (frontCm > 0) {
        if (frontCm <= CRUISE_STOP_CM) {
          target = 0;
        } else if (frontCm < CRUISE_FOLLOW_CM) {
          target = target * (frontCm - CRUISE_STOP_CM) /
            (CRUISE_FOLLOW_CM - CRUISE_STOP_CM);
        }
      }

      if (cruiseLevel < target) {
        long step = CRUISE_RAMP_PER_SEC * (long)dt / 1000L;
        if (step < 1) {
          step = 1;
        }
        cruiseLevel += step;
        if (cruiseLevel > target) {
          cruiseLevel = target;
        }
      } else {
        cruiseLevel = target;
      }

      if (pedalLevel > 0 && normalLevel > cruiseLevel) {
        outputLevel = normalLevel;
        cruiseStopping = false;
      } else {
        outputLevel = cruiseLevel;
        cruiseStopping = outputLevel < CRUISE_MIN_LEVEL;
      }

      if (cruiseStopping) {
        digitalWrite(BRAKE_LED, HIGH);
        neutral();
        outputPercent = 0;
        return;
      }
    } else {
      outputLevel = normalLevel;
    }

    escUs = ESC_NEUTRAL +
      (int)(outputLevel * FORWARD_SPAN_US / 1000L);

    outputPercent = (int)(outputLevel / 10L);

    forwardSinceReverse = true;
  }

  escUs = constrain(
    escUs,
    ESC_NEUTRAL - REVERSE_SPAN_US,
    ESC_NEUTRAL + FORWARD_SPAN_US
  );

  esc.writeMicroseconds(escUs);
}

// ===== 패킷 수신 =====
void receiveByte(uint8_t value) {
  unsigned long now = millis();

  if (packetCount > 0 &&
      now - lastByteTime > BYTE_TIMEOUT_MS) {
    packetCount = 0;
  }

  lastByteTime = now;
  packet[packetCount++] = value;

  if (packetCount < PACKET_SIZE) {
    return;
  }

  bool valid =
    packet[0] == 0xAA &&
    packet[1] == 0x55 &&
    packet[12] == 0x55 &&
    packet[13] == 0xAA;

  if (valid) {
    if (!havePacket ||
        now - lastPacketTime > LINK_TIMEOUT_MS) {
      safeReset();
    }

    lastPacketTime = now;
    havePacket = true;

    applyControls(
      readUint16LE(&packet[2]),
      readUint16LE(&packet[4]),
      readUint16LE(&packet[6]),
      readUint16LE(&packet[8]),
      readUint16LE(&packet[10])
    );

    Serial.write(packet, PACKET_SIZE);
    sendTelemetry(now);
    packetCount = 0;

    // 다음 패킷이 오기 전 빈 시간에 MP3 명령 1개 전송
    mp3SendOne();
  } else {
    for (byte i = 1; i < PACKET_SIZE; i++) {
      packet[i - 1] = packet[i];
    }

    packetCount = PACKET_SIZE - 1;
  }
}

// ===== 시작 =====
void setup() {
  Serial.begin(115200);

  randomSeed(analogRead(RANDOM_SEED_PIN));

  pinMode(LEFT_LED, OUTPUT);
  pinMode(RIGHT_LED, OUTPUT);
  pinMode(BRAKE_LED, OUTPUT);
  pinMode(LCD_HAPPY_PIN, OUTPUT);
  pinMode(LCD_ANGRY_PIN, OUTPUT);
  digitalWrite(LCD_HAPPY_PIN, HIGH);
  digitalWrite(LCD_ANGRY_PIN, HIGH);

  esc.writeMicroseconds(ESC_NEUTRAL);
  esc.attach(ESC_PIN, 1000, 2000);

  steering.write(STEER_CENTER);
  steering.attach(SERVO_PIN);

  if (USE_ULTRASONIC) {
    pinMode(US_TRIG, OUTPUT);
    pinMode(US_ECHO, INPUT);
    digitalWrite(US_TRIG, LOW);
  }

  if (REAR_ENABLED) {
    pinMode(US2_TRIG, OUTPUT);
    pinMode(US2_ECHO, INPUT);
    digitalWrite(US2_TRIG, LOW);
  }

  if (USE_TAIL) {
    tail.write(TAIL_CENTER);
    tail.attach(TAIL_PIN);
    lastTailAngle = TAIL_CENTER;
  }

  if (USE_MP3) {
    mp3Serial.begin(9600);
    mp3Serial.stopListening();
  }

  if (USE_LCD) {
    delay(60);
    initLcdSafe();
  }

  safeReset();
  bootTime = millis();
  lastControlTime = bootTime;
}

void loop() {
  checkConnection();

  for (byte i = 0; i < 32 && Serial.available() > 0; i++) {
    receiveByte((uint8_t)Serial.read());
  }

  unsigned long now = millis();

  updateIndicators(now);
  updateTail(now);
  updateTouch(now);
  updateUltrasonic(now);
  updateLcd(now);
}
