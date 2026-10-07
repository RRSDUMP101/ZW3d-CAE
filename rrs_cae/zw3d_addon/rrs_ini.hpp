// rrs_ini.hpp - INI reader/writer for the RRS CAE <-> ZW3D WuKong 2027 hand-off.
//
// Standard C++17 only, no ZW3D API here, so it can be unit-tested anywhere.
// The package (rrs_zw3d.ini) is written by RRS CAE in plain ASCII:
//   [section]
//   key=value          ; or # starts a comment line
#pragma once

#ifndef _CRT_SECURE_NO_WARNINGS
#define _CRT_SECURE_NO_WARNINGS
#endif

#include <cerrno>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <ctime>
#include <map>
#include <string>
#include <utility>
#include <vector>

#ifdef _WIN32
#ifndef WIN32_LEAN_AND_MEAN
#define WIN32_LEAN_AND_MEAN
#endif
#ifndef NOMINMAX
#define NOMINMAX
#endif
#include <windows.h>
#endif

namespace rrs {

using Section = std::map<std::string, std::string>;

struct Ini {
    std::map<std::string, Section> sections;

    const Section *get(const std::string &name) const {
        auto it = sections.find(name);
        return it == sections.end() ? nullptr : &it->second;
    }
    std::string str(const std::string &sec, const std::string &key,
                    const std::string &fallback = "") const {
        const Section *s = get(sec);
        if (!s) return fallback;
        auto it = s->find(key);
        return it == s->end() ? fallback : it->second;
    }
    // true when the key exists and is a finite number
    bool num(const std::string &sec, const std::string &key, double &out) const {
        std::string v = str(sec, key);
        if (v.empty()) return false;
        char *end = nullptr;
        errno = 0;
        double d = std::strtod(v.c_str(), &end);
        if (errno != 0 || end == v.c_str() || *end != '\0' || !std::isfinite(d)) return false;
        out = d;
        return true;
    }
};

inline std::string trim(const std::string &s) {
    size_t a = 0, b = s.size();
    while (a < b && (s[a] == ' ' || s[a] == '\t' || s[a] == '\r' || s[a] == '\n')) ++a;
    while (b > a && (s[b - 1] == ' ' || s[b - 1] == '\t' || s[b - 1] == '\r' || s[b - 1] == '\n')) --b;
    return s.substr(a, b - a);
}

inline Ini parseIni(const std::string &text) {
    Ini ini;
    std::string sec;
    size_t pos = 0;
    // skip a UTF-8 BOM if an editor added one
    if (text.size() >= 3 && (unsigned char)text[0] == 0xEF && (unsigned char)text[1] == 0xBB &&
        (unsigned char)text[2] == 0xBF)
        pos = 3;
    while (pos <= text.size()) {
        size_t nl = text.find('\n', pos);
        if (nl == std::string::npos) nl = text.size();
        std::string line = trim(text.substr(pos, nl - pos));
        pos = nl + 1;
        if (line.empty() || line[0] == ';' || line[0] == '#') continue;
        if (line.front() == '[' && line.back() == ']') {
            sec = trim(line.substr(1, line.size() - 2));
            ini.sections[sec];
            continue;
        }
        size_t eq = line.find('=');
        if (eq == std::string::npos) continue;
        ini.sections[sec][trim(line.substr(0, eq))] = trim(line.substr(eq + 1));
    }
    return ini;
}

// One material from a [material.N] section, in the order N = 1..material_count.
struct Material {
    std::string name, category, source;
    std::vector<std::pair<std::string, double>> values;  // INI key -> SI value
};

inline std::vector<Material> materials(const Ini &ini) {
    std::vector<Material> out;
    for (int i = 1; i < 1000; ++i) {
        std::string sec = "material." + std::to_string(i);
        const Section *s = ini.get(sec);
        if (!s) break;
        Material m;
        m.name = ini.str(sec, "name");
        m.category = ini.str(sec, "category");
        m.source = ini.str(sec, "source");
        for (const auto &kv : *s) {
            if (kv.first == "name" || kv.first == "category" || kv.first == "source") continue;
            double d = 0;
            if (ini.num(sec, kv.first, d)) m.values.emplace_back(kv.first, d);
        }
        if (!m.name.empty()) out.push_back(m);
    }
    return out;
}

// Opens a file whose path ZW3D handed over. ZW3D may pass UTF-8 or the ANSI code page,
// so on Windows try UTF-8 -> UTF-16 first and fall back to the narrow path.
inline FILE *openFile(const std::string &path, const char *mode) {
#ifdef _WIN32
    int n = MultiByteToWideChar(CP_UTF8, MB_ERR_INVALID_CHARS, path.c_str(), -1, nullptr, 0);
    if (n > 0) {
        std::wstring wpath((size_t)n, L'\0');
        MultiByteToWideChar(CP_UTF8, MB_ERR_INVALID_CHARS, path.c_str(), -1, &wpath[0], n);
        std::wstring wmode(mode, mode + std::strlen(mode));
        FILE *f = _wfopen(wpath.c_str(), wmode.c_str());
        if (f) return f;
    }
#endif
    return std::fopen(path.c_str(), mode);
}

inline bool readFile(const std::string &path, std::string &out) {
    FILE *f = openFile(path, "rb");
    if (!f) return false;
    out.clear();
    char buf[4096];
    size_t n;
    while ((n = std::fread(buf, 1, sizeof buf, f)) > 0) out.append(buf, n);
    std::fclose(f);
    return true;
}

inline bool writeFile(const std::string &path, const std::string &data) {
    FILE *f = openFile(path, "wb");
    if (!f) return false;
    bool ok = std::fwrite(data.data(), 1, data.size(), f) == data.size();
    return std::fclose(f) == 0 && ok;
}

// Folder part of a path, accepting both / and \ separators. Keeps the trailing separator.
inline std::string dirOf(const std::string &path) {
    size_t cut = path.find_last_of("/\\");
    return cut == std::string::npos ? std::string() : path.substr(0, cut + 1);
}

// Number text the Python side reads back exactly enough (same as RRS CAE writes).
inline std::string fmt(double v) {
    char buf[64];
    std::snprintf(buf, sizeof buf, "%.10g", v);
    return buf;
}

// Local time as 2026-10-07T13:45:00
inline std::string nowIso() {
    std::time_t t = std::time(nullptr);
    std::tm tmv{};
#ifdef _WIN32
    localtime_s(&tmv, &t);
#else
    localtime_r(&t, &tmv);
#endif
    char buf[32];
    std::strftime(buf, sizeof buf, "%Y-%m-%dT%H:%M:%S", &tmv);
    return buf;
}

// Values written to the report must stay on one line.
inline std::string oneLine(std::string s) {
    for (char &c : s)
        if (c == '\r' || c == '\n') c = ' ';
    return trim(s);
}

// Builds the report file section by section.
class Writer {
public:
    void section(const std::string &name) {
        if (!text_.empty()) text_ += "\r\n";
        text_ += "[" + name + "]\r\n";
    }
    void kv(const std::string &key, const std::string &value) {
        text_ += key + "=" + oneLine(value) + "\r\n";
    }
    void kv(const std::string &key, double value) { kv(key, fmt(value)); }
    void comment(const std::string &line) { text_ += "; " + oneLine(line) + "\r\n"; }
    const std::string &text() const { return text_; }

private:
    std::string text_;
};

}  // namespace rrs
