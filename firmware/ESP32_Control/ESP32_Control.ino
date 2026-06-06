#include <WiFi.h>
#include <WebSocketsClient.h>
#include <ArduinoJson.h>
#include <TinyGPS++.h>

// === WiFi Configuration ===
const char* ssid = "E303";
const char* password = "Error404";

// === Server Configuration ===
// Home network — laptop's local IP
const char* ws_host = "192.168.1.7";
const uint16_t ws_port = 5000;

// === GPS Configuration ===
TinyGPSPlus gps;
HardwareSerial SerialGPS(2); // Use Serial2 (RX=16, TX=17)
unsigned long lastTelemetryTime = 0;

// === TB6612FNG Motor Driver Pinout ===
const int PWMA = 25;
const int AIN1 = 26;
const int AIN2 = 27;
const int PWMB = 14;
const int BIN1 = 12;
const int BIN2 = 13;
const int STBY = 33;
const int LED_PIN = 32;

// === PWM Settings ===
const int freq = 500; 
const int resolution = 8; 
const int MAX_SAFE_SPEED = 230; 

// === Motor Direction Configuration ===
const bool INVERT_MOTOR_A = true;
const bool INVERT_MOTOR_B = false;

// === Motor Calibration ===
const float MOTOR_A_CALIBRATION = 0.80; 
const float MOTOR_B_CALIBRATION = 0.80; 

WebSocketsClient webSocket;
unsigned long lastWifiRetry = 0;
const unsigned long wifiRetryInterval = 10000;
int globalOverrideStatus = 0;

unsigned long lastCommandTime = 0;
const unsigned long FAILSAFE_TIMEOUT = 1000; 

int currentSpeedA = 0;
int currentSpeedB = 0;
int targetSpeed = 0;
int currentLimit = 100; 
String targetDrive = "stop";
const int RAMP_STEP = 10; 

unsigned long lastRampTime = 0;

void stopMotors() {
  targetSpeed = 0;
  targetDrive = "stop";
  currentSpeedA = 0;
  currentSpeedB = 0;
  ledcWrite(PWMA, 0);
  ledcWrite(PWMB, 0);
  digitalWrite(AIN1, LOW);
  digitalWrite(AIN2, LOW);
  digitalWrite(BIN1, LOW);
  digitalWrite(BIN2, LOW);
}

void controlMotors(String drive, int throttlePct) {
  lastCommandTime = millis();
  if (drive != "stop") {
    targetDrive = drive;
  }
  targetSpeed = map(throttlePct, 0, 100, 0, MAX_SAFE_SPEED);
  
  if (drive == "stop") stopMotors();
}

void sendTelemetry() {
  StaticJsonDocument<256> doc;
  doc["speed"] = (gps.speed.kmph() > 2.0) ? (int)gps.speed.kmph() : 0;
  doc["lat"] = gps.location.lat();
  doc["lng"] = gps.location.lng();
  doc["sat"] = gps.satellites.value();
  
  String output;
  serializeJson(doc, output);
  webSocket.sendTXT(output);
}

void handleJsonCommand(uint8_t * payload, size_t length) {
  StaticJsonDocument<512> doc;
  DeserializationError error = deserializeJson(doc, payload, length);
  if (!error) {
    if (doc.containsKey("throttle")) {
      int throttle = doc["throttle"];       
      String drive = doc["drive"] | "stop";
      controlMotors(drive, throttle);
    }
    if (doc.containsKey("override")) {
      globalOverrideStatus = doc["override"]; 
    }
    if (doc.containsKey("limit")) {
      float limitKmph = doc["limit"];
      currentLimit = (int)((limitKmph / 25.0) * 100);
      if (currentLimit > 100) currentLimit = 100;
      if (currentLimit < 0) currentLimit = 0;
    }
  }
}

void webSocketEvent(WStype_t type, uint8_t * payload, size_t length) {
  switch(type) {
    case WStype_DISCONNECTED: 
      Serial.println("[WS] Disconnected!");
      stopMotors(); 
      break;
    case WStype_CONNECTED: 
      Serial.printf("[WS] Connected to: %s\n", payload); 
      break;
    case WStype_TEXT: 
      handleJsonCommand(payload, length); 
      break;
    case WStype_ERROR:
      Serial.printf("[WS] Error! Type: %d, Length: %u\n", type, length);
      if(length > 0) Serial.printf("Payload: %s\n", payload);
      break;
  }
}

void setup() {
  Serial.begin(115200);
  delay(1000);
  Serial.println("\n--- SENTINEL ESP32 STARTUP ---");
  
  SerialGPS.begin(9600, SERIAL_8N1, 16, 17); // GPS RX=16, TX=17

  pinMode(AIN1, OUTPUT); pinMode(AIN2, OUTPUT);
  pinMode(BIN1, OUTPUT); pinMode(BIN2, OUTPUT);
  pinMode(STBY, OUTPUT); digitalWrite(STBY, HIGH);
  pinMode(LED_PIN, OUTPUT);
  ledcAttach(LED_PIN, freq, resolution);
  ledcAttach(PWMA, freq, resolution);
  ledcAttach(PWMB, freq, resolution);

  WiFi.mode(WIFI_STA);
  Serial.printf("Connecting to WiFi: %s\n", ssid);
  WiFi.begin(ssid, password);

  while (WiFi.status() != WL_CONNECTED) {
    delay(500);
    Serial.print(".");
  }
  Serial.println("\n[WiFi] Connected!");
  Serial.print("[WiFi] IP: "); Serial.println(WiFi.localIP());

  Serial.printf("[WS] Connecting to %s:%d/ws\n", ws_host, ws_port);
  webSocket.begin(ws_host, ws_port, "/ws");
  webSocket.onEvent(webSocketEvent);
  webSocket.setReconnectInterval(5000); 
}

void loop() {
  webSocket.loop(); 

  // --- Read GPS Data ---
  while (SerialGPS.available() > 0) {
    gps.encode(SerialGPS.read());
  }

  // --- Telemetry Push (Every 500ms) ---
  if (millis() - lastTelemetryTime > 500) {
    lastTelemetryTime = millis();
    
    // Debug print to Serial Monitor
    Serial.print("GPS Status: Sat="); Serial.print(gps.satellites.value());
    Serial.print(" | Lat="); Serial.print(gps.location.lat(), 6);
    Serial.print(" | FixAge="); Serial.print(gps.location.age());
    Serial.println(gps.location.isValid() ? " [VALID]" : " [WAITING FOR LOCK...]");

    if (webSocket.isConnected()) {
      sendTelemetry();
    }
  }

  // --- Smooth Ramping (Every 20ms) ---
  if (millis() - lastRampTime > 20) {
    lastRampTime = millis();
    
    if (targetDrive != "stop") {
      int speedCeiling = map(currentLimit, 0, 100, 0, MAX_SAFE_SPEED);
      int finalTarget = (globalOverrideStatus == 1) ? targetSpeed : min(targetSpeed, speedCeiling);

      if (currentSpeedA < finalTarget) currentSpeedA = min(currentSpeedA + RAMP_STEP, finalTarget);
      else if (currentSpeedA > finalTarget) currentSpeedA = max(currentSpeedA - RAMP_STEP, finalTarget);
      
      if (currentSpeedB < finalTarget) currentSpeedB = min(currentSpeedB + RAMP_STEP, finalTarget);
      else if (currentSpeedB > finalTarget) currentSpeedB = max(currentSpeedB - RAMP_STEP, finalTarget);
      
      int finalA = (int)(currentSpeedA * MOTOR_A_CALIBRATION);
      int finalB = (int)(currentSpeedB * MOTOR_B_CALIBRATION);
      
      ledcWrite(PWMA, finalA);
      ledcWrite(PWMB, finalB);

      if (targetDrive == "forward") {
        digitalWrite(AIN1, INVERT_MOTOR_A ? HIGH : LOW);
        digitalWrite(AIN2, INVERT_MOTOR_A ? LOW : HIGH);
        digitalWrite(BIN1, INVERT_MOTOR_B ? HIGH : LOW);
        digitalWrite(BIN2, INVERT_MOTOR_B ? LOW : HIGH);
      } else if (targetDrive == "reverse") {
        digitalWrite(AIN1, INVERT_MOTOR_A ? LOW : HIGH);
        digitalWrite(AIN2, INVERT_MOTOR_A ? HIGH : LOW);
        digitalWrite(BIN1, INVERT_MOTOR_B ? LOW : HIGH);
        digitalWrite(BIN2, INVERT_MOTOR_B ? HIGH : LOW);
      }

      if (currentSpeedA == 0 && targetSpeed == 0) {
        stopMotors();
      }
      }
      }

  // --- Failsafe ---
  if (targetDrive != "stop" && (millis() - lastCommandTime > FAILSAFE_TIMEOUT)) {
    stopMotors();
  }

  if (Serial.available() > 0) {
    String data = Serial.readStringUntil('\n');
    if (data.startsWith("{")) handleJsonCommand((uint8_t*)data.c_str(), data.length());
  }

  if (globalOverrideStatus == 1) {
    int b = (millis() % 2000 < 1000) ? map(millis() % 1000, 0, 1000, 0, 255) : map(millis() % 1000, 0, 1000, 255, 0);
    ledcWrite(LED_PIN, b);
  } else {
    ledcWrite(LED_PIN, 0);
  }
}
