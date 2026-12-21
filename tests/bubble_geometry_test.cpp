// bubble/geometry.h's tests, built and run by tests/test_bubble_layout.py.
#include <cstdio>

#include "geometry.h"

static int failures = 0;

static void expect(bool good, const char *what) {
  if (!good) {
    std::printf("FAIL %s\n", what);
    ++failures;
  }
}

// Terminus 20: 10x21 cells.
static void fits(const bubble::Geometry &shape, const char *what) {
  expect(shape.textLeft >= bubble::MARGIN && shape.textTop >= bubble::MARGIN, what);
  expect(shape.textLeft + shape.columns * 10 <= shape.width - bubble::MARGIN - bubble::GAUGE_WIDTH - bubble::GAUGE_GAP, what);
  expect(shape.textTop + shape.rows * 21 <= shape.height - bubble::MARGIN, what);
  // Centred: the same space either side, give or take a pixel.
  int spareX = shape.width - bubble::GAUGE_WIDTH - bubble::GAUGE_GAP - shape.columns * 10;
  expect(shape.textLeft == spareX / 2, what);
}

int main() {
  bubble::Geometry sideways = bubble::geometryFor(320, 172, 10, 21);
  expect(sideways.columns == 29 && sideways.rows == 7, "sideways: 29x7, a column for the gauge");
  fits(sideways, "sideways fits");

  bubble::Geometry upright = bubble::geometryFor(172, 320, 10, 21);
  expect(upright.columns == 15 && upright.rows == 14, "upright: 15x14, a column for the gauge");
  fits(upright, "upright fits");

  // The power menu's bands: the panel is 172 wide, 320 tall, upright.
  expect(bubble::bandAt(86, 10, 0, 172, 320, 2) == 0, "upright: near the top is the first band");
  expect(bubble::bandAt(86, 310, 0, 172, 320, 2) == 1, "upright: near the bottom is the second");
  expect(bubble::bandAt(170, 160, 1, 172, 320, 2) == 0, "turned once: the panel's right is the top");
  expect(bubble::bandAt(2, 160, 1, 172, 320, 2) == 1, "turned once: the panel's left is the bottom");
  expect(bubble::bandAt(86, 310, 2, 172, 320, 2) == 0, "turned twice: the panel's bottom is the top");
  expect(bubble::bandAt(2, 160, 3, 172, 320, 2) == 0, "turned three times: the panel's left is the top");
  expect(bubble::bandAt(500, 500, 1, 172, 320, 2) == 0, "off the panel: clamped to an edge");
  expect(bubble::bandAt(10, 10, 0, 172, 320, 0) == -1, "no bands: none");
  expect(bubble::bandAt(86, 319, 0, 172, 320, 3) == 2, "three bands: the last");

  // The battery gauge's segments.
  expect(bubble::segmentsLit(0) == 0, "empty: none lit");
  expect(bubble::segmentsLit(1) == 1, "nearly empty: one lit");
  expect(bubble::segmentsLit(20) == 1, "a fifth: one");
  expect(bubble::segmentsLit(21) == 2, "just over a fifth: two");
  expect(bubble::segmentsLit(90) == 5, "ninety: all five");
  expect(bubble::segmentsLit(100) == 5, "full: all five");
  expect(bubble::segmentsLit(130) == 5, "over full: all five");

  if (failures == 0) {
    std::puts("ok");
  }
  return failures == 0 ? 0 : 1;
}
