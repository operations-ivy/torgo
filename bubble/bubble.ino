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

#include "geometry.h"
#include "layout.h"
#include "terminus_fonts.h"
#include "touch.h"

constexpr const char *FIRMWARE_VERSION = "0.1.2";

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

// Black, and the theme's brightest colours (homelab-context docs/theme.md).
constexpr uint16_t COLOR_BLACK = RGB565(0x00, 0x00, 0x00);
constexpr uint16_t COLOR_SCANLINE = RGB565(0x0C, 0x10, 0x18);
constexpr uint16_t COLOR_TEXT = RGB565(0xD4, 0xE3, 0xF5);
constexpr uint16_t COLOR_CYAN = RGB565(0x5F, 0xC4, 0xE8);
constexpr uint16_t COLOR_ICE = RGB565(0x8A, 0xDC, 0xF5);
constexpr uint16_t COLOR_VIOLET = RGB565(0x9B, 0x60, 0xE4);
constexpr uint16_t COLOR_PINK = RGB565(0xE0, 0x7A, 0x90);
constexpr uint16_t COLOR_MINT = RGB565(0x8F, 0xD4, 0xBD);
constexpr uint16_t COLOR_DIM = RGB565(0x3A, 0x43, 0x50);
// A cyan glow under the text, falling away over two pixels like the face's
// bloom, so the two screens meet halfway (the user, 2026-12-18: 0.1.1's one
// faint ring wasn't fuzzy enough).
constexpr uint16_t COLOR_HALO_NEAR = RGB565(0x2E, 0x62, 0x74);
constexpr uint16_t COLOR_HALO_FAR = RGB565(0x14, 0x2C, 0x35);
constexpr int16_t HALO_REACH = 2;

// The bubble's text: Terminus 16, 8x17 cells. Where everything goes depends
// on the rotation (geometry.h).
constexpr int16_t CELL_WIDTH = Terminus16Advance;
constexpr int16_t CELL_HEIGHT = Terminus16LineHeight;
constexpr int16_t SHADOW = 3;
uint8_t rotation = DEFAULT_ROTATION;
bubble::Geometry shape{};

constexpr uint32_t BEAT_MS = 2000;  // a heartbeat this often, both ways
constexpr uint32_t LINK_LOST_MS = 3 * BEAT_MS;  // no word from torgo this long: say so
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
char previous = 0;  // the last character on this line, redrawn over the next one's glow
String state = "idle";
bool linked = false;
uint32_t lastHeard = 0;
uint32_t lastBeat = 0;
uint32_t beats = 0;
String incoming;
bool overlong = false;
// A finger held anywhere on the screen is torgo's talk button while the
// bubble is connected: torgo records while it's down (README.md, "Serial").
bubble::Hold hold;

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

// Drawing.

struct Point {
  int16_t x;
  int16_t y;
};

void drawOutline(int16_t offset, uint16_t color) {
  // Clockwise from the top-left chamfer, its tail included.
  const Point outline[] = {
    {shape.left, static_cast<int16_t>(shape.top + shape.chamfer)},
    {static_cast<int16_t>(shape.left + shape.chamfer), shape.top},
    {shape.tailLeft, shape.top},
    {shape.tailTipX, shape.tailTipY},
    {shape.tailRight, shape.top},
    {shape.right, shape.top},
    {shape.right, static_cast<int16_t>(shape.bottom - shape.chamfer)},
    {static_cast<int16_t>(shape.right - shape.chamfer), shape.bottom},
    {shape.left, shape.bottom},
  };
  constexpr size_t corners = sizeof(outline) / sizeof(outline[0]);
  for (size_t index = 0; index < corners; ++index) {
    const Point &from = outline[index];
    const Point &to = outline[(index + 1) % corners];
    gfx->drawLine(from.x + offset, from.y + offset, to.x + offset, to.y + offset, color);
  }
}

void drawFrame() {
  gfx->fillScreen(COLOR_BLACK);
  for (int16_t y = 1; y < shape.height; y += 3) {  // faint scanlines behind everything
    gfx->drawFastHLine(0, y, shape.width, COLOR_SCANLINE);
  }
  drawOutline(SHADOW, COLOR_VIOLET);
  // Black inside the bubble and its tail, over the scanlines and the shadow.
  gfx->fillRect(shape.left + 1, shape.top + 1, shape.right - shape.left - 1, shape.bottom - shape.top - 1, COLOR_BLACK);
  gfx->fillTriangle(shape.tailLeft, shape.top, shape.tailTipX, shape.tailTipY, shape.tailRight, shape.top, COLOR_BLACK);
  gfx->fillTriangle(shape.left, shape.top, shape.left + shape.chamfer, shape.top, shape.left,
                    shape.top + shape.chamfer, COLOR_BLACK);
  gfx->fillTriangle(shape.right, shape.bottom, shape.right - shape.chamfer, shape.bottom, shape.right,
                    shape.bottom - shape.chamfer, COLOR_BLACK);
  drawOutline(0, COLOR_CYAN);
  // Pink ticks where the chamfers start, and a HUD scale down the right.
  gfx->fillRect(shape.left - 1, shape.top + shape.chamfer, 3, 6, COLOR_PINK);
  gfx->fillRect(shape.right - 1, shape.bottom - shape.chamfer - 6, 3, 6, COLOR_PINK);
  for (int16_t y = shape.top + 24; y < shape.bottom - shape.chamfer - 12; y += 12) {
    gfx->drawFastHLine(shape.right + 2, y, (y / 12) % 4 == 0 ? 4 : 2, COLOR_DIM);
  }
  gfx->setFont(&Terminus12Bold);
  gfx->setTextColor(COLOR_DIM);
  gfx->setCursor(shape.width - 7 * Terminus12BoldAdvance - 4, 14);
  gfx->print("TRG//01");
  gfx->drawFastHLine(0, shape.statusTop - 3, shape.width, COLOR_VIOLET);
}

void drawStatus() {
  gfx->fillRect(0, shape.statusTop, shape.width, shape.height - shape.statusTop, COLOR_BLACK);
  gfx->setFont(&Terminus12Bold);
  gfx->setCursor(4, shape.statusBaseline);
  gfx->setTextColor(COLOR_VIOLET);
  gfx->print("TORGO//");
  gfx->setTextColor(COLOR_ICE);
  String label = state;
  label.toUpperCase();
  gfx->print(label.substring(0, 11));
  const char *link = linked ? "LINK" : "NO LINK";
  gfx->setTextColor(linked ? COLOR_MINT : COLOR_PINK);
  gfx->setCursor(shape.width - 4 - static_cast<int16_t>(strlen(link)) * Terminus12BoldAdvance, shape.statusBaseline);
  gfx->print(link);
}

int16_t cellX(int cellColumn) { return shape.textLeft + cellColumn * CELL_WIDTH; }
int16_t cellY(int cellRow) { return shape.textTop + cellRow * CELL_HEIGHT; }

void clearText() {
  // Wider all round than the cells: the glow reaches that far.
  gfx->fillRect(shape.textLeft - HALO_REACH, shape.textTop - HALO_REACH, shape.columns * CELL_WIDTH + 2 * HALO_REACH,
                shape.rows * CELL_HEIGHT + 2 * HALO_REACH, COLOR_BLACK);
  previous = 0;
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

void put(char character) {
  eraseCursor();
  if (character == '\n') {
    ++row;
    column = 0;
    previous = 0;
    return;
  }
  if (row >= shape.rows) {  // the page is full: a new one
    clearText();
  }
  gfx->setFont(&Terminus16);
  int16_t left = cellX(column);
  int16_t baseline = cellY(row) + Terminus16Ascent;
  if (character != ' ') {
    // The glow first, the far ring then the near one, then the character.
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
  gfx->setTextColor(COLOR_TEXT);
  if (previous != 0 && previous != ' ' && column > 0) {
    // This glow reaches into the last character's cell: put it back on top.
    gfx->setCursor(cellX(column - 1), baseline);
    gfx->write(static_cast<uint8_t>(previous));
  }
  gfx->setCursor(left, baseline);
  gfx->write(static_cast<uint8_t>(character));
  previous = character;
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
    drawCursor(state == "thinking" ? COLOR_VIOLET : COLOR_CYAN);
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
  send(message);
}

void sendTouch(bool down) {
  JsonDocument message;
  message["touch"] = down ? "down" : "up";
  send(message);
}

// Waveshare's library sets this from the chip's interrupt and reads the chip
// only when it's set; without it, a pass says nothing either way.
extern bool g_touch_int_flag;

void readTouch(uint32_t now) {
  bool reported = g_touch_int_flag;
  bsp_touch_read();
  touch_data_t points;
  bubble::Report report = bubble::Report::NONE;
  if (bsp_touch_get_coordinates(&points)) {
    report = bubble::Report::TOUCHING;
  } else if (reported) {
    report = bubble::Report::LIFTED;  // the chip answered: no finger
  }
  switch (hold.update(report, now)) {
    case bubble::Change::DOWN:
      sendTouch(true);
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
  drawFrame();
  clearText();
  drawStatus();
}

void handle(const String &line, uint32_t now) {
  JsonDocument message;
  if (deserializeJson(message, line) != DeserializationError::Ok || !message.is<JsonObject>()) {
    return;
  }
  lastHeard = now;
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
      state = next;
      eraseCursor();
      drawStatus();
    }
  }
  if (message["backlight"].is<int>()) {
    setBacklight(message["backlight"].as<int>());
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
  // Where on the screen a finger is doesn't matter (anywhere is the talk
  // button), so the touch layer stays upright whatever the rotation.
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
  type(now);
  blink(now);
  bool heard = lastHeard != 0 && now - lastHeard < LINK_LOST_MS;
  if (heard != linked) {
    linked = heard;
    drawStatus();
  }
  if (now - lastBeat >= BEAT_MS) {
    lastBeat = now;
    sendBeat();
  }
  delay(5);
}
