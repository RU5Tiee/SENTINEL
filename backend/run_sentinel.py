import threading
import serial
import sys
import time
import json
import logging
import socket
import sqlite3
import os
import re
from flask import Flask, request, jsonify
from flask_sock import Sock
from datetime import datetime
from pathlib import Path

# --- LOGGING SETUP ---
LOGS_DIR = Path(__file__).parent / 'logs'
LOGS_DIR.mkdir(exist_ok=True)
(LOGS_DIR / '.initialized').touch()

def get_log_path(name):
    return LOGS_DIR / f'{name}_{datetime.now().strftime("%Y%m%d")}.log'

def setup_logger(name):
    logger = logging.getLogger(name)
    logger.setLevel(logging.INFO)
    logger.handlers.clear()
    logger.addHandler(logging.FileHandler(get_log_path(name)))
    logger.addHandler(logging.StreamHandler())
    return logger

app_logger = setup_logger('sentinel')
gps_logger = setup_logger('gps')
zone_logger = setup_logger('zone')
speed_logger = setup_logger('speed')

def log_entry(event_type, details=None):
    """Log entry with comprehensive info."""
    timestamp = datetime.now().isoformat()
    entry = {
        "timestamp": timestamp,
        "event": event_type,
        "latitude": state.get('lat'),
        "longitude": state.get('lng'),
        "speed": state.get('speed'),
        "limit": state.get('limit'),
        "zone": state.get('zone'),
        "mode": state.get('mode'),
        "throttle": state.get('throttle'),
        "drive": state.get('drive'),
        "override": state.get('override')
    }
    if details:
        entry['details'] = details

    daily_log = LOGS_DIR / f'log_{datetime.now().strftime("%Y%m%d")}.json'
    with open(daily_log, 'a') as f:
        f.write(json.dumps(entry) + '\n')

    entry_log = LOGS_DIR / f'entries_{datetime.now().strftime("%Y%m%d")}.log'
    with open(entry_log, 'a') as f:
        zone_info = entry['zone'] if entry['zone'] else "No Zone"
        f.write(f"[{timestamp}] {event_type} | Lat: {entry['latitude']} | Lng: {entry['longitude']} | Zone: {zone_info} | Speed: {entry['speed']} | Limit: {entry['limit']} | Mode: {entry['mode']}\n")

    app_logger.info(f"LOG: {event_type} - Zone: {zone_info}, Speed: {entry['speed']}, Limit: {entry['limit']}")
    return entry

# Background heartbeat log every 30 seconds
def heartbeat_logger():
    while True:
        time.sleep(30)
        log_entry("HEARTBEAT", {"speed": state.get('speed'), "lat": state.get('lat'), "lng": state.get('lng'), "zone": state.get('zone')})

heartbeat_thread = threading.Thread(target=heartbeat_logger, daemon=True)
heartbeat_thread.start()

# --- CONFIGURATION ---
FLASK_PORT = 5000
OPEN_ROAD_LIMIT = 999

# Absolute path to the database in the project root
BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DB_FILE = os.path.join(BASE_DIR, 'sentinel.db')

def init_db_if_needed():
    """Ensure the database exists and has the required table."""
    try:
        conn = sqlite3.connect(DB_FILE)
        cursor = conn.cursor()
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS speed_zones (
                sl_no INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT,
                lat_min REAL,
                lat_max REAL,
                lng_min REAL,
                lng_max REAL,
                max_speed REAL
            )
        ''')
        cursor.execute('SELECT COUNT(*) FROM speed_zones')
        # Force re-init if user requested or if names don't match the new requirement
        cursor.execute('SELECT name FROM speed_zones LIMIT 1')
        first_zone = cursor.fetchone()
        
        if not first_zone or first_zone[0] == "South Zone" or first_zone[0] == "Square Test Zone":
            app_logger.info("Re-initializing database with new zone limits: South=1, Middle=3, North=6 km/h")
            cursor.execute('DELETE FROM speed_zones')
            zones = [
                ("SOUTH ZONE",  23.181350, 23.181550, 72.622680, 72.622840, 1.0),
                ("MIDDLE ZONE", 23.181600, 23.181820, 72.622770, 72.622890, 3.0),
                ("NORTH ZONE",  23.181880, 23.181980, 72.622830, 72.622930, 6.0),
            ]
            cursor.executemany('''
                INSERT INTO speed_zones (name, lat_min, lat_max, lng_min, lng_max, max_speed)
                VALUES (?, ?, ?, ?, ?, ?)
            ''', zones)
            conn.commit()
        conn.close()
    except Exception as e:
        app_logger.error(f"Failed to initialize DB: {e}")

# --- FLASK SETUP ---
app = Flask(__name__, static_folder='../frontend')
sock = Sock(app)

state = {
    "throttle": 0, "drive": "stop", "override": 0, "speed": 0,
    "limit": OPEN_ROAD_LIMIT, "mode": "NORMAL", "lat": 0.0, "lng": 0.0,
    "sat": 0, "zone": "OPEN ROAD"
}

# Hardware connection state — True when ESP32 is connected and sending GPS data
hardware_connected = False
# Last time we received hardware data
last_hardware_data = 0
HARDWARE_TIMEOUT = 5.0  # seconds — if no data, assume disconnected

clients = set()

def get_zone_from_db(lat, lng):
    """Query SQLite for the zone matching the current GPS coordinate."""
    try:
        conn = sqlite3.connect(DB_FILE)
        cursor = conn.cursor()
        zone_logger.info(f"Looking up zone for: {lat:.6f}, {lng:.6f}")
        cursor.execute('''
            SELECT name, max_speed FROM speed_zones
            WHERE ? BETWEEN lat_min AND lat_max
            AND ? BETWEEN lng_min AND lng_max
        ''', (lat, lng))
        result = cursor.fetchone()
        conn.close()
        if result:
            zone_logger.info(f"Matched: {result[0]} (Limit: {result[1]} km/h)")
            return result[1], result[0]
        else:
            zone_logger.warning(f"No match for: {lat:.6f}, {lng:.6f} - Open Road")
            return OPEN_ROAD_LIMIT, "OPEN ROAD"
    except Exception as e:
        zone_logger.error(f"DB Error: {e}")
    return OPEN_ROAD_LIMIT, "OPEN ROAD"

def update_mode():
    """Update mode based on current state. Call after changing override or zone."""
    global state
    if state['override']:
        state['mode'] = "OVERRIDE"
    elif state['zone'] != "OPEN ROAD":
        state['mode'] = "LIMITING"
    else:
        state['mode'] = "NORMAL"

def get_ip():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(('8.8.8.8', 1))
        IP = s.getsockname()[0]
    except:
        IP = '127.0.0.1'
    finally:
        s.close()
    return IP

def broadcast_state():
    payload = json.dumps(state)
    for client in list(clients):
        try:
            client.send(payload)
        except:
            if client in clients:
                clients.remove(client)

def hardware_monitor():
    """Monitor hardware connection. If ESP32 stops sending data, mark as disconnected."""
    global hardware_connected
    while True:
        time.sleep(2)
        if hardware_connected and (time.time() - last_hardware_data) > HARDWARE_TIMEOUT:
            hardware_connected = False
            app_logger.warning("Hardware timeout — switching to idle")

# Track last zone for hardware mode — defined before route to avoid reference errors
last_hardware_zone = "OPEN ROAD"

@sock.route('/ws')
def websocket_route(ws):
    global hardware_connected, last_hardware_data, last_hardware_zone

    clients.add(ws)
    app_logger.info("Client connected")
    try:
        ws.send(json.dumps(state))
        while True:
            data = ws.receive()
            if not data:
                break
            try:
                p = json.loads(data)
                app_logger.info(f"Incoming: {p}")

                # Detect ESP32 hardware telemetry by presence of 'sat' field
                # ESP32 sends: {speed, lat, lng, sat}
                if 'sat' in p and 'lat' in p and 'lng' in p:
                    hardware_connected = True
                    last_hardware_data = time.time()

                    # Update state from hardware
                    state['speed'] = p['speed'] if p['speed'] > 2.0 else 0
                    state['lat'] = float(p['lat'])
                    state['lng'] = float(p['lng'])
                    state['sat'] = int(p['sat'])

                    # Zone lookup from lat/lng
                    if abs(state['lat']) > 0.0001:
                        state['limit'], state['zone'] = get_zone_from_db(state['lat'], state['lng'])
                    else:
                        state['limit'] = OPEN_ROAD_LIMIT
                        state['zone'] = "OPEN ROAD"

                    # Apply control values from hardware (override, drive, throttle)
                    if 'override' in p:
                        state['override'] = int(p['override'])
                    if 'drive' in p:
                        state['drive'] = p['drive']
                    if 'throttle' in p:
                        state['throttle'] = int(p['throttle'])

                    update_mode()

                    # Log zone entry on transition
                    if state['zone'] != last_hardware_zone:
                        log_entry("ZONE_ENTRY", {"zone": state['zone'], "limit": state['limit'], "lat": state['lat'], "lng": state['lng']})
                        last_hardware_zone = state['zone']

                    # GPS log throttled
                    gps_logger.info(f"GPS | Lat: {state['lat']:.6f} | Lng: {state['lng']:.6f} | Sat: {state['sat']} | Speed: {state['speed']:.1f}")

                    broadcast_state()

                # Frontend simulation control — only used when hardware is NOT connected
                elif 'target_speed' in p and not hardware_connected:
                    if 'override' in p:
                        state['override'] = int(p['override'])
                    if 'drive' in p:
                        state['drive'] = p['drive']
                    if 'throttle' in p:
                        state['throttle'] = int(p['throttle'])
                    update_mode()
                    broadcast_state()

                # Legacy: simple throttle/drive/override
                else:
                    for key in ['throttle', 'drive', 'override']:
                        if key in p:
                            val = p[key]
                            if key == 'override':
                                val = int(val)
                            state[key] = val
                    update_mode()
                    broadcast_state()

            except json.JSONDecodeError:
                app_logger.warning(f"Invalid JSON received")
            except Exception as e:
                app_logger.error(f"WebSocket error: {e}")
    finally:
        clients.remove(ws)
        app_logger.info("Client disconnected")

@app.route('/')
def index(): return app.send_static_file('index.html')

@app.route('/<path:path>')
def static_files(path): return app.send_static_file(path)

@app.route('/api/zones', methods=['GET'])
def get_zones():
    try:
        conn = sqlite3.connect(DB_FILE)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()
        cursor.execute('SELECT * FROM speed_zones')
        rows = cursor.fetchall()
        conn.close()
        return jsonify([dict(row) for row in rows])
    except Exception as e:
        app_logger.error(f"API Error: {e}")
        return jsonify({"error": str(e)}), 500

@app.route('/api/status', methods=['GET'])
def get_status():
    """Return current hardware connection status."""
    return jsonify({
        "hardware_connected": hardware_connected,
        "mode": state['mode'],
        "zone": state['zone'],
        "limit": state['limit'],
        "speed": state['speed']
    })

if __name__ == '__main__':
    init_db_if_needed()
    log_entry("SYSTEM_STARTUP", {"version": "3.0", "db": str(DB_FILE)})

    # Start hardware monitor thread
    hw_thread = threading.Thread(target=hardware_monitor, daemon=True)
    hw_thread.start()

    local_ip = get_ip()
    print(f"[*] SENTINEL Core v3 running at http://{local_ip}:{FLASK_PORT}")
    print(f"[*] Access from phone: http://{local_ip}:{FLASK_PORT}")
    app.run(host='0.0.0.0', port=FLASK_PORT, debug=False, threaded=True)
