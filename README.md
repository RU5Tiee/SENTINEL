# SENTINEL — Speed Enforcement & Navigation-based Traffic Intelligent Limiter

A GPS-based autonomous speed limiter demonstrated on an RC car prototype. The car detects its real-time GPS position, queries a geofence database, and hard-caps motor PWM output to enforce the speed limit for that zone — automatically, without driver input.

---

## Demo

| Live Map Dashboard | Analytics View |
|---|---|
| Real-time satellite map, zone overlays, speedometer | Speed vs Time/Distance, Deceleration graphs |

---

## How It Works

```
NEO-6M GPS → ESP32 → WebSocket → Flask Server → SQLite Zone DB
                                        ↓
                                  Zone matched?
                                  Yes → push limit back to ESP32
                                  ESP32 clamps PWM ceiling
                                        ↓
                                  Browser Dashboard
                                  (Leaflet map + Chart.js analytics)
```

**Enforcement is dual-layered:**
- Server computes zone limit and pushes it to the car
- ESP32 enforces it locally via PWM ceiling — limit persists even if WiFi drops momentarily

**Three modes:**

| Mode | Condition |
|------|-----------|
| `NORMAL` | No zone detected (open road) |
| `LIMITING` | Inside a speed-limited geofence |
| `OVERRIDE` | 15-second timed bypass, LED pulses on car |

---

## Project Structure

```
SENTINEL_git/
├── firmware/
│   └── ESP32_Control/
│       └── ESP32_Control.ino     ← Arduino firmware (WiFi + GPS + motor control)
├── backend/
│   ├── run_sentinel.py           ← Flask server + WebSocket hub + zone logic
│   ├── init_db.py                ← Standalone DB seeder (run once if needed)
│   └── speed_zones.json          ← Zone reference / backup
├── frontend/
│   └── index.html                ← Browser dashboard (Leaflet + Chart.js, no build step)
├── docs/
│   ├── RUN_GUIDE.md              ← Setup & run instructions
│   ├── pinout.txt                ← ESP32 → TB6612FNG wiring
│   ├── Shopping_List.md          ← Bill of materials
│   └── sys_functionality.txt     ← Feature list
├── serial_monitor.py             ← Debug utility: read ESP32 serial over USB
├── start_server.bat              ← One-click server launcher (Windows)
├── requirements.txt
└── .gitignore
```

> `sentinel.db` is auto-generated on first server run — it is **not** committed.

---

## Hardware

| Component | Purpose |
|-----------|---------|
| ESP32 (38-pin) | Main microcontroller + WiFi |
| NEO-6M GPS Module | Real-time position + speed |
| TB6612FNG Dual Motor Driver | PWM motor control |
| 2× DC Motors | Drive wheels |
| 7.4V LiPo Battery | Motor power |
| LED (GPIO 32) | Override indicator (breathing effect) |

**Pinout summary:**

| Signal | GPIO |
|--------|------|
| GPS RX (Serial2) | 16 |
| GPS TX (Serial2) | 17 |
| PWMA | 25 |
| AIN1 / AIN2 | 26 / 27 |
| PWMB | 14 |
| BIN1 / BIN2 | 12 / 13 |
| STBY | 33 |
| LED | 32 |

See [`docs/pinout.txt`](docs/pinout.txt) for full wiring with capacitors.

---

## Setup & Run

### 1. Arduino Firmware

Install these libraries via Arduino Library Manager:
- `WebSockets` by Markus Sattler
- `ArduinoJson` by Benoit Blanchon
- `TinyGPSPlus` by Mikal Hart

Edit `firmware/ESP32_Control/ESP32_Control.ino`:
```cpp
const char* ssid     = "YOUR_WIFI_SSID";
const char* password = "YOUR_WIFI_PASSWORD";
const char* ws_host  = "YOUR_LAPTOP_IP";  // run `ipconfig` to find it
```

Upload to ESP32 via Arduino IDE.

### 2. Python Backend

```bash
pip install -r requirements.txt
python backend/run_sentinel.py
```

Or on Windows, double-click `start_server.bat`.

Server starts at `http://0.0.0.0:5000`. The SQLite database is auto-created with 3 test speed zones on first run.

### 3. Dashboard

Open `http://localhost:5000` in a browser (or `http://<YOUR_IP>:5000` from any device on the same network).

### 4. Serial Debug (optional)

```bash
python serial_monitor.py COM8      # replace COM8 with your ESP32 port
```

---

## Speed Zones (Default)

Three test zones are seeded automatically. Coordinates are for the test track:

| Zone | Lat Range | Lng Range | Limit |
|------|-----------|-----------|-------|
| SOUTH ZONE | 23.181350 – 23.181550 | 72.622680 – 72.622840 | 1 km/h |
| MIDDLE ZONE | 23.181600 – 23.181820 | 72.622770 – 72.622890 | 3 km/h |
| NORTH ZONE | 23.181880 – 23.181980 | 72.622830 – 72.622930 | 6 km/h |

To use your own zones, edit the `zones` list in `backend/run_sentinel.py` (inside `init_db_if_needed()`) or modify `sentinel.db` directly.

---

## Tech Stack

| Layer | Technology |
|-------|-----------|
| Firmware | C++ (Arduino), TinyGPS++, ArduinoJson, WebSocketsClient |
| Transport | WebSocket (bidirectional, 500ms cadence) |
| Backend | Python 3, Flask, flask-sock, SQLite3 |
| Frontend | Vanilla HTML/JS — Leaflet.js, Chart.js (no build step) |

---

## Known Limitations

- GPS speed dead-band: readings below 2 km/h are zeroed out (GPS noise floor)
- Zone lookup is a full table scan (`BETWEEN` query) — fine for small zone counts
- No authentication on WebSocket — any device on the same LAN can control the car
- CAN bus integration (Phase 3–6 in roadmap) is not yet implemented

---

## License

MIT
