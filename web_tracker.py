import asyncio
from bleak import BleakScanner
from datetime import datetime
from collections import defaultdict
from flask import Flask, render_template, jsonify
import threading
import json

app = Flask(__name__)

class AirTagTracker:
    def __init__(self):
        self.devices = {}
        self.device_history = defaultdict(list)
        self.scanner = None
        self.scanning = False

    def get_signal_bar(self, rssi):
        """Convert RSSI to visual signal strength bar"""
        if rssi > -50:
            return "████████████ VERY CLOSE"
        elif rssi > -60:
            return "█████████░░░ CLOSE"
        elif rssi > -70:
            return "██████░░░░░░ MEDIUM"
        elif rssi > -80:
            return "███░░░░░░░░░ FAR"
        else:
            return "█░░░░░░░░░░░ VERY FAR"

    def get_signal_level(self, rssi):
        """Get signal level as number for styling"""
        if rssi > -50:
            return 5
        elif rssi > -60:
            return 4
        elif rssi > -70:
            return 3
        elif rssi > -80:
            return 2
        else:
            return 1

    def get_distance_estimate(self, rssi):
        """Rough distance estimate in meters"""
        if rssi > -50:
            return "< 1m"
        elif rssi > -60:
            return "1-2m"
        elif rssi > -70:
            return "2-4m"
        elif rssi > -80:
            return "4-8m"
        else:
            return "> 8m"

    def identify_device_type(self, manufacturer_data_bytes):
        """Identify Apple device type from manufacturer data"""
        if len(manufacturer_data_bytes) < 2:
            return {"type": "Unknown Apple Device", "icon": "📱", "category": "unknown"}

        # The first byte after Apple company ID indicates the data type
        data_type = manufacturer_data_bytes[0]

        # Apple Continuity protocols
        # Reference: https://github.com/furiousMAC/continuity
        device_types = {
            0x02: {"type": "iBeacon", "icon": "📍", "category": "beacon"},
            0x05: {"type": "AirDrop", "icon": "📲", "category": "airdrop"},
            0x07: {"type": "AirPods", "icon": "🎧", "category": "airpods"},
            0x09: {"type": "AirPlay Target", "icon": "📺", "category": "airplay"},
            0x0A: {"type": "AirPlay Source", "icon": "📱", "category": "airplay"},
            0x0C: {"type": "Handoff", "icon": "🔄", "category": "handoff"},
            0x0F: {"type": "HomeKit", "icon": "🏠", "category": "homekit"},
            0x10: {"type": "Nearby Action", "icon": "⚡", "category": "action"},
            0x12: {"type": "Find My Network", "icon": "🏷️", "category": "findmy"},
        }

        device_info = device_types.get(data_type, {"type": "Apple Device", "icon": "📱", "category": "unknown"})

        # Additional detection for AirTags specifically
        # AirTags typically use Find My Network (0x12) and have specific patterns
        if data_type == 0x12:
            # Check for AirTag-specific patterns in the data
            if len(manufacturer_data_bytes) >= 3:
                status_byte = manufacturer_data_bytes[1] if len(manufacturer_data_bytes) > 1 else 0
                # AirTags have specific status bytes that indicate separated/connected state
                device_info = {"type": "AirTag / Find My Device", "icon": "🏷️", "category": "airtag"}

        return device_info

    def detection_callback(self, device, advertisement_data):
        """Called whenever a device is detected"""
        manufacturer_data = advertisement_data.manufacturer_data

        if 76 in manufacturer_data:  # Apple's company ID
            current_time = datetime.now().strftime("%H:%M:%S")

            # Identify device type
            device_type_info = self.identify_device_type(manufacturer_data[76])

            self.devices[device.address] = {
                'rssi': advertisement_data.rssi,
                'name': device.name or 'Unknown',
                'last_seen': current_time,
                'data': manufacturer_data[76].hex(),
                'signal_bar': self.get_signal_bar(advertisement_data.rssi),
                'signal_level': self.get_signal_level(advertisement_data.rssi),
                'distance': self.get_distance_estimate(advertisement_data.rssi),
                'device_type': device_type_info['type'],
                'device_icon': device_type_info['icon'],
                'device_category': device_type_info['category']
            }

            self.device_history[device.address].append({
                'time': current_time,
                'rssi': advertisement_data.rssi
            })

            if len(self.device_history[device.address]) > 10:
                self.device_history[device.address].pop(0)

    def get_rssi_trend(self, address):
        """Determine if signal is getting stronger or weaker"""
        history = self.device_history[address]
        if len(history) < 3:
            return {"text": "→ STABLE", "direction": "stable"}

        recent_avg = sum(h['rssi'] for h in history[-3:]) / 3
        older_avg = sum(h['rssi'] for h in history[-6:-3]) / 3 if len(history) >= 6 else recent_avg

        diff = recent_avg - older_avg
        if diff > 3:
            return {"text": "↑ GETTING CLOSER", "direction": "closer"}
        elif diff < -3:
            return {"text": "↓ GETTING FARTHER", "direction": "farther"}
        else:
            return {"text": "→ STABLE", "direction": "stable"}

    def get_devices_data(self):
        """Get all devices data for API"""
        devices_list = []
        for address, info in self.devices.items():
            device_data = {
                'address': address,
                **info,
                'trend': self.get_rssi_trend(address)
            }
            # Filter out very far devices (RSSI <= -80)
            if device_data['rssi'] > -80:
                devices_list.append(device_data)

        # Sort by device type priority, then by RSSI (strongest signal first)
        # Priority order: airtag/findmy > airpods > others
        type_priority = {
            'airtag': 0,
            'findmy': 0,
            'airpods': 1,
            'beacon': 2,
            'airdrop': 3,
            'handoff': 4,
            'airplay': 5,
            'homekit': 6,
            'action': 7,
            'unknown': 8
        }

        devices_list.sort(key=lambda x: (type_priority.get(x['device_category'], 9), -x['rssi']))
        return devices_list

tracker = AirTagTracker()

async def scan_loop():
    """Background scanning loop"""
    scanner = BleakScanner(detection_callback=tracker.detection_callback)
    tracker.scanner = scanner

    await scanner.start()
    tracker.scanning = True

    try:
        while tracker.scanning:
            await asyncio.sleep(1)
    finally:
        await scanner.stop()

def start_scanner():
    """Start the scanner in a new event loop"""
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    loop.run_until_complete(scan_loop())

@app.route('/')
def index():
    """Serve the main page"""
    return render_template('index.html')

@app.route('/api/devices')
def get_devices():
    """API endpoint to get current devices"""
    return jsonify({
        'devices': tracker.get_devices_data(),
        'total': len(tracker.devices),
        'scanning': tracker.scanning,
        'last_checked': datetime.now().strftime("%H:%M:%S")
    })

@app.route('/api/start')
def start_scan():
    """Start scanning"""
    if not tracker.scanning:
        scanner_thread = threading.Thread(target=start_scanner, daemon=True)
        scanner_thread.start()
        return jsonify({'status': 'started'})
    return jsonify({'status': 'already_running'})

@app.route('/api/stop')
def stop_scan():
    """Stop scanning"""
    tracker.scanning = False
    return jsonify({'status': 'stopped'})

if __name__ == '__main__':
    # Start scanner automatically
    scanner_thread = threading.Thread(target=start_scanner, daemon=True)
    scanner_thread.start()

    print("=" * 80)
    print("AirTag Tracker Web Interface")
    print("=" * 80)
    print("Starting web server at http://localhost:5001")
    print("Open this URL in your web browser to view the tracker")
    print("Press Ctrl+C to stop")
    print("=" * 80)

    app.run(debug=False, host='0.0.0.0', port=5001)
