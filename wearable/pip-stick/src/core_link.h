#pragma once
#include <M5CoreS3.h>
#include <WiFi.h>
#include <HTTPClient.h>
#include <img_converters.h>
#include <memory>
#if __has_include("pip_wifi.h")
#include "pip_wifi.h"
#else
#define PIP_WIFI_NAME ""
#define PIP_WIFI_PASSWORD ""
#define PIP_LAPTOP_ORIGIN ""
#define PIP_PAIR_KEY ""
#endif

namespace corelink {
inline String endpoint(const char* verb) {
    return String(PIP_LAPTOP_ORIGIN) + "/" + verb + "/" + PIP_PAIR_KEY;
}
inline void eyes(uint16_t color, int height) {
    auto& display = CoreS3.Display;
    display.fillScreen(TFT_BLACK);
    int y=(display.height()-height)/2;
    for (int side : {-1,1}) display.fillRoundRect(display.width()/2+side*45-17,y,34,height,10,color);
}
inline void setup() {
    auto cfg=M5.config(); CoreS3.begin(cfg);
    if (strlen(PIP_WIFI_NAME)) {
        WiFi.mode(WIFI_STA);
        WiFi.begin(PIP_WIFI_NAME,PIP_WIFI_PASSWORD);
    }
}
static bool cameraReady=false;
inline bool picture() {
    if (WiFi.status()!=WL_CONNECTED) return false;
    eyes(TFT_ORANGE,30);
    if (!cameraReady) cameraReady=CoreS3.Camera.begin();
    if (!cameraReady || !CoreS3.Camera.get()) return false;
    uint8_t* jpeg=nullptr; size_t size=0;
    bool ok=frame2jpg(CoreS3.Camera.fb,80,&jpeg,&size);
    CoreS3.Camera.free();
    if (!ok) return false;
    HTTPClient client;
    client.begin(endpoint("capture")); client.addHeader("Content-Type","image/jpeg");
    int status=client.POST(jpeg,size); client.end(); free(jpeg);
    return status==201;
}
inline bool voice() {
    if (WiFi.status()!=WL_CONNECTED) return false;
    constexpr size_t samples=16000*4, bytes=samples*2;
    std::unique_ptr<uint8_t,decltype(&free)> buffer(static_cast<uint8_t*>(ps_malloc(44+bytes)),free);
    if (!buffer) return false;
    auto* data=buffer.get();
    memcpy(data,"RIFF\0\0\0\0WAVEfmt ",16);
    uint32_t format[]={16,0x00010001,16000,32000,0x00100002};
    uint32_t riff=bytes+36, audio=bytes;
    memcpy(data+4,&riff,4);memcpy(data+16,format,20);memcpy(data+36,"data",4);memcpy(data+40,&audio,4);
    CoreS3.Speaker.end();
    if (!CoreS3.Mic.begin()) return false;
    eyes(TFT_RED,38);
    bool recorded=CoreS3.Mic.record(reinterpret_cast<int16_t*>(data+44),samples,16000);
    while (recorded && CoreS3.Mic.isRecording()) delay(8);
    CoreS3.Mic.end();
    if (!recorded) return false;
    eyes(TFT_BLUE,12);
    HTTPClient client;
    // Allow long CPU replies, checking for a bounded WAV body before playback.
    client.begin(endpoint("voice"));client.setTimeout(60000);client.addHeader("Content-Type","audio/wav");
    int status=client.POST(data,bytes+44);
    int size=client.getSize();
    if (status!=200 || size<44 || size>3000000) { client.end();return false; }
    std::unique_ptr<uint8_t,decltype(&free)> wav(static_cast<uint8_t*>(ps_malloc(size)),free);
    bool ok=wav && client.getStreamPtr()->readBytes(wav.get(),size)==static_cast<size_t>(size);
    client.end();
    if (!ok || memcmp(wav.get(),"RIFF",4)!=0) return false;
    CoreS3.Speaker.begin();eyes(TFT_CYAN,38);
    ok=CoreS3.Speaker.playWav(wav.get(),size);
    while (ok && CoreS3.Speaker.isPlaying()) delay(8);
    return ok;
}
inline String deskState() {
    if (WiFi.status()!=WL_CONNECTED) return "";
    HTTPClient client; client.begin(endpoint("state"));client.setConnectTimeout(700);client.setTimeout(900);
    int code=client.POST(""); String state=code==200?client.getString():""; client.end();
    return state;
}
}
