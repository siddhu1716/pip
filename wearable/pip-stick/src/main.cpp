#include <Arduino.h>
#include <Avatar.h>
#include <M5Unified.h>
#include <cmath>
#include <cstring>
#include "../../../upstream/pixel-pets/src/pip/pip_tuning.h"

using m5avatar::Avatar;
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
Avatar avatar;
const Mood* deskMood = &moods[0];
const Mood* gestureMood = nullptr;
const Mood* drawnMood = nullptr;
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
    if (gestureMood && static_cast<int32_t>(now - gestureUntil) >= 0) gestureMood = nullptr;
    const Mood* current = gestureMood ? gestureMood : deskMood;
    if (current != drawnMood) {
        avatar.setExpression(current->expression);
        drawnMood = current;
    }
    const bool dizzy = strcmp(current->name, "dizzy") == 0;
    const bool typing = strcmp(current->name, "typing") == 0;
    avatar.setRotation(dizzy ? 9.0f * sinf(now / 70.0f) : typing ? 2.0f * sinf(now / 105.0f) : 0.0f);
    const bool speaking = strcmp(current->name, "speaking") == 0;
    avatar.setMouthOpenRatio(speaking ? 0.25f + 0.65f * fabsf(sinf(now / 95.0f)) :
                             strcmp(current->name, "listening") == 0 ? 0.25f : 0.0f);
}
}  // namespace

void setup() {
    auto cfg = M5.config();
    cfg.internal_imu = true;
    cfg.serial_baudrate = 115200;
    M5.begin(cfg);
    Serial.begin(115200);
    M5.Display.setRotation(1);
    m5avatar::ColorPalette colors;
    colors.set(COLOR_PRIMARY, M5.Display.color565(48, 74, 67));
    colors.set(COLOR_BACKGROUND, M5.Display.color565(244, 239, 211));
    avatar.setColorPalette(colors);
    // The upstream face draws into a 320 x 240 sprite centered on its bounding rectangle.
    avatar.setPosition((M5.Display.height() - 240) / 2, (M5.Display.width() - 320) / 2);
    avatar.setScale(fminf(M5.Display.width() / 320.0f, M5.Display.height() / 240.0f));
    avatar.init();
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
