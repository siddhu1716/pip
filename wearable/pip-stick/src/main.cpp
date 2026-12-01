#include <Arduino.h>
#include <Avatar.h>
#include <M5Unified.h>
#include <cmath>
#include <cstring>
#include "../../../upstream/pixel-pets/src/pip/pip_tuning.h"

using m5avatar::Expression;

namespace {
struct Mood {
    const char* name;
    Expression expression;
};
const Mood moods[] = {
    {"idle", Expression::Neutral}, {"happy", Expression::Happy},
    {"dizzy", Expression::Doubt}, {"curious", Expression::Doubt},
    {"typing", Expression::Neutral}, {"focus", Expression::Sleepy},
    {"listening", Expression::Neutral}, {"thinking", Expression::Doubt},
    {"speaking", Expression::Happy}
};
m5avatar::ColorPalette colors;
M5Canvas screen(&M5.Display);
m5avatar::Eye leftEye(21, true), rightEye(21, false);
const Mood* deskMood = &moods[0];
const Mood* gestureMood = nullptr;
uint32_t lastFrame = 0;
uint32_t gestureUntil = 0;
uint32_t lastShake = 0;
bool shakeArmed = true;
uint32_t lastMotionSample = 0;

const Mood* findMood(const char* name) {
    for (const auto& mood : moods) {
        if (strcmp(name, mood.name) == 0) return &mood;
    }
    return nullptr;
}

void gesture(const char* event, const char* name, uint32_t now) {
    gestureMood = findMood(name);
    gestureUntil = now + 1400;
    if (Serial) Serial.printf("PIP/1 EVENT %s\n", event);
}

void onLine(const char* line) {
    if (strcmp(line, "PIP/1 HELLO") == 0) {
        Serial.println("PIP/1 READY");
        return;
    }
    constexpr char prefix[] = "PIP/1 MOOD ";
    if (strncmp(line, prefix, sizeof(prefix) - 1) == 0) {
        const Mood* mood = findMood(line + sizeof(prefix) - 1);
        if (mood) deskMood = mood;
    }
}

void readDesk() {
    static char line[48];
    static size_t length = 0;
    static bool overflow = false;
    for (int budget = 128; budget && Serial.available(); --budget) {
        int ch = Serial.read();
        if (ch == '\n') {
            if (!overflow) {
                line[length] = '\0';
                onLine(line);
            }
            length = 0;
            overflow = false;
        } else if (ch != '\r') {
            if (length < sizeof(line) - 1) line[length++] = static_cast<char>(ch);
            else overflow = true;
        }
    }
}

void drawMood(uint32_t now) {
    if (now - lastFrame < 40) return;
    lastFrame = now;
    if (gestureMood && static_cast<int32_t>(now - gestureUntil) >= 0) gestureMood = nullptr;
    const Mood* current = gestureMood ? gestureMood : deskMood;
    const int middle = screen.height() / 2;
    const int left = screen.width() / 3, right = screen.width() - left;
    screen.fillSprite(colors.get(COLOR_BACKGROUND));
    if (strcmp(current->name,"dizzy") == 0) {
        for (int cx : {left,right}) {
            int x=cx, y=middle;
            for (int step=1; step<=40; ++step) {
                const float angle=step*0.28f + now/220.0f;
                int nx=cx+roundf(cosf(angle)*step*0.52f), ny=middle+roundf(sinf(angle)*step*0.52f);
                screen.drawWideLine(x,y,nx,ny,3,colors.get(COLOR_PRIMARY));
                x=nx; y=ny;
            }
        }
    } else {
        const bool typing=strcmp(current->name,"typing")==0, talking=strcmp(current->name,"speaking")==0;
        const float openness=now%3900 < 145 ? 0.0f : 1.0f;
        const int lift=talking ? roundf(sinf(now/100.0f)*3) : typing ? 4 : 0;
        m5avatar::Gaze gaze(0,typing ? sinf(now/130.0f) : sinf(now/1700.0f));
        m5avatar::DrawContext frame(current->expression,0,&colors,gaze,openness,gaze,openness,
            0,"",0,1,16,m5avatar::BatteryIconStatus::invisible,0,nullptr);
        leftEye.draw(&screen,m5avatar::BoundingRect(middle+lift,left),&frame);
        rightEye.draw(&screen,m5avatar::BoundingRect(middle+lift,right),&frame);
    }
    screen.pushSprite(0,0);
}
}  // namespace

void setup() {
    auto cfg = M5.config();
    cfg.internal_imu = true;
    cfg.serial_baudrate = 115200;
    M5.begin(cfg);
    Serial.begin(115200);
    M5.Display.setRotation(1);
    colors.set(COLOR_PRIMARY, M5.Display.color565(180, 242, 201));
    colors.set(COLOR_BACKGROUND, M5.Display.color565(15, 24, 36));
    screen.setColorDepth(16);
    screen.createSprite(M5.Display.width(), M5.Display.height());
}

void loop() {
    M5.update();
    readDesk();
    const uint32_t now = millis();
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
