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

static void fits(const bubble::Geometry &shape, const char *what) {
  // Terminus 16: 8x17 cells.
  expect(shape.textLeft + shape.columns * 8 <= shape.right - bubble::MARGIN + 7, what);
  expect(shape.textTop + shape.rows * 17 <= shape.bottom, what);
  expect(shape.bottom < shape.statusTop - 3, what);  // the line above the status
  expect(shape.statusBaseline < shape.height, what);
  expect(shape.tailTipY < shape.top && shape.tailRight < shape.right, what);
}

int main() {
  bubble::Geometry upright = bubble::geometryFor(172, 320, 8, 17);
  expect(upright.columns == 17 && upright.rows == 13, "upright: 17x13");
  fits(upright, "upright fits");

  bubble::Geometry sideways = bubble::geometryFor(320, 172, 8, 17);
  expect(sideways.columns == 36 && sideways.rows == 5, "sideways: 36x5");
  fits(sideways, "sideways fits");

  if (failures == 0) {
    std::puts("ok");
  }
  return failures == 0 ? 0 : 1;
}
