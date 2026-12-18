// bubble/layout.h's tests, built and run by tests/test_bubble_layout.py.
#include <cstdio>
#include <string>

#include "layout.h"

static int failures = 0;

static void expect(const std::string &got, const std::string &wanted, const char *what) {
  if (got != wanted) {
    std::printf("FAIL %s: got [%s], wanted [%s]\n", what, got.c_str(), wanted.c_str());
    ++failures;
  }
}

int main() {
  using bubble::ascii;
  using bubble::wrap;

  expect(ascii("plain text"), "plain text", "ascii keeps printable ASCII");
  expect(ascii("caf\xC3\xA9 \xE2\x80\x94 ok"), "caf? ? ok", "ascii shows one ? per UTF-8 character");
  expect(ascii("two\nlines\tand\x07 bell"), "two lines and bell", "ascii: line breaks and tabs are spaces");

  expect(wrap("the quick brown fox", 0, 10), "the quick\nbrown fox", "words wrap whole");
  expect(wrap("abc defgh", 0, 9), "abc defgh", "a word that just fits stays");
  expect(wrap("abc defghi", 0, 9), "abc\ndefghi", "a word one too long moves down");
  expect(wrap("abcdefghijklm", 0, 5), "abcde\nfghij\nklm", "a word longer than a line breaks");
  expect(wrap(" leading", 0, 10), "leading", "no space at a line's start");
  expect(wrap(" next one", 7, 10), "\nnext one", "a sentence that won't fit after the last starts a line");
  expect(wrap(" ok", 5, 10), " ok", "a sentence that fits follows the last");
  expect(wrap("abcde fg", 0, 5), "abcde\nfg", "the space after a full line goes");
  expect(wrap("", 3, 10), "", "nothing stays nothing");

  if (failures == 0) {
    std::puts("ok");
  }
  return failures == 0 ? 0 : 1;
}
