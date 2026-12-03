#pragma once
#include <cctype>
#include <cstdio>
#include <cstring>

// Decode a USB setup frame into RAM. The portable part also runs in the host simulator.
namespace pip_setup {
struct Network {
    char ssid[33]{};
    char password[65]{};
    char origin[40]{};
    char token[65]{};
};

inline int digit(char ch) {
    if (ch >= '0' && ch <= '9') return ch - '0';
    if (ch >= 'a' && ch <= 'f') return ch - 'a' + 10;
    if (ch >= 'A' && ch <= 'F') return ch - 'A' + 10;
    return -1;
}

template <size_t N>
bool textField(const char* field, char (&out)[N]) {
    if (std::strcmp(field, "-") == 0) {
        out[0] = '\0';
        return true;
    }
    size_t size = std::strlen(field);
    if (size == 0 || size % 2 || size / 2 >= N) return false;
    for (size_t i = 0; i < size; i += 2) {
        int high = digit(field[i]);
        int low = digit(field[i + 1]);
        if (high < 0 || low < 0) return false;
        int byte = high * 16 + low;
        if (byte < 32 || byte == 127) return false;
        out[i / 2] = static_cast<char>(byte);
    }
    out[size / 2] = '\0';
    return true;
}

inline bool decode(char* input, Network& config) {
    char* fields[4] = {input};
    for (int i = 1; i < 4; ++i) {
        char* space = std::strchr(fields[i - 1], ' ');
        if (!space) return false;
        *space = '\0';
        fields[i] = space + 1;
    }
    if (!textField(fields[0], config.ssid) || !config.ssid[0] ||
        !textField(fields[1], config.password)) return false;
    unsigned a, b, c, d, port;
    char extra;
    if (std::strlen(fields[2]) > 21 ||
        std::sscanf(fields[2], "%3u.%3u.%3u.%3u:%5u%c", &a, &b, &c, &d, &port, &extra) != 5 ||
        a > 255 || b > 255 || c > 255 || d > 255 || port == 0 || port > 65535) return false;
    if (!(a == 10 || (a == 172 && b >= 16 && b <= 31) || (a == 192 && b == 168))) return false;
    size_t length = std::strlen(fields[3]);
    if (!length || length >= sizeof(config.token)) return false;
    for (size_t i = 0; i < length; ++i) {
        unsigned char ch = static_cast<unsigned char>(fields[3][i]);
        if (!(std::isalnum(ch) || ch == '-' || ch == '_')) return false;
    }
    std::snprintf(config.origin, sizeof(config.origin), "http://%u.%u.%u.%u:%u", a, b, c, d, port);
    std::memcpy(config.token, fields[3], length + 1);
    return true;
}

template <typename Connect>
const char* usbReply(char* line, Connect connect) {
    if (std::strcmp(line, "PIP/1 NET?") == 0) return "PIP/1 CORES3 RAM";
    constexpr char prefix[] = "PIP/1 NET ";
    if (std::strncmp(line, prefix, sizeof(prefix) - 1) != 0) return nullptr;
    Network next{};
    bool accepted = decode(line + sizeof(prefix) - 1, next) && connect(next);
    return accepted ? "PIP/1 NET ACCEPTED" : "PIP/1 NET REJECTED";
}
}
