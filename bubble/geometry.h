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

// The battery gauge: a thin column of segments down the right edge, with a
// gap before the text.
constexpr int16_t GAUGE_WIDTH = 4;
constexpr int16_t GAUGE_GAP = 4;
constexpr int GAUGE_SEGMENTS = 5;

inline Geometry geometryFor(int16_t width, int16_t height, int16_t cellWidth, int16_t cellHeight) {
  Geometry shape{};
  shape.width = width;
  shape.height = height;
  int16_t textWidth = width - GAUGE_WIDTH - GAUGE_GAP;
  shape.columns = (textWidth - 2 * MARGIN) / cellWidth;
  shape.rows = (height - 2 * MARGIN) / cellHeight;
  shape.textLeft = (textWidth - shape.columns * cellWidth) / 2;
  shape.textTop = (height - shape.rows * cellHeight) / 2;
  return shape;
}

// How many of the gauge's segments are lit for a charge in percent: any
// charge lights one, a full one all.
inline int segmentsLit(int percent) {
  if (percent <= 0) {
    return 0;
  }
  if (percent >= 100) {
    return GAUGE_SEGMENTS;
  }
  return (percent * GAUGE_SEGMENTS + 99) / 100;
}

// Which of `bands` equal, full-width bands (stacked down the screen as it's
// turned) a touch is in. The touch layer reports in the panel's upright
// coordinates whatever the turn (setup() keeps it at rotation 0), so this
// turns the point the way Arduino_GFX turns the screen: rotation 1 is a
// quarter turn clockwise, so the screen's top edge is the panel's right.
inline int bandAt(int px, int py, uint8_t rotation, int panelWidth, int panelHeight, int bands) {
  if (bands <= 0) {
    return -1;
  }
  int down = 0;
  int tall = 0;
  switch (rotation % 4) {
    case 1:
      down = panelWidth - 1 - px;
      tall = panelWidth;
      break;
    case 2:
      down = panelHeight - 1 - py;
      tall = panelHeight;
      break;
    case 3:
      down = px;
      tall = panelWidth;
      break;
    default:
      down = py;
      tall = panelHeight;
      break;
  }
  if (down < 0) {
    down = 0;
  }
  if (down >= tall) {
    down = tall - 1;
  }
  return down * bands / tall;
}

}  // namespace bubble
