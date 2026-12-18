// The bubble's text layout: no Arduino in here, so tests/test_bubble_layout.py
// can build and run it on the laptop (tests/bubble_layout_test.cpp).
#pragma once

#include <string>

namespace bubble {

// Only printable ASCII has glyphs (terminus_fonts.h). torgo folds its text to
// ASCII before sending it; anything else that still arrives shows as '?', one
// per UTF-8 character, and a line break or tab as a space.
inline std::string ascii(const std::string &text) {
  std::string out;
  out.reserve(text.size());
  for (unsigned char code : text) {
    if (code == '\n' || code == '\r' || code == '\t') {
      out += ' ';
    } else if (code >= 0x20 && code < 0x7F) {
      out += static_cast<char>(code);
    } else if (code >= 0xC0) {  // the first byte of a UTF-8 character
      out += '?';
    }  // the rest of a UTF-8 character, or a control byte: dropped
  }
  return out;
}

// `text` laid out on lines `columns` wide, the first starting at `column`:
// a '\n' where each new line starts. Words wrap whole, a word longer than a
// line is broken, and a line never starts with a space.
inline std::string wrap(const std::string &text, int column, int columns) {
  std::string out;
  out.reserve(text.size() + text.size() / columns + 1);
  for (std::string::size_type index = 0; index < text.size(); ++index) {
    char character = text[index];
    if (character == ' ') {
      if (column == 0) {
        continue;
      }
      auto end = text.find(' ', index + 1);
      int word = static_cast<int>((end == std::string::npos ? text.size() : end) - index - 1);
      if (column + 1 + word > columns && word <= columns) {
        out += '\n';
        column = 0;
        continue;
      }
    } else if (column == columns) {  // a word as long as the line, or longer
      out += '\n';
      column = 0;
    }
    if (column == columns) {  // a space at the very end of a full line
      out += '\n';
      column = 0;
      continue;
    }
    out += character;
    ++column;
  }
  return out;
}

}  // namespace bubble
