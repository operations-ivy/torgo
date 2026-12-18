// Where the text goes on the bubble's screen, for its size in either
// orientation: nothing else is drawn, so it has the whole screen, centred.
// No Arduino in here, so tests/test_bubble_layout.py can build and run it on
// the laptop (tests/bubble_geometry_test.cpp).
#pragma once

#include <cstdint>

namespace bubble {

struct Geometry {
  int16_t width;
  int16_t height;
  // The text, in cells of the font.
  int16_t textLeft;
  int16_t textTop;
  int columns;
  int rows;
};

// Kept clear at every edge: the glow around the text reaches two pixels, and
// the panel's rounded corners a few more.
constexpr int16_t MARGIN = 6;

inline Geometry geometryFor(int16_t width, int16_t height, int16_t cellWidth, int16_t cellHeight) {
  Geometry shape{};
  shape.width = width;
  shape.height = height;
  shape.columns = (width - 2 * MARGIN) / cellWidth;
  shape.rows = (height - 2 * MARGIN) / cellHeight;
  shape.textLeft = (width - shape.columns * cellWidth) / 2;
  shape.textTop = (height - shape.rows * cellHeight) / 2;
  return shape;
}

}  // namespace bubble
