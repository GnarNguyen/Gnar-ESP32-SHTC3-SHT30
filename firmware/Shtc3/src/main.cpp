#include <Arduino.h>
#include <WiFi.h>
#include <ModbusMaster.h>
#include <time.h>
#include <Firebase_ESP_Client.h>
#include <addons/TokenHelper.h>
#include <addons/RTDBHelper.h>
#include <Preferences.h>
#include <WiFiManager.h>

#define NODE_ID "node_2"

// CẤU HÌNH CHÂN
#define RX_PIN 16
#define TX_PIN 17

#define LED_ALARM_PIN 22  
#define BUZZER_PIN 25
#define MUTE_BUTTON_PIN 0 
#define READ_INTERVAL_MS 5000   
#define COMMAND_CHECK_MS 5000   
#define LOG_INTERVAL_MS  60000  

// LOGIC CÒI
#define BUZZER_ON  HIGH
#define BUZZER_OFF LOW

ModbusMaster node;

// FIREBASE
#define API_KEY "AIzaSyDRDF-96NagL-pRC3KrrCrPLXvFGUjcLeA"
#define DATABASE_URL "https://esp32-9c3b9-default-rtdb.asia-southeast1.firebasedatabase.app/"
#define FIREBASE_SECRET "zDrLDAnwBnbXgCvfedDWGnnilFVoosFB5J165QwW"

FirebaseData fbdo;
FirebaseAuth auth;
FirebaseConfig config;
Preferences preferences;

// WIFIMANAGER
WiFiManager wm;

// NGƯỠNG CẢNH BÁO
float TEMP_MAX = 34.5; 
float TEMP_MIN = 18.5;
float RH_MAX = 59.0; 
float RH_MIN = 31.0;
float HYSTERESIS = 0.5; 

float currentT = 0;
float currentRH = 0;
bool basicAlarm = false;
bool smartAlarm = false;
bool earlyWarning = false;
bool alarmMuted = false; 
bool userAcknowledged = false; 
bool blinkState = false;

// Biến đếm thời gian an toàn
unsigned long safeStartTime = 0;
bool isCheckingSafe = false;
const unsigned long SAFE_DURATION_MS = 5000; 

unsigned long lastRead = 0;
unsigned long lastLog = 0;
unsigned long lastCommandCheck = 0;
unsigned long lastBlink = 0;

// --- KHAI BÁO HÀM ---
void configModeCallback (WiFiManager *myWiFiManager);
String isoLocal();
void checkPythonCommands(); 
void updateAlarmOutputs(); 
void readSHTC3();

String isoLocal(){
  time_t now; time(&now); struct tm t; localtime_r(&now,&t);
  char b[30]; strftime(b,sizeof(b),"%Y-%m-%dT%H:%M:%S", &t);
  return String(b);
}

void readSHTC3() {
    uint8_t result = node.readHoldingRegisters(0x0000, 2);
    if (result == node.ku8MBSuccess) {
        float t = (int16_t)node.getResponseBuffer(1) / 10.0;
        float h = (int16_t)node.getResponseBuffer(0) / 10.0;
        if (t > -40 && t < 125 && h >= 0 && h <= 100) {
            currentT = t; 
            currentRH = h;
            if (!basicAlarm) {
                if (currentT >= TEMP_MAX || currentT <= TEMP_MIN || currentRH >= RH_MAX || currentRH <= RH_MIN) {
                    basicAlarm = true;
                }
            } 
            else {
                bool tempSafe = (currentT < (TEMP_MAX - HYSTERESIS)) && (currentT > (TEMP_MIN + HYSTERESIS));
                bool humSafe = (currentRH < (RH_MAX - HYSTERESIS)) && (currentRH > (RH_MIN + HYSTERESIS));
                if (tempSafe && humSafe) {
                    basicAlarm = false;
                }
            }
        }
    }
}

// CALLBACK KHI CHƯA CÓ WIFI
void configModeCallback (WiFiManager *myWiFiManager) {
  Serial.println(">> CHUA CO WIFI! Phat song: ESP32_SETUP_KHO");
  digitalWrite(LED_ALARM_PIN, HIGH); 
}

void connectWiFiManager(){
  WiFi.mode(WIFI_STA);

  wm.setAPCallback(configModeCallback);
  wm.setConnectTimeout(180); 

  // Tự động kết nối
  if(!wm.autoConnect("ESP32_SETUP_KHO")) {
      Serial.println("failed to connect and hit timeout");
      ESP.restart(); // Reset thử lại
  } 
  
  Serial.println(">> WIFI CONNECTED!");
  digitalWrite(LED_ALARM_PIN, LOW);
}

void checkPythonCommands() {
  if (!Firebase.ready()) return;
  String cmdPath = "/node_2/control/command";
  if(Firebase.RTDB.getString(&fbdo, cmdPath)) {
    String manualCommand = fbdo.stringData();
    if (manualCommand.length() > 0) {
        if (manualCommand == "MUTE") { 
            alarmMuted = true; userAcknowledged = true; 
            Serial.println("🔇 WEB: MUTE"); 
        } 
        else if (manualCommand == "UNMUTE") { 
            alarmMuted = false; userAcknowledged = false; 
            Serial.println("🔊 WEB: UNMUTE"); 
        }
        else if (manualCommand == "CLEAR") { 
             smartAlarm = false; earlyWarning = false; userAcknowledged = false; 
             Serial.println("🧹 CLEAR AI");
        }
        Firebase.RTDB.setString(&fbdo, cmdPath, "");
    }
  }
  String aiPath = "/node_2/control/alarm_type";
  if(Firebase.RTDB.getString(&fbdo, aiPath)) {
    String command = fbdo.stringData();
    if (command.length() > 0) {
        if(command == "SMART_ALARM") { smartAlarm = true; earlyWarning = false; } 
        else if(command == "EARLY_WARNING") { earlyWarning = true; smartAlarm = false; }
        else if (command == "CLEAR_ALARM") { smartAlarm = false; earlyWarning = false; userAcknowledged = false; }
        Firebase.RTDB.setString(&fbdo, aiPath, "");
    }
  }
}

void updateAlarmOutputs() {
  unsigned long now = millis();
  if(now - lastBlink >= 500) { lastBlink = now; blinkState = !blinkState; }
  
  // Logic kiểm tra an toàn sau khi hết cảnh báo
  bool hasActiveAlarm = (basicAlarm || smartAlarm);
  bool systemIsClean = (!basicAlarm && !smartAlarm && !earlyWarning);

  if (systemIsClean) {
      if (!isCheckingSafe) {
          isCheckingSafe = true; safeStartTime = now;
      } else if (now - safeStartTime >= SAFE_DURATION_MS) {
          alarmMuted = false; userAcknowledged = false; 
          preferences.putBool("muted", false);
          isCheckingSafe = false;
      }
  } else {
      isCheckingSafe = false; 
  }
  
  // Điều khiển Đèn/Còi
  if (hasActiveAlarm) {
      digitalWrite(LED_ALARM_PIN, basicAlarm ? HIGH : blinkState);
      digitalWrite(BUZZER_PIN, (alarmMuted || userAcknowledged) ? BUZZER_OFF : BUZZER_ON);
  } 
  else if (earlyWarning) {
      digitalWrite(LED_ALARM_PIN, (now % 1000 < 500)); // Nháy chậm
      digitalWrite(BUZZER_PIN, BUZZER_OFF); 
  } 
  else {
      // Khi có WiFi tắt đèn, mất WiFi nháy nhanh
      if (WiFi.status() == WL_CONNECTED) {
          digitalWrite(LED_ALARM_PIN, LOW);
      } else {
          digitalWrite(LED_ALARM_PIN, (now % 200 < 100)); // Nháy nhanh báo mất mạng
      }
      digitalWrite(BUZZER_PIN, BUZZER_OFF);
  }
}

void setup() {
  Serial.begin(115200);
  
  // Cấu hình chân
  pinMode(LED_ALARM_PIN, OUTPUT);
  pinMode(BUZZER_PIN, OUTPUT);
  pinMode(MUTE_BUTTON_PIN, INPUT_PULLUP);
  
  digitalWrite(LED_ALARM_PIN, HIGH);
  digitalWrite(BUZZER_PIN, BUZZER_OFF);

  // Modbus
  Serial2.begin(4800, SERIAL_8N1, RX_PIN, TX_PIN);
  node.begin(1, Serial2); 

  connectWiFiManager();

  //CẤU HÌNH THỜI GIAN
  configTime(7 * 3600, 0, "pool.ntp.org", "time.nist.gov");
  
  Serial.print(">> Cap nhat gio");
  struct tm timeinfo;
  int retry = 0;
  while(!getLocalTime(&timeinfo) && retry < 20){
      Serial.print("."); delay(500); retry++;
  }
  Serial.println(isoLocal());

  // KẾT NỐI FIREBASE
  config.api_key = API_KEY;
  config.database_url = DATABASE_URL;
  config.signer.tokens.legacy_token = FIREBASE_SECRET;
  
  Firebase.begin(&config, &auth);
  Firebase.reconnectNetwork(true);
  
  Serial.print(">> SYSTEM READY: "); Serial.println(NODE_ID);
  
  // Bíp cái báo hiệu xong
  digitalWrite(BUZZER_PIN, HIGH); delay(100); digitalWrite(BUZZER_PIN, LOW);
}

void loop() {
  unsigned long nowMs = millis();

  // XỬ LÝ NÚT BẤM (GIỮ 5 GIÂY ĐỂ RESET WIFI)
  if (digitalRead(MUTE_BUTTON_PIN) == LOW) {
    delay(50);
    if (digitalRead(MUTE_BUTTON_PIN) == LOW) {
      
      unsigned long holdStart = millis();
      bool resetWifi = false;
      
      // Kiểm tra giữ nút
      while (digitalRead(MUTE_BUTTON_PIN) == LOW) { 
          if(millis() - holdStart > 5000) { resetWifi = true; break; }
      }
      
      if (resetWifi) {
          Serial.println(">> RESET WIFI SETTINGS!");
          digitalWrite(BUZZER_PIN, HIGH); delay(1000); digitalWrite(BUZZER_PIN, LOW);
          wm.resetSettings();
          ESP.restart();
      } else {
          // Bấm ngắn -> Tắt còi
          if (basicAlarm || smartAlarm) {
            alarmMuted = true;
            userAcknowledged = true;
            preferences.putBool("muted", true);
            Serial.println(">> DA TAT COI");
            digitalWrite(BUZZER_PIN, HIGH); delay(100); digitalWrite(BUZZER_PIN, LOW);
          }
      }
    }
  }

  updateAlarmOutputs();

  // REALTIME
  if (nowMs - lastRead >= READ_INTERVAL_MS) {
    lastRead = nowMs;
    readSHTC3(); 

    if (Firebase.ready()) {
      FirebaseJson state;
      state.set("T", currentT);
      state.set("RH", currentRH);
      state.set("basicAlarm", basicAlarm);
      state.set("smartAlarm", smartAlarm);
      state.set("earlyWarning", earlyWarning);
      state.set("alarmMuted", alarmMuted);
      state.set("updated_at", isoLocal()); 
      
      String path = "/state/"; path += NODE_ID; 
      Firebase.RTDB.setJSON(&fbdo, path, &state);
    }
  }

  // KIỂM TRA LỆNH
  if (nowMs - lastCommandCheck >= COMMAND_CHECK_MS) {
    lastCommandCheck = nowMs;
    checkPythonCommands();
  }
  
  // LOGGING
  if (nowMs - lastLog >= LOG_INTERVAL_MS) { 
    lastLog = nowMs;
    if (Firebase.ready() && currentT != 0) {
       FirebaseJson history;
       history.set("T", currentT);
       history.set("RH", currentRH);
       history.set("basicAlarm", basicAlarm ? 1 : 0);
       history.set("smartAlarm", smartAlarm ? 1 : 0);
       history.set("earlyWarning", earlyWarning ? 1 : 0);
       history.set("time_local", isoLocal()); 
       String logPath = "/telemetry/"; logPath += NODE_ID;
       Firebase.RTDB.pushJSON(&fbdo, logPath, &history);
    }
  }
}