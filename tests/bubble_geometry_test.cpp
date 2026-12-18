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
  expect(shape.textLeft + shape.columns * 10 <= shape.width - bubble::MARGIN, what);
  expect(shape.textTop + shape.rows * 21 <= shape.height - bubble::MARGIN, what);
  // Centred: the same space either side, give or take a pixel.
  int spareX = shape.width - shape.columns * 10;
  expect(shape.textLeft == spareX / 2, what);
}

int main() {
  bubble::Geometry sideways = bubble::geometryFor(320, 172, 10, 21);
  expect(sideways.columns == 30 && sideways.rows == 7, "sideways: 30x7");
  fits(sideways, "sideways fits");

  bubble::Geometry upright = bubble::geometryFor(172, 320, 10, 21);
  expect(upright.columns == 16 && upright.rows == 14, "upright: 16x14");
  fits(upright, "upright fits");

  if (failures == 0) {
    std::puts("ok");
  }
  return failures == 0 ? 0 : 1;
}
