// bubble/touch.h's tests, built and run by tests/test_bubble_layout.py.
#include <cstdio>

#include "touch.h"

using bubble::Change;
using bubble::Hold;
using bubble::Report;

static int failures = 0;

static void expect(Change got, Change wanted, const char *what) {
  if (got != wanted) {
    std::printf("FAIL %s: got %d, wanted %d\n", what, static_cast<int>(got), static_cast<int>(wanted));
    ++failures;
  }
}

int main() {
  {
    Hold hold;
    expect(hold.update(Report::NONE, 0), Change::NONE, "nothing, nothing");
    expect(hold.update(Report::TOUCHING, 10), Change::DOWN, "the first report is a press");
    expect(hold.update(Report::TOUCHING, 30), Change::NONE, "more reports are the same press");
    expect(hold.update(Report::NONE, 200), Change::NONE, "a quiet moment isn't a lift");
    expect(hold.update(Report::TOUCHING, 240), Change::NONE, "and the finger's still there");
    expect(hold.update(Report::LIFTED, 300), Change::UP, "the chip saying none is a lift");
    expect(hold.update(Report::LIFTED, 310), Change::NONE, "a second lift is nothing");
  }
  {
    Hold hold;
    hold.update(Report::TOUCHING, 1000);
    expect(hold.update(Report::NONE, 1000 + Hold::RELEASE_MS - 1), Change::NONE, "just under the timeout");
    expect(hold.update(Report::NONE, 1000 + Hold::RELEASE_MS), Change::UP, "reports stopping is a lift");
    expect(hold.update(Report::TOUCHING, 2000), Change::DOWN, "then a new press");
  }
  {
    Hold hold;
    hold.update(Report::TOUCHING, 0xFFFFFFF0u);  // 32 ms before 0x10, across the wrap
    expect(hold.update(Report::NONE, 0x00000010u), Change::NONE, "millis() wrapping isn't a lift");
  }
  if (failures == 0) {
    std::puts("ok");
  }
  return failures == 0 ? 0 : 1;
}
