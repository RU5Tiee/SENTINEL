import sqlite3

def init_db():
    conn = sqlite3.connect('sentinel.db')
    cursor = conn.cursor()
    
    # Create table with your requested schema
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
    
    # Clear existing data for fresh test
    cursor.execute('DELETE FROM speed_zones')
    
    # 3 Zones, 10m squares, 5m apart along your road
    zones = [
        ("Test #1 (South)", 23.181465, 23.181565, 72.622720, 72.622820, 5.0),
        ("Test #2 (Middle)", 23.181615, 23.181715, 72.622720, 72.622820, 10.0),
        ("Test #3 (North)", 23.181765, 23.181865, 72.622720, 72.622820, 15.0)
    ]
    
    cursor.executemany('''
        INSERT INTO speed_zones (name, lat_min, lat_max, lng_min, lng_max, max_speed)
        VALUES (?, ?, ?, ?, ?, ?)
    ''', zones)
    
    conn.commit()
    conn.close()
    print("[+] SQLite Database 'sentinel.db' initialized with 3 test zones.")

if __name__ == '__main__':
    init_db()
