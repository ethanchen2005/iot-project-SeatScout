/**
 * OLED screen layout for the display node (128 x 64, monochrome).
 * Only Adafruit_GFX drawing, no Wi-Fi or MQTT, so the same code can render previews on a PC.
 *
 *   y  0-11  header   SEAT 01                [report dot] [link]
 *   y 18-33  status   [icon]  NO ONE
 *   y 37-53  detail           for 34 min / check for bags
 *   y 56-63  context  [sun] 126 lx  [thermo] 22.4°  [drop] 55%
 */
#pragma once
#include <Adafruit_GFX.h>
#include <math.h>
#include <stdio.h>
#include <string.h>

namespace ui {

// Pixel colours on a monochrome screen
constexpr uint16_t ON = 1;
constexpr uint16_t OFF = 0;

constexpr uint32_t RECENT_S = 600;  // under 10 min empty: may come back (same as the phone app)

// The four screens (same wording as the phone app)
enum Status : uint8_t {
  NO_ONE,   // empty for 10 min or more
  LEFT,     // empty for less than 10 min, may be a short break
  IN_USE,   // someone is at the seat
  NO_DATA   // no fresh report: connection lost or sensor silent
};

// Everything one frame needs; filled in by display_node.ino
struct Screen {
  const char *seat;     // e.g. "seat01"
  Status status;
  uint32_t awaySec;     // seconds without a person
  float lux, tempC, humidity;  // NAN = no reading
  const char *reason;   // why there is no data (NO_DATA only)
  bool online;          // Wi-Fi and broker connected
  bool pulse;           // a report just arrived
};

// Sensing node presence + time away -> screen status.
// A report that is not fresh always gives NO_DATA.
inline Status statusOf(const char *presence, uint32_t awaySec, bool fresh) {
  if (!fresh) return NO_DATA;
  if (!strcmp(presence, "PRESENT")) return IN_USE;
  if (!strcmp(presence, "ABSENT")) return awaySec < RECENT_S ? LEFT : NO_ONE;
  return NO_DATA;
}

// Ease-out for the slide-in: fast start, gentle stop (t from 0 to 1)
inline float easeOut(float t) {
  return 1 - powf(1 - t, 3);
}

// --- SMALL ICONS (7 x 7) ---
// One byte per row, left pixel = top bit
static const uint8_t SUN[] = {0x10, 0x92, 0x38, 0xFE, 0x38, 0x92, 0x10};
static const uint8_t THERMO[] = {0x10, 0x28, 0x28, 0x28, 0x38, 0x7C, 0x38};
static const uint8_t DROP[] = {0x10, 0x10, 0x38, 0x7C, 0x7C, 0x7C, 0x38};

// --- STATUS ICONS (22 x 22) ---
// Drawn with lines and circles instead of bitmaps, so they stay sharp on a 1-bit screen.

// Two-pixel-wide line
inline void thickLine(Adafruit_GFX &g, int x0, int y0, int x1, int y1) {
  g.drawLine(x0, y0, x1, y1, ON);
  g.drawLine(x0, y0 + 1, x1, y1 + 1, ON);
}

// NO ONE: circle with a check mark
inline void iconCheck(Adafruit_GFX &g, int x, int y) {
  g.drawCircle(x + 11, y + 11, 10, ON);
  thickLine(g, x + 6, y + 11, x + 9, y + 14);
  thickLine(g, x + 9, y + 14, x + 16, y + 7);
}

// LEFT: clock face
inline void iconClock(Adafruit_GFX &g, int x, int y) {
  g.drawCircle(x + 11, y + 11, 10, ON);
  g.drawCircle(x + 11, y + 11, 9, ON);              // thicker rim
  g.drawFastVLine(x + 11, y + 5, 7, ON);           // minute hand
  g.drawFastVLine(x + 12, y + 5, 7, ON);
  thickLine(g, x + 11, y + 11, x + 15, y + 13);     // hour hand
}

// IN USE: solid disc with a person cut out
inline void iconPerson(Adafruit_GFX &g, int x, int y) {
  g.fillCircle(x + 11, y + 11, 10, ON);
  g.fillCircle(x + 11, y + 8, 3, OFF);             // head
  g.fillRoundRect(x + 5, y + 13, 13, 6, 3, OFF);   // shoulders
  g.fillRect(x + 5, y + 17, 13, 3, ON);            // flat base under the shoulders
  g.drawCircle(x + 11, y + 11, 10, ON);             // restore the outline
}

// NO DATA: dotted ring with a question mark
inline void iconQuestion(Adafruit_GFX &g, int x, int y) {
  for (int deg = 0; deg < 360; deg += 20) {  // dotted ring
    float rad = deg * 3.14159265f / 180;
    g.drawPixel(x + 11 + lroundf(10 * cosf(rad)), y + 11 + lroundf(10 * sinf(rad)), ON);
  }
  g.setTextSize(2);
  g.setCursor(x + 6, y + 4);
  g.write('?');
}

// Three bars when online, a cross when not
inline void iconLink(Adafruit_GFX &g, int x, int y, bool online) {
  if (online) {
    g.fillRect(x, y + 5, 2, 3, ON);
    g.fillRect(x + 3, y + 3, 2, 5, ON);
    g.fillRect(x + 6, y, 2, 8, ON);
  } else {
    g.drawLine(x, y, x + 6, y + 6, ON);
    g.drawLine(x, y + 6, x + 6, y, ON);
  }
}

// --- TEXT HELPERS ---
// Print text at a position; size 2 = double height
inline void text(Adafruit_GFX &g, int x, int y, const char *s, uint8_t size = 1) {
  g.setTextSize(size);
  g.setCursor(x, y);
  g.print(s);
}

// Time away: "45s", "34 min" or "1h 05m"
inline void formatDuration(char *out, size_t n, uint32_t sec) {
  unsigned long hours = sec / 3600;
  unsigned long minutes = sec / 60;
  if (sec < 60) snprintf(out, n, "%lus", (unsigned long)sec);
  else if (sec < 3600) snprintf(out, n, "%lu min", minutes);
  else snprintf(out, n, "%luh %02lum", hours, minutes % 60);
}

// Small character helpers for seatTitle()
inline bool isDigitChar(char c) {
  return c >= '0' && c <= '9';
}

inline char upperChar(char c) {
  return (c >= 'a' && c <= 'z') ? c - 32 : c;
}

// "seat01" -> "SEAT 01"
inline void seatTitle(char *out, size_t n, const char *id) {
  size_t i = 0, j = 0;
  for (; id[i] && !isDigitChar(id[i]) && j + 1 < n; i++) out[j++] = upperChar(id[i]);
  if (id[i] && j > 0 && j + 1 < n) out[j++] = ' ';
  for (; id[i] && j + 1 < n; i++) out[j++] = id[i];
  out[j] = 0;
}

// --- STATUS BLOCK ---
// Text part of the status block: big word + two small lines.
// dx shifts the block to the right during the slide-in.
inline void statusBlock(Adafruit_GFX &g, int dx, const char *word,
                        const char *line1, const char *line2) {
  text(g, 28 + dx, 18, word, 2);
  text(g, 28 + dx, 37, line1);
  text(g, 28 + dx, 46, line2);
}

// NO ONE: how long it has been empty, plus a reminder that bags are not sensed
inline void drawNoOne(Adafruit_GFX &g, const Screen &s, int dx) {
  char duration[12], line[20];
  formatDuration(duration, sizeof duration, s.awaySec);
  snprintf(line, sizeof line, "for %s", duration);
  iconCheck(g, dx, 15);
  statusBlock(g, dx, "NO ONE", line, "check for bags");
}

// LEFT: minutes and seconds since the person left
inline void drawLeft(Adafruit_GFX &g, const Screen &s, int dx) {
  char line[20];
  unsigned long minutes = s.awaySec / 60;
  unsigned long seconds = s.awaySec % 60;
  snprintf(line, sizeof line, "%lu:%02lu ago", minutes, seconds);
  iconClock(g, dx, 15);
  statusBlock(g, dx, "LEFT", line, "may come back");
}

// IN USE
inline void drawInUse(Adafruit_GFX &g, int dx) {
  iconPerson(g, dx, 15);
  statusBlock(g, dx, "IN USE", "someone is here", "");
}

// NO DATA: shows the reason (no Wi-Fi / no broker / sensor silent)
inline void drawNoData(Adafruit_GFX &g, const Screen &s, int dx) {
  iconQuestion(g, dx, 15);
  statusBlock(g, dx, "NO DATA", s.reason ? s.reason : "", "status unknown");
}

// Pick the right status block
inline void drawStatus(Adafruit_GFX &g, const Screen &s, int dx) {
  switch (s.status) {
    case NO_ONE: drawNoOne(g, s, dx); break;
    case LEFT:   drawLeft(g, s, dx); break;
    case IN_USE: drawInUse(g, dx); break;
    default:     drawNoData(g, s, dx);
  }
}

// --- BOTTOM ROW: LIGHT, TEMPERATURE, HUMIDITY ---
// Value and unit need a space: in the 5x7 font "70lx" reads as "701x"
// Light, e.g. "126 lx"; "--" when the reading failed
inline void formatLux(char *out, size_t n, float lux) {
  if (isnan(lux)) snprintf(out, n, "--");
  else if (lux >= 999.5f) snprintf(out, n, "%.1fk", lux / 1000);  // direct sunlight: keep it short
  else snprintf(out, n, "%d lx", (int)lroundf(lux));
}

// Temperature, e.g. "22.4°"
inline void formatTemp(char *out, size_t n, float tempC) {
  if (isnan(tempC)) snprintf(out, n, "--");
  else snprintf(out, n, "%.1f\xF8", tempC);  // 0xF8 = degree sign
}

// Humidity, e.g. "55%"
inline void formatHumidity(char *out, size_t n, float humidity) {
  if (isnan(humidity)) snprintf(out, n, "--");
  else snprintf(out, n, "%d%%", (int)lroundf(humidity));
}

// Bottom row: icon + value for light, temperature and humidity
inline void drawContext(Adafruit_GFX &g, const Screen &s) {
  char value[12];

  g.drawBitmap(0, 56, SUN, 7, 7, ON);
  formatLux(value, sizeof value, s.lux);
  text(g, 10, 56, value);

  g.drawBitmap(49, 56, THERMO, 7, 7, ON);
  formatTemp(value, sizeof value, s.tempC);
  text(g, 59, 56, value);

  g.drawBitmap(92, 56, DROP, 7, 7, ON);
  formatHumidity(value, sizeof value, s.humidity);
  text(g, 102, 56, value);
}

// --- HEADER ---
// Seat name, report dot and link icon.
// The header fits the yellow band of two-colour modules.
inline void drawHeader(Adafruit_GFX &g, const Screen &s) {
  char title[16];
  seatTitle(title, sizeof title, s.seat);
  text(g, 0, 2, title);

  if (s.pulse) g.fillCircle(112, 5, 2, ON);  // big dot just after a report
  else g.drawPixel(112, 5, ON);              // small dot otherwise
  iconLink(g, 118, 1, s.online);

  for (int x = 0; x < 128; x += 2) g.drawPixel(x, 12, ON);  // dotted line under the header
}

// --- WHOLE FRAME ---
// Draw one complete frame; dx = slide-in offset of the status block (0 when settled)
inline void draw(Adafruit_GFX &g, const Screen &s, int dx = 0) {
  g.fillScreen(OFF);
  g.cp437(true);         // correct character set (needed for the degree sign)
  g.setTextColor(ON);
  g.setTextWrap(false);  // long text is cut off, never wrapped

  drawHeader(g, s);
  drawStatus(g, s, dx);
  if (s.status != NO_DATA) drawContext(g, s);  // old values are hidden when there is no data
}

}  // namespace ui
