// torgo's speech bubble: a Waveshare ESP32-C6-Touch-LCD-1.47 on torgo's USB.
//
// torgo's face (the Whisplay) never shows text; the answer is typed out here,
// a sentence at a time, as torgo plays it. torgo is the brain: it sends JSON
// lines over the USB serial port and this draws them (README.md, "Serial").
//
// Built by Jenkins (brick-cicd-config's build-torgo-bubble) with the versions
// in build.yaml, against Waveshare's own libraries for the board.

#include <Arduino_GFX_Library.h>
#include <ArduinoJson.h>
#include <Wire.h>
#include <esp_lcd_touch_axs5106l.h>

#include <string>
#include <vector>

#include "geometry.h"
#include "layout.h"
#include "terminus_fonts.h"
#include "touch.h"

constexpr const char *FIRMWARE_VERSION = "0.4.1";

// The board's wiring, from Waveshare's examples.
constexpr int8_t PIN_LCD_DC = 15;
constexpr int8_t PIN_LCD_CS = 14;
constexpr int8_t PIN_LCD_SCK = 1;
constexpr int8_t PIN_LCD_MOSI = 2;
constexpr int8_t PIN_LCD_RST = 22;
constexpr int8_t PIN_LCD_BACKLIGHT = 23;
constexpr int8_t PIN_I2C_SDA = 18;
constexpr int8_t PIN_I2C_SCL = 19;
constexpr int8_t PIN_TOUCH_RST = 20;
constexpr int8_t PIN_TOUCH_INT = 21;

// The panel upright is 172x320. The bubble sits on its side on torgo, so it
// starts a quarter turn clockwise (Arduino_GFX's rotation 1), landscape;
// torgo can send another ("rotation", README.md) without a new build.
constexpr int16_t PANEL_WIDTH = 172;
constexpr int16_t PANEL_HEIGHT = 320;
constexpr uint8_t DEFAULT_ROTATION = 1;

Arduino_DataBus *bus = new Arduino_HWSPI(PIN_LCD_DC, PIN_LCD_CS, PIN_LCD_SCK, PIN_LCD_MOSI);
// The panel is a JD9853: Waveshare drives it as an ST7789 with its own
// register setup (lcd_reg_init), and a 34-pixel column offset.
Arduino_GFX *gfx = new Arduino_ST7789(bus, PIN_LCD_RST, 0 /* rotation */, false /* IPS */, PANEL_WIDTH,
                                      PANEL_HEIGHT, 34, 0, 34, 0);

// Black, the text, and the cursor's two colours: cyan, violet while thinking.
constexpr uint16_t COLOR_BLACK = RGB565(0x00, 0x00, 0x00);
constexpr uint16_t COLOR_TEXT = RGB565(0xD4, 0xE3, 0xF5);
constexpr uint16_t COLOR_CYAN = RGB565(0x5F, 0xC4, 0xE8);
constexpr uint16_t COLOR_VIOLET = RGB565(0x9B, 0x60, 0xE4);
// A cyan glow under the text, falling away over two pixels like the face's
// bloom, so the two screens meet halfway (the user, 2026-12-18: 0.1.1's one
// faint ring wasn't fuzzy enough).
constexpr uint16_t COLOR_HALO_NEAR = RGB565(0x2E, 0x62, 0x74);
constexpr uint16_t COLOR_HALO_FAR = RGB565(0x14, 0x2C, 0x35);
// While torgo sleeps, the text goes a dark grey, unlit, and the backlight
// dims as well (the user, 2026-12-18: dim it, then dimmer still; half the
// face's sleeping grey, #3A4350).
constexpr uint16_t COLOR_ASLEEP = RGB565(0x1C, 0x21, 0x28);
constexpr int16_t HALO_REACH = 2;
// The battery gauge: green, and red once only the last segment is left.
constexpr uint16_t COLOR_GAUGE = RGB565(0x4C, 0xD9, 0x64);
constexpr uint16_t COLOR_GAUGE_LOW = RGB565(0xE8, 0x3A, 0x3A);

// Nothing on the screen but the text (the user, 2026-12-18): Terminus 20,
// 10x21 cells, over the whole screen; where depends on the rotation
// (geometry.h).
constexpr int16_t CELL_WIDTH = Terminus20Advance;
constexpr int16_t CELL_HEIGHT = Terminus20LineHeight;
uint8_t rotation = DEFAULT_ROTATION;
bubble::Geometry shape{};

constexpr uint32_t BEAT_MS = 2000;  // a heartbeat this often, both ways
constexpr uint32_t BLINK_MS = 500;
constexpr size_t LONGEST_LINE = 4096;  // a longer line from torgo is dropped

struct Typing {
  std::string text;  // wrapped: '\n' where a line starts
  size_t shown = 0;
  uint32_t started = 0;
  uint32_t ms = 1;
};

Typing typing;
int row = 0;
int column = 0;
bool cursorDrawn = false;
std::vector<std::string> page;  // what's on the screen, a line each, to draw it again
String state = "idle";
uint32_t lastBeat = 0;
uint32_t beats = 0;
String incoming;
bool overlong = false;
// A finger held anywhere on the screen is torgo's talk button while the
// bubble is connected: torgo records while it's down (README.md, "Serial").
bubble::Hold hold;
// A menu from torgo (its power menu): full-width bands, one an item, in place
// of the text until torgo sends an empty one. A touch then says which band.
std::vector<std::string> menu;
// The battery, from torgo ("battery", "charging"); -1 until it says.
int batteryPercent = -1;
bool batteryCharging = false;

// Waveshare's register setup for the JD9853 panel, as in their
// 01_gfx_helloworld example (Apache-2.0).
void lcd_reg_init() {
  static const uint8_t init_operations[] = {
    BEGIN_WRITE,
    WRITE_COMMAND_8, 0x11,  // 2: Out of sleep mode, no args, w/delay
    END_WRITE,
    DELAY, 120,

    BEGIN_WRITE,
    WRITE_C8_D16, 0xDF, 0x98, 0x53,
    WRITE_C8_D8, 0xB2, 0x23,

    WRITE_COMMAND_8, 0xB7,
    WRITE_BYTES, 4,
    0x00, 0x47, 0x00, 0x6F,

    WRITE_COMMAND_8, 0xBB,
    WRITE_BYTES, 6,
    0x1C, 0x1A, 0x55, 0x73, 0x63, 0xF0,

    WRITE_C8_D16, 0xC0, 0x44, 0xA4,
    WRITE_C8_D8, 0xC1, 0x16,

    WRITE_COMMAND_8, 0xC3,
    WRITE_BYTES, 8,
    0x7D, 0x07, 0x14, 0x06, 0xCF, 0x71, 0x72, 0x77,

    WRITE_COMMAND_8, 0xC4,
    WRITE_BYTES, 12,
    0x00, 0x00, 0xA0, 0x79, 0x0B, 0x0A, 0x16, 0x79, 0x0B, 0x0A, 0x16, 0x82,

    WRITE_COMMAND_8, 0xC8,
    WRITE_BYTES, 32,
    0x3F, 0x32, 0x29, 0x29, 0x27, 0x2B, 0x27, 0x28, 0x28, 0x26, 0x25, 0x17, 0x12, 0x0D, 0x04, 0x00, 0x3F, 0x32, 0x29, 0x29, 0x27, 0x2B, 0x27, 0x28, 0x28, 0x26, 0x25, 0x17, 0x12, 0x0D, 0x04, 0x00,

    WRITE_COMMAND_8, 0xD0,
    WRITE_BYTES, 5,
    0x04, 0x06, 0x6B, 0x0F, 0x00,

    WRITE_C8_D16, 0xD7, 0x00, 0x30,
    WRITE_C8_D8, 0xE6, 0x14,
    WRITE_C8_D8, 0xDE, 0x01,

    WRITE_COMMAND_8, 0xB7,
    WRITE_BYTES, 5,
    0x03, 0x13, 0xEF, 0x35, 0x35,

    WRITE_COMMAND_8, 0xC1,
    WRITE_BYTES, 3,
    0x14, 0x15, 0xC0,

    WRITE_C8_D16, 0xC2, 0x06, 0x3A,
    WRITE_C8_D16, 0xC4, 0x72, 0x12,
    WRITE_C8_D8, 0xBE, 0x00,
    WRITE_C8_D8, 0xDE, 0x02,

    WRITE_COMMAND_8, 0xE5,
    WRITE_BYTES, 3,
    0x00, 0x02, 0x00,

    WRITE_COMMAND_8, 0xE5,
    WRITE_BYTES, 3,
    0x01, 0x02, 0x00,

    WRITE_C8_D8, 0xDE, 0x00,
    WRITE_C8_D8, 0x35, 0x00,
    WRITE_C8_D8, 0x3A, 0x05,

    WRITE_COMMAND_8, 0x2A,
    WRITE_BYTES, 4,
    0x00, 0x22, 0x00, 0xCD,

    WRITE_COMMAND_8, 0x2B,
    WRITE_BYTES, 4,
    0x00, 0x00, 0x01, 0x3F,

    WRITE_C8_D8, 0xDE, 0x02,

    WRITE_COMMAND_8, 0xE5,
    WRITE_BYTES, 3,
    0x00, 0x02, 0x00,

    WRITE_C8_D8, 0xDE, 0x00,
    WRITE_C8_D8, 0x36, 0x00,
    WRITE_COMMAND_8, 0x21,
    END_WRITE,

    DELAY, 10,

    BEGIN_WRITE,
    WRITE_COMMAND_8, 0x29,  // 5: Main screen turn on, no args, w/delay
    END_WRITE
  };
  bus->batchOperation(init_operations, sizeof(init_operations));
}

// Drawing: only the text, on black.

int16_t cellX(int cellColumn) { return shape.textLeft + cellColumn * CELL_WIDTH; }
int16_t cellY(int cellRow) { return shape.textTop + cellRow * CELL_HEIGHT; }

void clearText() {
  // Wider all round than the cells: the glow reaches that far.
  gfx->fillRect(shape.textLeft - HALO_REACH, shape.textTop - HALO_REACH, shape.columns * CELL_WIDTH + 2 * HALO_REACH,
                shape.rows * CELL_HEIGHT + 2 * HALO_REACH, COLOR_BLACK);
  page.assign(shape.rows, std::string());
  row = 0;
  column = 0;
  cursorDrawn = false;
}

void eraseCursor() {
  if (cursorDrawn && row < shape.rows && column < shape.columns) {
    gfx->fillRect(cellX(column) + 1, cellY(row) + 2, CELL_WIDTH - 2, CELL_HEIGHT - 3, COLOR_BLACK);
  }
  cursorDrawn = false;
}

void drawCursor(uint16_t color) {
  if (row < shape.rows && column < shape.columns) {
    // A pixel in from the left and two from the top: the glow spilling into
    // this cell from the character before, and the line above, stays.
    gfx->fillRect(cellX(column) + 1, cellY(row) + 2, CELL_WIDTH - 2, CELL_HEIGHT - 3, color);
    cursorDrawn = true;
  }
}

bool asleep() { return state == "sleeping"; }

// The glow around a character, the far ring then the near one.
void drawGlow(char character, int16_t left, int16_t baseline) {
  constexpr int8_t FAR[][2] = {{-2, 0}, {2, 0}, {0, -2}, {0, 2}, {-1, -1}, {1, -1}, {-1, 1}, {1, 1}};
  constexpr int8_t NEAR[][2] = {{-1, 0}, {1, 0}, {0, -1}, {0, 1}};
  gfx->setTextColor(COLOR_HALO_FAR);
  for (const auto &offset : FAR) {
    gfx->setCursor(left + offset[0], baseline + offset[1]);
    gfx->write(static_cast<uint8_t>(character));
  }
  gfx->setTextColor(COLOR_HALO_NEAR);
  for (const auto &offset : NEAR) {
    gfx->setCursor(left + offset[0], baseline + offset[1]);
    gfx->write(static_cast<uint8_t>(character));
  }
}

void drawCharacter(char character, int16_t left, int16_t baseline) {
  gfx->setTextColor(asleep() ? COLOR_ASLEEP : COLOR_TEXT);
  gfx->setCursor(left, baseline);
  gfx->write(static_cast<uint8_t>(character));
}

int16_t baselineOf(int cellRow) { return cellY(cellRow) + Terminus20Ascent; }

// Everything on the page again, lit or asleep: every glow first, then every
// character, so no glow lands on a character.
void redrawPage() {
  gfx->fillRect(shape.textLeft - HALO_REACH, shape.textTop - HALO_REACH, shape.columns * CELL_WIDTH + 2 * HALO_REACH,
                shape.rows * CELL_HEIGHT + 2 * HALO_REACH, COLOR_BLACK);
  cursorDrawn = false;
  gfx->setFont(&Terminus20);
  for (bool glow : {true, false}) {
    if (glow && asleep()) {
      continue;
    }
    for (int line = 0; line < static_cast<int>(page.size()); ++line) {
      for (int cell = 0; cell < static_cast<int>(page[line].size()); ++cell) {
        char character = page[line][cell];
        if (character == ' ') {
          continue;
        }
        if (glow) {
          drawGlow(character, cellX(cell), baselineOf(line));
        } else {
          drawCharacter(character, cellX(cell), baselineOf(line));
        }
      }
    }
  }
}

void put(char character) {
  eraseCursor();
  if (character == '\n') {
    ++row;
    column = 0;
    return;
  }
  if (row >= shape.rows) {  // the page is full: a new one
    clearText();
  }
  gfx->setFont(&Terminus20);
  int16_t left = cellX(column);
  int16_t baseline = baselineOf(row);
  if (character != ' ' && !asleep()) {
    drawGlow(character, left, baseline);
    if (column > 0 && page[row].back() != ' ') {
      // This glow reaches into the last character's cell: put it back on top.
      drawCharacter(page[row].back(), cellX(column - 1), baseline);
    }
  }
  drawCharacter(character, left, baseline);
  page[row].push_back(character);
  ++column;
}

bool typingNow() { return typing.shown < typing.text.size(); }

void finishTyping() {
  while (typingNow()) {
    put(typing.text[typing.shown++]);
  }
}

void type(uint32_t now) {
  if (!typingNow()) {
    return;
  }
  uint32_t elapsed = now - typing.started;
  size_t due = elapsed >= typing.ms
                   ? typing.text.size()
                   : static_cast<size_t>(static_cast<uint64_t>(typing.text.size()) * elapsed / typing.ms);
  while (typing.shown < due) {
    put(typing.text[typing.shown++]);
  }
}

void blink(uint32_t now) {
  bool on = typingNow() || (now / BLINK_MS) % 2 == 0;
  if (on && !cursorDrawn) {
    drawCursor(asleep() ? COLOR_ASLEEP : state == "thinking" ? COLOR_VIOLET : COLOR_CYAN);
  } else if (!on && cursorDrawn) {
    eraseCursor();
  }
}

// Serial: one JSON object a line, both ways.

void send(JsonDocument &message) {
  serializeJson(message, Serial);
  Serial.print('\n');
}

void sendHello() {
  JsonDocument message;
  JsonObject hello = message["hello"].to<JsonObject>();
  hello["firmware"] = FIRMWARE_VERSION;
  hello["columns"] = shape.columns;
  hello["rows"] = shape.rows;
  hello["rotation"] = rotation;
  JsonArray has = hello["has"].to<JsonArray>();
  has.add("screen");
  has.add("backlight");
  has.add("touch");
  has.add("menu");
  has.add("battery");
  send(message);
}

void sendTouch(bool down, int item = -1) {
  JsonDocument message;
  message["touch"] = down ? "down" : "up";
  if (item >= 0) {
    message["item"] = item;
  }
  send(message);
}

// The menu: each item a band, outlined, its label centred and lit like the
// text. torgo decides what a tap on one means.
void drawMenu() {
  gfx->fillScreen(COLOR_BLACK);
  cursorDrawn = false;
  int count = static_cast<int>(menu.size());
  int16_t bandHeight = gfx->height() / count;
  gfx->setFont(&Terminus20);
  for (int item = 0; item < count; ++item) {
    int16_t top = item * bandHeight;
    gfx->drawRoundRect(bubble::MARGIN, top + bubble::MARGIN, gfx->width() - 2 * bubble::MARGIN,
                       bandHeight - 2 * bubble::MARGIN, 8, COLOR_CYAN);
    std::string label = bubble::ascii(menu[item].c_str());
    if (static_cast<int>(label.size()) > shape.columns) {
      label.resize(shape.columns);
    }
    int16_t left = (gfx->width() - static_cast<int16_t>(label.size()) * CELL_WIDTH) / 2;
    int16_t baseline = top + (bandHeight - CELL_HEIGHT) / 2 + Terminus20Ascent;
    for (bool glow : {true, false}) {
      for (size_t cell = 0; cell < label.size(); ++cell) {
        if (label[cell] == ' ') {
          continue;
        }
        int16_t at = left + static_cast<int16_t>(cell) * CELL_WIDTH;
        if (glow) {
          drawGlow(label[cell], at, baseline);
        } else {
          gfx->setTextColor(COLOR_TEXT);
          gfx->setCursor(at, baseline);
          gfx->write(static_cast<uint8_t>(label[cell]));
        }
      }
    }
  }
}

// The battery gauge down the right edge: GAUGE_SEGMENTS stacked, lit from the
// bottom. Not drawn under a menu, or before torgo has said.
void drawGauge() {
  if (!menu.empty() || batteryPercent < 0) {
    return;
  }
  int16_t left = gfx->width() - bubble::MARGIN - bubble::GAUGE_WIDTH;
  int16_t top = bubble::MARGIN;
  int16_t pitch = (gfx->height() - 2 * bubble::MARGIN) / bubble::GAUGE_SEGMENTS;
  int lit = bubble::segmentsLit(batteryPercent);
  uint16_t color = asleep() ? COLOR_ASLEEP : lit <= 1 ? COLOR_GAUGE_LOW : COLOR_GAUGE;
  for (int segment = 0; segment < bubble::GAUGE_SEGMENTS; ++segment) {
    // Segment 0 is the bottom one.
    int16_t y = top + (bubble::GAUGE_SEGMENTS - 1 - segment) * pitch;
    gfx->fillRect(left, y, bubble::GAUGE_WIDTH, pitch - 3, COLOR_BLACK);
    if (segment < lit) {
      gfx->fillRect(left, y, bubble::GAUGE_WIDTH, pitch - 3, color);
    } else {
      gfx->drawRect(left, y, bubble::GAUGE_WIDTH, pitch - 3, COLOR_HALO_FAR);
    }
  }
}

void setMenu(JsonArray items) {
  menu.clear();
  for (JsonVariant item : items) {
    if (item.is<const char *>()) {
      menu.emplace_back(item.as<const char *>());
    }
  }
  if (menu.empty()) {
    gfx->fillScreen(COLOR_BLACK);
    redrawPage();  // the text as it was
    drawGauge();
  } else {
    drawMenu();
  }
}

// Waveshare's library sets this from the chip's interrupt and reads the chip
// only when it's set; without it, a pass says nothing either way.
extern bool g_touch_int_flag;

void readTouch(uint32_t now) {
  bool reported = g_touch_int_flag;
  bsp_touch_read();
  touch_data_t points;
  bubble::Report report = bubble::Report::NONE;
  bool touching = bsp_touch_get_coordinates(&points);
  if (touching) {
    report = bubble::Report::TOUCHING;
  } else if (reported) {
    report = bubble::Report::LIFTED;  // the chip answered: no finger
  }
  switch (hold.update(report, now)) {
    case bubble::Change::DOWN:
      if (touching && !menu.empty()) {
        sendTouch(true, bubble::bandAt(points.coords[0].x, points.coords[0].y, rotation, PANEL_WIDTH, PANEL_HEIGHT,
                                       static_cast<int>(menu.size())));
      } else {
        sendTouch(true);
      }
      break;
    case bubble::Change::UP:
      sendTouch(false);
      break;
    case bubble::Change::NONE:
      break;
  }
}

void sendBeat() {
  JsonDocument message;
  message["beat"] = ++beats;
  send(message);
}

void setBacklight(int percent) {
  percent = constrain(percent, 0, 100);
  ledcWrite(PIN_LCD_BACKLIGHT, percent * 1023 / 100);
}

void startSentence(const char *text, uint32_t ms, uint32_t now) {
  finishTyping();
  std::string words = bubble::ascii(text);
  if (column > 0) {
    words.insert(0, 1, ' ');
  }
  typing.text = bubble::wrap(words, column, shape.columns);
  typing.shown = 0;
  typing.started = now;
  typing.ms = ms > 0 ? ms : 1;
}

// Turn the screen and draw everything again, empty.
void setRotation(uint8_t turned) {
  rotation = turned % 4;
  gfx->setRotation(rotation);
  shape = bubble::geometryFor(gfx->width(), gfx->height(), CELL_WIDTH, CELL_HEIGHT);
  typing = Typing();
  gfx->fillScreen(COLOR_BLACK);
  clearText();
  drawGauge();
}

void handle(const String &line, uint32_t now) {
  JsonDocument message;
  if (deserializeJson(message, line) != DeserializationError::Ok || !message.is<JsonObject>()) {
    return;
  }
  if (message["hello"].is<bool>()) {
    sendHello();
  }
  if (message["rotation"].is<int>() && message["rotation"].as<int>() != rotation) {
    setRotation(static_cast<uint8_t>(message["rotation"].as<int>()));
    sendHello();  // its columns and rows have changed
  }
  if (message["clear"].is<bool>()) {
    typing = Typing();
    clearText();
  }
  if (message["bubble"].is<const char *>()) {
    startSentence(message["bubble"].as<const char *>(), message["ms"] | 0u, now);
  }
  if (message["state"].is<const char *>()) {
    String next = message["state"].as<const char *>();
    if (next != state) {
      bool wasAsleep = asleep();
      eraseCursor();  // it comes back in the state's colour
      state = next;
      if (asleep() != wasAsleep) {
        redrawPage();  // dimmed for sleep, lit again on waking
        drawGauge();
      }
    }
  }
  if (message["backlight"].is<int>()) {
    setBacklight(message["backlight"].as<int>());
  }
  if (message["battery"].is<int>()) {
    int percent = constrain(message["battery"].as<int>(), 0, 100);
    bool charging = message["charging"] | false;
    if (percent != batteryPercent || charging != batteryCharging) {
      batteryPercent = percent;
      batteryCharging = charging;
      drawGauge();
    }
  }
  if (message["menu"].is<JsonArray>()) {
    setMenu(message["menu"].as<JsonArray>());
  }
}

void readSerial(uint32_t now) {
  while (Serial.available() > 0) {
    int received = Serial.read();
    if (received < 0) {
      break;
    }
    if (received == '\n') {
      if (!overlong) {
        handle(incoming, now);
      }
      incoming = "";
      overlong = false;
    } else if (incoming.length() < LONGEST_LINE) {
      incoming += static_cast<char>(received);
    } else {
      overlong = true;
    }
  }
}

void setup() {
  Serial.begin(115200);
  Serial.setTxTimeoutMs(0);  // never wait on torgo: if it isn't reading, drop it

  if (!gfx->begin()) {
    Serial.println("{\"error\":\"screen\"}");
  }
  lcd_reg_init();
  ledcAttach(PIN_LCD_BACKLIGHT, 5000, 10);
  // The touch layer stays upright whatever the rotation: anywhere is the
  // talk button, and bubble::bandAt turns a menu's touches itself.
  Wire.begin(PIN_I2C_SDA, PIN_I2C_SCL);
  bsp_touch_init(&Wire, PIN_TOUCH_RST, PIN_TOUCH_INT, 0, PANEL_WIDTH, PANEL_HEIGHT);
  setRotation(DEFAULT_ROTATION);
  setBacklight(100);
  incoming.reserve(256);
  sendHello();
}

void loop() {
  uint32_t now = millis();
  readSerial(now);
  readTouch(now);
  if (menu.empty()) {  // the menu covers the text: it waits until it closes
    type(now);
    blink(now);
  }
  if (now - lastBeat >= BEAT_MS) {
    lastBeat = now;
    sendBeat();
  }
  delay(5);
}
