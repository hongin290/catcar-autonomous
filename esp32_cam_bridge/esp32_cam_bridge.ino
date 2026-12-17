/*
 * CatCar ESP32-CAM Wi-Fi AP + MJPEG Camera + UDP<->UART Bridge
 *
 * Hardware (perfboard_layout.html — AI-Thinker ESP32-CAM on Aux Board):
 *   - Power : 5V-A (from Uno #1 via J16 -> J14 -> J14-B) + C4 100uF
 *   - UART0 : U0T (GPIO1) -> Nano RX0 (direct)
 *             U0R (GPIO3) <- 1k/2k divider <- Nano TX1
 *   - Flash : J-UP + J-BOOT (IO0-GND) -> detach J14-B before uploading!
 *
 * IMPORTANT:
 *   Do NOT use Serial.println() for debug logs! Hardware Serial (GPIO1/GPIO3)
 *   is wired directly to Arduino Nano RX0/TX1 for binary 14-byte T98 packets
 *   and 10-byte Nano telemetry packets.
 *
 * Network:
 *   - Wi-Fi SoftAP : SSID "CatCar-ESP32", PW "catcar1234", IP 192.168.4.1
 *   - MJPEG Stream : http://192.168.4.1:81/stream
 *   - Snapshot     : http://192.168.4.1/capture
 *   - Config/LED   : http://192.168.4.1/config?res=vga&q=14&led=0
 *   - Status JSON  : http://192.168.4.1/status
 *   - Control UDP  : 192.168.4.1:4210
 *       RX (Mac -> ESP -> Nano): 14-byte T98 frame (AA 55 ... 55 AA)
 *       TX (Nano -> ESP -> Mac): 10-byte Telemetry frame (BB 66 ... 66 BB)
 *
 * Arduino IDE Board Settings:
 *   - Board: "AI Thinker ESP32-CAM" (esp32 by Espressif Systems)
 *   - Partition Scheme: "Huge APP (3MB No OTA/1MB SPIFFS)"
 */

#include <Arduino.h>
#include <WiFi.h>
#include <WiFiUdp.h>
#include "esp_camera.h"
#include "esp_http_server.h"
#include "esp_timer.h"
#include "esp_wifi.h"
#include "soc/soc.h"
#include "soc/rtc_cntl_reg.h"

// ===== Wi-Fi SoftAP Settings =====
static const char* AP_SSID = "CatCar-ESP32";
static const char* AP_PASS = nullptr;        // 비밀번호 없음 (개방형 AP)
static const uint8_t AP_CHANNEL = 6;         // 처음 가장 안정적이었던 채널 6
static const uint16_t UDP_PORT = 4210;

// ===== Camera Pins (AI-Thinker ESP32-CAM) =====
#define PWDN_GPIO_NUM     32
#define RESET_GPIO_NUM    -1
#define XCLK_GPIO_NUM      0
#define SIOD_GPIO_NUM     26
#define SIOC_GPIO_NUM     27

#define Y9_GPIO_NUM       35
#define Y8_GPIO_NUM       34
#define Y7_GPIO_NUM       39
#define Y6_GPIO_NUM       36
#define Y5_GPIO_NUM       21
#define Y4_GPIO_NUM       19
#define Y3_GPIO_NUM       18
#define Y2_GPIO_NUM        5
#define VSYNC_GPIO_NUM    25
#define HREF_GPIO_NUM     23
#define PCLK_GPIO_NUM     22

#define FLASH_LED_PIN      4   // High-power white LED (active HIGH)
#define STATUS_LED_PIN    33   // Small red LED on back (active LOW)

// ===== Binary Protocol Constants =====
static const size_t CTRL_PACKET_SIZE = 14;  // AA 55 + 10B + 55 AA
static const size_t TELEM_PACKET_SIZE = 10; // BB 66 + 6B  + 66 BB
static const uint32_t UART_BAUD = 115200;

// ===== Globals =====
WiFiUDP udp;
IPAddress lastClientIp(0, 0, 0, 0);
uint16_t lastClientPort = 0;
bool hasClient = false;

volatile uint32_t udpRxCount = 0;
volatile uint32_t telemTxCount = 0;
volatile uint32_t lastUdpMs = 0;
bool flashLedOn = false;

// Nano -> ESP telemetry parser buffer
uint8_t telemBuf[TELEM_PACKET_SIZE];
size_t telemIdx = 0;
uint32_t lastTelemByteMs = 0;

// HTTP server handles
httpd_handle_t controlHttpd = nullptr;
httpd_handle_t streamHttpd = nullptr;

// ===== MJPEG Constants =====
#define PART_BOUNDARY "123456789000000000000987654321"
static const char* STREAM_CONTENT_TYPE =
    "multipart/x-mixed-replace;boundary=" PART_BOUNDARY;
static const char* STREAM_BOUNDARY = "\r\n--" PART_BOUNDARY "\r\n";
static const char* STREAM_PART =
    "Content-Type: image/jpeg\r\nContent-Length: %u\r\n\r\n";

// ===== Helpers =====
static inline bool isValidCtrlPacket(const uint8_t* p) {
  return p[0] == 0xAA && p[1] == 0x55 && p[12] == 0x55 && p[13] == 0xAA;
}

static inline bool isValidTelemPacket(const uint8_t* p) {
  return p[0] == 0xBB && p[1] == 0x66 && p[8] == 0x66 && p[9] == 0xBB;
}

static void setFlashLed(bool on) {
  flashLedOn = on;
  digitalWrite(FLASH_LED_PIN, on ? HIGH : LOW);
}

// ===== HTTP Handlers =====
static esp_err_t streamHandler(httpd_req_t* req) {
  camera_fb_t* fb = nullptr;
  esp_err_t res = ESP_OK;
  char partBuf[64];

  res = httpd_resp_set_type(req, STREAM_CONTENT_TYPE);
  if (res != ESP_OK) return res;

  httpd_resp_set_hdr(req, "Access-Control-Allow-Origin", "*");
  httpd_resp_set_hdr(req, "X-Framerate", "30");

  while (true) {
    int64_t frameStart = esp_timer_get_time();

    fb = esp_camera_fb_get();
    if (!fb) {
      vTaskDelay(pdMS_TO_TICKS(20));
      continue;
    }

    size_t hlen = snprintf(partBuf, sizeof(partBuf), STREAM_PART, fb->len);

    res = httpd_resp_send_chunk(req, STREAM_BOUNDARY, strlen(STREAM_BOUNDARY));
    if (res == ESP_OK) {
      res = httpd_resp_send_chunk(req, partBuf, hlen);
    }
    if (res == ESP_OK) {
      res = httpd_resp_send_chunk(req, (const char*)fb->buf, fb->len);
    }

    esp_camera_fb_return(fb);
    fb = nullptr;

    if (res != ESP_OK) {
      break;
    }

    // Pace to a rock-solid ~15 FPS (66ms/frame) so TCP/LWIP never overflows on congested 2.4GHz Wi-Fi
    int64_t elapsedMs = (esp_timer_get_time() - frameStart) / 1000;
    int64_t waitMs = 66 - elapsedMs;
    vTaskDelay(pdMS_TO_TICKS(waitMs > 10 ? waitMs : 10));
  }

  return res;
}

static esp_err_t captureHandler(httpd_req_t* req) {
  camera_fb_t* fb = esp_camera_fb_get();
  if (!fb) {
    httpd_resp_send_500(req);
    return ESP_FAIL;
  }

  httpd_resp_set_type(req, "image/jpeg");
  httpd_resp_set_hdr(req, "Access-Control-Allow-Origin", "*");
  esp_err_t res = httpd_resp_send(req, (const char*)fb->buf, fb->len);
  esp_camera_fb_return(fb);
  return res;
}

static esp_err_t statusHandler(httpd_req_t* req) {
  char json[256];
  int len = snprintf(
      json, sizeof(json),
      "{\"ok\":true,\"ip\":\"%s\",\"stations\":%d,\"udp_rx\":%lu,"
      "\"telem_tx\":%lu,\"led\":%s,\"uptime_ms\":%lu}",
      WiFi.softAPIP().toString().c_str(),
      WiFi.softAPgetStationNum(),
      (unsigned long)udpRxCount,
      (unsigned long)telemTxCount,
      flashLedOn ? "true" : "false",
      (unsigned long)millis());
  httpd_resp_set_type(req, "application/json");
  httpd_resp_set_hdr(req, "Access-Control-Allow-Origin", "*");
  return httpd_resp_send(req, json, len);
}

static esp_err_t configHandler(httpd_req_t* req) {
  char query[128] = {0};
  if (httpd_req_get_url_query_str(req, query, sizeof(query)) == ESP_OK) {
    char val[32];
    sensor_t* s = esp_camera_sensor_get();

    if (httpd_query_key_value(query, "led", val, sizeof(val)) == ESP_OK) {
      setFlashLed(atoi(val) != 0);
    }
    if (s && httpd_query_key_value(query, "q", val, sizeof(val)) == ESP_OK) {
      int q = constrain(atoi(val), 10, 40);
      s->set_quality(s, q);
    }
    if (s && httpd_query_key_value(query, "res", val, sizeof(val)) == ESP_OK) {
      if (strcmp(val, "qvga") == 0) {
        s->set_framesize(s, FRAMESIZE_QVGA);
      } else if (strcmp(val, "cif") == 0) {
        s->set_framesize(s, FRAMESIZE_CIF);
      } else if (strcmp(val, "vga") == 0) {
        s->set_framesize(s, FRAMESIZE_VGA);
      } else if (strcmp(val, "hvga") == 0) {
        s->set_framesize(s, FRAMESIZE_HVGA);
      }
    }
    if (s && httpd_query_key_value(query, "vflip", val, sizeof(val)) == ESP_OK) {
      s->set_vflip(s, atoi(val) != 0 ? 1 : 0);
    }
    if (s && httpd_query_key_value(query, "hmirror", val, sizeof(val)) == ESP_OK) {
      s->set_hmirror(s, atoi(val) != 0 ? 1 : 0);
    }
  }

  return statusHandler(req);
}

static bool startHttpServers() {
  httpd_config_t cfg = HTTPD_DEFAULT_CONFIG();
  cfg.server_port = 80;
  cfg.ctrl_port = 32768;
  cfg.core_id = 0;  // Run HTTP on Core 0 so Core 1 stays dedicated to UDP<->UART

  httpd_uri_t statusUri  = { "/status",  HTTP_GET, statusHandler,  nullptr };
  httpd_uri_t captureUri = { "/capture", HTTP_GET, captureHandler, nullptr };
  httpd_uri_t configUri  = { "/config",  HTTP_GET, configHandler,  nullptr };

  if (httpd_start(&controlHttpd, &cfg) == ESP_OK) {
    httpd_register_uri_handler(controlHttpd, &statusUri);
    httpd_register_uri_handler(controlHttpd, &captureUri);
    httpd_register_uri_handler(controlHttpd, &configUri);
  }

  httpd_config_t streamCfg = HTTPD_DEFAULT_CONFIG();
  streamCfg.server_port = 81;
  streamCfg.ctrl_port = 32769;
  streamCfg.core_id = 0;
  streamCfg.send_wait_timeout = 4;
  streamCfg.recv_wait_timeout = 4;
  streamCfg.lru_purge_enable = true;

  httpd_uri_t streamUri = { "/stream", HTTP_GET, streamHandler, nullptr };
  if (httpd_start(&streamHttpd, &streamCfg) == ESP_OK) {
    httpd_register_uri_handler(streamHttpd, &streamUri);
    return true;
  }
  return false;
}

static bool initCamera() {
  camera_config_t config;
  config.ledc_channel = LEDC_CHANNEL_0;
  config.ledc_timer = LEDC_TIMER_0;
  config.pin_d0 = Y2_GPIO_NUM;
  config.pin_d1 = Y3_GPIO_NUM;
  config.pin_d2 = Y4_GPIO_NUM;
  config.pin_d3 = Y5_GPIO_NUM;
  config.pin_d4 = Y6_GPIO_NUM;
  config.pin_d5 = Y7_GPIO_NUM;
  config.pin_d6 = Y8_GPIO_NUM;
  config.pin_d7 = Y9_GPIO_NUM;
  config.pin_xclk = XCLK_GPIO_NUM;
  config.pin_pclk = PCLK_GPIO_NUM;
  config.pin_vsync = VSYNC_GPIO_NUM;
  config.pin_href = HREF_GPIO_NUM;
  config.pin_sccb_sda = SIOD_GPIO_NUM;
  config.pin_sccb_scl = SIOC_GPIO_NUM;
  config.pin_pwdn = PWDN_GPIO_NUM;
  config.pin_reset = RESET_GPIO_NUM;
  // 10MHz XCLK reduces RF interference with the PCB Wi-Fi antenna on AI-Thinker ESP32-CAM
  config.xclk_freq_hz = 10000000;
  config.pixel_format = PIXFORMAT_JPEG;

  if (psramFound()) {
    // CIF (400x296) @ q=20 -> ~8-11KB/frame (~1 Mbps at 15 FPS): rock-solid even in 34-AP Wi-Fi rooms
    config.frame_size = FRAMESIZE_CIF;
    config.jpeg_quality = 20;
    config.fb_count = 2;
    config.fb_location = CAMERA_FB_IN_PSRAM;
    config.grab_mode = CAMERA_GRAB_LATEST;
  } else {
    config.frame_size = FRAMESIZE_QVGA;
    config.jpeg_quality = 20;
    config.fb_count = 1;
    config.fb_location = CAMERA_FB_IN_DRAM;
    config.grab_mode = CAMERA_GRAB_WHEN_EMPTY;
  }

  esp_err_t err = esp_camera_init(&config);
  if (err != ESP_OK) {
    return false;
  }

  sensor_t* s = esp_camera_sensor_get();
  if (s) {
    // Reasonable indoor auto-exposure & white balance for sign readability
    s->set_whitebal(s, 1);
    s->set_awb_gain(s, 1);
    s->set_exposure_ctrl(s, 1);
    s->set_aec2(s, 1);
    s->set_gain_ctrl(s, 1);
    // Flip camera here if mounted upside-down on the car:
    // s->set_vflip(s, 1);
    // s->set_hmirror(s, 1);
  }
  return true;
}

// ===== UDP <-> UART Bridge =====
static void handleUdpToNano() {
  int pktLen = udp.parsePacket();
  while (pktLen > 0) {
    uint8_t buf[32];
    int n = udp.read(buf, sizeof(buf));
    if (n == (int)CTRL_PACKET_SIZE && isValidCtrlPacket(buf)) {
      lastClientIp = udp.remoteIP();
      lastClientPort = udp.remotePort();
      hasClient = true;
      lastUdpMs = millis();
      udpRxCount++;

      // Forward exact 14-byte T98 frame to Arduino Nano RX0
      Serial.write(buf, CTRL_PACKET_SIZE);
    }
    pktLen = udp.parsePacket();
  }
}

static void feedTelemByte(uint8_t b) {
  uint32_t now = millis();
  if (telemIdx > 0 && (now - lastTelemByteMs) > 50) {
    telemIdx = 0;
  }
  lastTelemByteMs = now;

  if (telemIdx == 0) {
    if (b == 0xBB) telemBuf[telemIdx++] = b;
    return;
  }
  if (telemIdx == 1) {
    if (b == 0x66) {
      telemBuf[telemIdx++] = b;
    } else {
      telemIdx = (b == 0xBB) ? 1 : 0;
    }
    return;
  }

  telemBuf[telemIdx++] = b;
  if (telemIdx < TELEM_PACKET_SIZE) return;

  if (isValidTelemPacket(telemBuf)) {
    if (hasClient) {
      udp.beginPacket(lastClientIp, lastClientPort);
      udp.write(telemBuf, TELEM_PACKET_SIZE);
      udp.endPacket();
      telemTxCount++;
    }
    telemIdx = 0;
    return;
  }

  // Resync if malformed
  telemIdx = 0;
}

static void handleNanoToUdp() {
  for (uint8_t i = 0; i < 64 && Serial.available() > 0; i++) {
    uint8_t b = (uint8_t)Serial.read();
    feedTelemByte(b);
  }
}

static void updateStatusLed() {
  uint32_t now = millis();
  bool active = hasClient && (now - lastUdpMs < 500);
  if (active) {
    // Solid ON (active LOW) when receiving control packets
    digitalWrite(STATUS_LED_PIN, LOW);
  } else if (WiFi.softAPgetStationNum() > 0) {
    // Slow blink when MacBook is connected to Wi-Fi
    digitalWrite(STATUS_LED_PIN, ((now / 500) % 2 == 0) ? LOW : HIGH);
  } else {
    // Fast blink while waiting for Wi-Fi connection
    digitalWrite(STATUS_LED_PIN, ((now / 150) % 2 == 0) ? LOW : HIGH);
  }
}

// ===== Setup & Loop =====
void setup() {
  // Disable brownout detector so Wi-Fi TX spikes don't reset ESP32-CAM on 5V-A
  WRITE_PERI_REG(RTC_CNTL_BROWN_OUT_REG, 0);

  pinMode(FLASH_LED_PIN, OUTPUT);
  digitalWrite(FLASH_LED_PIN, LOW);

  pinMode(STATUS_LED_PIN, OUTPUT);
  digitalWrite(STATUS_LED_PIN, HIGH);  // OFF (active LOW)

  // Hardware UART0 to Arduino Nano (115200 8N1)
  Serial.begin(UART_BAUD);
  Serial.setRxBufferSize(512);

  initCamera();

  // Start Wi-Fi SoftAP (Channel 6, open AP, IDF power-save disabled for rock-solid stability)
  WiFi.mode(WIFI_AP);
  WiFi.softAP(AP_SSID, AP_PASS, AP_CHANNEL, false, 4);
  WiFi.setSleep(false);
  esp_wifi_set_ps(WIFI_PS_NONE);

  udp.begin(UDP_PORT);
  startHttpServers();
}

void loop() {
  handleUdpToNano();
  handleNanoToUdp();
  updateStatusLed();
  delay(1);
}
