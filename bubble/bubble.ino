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

#include "layout.h"
#include "terminus_fonts.h"

constexpr const char *FIRMWARE_VERSION = "0.1.0";

// The board's wiring, from Waveshare's examples.
constexpr int8_t PIN_LCD_DC = 15;
constexpr int8_t PIN_LCD_CS = 14;
constexpr int8_t PIN_LCD_SCK = 1;
constexpr int8_t PIN_LCD_MOSI = 2;
constexpr int8_t PIN_LCD_RST = 22;
constexpr int8_t PIN_LCD_BACKLIGHT = 23;

constexpr int16_t WIDTH = 172;
constexpr int16_t HEIGHT = 320;

Arduino_DataBus *bus = new Arduino_HWSPI(PIN_LCD_DC, PIN_LCD_CS, PIN_LCD_SCK, PIN_LCD_MOSI);
// The panel is a JD9853: Waveshare drives it as an ST7789 with its own
// register setup (lcd_reg_init), and a 34-pixel column offset.
Arduino_GFX *gfx = new Arduino_ST7789(bus, PIN_LCD_RST, 0 /* rotation */, false /* IPS */, WIDTH, HEIGHT,
                                      34, 0, 34, 0);

// Black, and the theme's brightest colours (homelab-context docs/theme.md).
constexpr uint16_t BLACK = RGB565(0x00, 0x00, 0x00);
constexpr uint16_t SCANLINE = RGB565(0x0C, 0x10, 0x18);
constexpr uint16_t TEXT = RGB565(0xD4, 0xE3, 0xF5);
constexpr uint16_t CYAN = RGB565(0x5F, 0xC4, 0xE8);
constexpr uint16_t ICE = RGB565(0x8A, 0xDC, 0xF5);
constexpr uint16_t VIOLET = RGB565(0x9B, 0x60, 0xE4);
constexpr uint16_t PINK = RGB565(0xE0, 0x7A, 0x90);
constexpr uint16_t MINT = RGB565(0x8F, 0xD4, 0xBD);
constexpr uint16_t DIM = RGB565(0x3A, 0x43, 0x50);

// The bubble: chamfered top-left and bottom-right, a violet shadow, its tail
// up and to the left, toward the face.
constexpr int16_t BUBBLE_LEFT = 4;
constexpr int16_t BUBBLE_TOP = 30;
constexpr int16_t BUBBLE_RIGHT = 165;
constexpr int16_t BUBBLE_BOTTOM = 286;
constexpr int16_t CHAMFER = 12;
constexpr int16_t SHADOW = 3;
constexpr int16_t TAIL_TIP_X = 6;
constexpr int16_t TAIL_TIP_Y = 4;
constexpr int16_t TAIL_LEFT = 24;
constexpr int16_t TAIL_RIGHT = 44;

// Text inside it: Terminus 16, 8x17 cells.
constexpr int16_t TEXT_LEFT = BUBBLE_LEFT + 10;
constexpr int16_t TEXT_TOP = BUBBLE_TOP + 10;
constexpr int16_t CELL_WIDTH = Terminus16Advance;
constexpr int16_t CELL_HEIGHT = Terminus16LineHeight;
constexpr int COLUMNS = (BUBBLE_RIGHT - BUBBLE_LEFT - 20) / CELL_WIDTH;
constexpr int ROWS = (BUBBLE_BOTTOM - BUBBLE_TOP - 20) / CELL_HEIGHT;

// The status line along the bottom.
constexpr int16_t STATUS_TOP = 296;
constexpr int16_t STATUS_BASELINE = 312;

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
String state = "idle";
bool linked = false;
uint32_t lastHeard = 0;
uint32_t lastBeat = 0;
uint32_t beats = 0;
String incoming;
bool overlong = false;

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

// The bubble's outline, clockwise from the top-left chamfer, its tail included.
constexpr Point OUTLINE[] = {
  {BUBBLE_LEFT, BUBBLE_TOP + CHAMFER},
  {BUBBLE_LEFT + CHAMFER, BUBBLE_TOP},
  {TAIL_LEFT, BUBBLE_TOP},
  {TAIL_TIP_X, TAIL_TIP_Y},
  {TAIL_RIGHT, BUBBLE_TOP},
  {BUBBLE_RIGHT, BUBBLE_TOP},
  {BUBBLE_RIGHT, BUBBLE_BOTTOM - CHAMFER},
  {BUBBLE_RIGHT - CHAMFER, BUBBLE_BOTTOM},
  {BUBBLE_LEFT, BUBBLE_BOTTOM},
};

void drawOutline(int16_t offset, uint16_t color) {
  constexpr size_t corners = sizeof(OUTLINE) / sizeof(OUTLINE[0]);
  for (size_t index = 0; index < corners; ++index) {
    const Point &from = OUTLINE[index];
    const Point &to = OUTLINE[(index + 1) % corners];
    gfx->drawLine(from.x + offset, from.y + offset, to.x + offset, to.y + offset, color);
  }
}

void drawFrame() {
  gfx->fillScreen(BLACK);
  for (int16_t y = 1; y < HEIGHT; y += 3) {  // faint scanlines behind everything
    gfx->drawFastHLine(0, y, WIDTH, SCANLINE);
  }
  drawOutline(SHADOW, VIOLET);
  // Black inside the bubble and its tail, over the scanlines and the shadow.
  gfx->fillRect(BUBBLE_LEFT + 1, BUBBLE_TOP + 1, BUBBLE_RIGHT - BUBBLE_LEFT - 1, BUBBLE_BOTTOM - BUBBLE_TOP - 1, BLACK);
  gfx->fillTriangle(TAIL_LEFT, BUBBLE_TOP, TAIL_TIP_X, TAIL_TIP_Y, TAIL_RIGHT, BUBBLE_TOP, BLACK);
  gfx->fillTriangle(BUBBLE_LEFT, BUBBLE_TOP, BUBBLE_LEFT + CHAMFER, BUBBLE_TOP, BUBBLE_LEFT, BUBBLE_TOP + CHAMFER, BLACK);
  gfx->fillTriangle(BUBBLE_RIGHT, BUBBLE_BOTTOM, BUBBLE_RIGHT - CHAMFER, BUBBLE_BOTTOM, BUBBLE_RIGHT, BUBBLE_BOTTOM - CHAMFER, BLACK);
  drawOutline(0, CYAN);
  // Pink ticks where the chamfers start, and a HUD scale down the right.
  gfx->fillRect(BUBBLE_LEFT - 1, BUBBLE_TOP + CHAMFER, 3, 6, PINK);
  gfx->fillRect(BUBBLE_RIGHT - 1, BUBBLE_BOTTOM - CHAMFER - 6, 3, 6, PINK);
  for (int16_t y = BUBBLE_TOP + 24; y < BUBBLE_BOTTOM - CHAMFER - 12; y += 12) {
    gfx->drawFastHLine(BUBBLE_RIGHT + 2, y, (y / 12) % 4 == 0 ? 4 : 2, DIM);
  }
  gfx->setFont(&Terminus12Bold);
  gfx->setTextColor(DIM);
  gfx->setCursor(WIDTH - 7 * Terminus12BoldAdvance - 4, 14);
  gfx->print("TRG//01");
  gfx->drawFastHLine(0, STATUS_TOP - 3, WIDTH, VIOLET);
}

void drawStatus() {
  gfx->fillRect(0, STATUS_TOP, WIDTH, HEIGHT - STATUS_TOP, BLACK);
  gfx->setFont(&Terminus12Bold);
  gfx->setCursor(4, STATUS_BASELINE);
  gfx->setTextColor(VIOLET);
  gfx->print("TORGO//");
  gfx->setTextColor(ICE);
  String label = state;
  label.toUpperCase();
  gfx->print(label.substring(0, 11));
  const char *link = linked ? "LINK" : "NO LINK";
  gfx->setTextColor(linked ? MINT : PINK);
  gfx->setCursor(WIDTH - 4 - static_cast<int16_t>(strlen(link)) * Terminus12BoldAdvance, STATUS_BASELINE);
  gfx->print(link);
}

int16_t cellX(int cellColumn) { return TEXT_LEFT + cellColumn * CELL_WIDTH; }
int16_t cellY(int cellRow) { return TEXT_TOP + cellRow * CELL_HEIGHT; }

void clearText() {
  gfx->fillRect(TEXT_LEFT, TEXT_TOP, COLUMNS * CELL_WIDTH, ROWS * CELL_HEIGHT, BLACK);
  row = 0;
  column = 0;
  cursorDrawn = false;
}

void eraseCursor() {
  if (cursorDrawn && row < ROWS && column < COLUMNS) {
    gfx->fillRect(cellX(column), cellY(row) + 1, CELL_WIDTH, CELL_HEIGHT - 2, BLACK);
  }
  cursorDrawn = false;
}

void drawCursor(uint16_t color) {
  if (row < ROWS && column < COLUMNS) {
    gfx->fillRect(cellX(column), cellY(row) + 1, CELL_WIDTH, CELL_HEIGHT - 2, color);
    cursorDrawn = true;
  }
}

void put(char character) {
  eraseCursor();
  if (character == '\n') {
    ++row;
    column = 0;
    return;
  }
  if (row >= ROWS) {  // the page is full: a new one
    clearText();
  }
  gfx->setFont(&Terminus16);
  gfx->setTextColor(TEXT);
  gfx->setCursor(cellX(column), cellY(row) + Terminus16Ascent);
  gfx->write(static_cast<uint8_t>(character));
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
    drawCursor(state == "thinking" ? VIOLET : CYAN);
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
  hello["columns"] = COLUMNS;
  hello["rows"] = ROWS;
  JsonArray has = hello["has"].to<JsonArray>();
  has.add("screen");
  has.add("backlight");
  send(message);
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
  typing.text = bubble::wrap(words, column, COLUMNS);
  typing.shown = 0;
  typing.started = now;
  typing.ms = ms > 0 ? ms : 1;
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
  gfx->setRotation(0);
  ledcAttach(PIN_LCD_BACKLIGHT, 5000, 10);
  drawFrame();
  drawStatus();
  setBacklight(100);
  incoming.reserve(256);
  sendHello();
}

void loop() {
  uint32_t now = millis();
  readSerial(now);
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
