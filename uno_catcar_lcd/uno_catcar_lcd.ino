/*
 * CatCar 전면 16x2 I2C LCD 고양이 입모양 전용 스케치 (Arduino Uno)
 *
 * 배선:
 *   - LCD VCC -> Uno 5V
 *   - LCD GND -> Uno GND
 *   - LCD SDA -> Uno A4
 *   - LCD SCL -> Uno A5
 *
 * 선택 배선 (나노와 표정 연동 — 안 꽂아도 평소 살짝 웃음 정상 표시):
 *   - Uno GND <-> Nano GND (이미 공통 GND면 생략 가능)
 *   - Uno D2  <- Nano D8  (LOW = 터치/쓰다듬기 활짝 웃음)
 *   - Uno D3  <- Nano D9  (LOW = 경적/장애물 송곳니 화난 입)
 *   * D2나 D3를 GND에 살짝 대보면 바로 표정 전환 테스트 가능!
 */

#include <Wire.h>
#include <LiquidCrystal_I2C.h>

const byte PIN_HAPPY = 2;   // LOW일 때 활짝 웃음 (Nano D8 연결)
const byte PIN_ANGRY = 3;   // LOW일 때 화난 입 (Nano D9 연결)

enum MouthState { MOUTH_NONE, MOUTH_SMILE, MOUTH_HAPPY, MOUTH_ANGRY };
MouthState currentMouth = MOUTH_NONE;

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

// 2) 터치(쓰다듬기) · 활짝 웃음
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

LiquidCrystal_I2C* lcd = nullptr;
uint8_t lcdAddr = 0x27;

uint8_t detectLcdAddress() {
  Wire.begin();
  Wire.setWireTimeout(25000, true);
  const uint8_t candidates[2] = {0x27, 0x3F};
  for (byte i = 0; i < 2; i++) {
    Wire.clearWireTimeoutFlag();
    Wire.beginTransmission(candidates[i]);
    if (Wire.endTransmission() == 0 && !Wire.getWireTimeoutFlag()) {
      return candidates[i];
    }
  }
  return 0x27;
}

void drawMouth(MouthState target) {
  if (!lcd || target == currentMouth) {
    return;
  }

  uint8_t row0[16];
  uint8_t row1[16];
  for (byte i = 0; i < 16; i++) {
    row0[i] = ' ';
    row1[i] = ' ';
  }

  if (target == MOUTH_SMILE) {
    lcd->createChar(0, CH_SMILE_TL);
    lcd->createChar(1, CH_SMILE_TR);
    lcd->createChar(2, CH_SMILE_BL);
    lcd->createChar(3, CH_SMILE_MID);
    lcd->createChar(4, CH_SMILE_BR);

    row0[1] = 0;
    row0[14] = 1;
    row1[2] = 2;
    for (byte i = 3; i <= 12; i++) row1[i] = 3;
    row1[13] = 4;
  } else if (target == MOUTH_HAPPY) {
    lcd->createChar(0, CH_HAPPY_TL);
    lcd->createChar(1, CH_HAPPY_TOP);
    lcd->createChar(2, CH_HAPPY_TR);
    lcd->createChar(3, CH_HAPPY_BL);
    lcd->createChar(4, CH_HAPPY_BOT);
    lcd->createChar(5, CH_HAPPY_BR);

    row0[1] = 0;
    for (byte i = 2; i <= 13; i++) row0[i] = 1;
    row0[14] = 2;
    row1[2] = 3;
    for (byte i = 3; i <= 12; i++) row1[i] = 4;
    row1[13] = 5;
  } else if (target == MOUTH_ANGRY) {
    lcd->createChar(0, CH_ANGRY_TL);
    lcd->createChar(1, CH_ANGRY_TOP);
    lcd->createChar(2, CH_ANGRY_FANG_T);
    lcd->createChar(3, CH_ANGRY_TR);
    lcd->createChar(4, CH_ANGRY_BL);
    lcd->createChar(5, CH_ANGRY_FANG_B);
    lcd->createChar(6, CH_ANGRY_BR);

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

  lcd->setCursor(0, 0);
  for (byte i = 0; i < 16; i++) lcd->write(row0[i]);

  lcd->setCursor(0, 1);
  for (byte i = 0; i < 16; i++) lcd->write(row1[i]);

  currentMouth = target;
}

void setup() {
  pinMode(PIN_HAPPY, INPUT_PULLUP);
  pinMode(PIN_ANGRY, INPUT_PULLUP);

  delay(60);
  lcdAddr = detectLcdAddress();
  lcd = new LiquidCrystal_I2C(lcdAddr, 16, 2);
  lcd->init();
  lcd->backlight();
  lcd->clear();

  drawMouth(MOUTH_SMILE);
}

void loop() {
  bool angry = (digitalRead(PIN_ANGRY) == LOW);
  bool happy = (digitalRead(PIN_HAPPY) == LOW);

  MouthState target = MOUTH_SMILE;
  if (angry) {
    target = MOUTH_ANGRY;
  } else if (happy) {
    target = MOUTH_HAPPY;
  }

  drawMouth(target);
  delay(20);
}
