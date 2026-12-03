#include "core_setup.h"
#include <cstdio>
#include <initializer_list>
#include <cstdlib>
#include <cstring>

// The radio is replaced by an in-memory access point for the USB setup acceptance test.
int main() {
    bool connected = false;
    auto connect = [&](const pip_setup::Network& settings) {
        connected = std::strcmp(settings.ssid, std::getenv("PIP_TEST_SSID")) == 0 &&
                    std::strcmp(settings.password, std::getenv("PIP_TEST_PASSWORD")) == 0 &&
                    std::strcmp(settings.origin, std::getenv("PIP_TEST_ORIGIN")) == 0 &&
                    std::strcmp(settings.token, std::getenv("PIP_TEST_TOKEN")) == 0;
        return connected;
    };
    for (const char* name : {"PIP_TEST_SSID", "PIP_TEST_PASSWORD", "PIP_TEST_ORIGIN", "PIP_TEST_TOKEN"}) {
        if (!std::getenv(name)) return 2;
    }
    char line[320]{};
    while (std::fgets(line, sizeof(line), stdin)) {
        line[std::strcspn(line, "\r\n")] = '\0';
        const char* reply = pip_setup::usbReply(line, connect);
        if (!reply && std::strcmp(line, "TEST STATE") == 0) reply = connected ? "CONNECTED" : "OFFLINE";
        if (reply) {
            std::puts(reply);
            std::fflush(stdout);
        }
        std::memset(line, 0, sizeof(line));
    }
}
