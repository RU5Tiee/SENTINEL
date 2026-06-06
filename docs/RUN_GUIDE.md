# SENTINEL - How to Run

## One-Time Setup (Do Once)

### 1. Install ESP32 board libraries
- Install from Arduino Library Manager:
  - `WebSockets` by Markus Sattler
  - `ArduinoJson` by Benoit Blanchon
  - `TinyGPSPlus` by Mikal Hart

### 2. Configure WiFi and Server IP
1. Open `Aruduino Scripts\ESP32_Control\ESP32_Control.ino`.
2. Ensure `ssid` and `password` match your home network.
3. Update `ws_host` to your laptop's current local IP address.
4. **Upload the code to your ESP32** using the Arduino IDE.

---

## Normal Run (Each Time)

### 1. Start the Backend
1. Double-click `start_server.bat`.
2. This launches the Flask server on port 5000.

### 2. Connect the Car
1. Power on the ESP32.
2. It will automatically connect to the specified WiFi and establish a WebSocket connection to your laptop.

### 3. Access the Dashboard
1. On your laptop or any device on the same network, open a browser.
2. Go to: `http://localhost:5000` (on the laptop) or `http://<YOUR_LAPTOP_IP>:5000` (on other devices).
3. The GUI will load with a live map, telemetry, and controls.

---

## Troubleshooting

**ESP32 not connecting?**
- Ensure the ESP32 is within range of the WiFi network `{E303:Error404}`.
- Check that the `ws_host` in the Arduino code matches your laptop's current IP (run `ipconfig` in CMD to verify).
- Check the ESP32 Serial Monitor for connection errors.

**Serial monitor shows "WS Disconnected"?**
- Verify the Flask server is running (`start_server.bat`).
- Check if your firewall is blocking port 5000.
