#include <Arduino.h>
#include <M5Unified.h>
#ifdef PIP_CORES3
#include "core_link.h"
#endif
#include <cmath>
#include <cstring>
#include "../../../upstream/pixel-pets/src/pip/pip_tuning.h"

extern const uint8_t eyes[] asm("_binary_eyes_bin_start");

namespace {
// EYE1 header: magic, width, height, frames per mood, mood count.
// Each 16-byte directory entry has a 12-byte name and a little-endian frame period.
constexpr size_t headerSize = 8, recordSize = 16;
M5Canvas screen(&M5.Display);
int deskMood = 0, gestureMood = -1, drawnMood = -1, drawnFrame = -1;
uint32_t moodStarted = 0;
uint32_t gestureUntil = 0;
uint32_t lastShake = 0;
bool shakeArmed = true;
uint32_t lastMotionSample = 0;

int findMood(const char* name) {
    for (int i = 0; i < eyes[7]; ++i) {
        const char* entry = reinterpret_cast<const char*>(eyes + headerSize + i*recordSize);
        if (strcmp(name, entry) == 0) return i;
    }
    return -1;
}

void gesture(const char* event, const char* name, uint32_t now) {
    gestureMood = findMood(name);
    gestureUntil = now + 1400;
    if (Serial) Serial.printf("PIP/1 EVENT %s\n", event);
}

void onLine(char* line) {
#ifdef PIP_CORES3
    if (const char* reply = pip_setup::usbReply(line, corelink::configure)) {
        Serial.println(reply);
        return;
    }
#endif
    if (strcmp(line, "PIP/1 HELLO") == 0) {
        Serial.println("PIP/1 READY");
        return;
    }
    constexpr char prefix[] = "PIP/1 MOOD ";
    if (strncmp(line, prefix, sizeof(prefix) - 1) == 0) {
        int mood = findMood(line + sizeof(prefix) - 1);
        if (mood >= 0) deskMood = mood;
    }
}

void readDesk() {
#ifdef PIP_CORES3
    static char line[320];
#else
    static char line[48];
#endif
    static size_t length = 0;
    static bool overflow = false;
    for (int budget = 128; budget && Serial.available(); --budget) {
        int ch = Serial.read();
        if (ch == '\n') {
            if (!overflow) {
                line[length] = '\0';
                onLine(line);
            }
#ifdef PIP_CORES3
            memset(line, 0, length);
#endif
            length = 0;
            overflow = false;
        } else if (ch != '\r') {
            if (length < sizeof(line) - 1) line[length++] = static_cast<char>(ch);
            else overflow = true;
        }
    }
}

void drawMood(uint32_t now) {
    if (gestureMood >= 0 && static_cast<int32_t>(now - gestureUntil) >= 0) gestureMood = -1;
    int mood = gestureMood >= 0 ? gestureMood : deskMood;
    if (mood != drawnMood) moodStarted = now;
    const uint8_t* entry = eyes + headerSize + mood*recordSize;
    uint32_t period = entry[12] | static_cast<uint32_t>(entry[13]) << 8;
    int frame = (now - moodStarted) / period % eyes[6];
    if (mood == drawnMood && frame == drawnFrame) return;
    drawnMood = mood;
    drawnFrame = frame;
    int width = eyes[4], height = eyes[5];
    size_t stride = width / 8 * height;
    const uint8_t* bitmap = eyes + headerSize + eyes[7]*recordSize + (mood*eyes[6] + frame)*stride;
    screen.fillSprite(M5.Display.color565(15,24,36));
    screen.drawXBitmap((screen.width()-width)/2, (screen.height()-height)/2, bitmap, width, height,
                       M5.Display.color565(180,242,201));
    screen.pushSprite(0,0);
}
}  // namespace

void setup() {
#ifdef PIP_CORES3
    corelink::setup();
#else
    auto cfg = M5.config();
    cfg.internal_imu = true;
    cfg.serial_baudrate = 115200;
    M5.begin(cfg);
#endif
    Serial.begin(115200);
    M5.Display.setRotation(1);
    screen.setColorDepth(16);
    screen.createSprite(M5.Display.width(), M5.Display.height());
}

void loop() {
    M5.update();
    readDesk();
    const uint32_t now = millis();
#ifdef PIP_CORES3
    static uint32_t nextDesk=0;
    auto touch=M5.Touch.getDetail();
    if (touch.wasClicked()) {
        bool ok=touch.x<M5.Display.width()/2 ? corelink::voice() : corelink::picture();
        gestureMood=findMood(ok?"happy":"dizzy");
        gestureUntil=millis()+1400; drawnMood=-1;
    } else if (static_cast<int32_t>(now-nextDesk)>=0) {
        nextDesk=now+5000;
        String state=corelink::deskState();
        int candidate=findMood(state.c_str());
        if (candidate>=0) deskMood=candidate;
    }
#endif
    if (M5.BtnA.wasPressed()) gesture("pet", "happy", now);
    if (M5.BtnB.wasPressed()) gesture("revisit", "curious", now);
    if (now - lastMotionSample >= 35 && M5.Imu.isEnabled()) {
        lastMotionSample = now;
        float x, y, z;
        if (M5.Imu.getAccel(&x, &y, &z)) {
            // Pixel-Pets' StickS3 wrist gesture uses deviation from gravity in any orientation.
            const float motion = fabsf(sqrtf(x*x + y*y + z*z) - 1.0f);
            if (motion <= pip::SHAKE_LOW_HYS) shakeArmed = true;
            if (shakeArmed && motion > pip::SHAKE_PEAK_G) {
                shakeArmed = false;
                if (now - lastShake >= pip::SHAKE_COOLDOWN_MS) {
                    lastShake = now;
                    gesture("shake", "dizzy", now);
                }
            }
        }
    }
    drawMood(now);
    delay(12);
}
