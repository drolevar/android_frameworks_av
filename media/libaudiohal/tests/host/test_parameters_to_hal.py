#!/usr/bin/env python3
"""Run extracted CoreConversionHelperHidl::parametersToHal with ASan/UBSan (host g++ required).

Usage: python3 media/libaudiohal/tests/host/test_parameters_to_hal.py [git_revision]
Executes production CoreConversionHelperHidl::parametersToHal() against a minimal
host model of android::String8, ParameterValue, hidl_vec, and AudioParameter.
"""

from __future__ import annotations

import pathlib
import subprocess
import sys
import tempfile

HAL = pathlib.Path(__file__).resolve().parents[2]
WT = HAL.parents[1]

source = (HAL / "impl/CoreConversionHelperHidl.cpp").read_text(encoding="utf-8")
if len(sys.argv) > 1:
    source = subprocess.check_output(
        ["git", "-C", str(WT), "show", f"{sys.argv[1]}:media/libaudiohal/impl/CoreConversionHelperHidl.cpp"],
        text=True,
    )

start_marker = "void CoreConversionHelperHidl::parametersToHal("
end_marker = "CoreConversionHelperHidl::CoreConversionHelperHidl("
fn_body = source[source.index(start_marker) : source.index(end_marker)]

harness = (
    r"""
#include <algorithm>
#include <cassert>
#include <iostream>
#include <string>
#include <utility>
#include <vector>

namespace android {

struct String8 {
    std::string data;
    String8() = default;
    explicit String8(const char* s) : data(s ? s : "") {}
    explicit String8(const std::string& s) : data(s) {}
    const char* c_str() const { return data.c_str(); }
    String8& operator+=(const char* s) {
        data += (s ? s : "");
        return *this;
    }
    String8& operator+=(const String8& o) {
        data += o.data;
        return *this;
    }
};

struct HidlString {
    std::string data;
    HidlString() = default;
    HidlString(const char* s) : data(s ? s : "") {}
    HidlString(std::string s) : data(std::move(s)) {}
    const char* c_str() const { return data.c_str(); }
    bool empty() const { return data.empty(); }
};

struct ParameterValue {
    HidlString key;
    HidlString value;
};

template <typename T>
struct hidl_vec : public std::vector<T> {
    using std::vector<T>::vector;
};

class AudioParameter {
public:
    void add(const String8& key, const String8& value) {
        for (auto& kv : params_) {
            if (kv.first.data == key.data) {
                kv.second = value;
                return;
            }
        }
        params_.emplace_back(key, value);
    }

    String8 keysToString() const { return toStringImpl(false); }
    String8 toString() const { return toStringImpl(true); }

private:
    String8 toStringImpl(bool useValues) const {
        String8 str("");
        for (size_t i = 0; i < params_.size(); ++i) {
            str += params_[i].first;
            if (useValues) {
                str += "=";
                str += params_[i].second;
            }
            if (i + 1 < params_.size()) {
                str += ";";
            }
        }
        return str;
    }

    std::vector<std::pair<String8, String8>> params_;
};

struct CoreConversionHelperHidl {
    static void parametersToHal(const hidl_vec<ParameterValue>& parameters, String8* values);
};

"""
    + fn_body
    + r"""
}  // namespace android

using android::CoreConversionHelperHidl;
using android::ParameterValue;
using android::String8;
using android::hidl_vec;

static std::string runCase(const std::vector<std::pair<std::string, std::string>>& items) {
    hidl_vec<ParameterValue> params;
    for (const auto& it : items) {
        params.push_back(ParameterValue{it.first, it.second});
    }
    String8 out;
    CoreConversionHelperHidl::parametersToHal(params, &out);
    return out.data;
}

int main() {
    // 1. EMUI voice_proxy_get_status returns bare key without '='
    assert(runCase({{"voice_proxy_ok", ""}}) == "voice_proxy_ok");
    // 2. EMUI _get_om_data bare string
    assert(runCase({{"1 2 3 4", ""}}) == "1 2 3 4");
    // 3. EMUI _get_ims_config_result byte 0 (empty) and byte 1 ("\x01")
    assert(runCase({{"", ""}}) == "");
    assert(runCase({{"\x01", ""}}) == "\x01");
    // 4. Standard single key=value query preserves '='
    assert(runCase({{"key", "val"}}) == "key=val");
    // 5. Multiple parameters preserve '=' even when one value is empty
    assert(runCase({{"a", ""}, {"b", "1"}}) == "a=;b=1");
    // 6. Empty vector returns empty string
    assert(runCase({}) == "");
    std::cout << "7 parametersToHal assertions passed\n";
    return 0;
}
"""
)

with tempfile.TemporaryDirectory(prefix="audio5-params-") as d:
    p = pathlib.Path(d)
    cpp = p / "test.cpp"
    exe = p / "test"
    cpp.write_text(harness, encoding="utf-8")
    subprocess.run(
        [
            "g++",
            "-std=c++17",
            "-Wall",
            "-Wextra",
            "-Werror",
            "-fsanitize=address,undefined",
            "-fno-omit-frame-pointer",
            str(cpp),
            "-o",
            str(exe),
        ],
        check=True,
    )
    subprocess.run([str(exe)], check=True)
