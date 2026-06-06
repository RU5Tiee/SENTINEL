import serial
import sys
import time

def run_monitor(port, baudrate=115200):
    try:
        ser = serial.Serial(port, baudrate, timeout=1)
        print(f"--- Monitoring {port} at {baudrate} baud ---")
        print("--- Press Ctrl+C to stop ---")
        while True:
            if ser.in_waiting > 0:
                line = ser.readline().decode('utf-8', errors='replace').strip()
                if line:
                    print(line)
            time.sleep(0.01)
    except serial.SerialException as e:
        print(f"Error: {e}")
    except KeyboardInterrupt:
        print("\nStopping monitor...")
    finally:
        if 'ser' in locals() and ser.is_open:
            ser.close()

if __name__ == "__main__":
    port = "COM8"
    if len(sys.argv) > 1:
        port = sys.argv[1]
    run_monitor(port)
