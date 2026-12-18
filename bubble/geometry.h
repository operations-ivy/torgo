// Where everything goes on the bubble's screen, for its size in either
// orientation. No Arduino in here, so tests/test_bubble_layout.py can build
// and run it on the laptop (tests/bubble_geometry_test.cpp).
#pragma once

#include <cstdint>

namespace bubble {

struct Geometry {
  int16_t width;
  int16_t height;
  // The bubble: chamfered top-left and bottom-right, its tail up and to the
  // left, toward the face.
  int16_t left;
  int16_t top;
  int16_t right;
  int16_t bottom;
  int16_t chamfer;
  int16_t tailTipX;
  int16_t tailTipY;
  int16_t tailLeft;
  int16_t tailRight;
  // The text inside it, in cells of the body font.
  int16_t textLeft;
  int16_t textTop;
  int columns;
  int rows;
  // The status line along the bottom.
  int16_t statusTop;
  int16_t statusBaseline;
};

constexpr int16_t MARGIN = 10;  // between the bubble's edge and its text

inline Geometry geometryFor(int16_t width, int16_t height, int16_t cellWidth, int16_t cellHeight) {
  Geometry shape{};
  shape.width = width;
  shape.height = height;
  shape.left = 4;
  shape.top = height > width ? 30 : 24;  // a wide screen spares less for the tail
  shape.right = width - 7;  // room for the shadow and the scale beside it
  shape.bottom = height - 34;
  shape.chamfer = 12;
  shape.tailTipX = 6;
  shape.tailTipY = 4;
  shape.tailLeft = 24;
  shape.tailRight = 44;
  shape.textLeft = shape.left + MARGIN;
  shape.textTop = shape.top + MARGIN;
  shape.columns = (shape.right - shape.left - 2 * MARGIN) / cellWidth;
  shape.rows = (shape.bottom - shape.top - 2 * MARGIN) / cellHeight;
  shape.statusTop = height - 24;
  shape.statusBaseline = height - 8;
  return shape;
}

}  // namespace bubble
