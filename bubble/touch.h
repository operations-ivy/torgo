// A finger on the bubble: held or not. No Arduino in here, so
// tests/test_bubble_layout.py can build and run it on the laptop
// (tests/bubble_touch_test.cpp).
//
// Waveshare's AXS5106L library reads the chip only after its interrupt, so a
// loop pass without one says nothing. The chip reports over and over while a
// finger is down and once with no points when it lifts; the finger is down
// from its first report until that, or until reports stop for RELEASE_MS.
#pragma once

#include <cstdint>

namespace bubble {

enum class Report { NONE, TOUCHING, LIFTED };
enum class Change { NONE, DOWN, UP };

class Hold {
 public:
  static constexpr uint32_t RELEASE_MS = 250;

  Change update(Report report, uint32_t now) {
    switch (report) {
      case Report::TOUCHING:
        last_ = now;
        if (!down_) {
          down_ = true;
          return Change::DOWN;
        }
        return Change::NONE;
      case Report::LIFTED:
        return release();
      case Report::NONE:
        return down_ && now - last_ >= RELEASE_MS ? release() : Change::NONE;
    }
    return Change::NONE;
  }

  bool down() const { return down_; }

 private:
  Change release() {
    if (!down_) {
      return Change::NONE;
    }
    down_ = false;
    return Change::UP;
  }

  bool down_ = false;
  uint32_t last_ = 0;
};

}  // namespace bubble
