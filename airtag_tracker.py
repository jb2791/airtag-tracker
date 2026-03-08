import asyncio
from bleak import BleakScanner
from datetime import datetime
from collections import defaultdict
import os

class AirTagTracker:
    def __init__(self):
        self.devices = {}
        self.device_history = defaultdict(list)
        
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
    
    def get_distance_estimate(self, rssi):
        """Rough distance estimate in meters"""
        # This is approximate - actual distance varies with obstacles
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
    
    def detection_callback(self, device, advertisement_data):
        """Called whenever a device is detected"""
        # Check for Apple manufacturer ID
        manufacturer_data = advertisement_data.manufacturer_data

        if 76 in manufacturer_data:  # Apple's company ID
            current_time = datetime.now().strftime("%H:%M:%S")

            # Track this device
            self.devices[device.address] = {
                'rssi': advertisement_data.rssi,
                'name': device.name or 'Unknown',
                'last_seen': current_time,
                'data': manufacturer_data[76].hex()
            }

            # Keep history for trend analysis
            self.device_history[device.address].append({
                'time': current_time,
                'rssi': advertisement_data.rssi
            })
            
            # Keep only last 10 readings
            if len(self.device_history[device.address]) > 10:
                self.device_history[device.address].pop(0)
    
    def get_rssi_trend(self, address):
        """Determine if signal is getting stronger or weaker"""
        history = self.device_history[address]
        if len(history) < 3:
            return "→ STABLE"
        
        recent_avg = sum(h['rssi'] for h in history[-3:]) / 3
        older_avg = sum(h['rssi'] for h in history[-6:-3]) / 3 if len(history) >= 6 else recent_avg
        
        diff = recent_avg - older_avg
        if diff > 3:
            return "↑ GETTING CLOSER"
        elif diff < -3:
            return "↓ GETTING FARTHER"
        else:
            return "→ STABLE"
    
    def display_devices(self):
        """Display all detected devices with formatting"""
        os.system('clear' if os.name == 'posix' else 'cls')
        
        print("=" * 80)
        print("AIRTAG / FIND MY DEVICE REAL-TIME SCANNER")
        print("=" * 80)
        print(f"Scanning... | Active Devices: {len(self.devices)} | Press Ctrl+C to stop\n")
        
        if not self.devices:
            print("No Apple Find My devices detected yet...")
            print("Move your MacBook around your car to scan different areas.\n")
        else:
            for i, (address, info) in enumerate(self.devices.items(), 1):
                rssi = info['rssi']
                trend = self.get_rssi_trend(address)
                
                print(f"Device #{i}")
                print(f"  Address: {address}")
                print(f"  Last Seen: {info['last_seen']}")
                print(f"  Signal: {self.get_signal_bar(rssi)}")
                print(f"  RSSI: {rssi} dBm")
                print(f"  Distance: ~{self.get_distance_estimate(rssi)}")
                print(f"  Trend: {trend}")
                print(f"  Data: {info['data'][:32]}..." if len(info['data']) > 32 else f"  Data: {info['data']}")
                print()
        
        print("=" * 80)
        print("TIP: Move MacBook slowly around car. Higher RSSI = closer to device")
        print("=" * 80)

async def continuous_scan():
    tracker = AirTagTracker()
    scanner = BleakScanner(detection_callback=tracker.detection_callback)
    
    print("Starting continuous scan...")
    print("This will update every 2 seconds.")
    print("Move your MacBook around to locate devices.\n")
    
    await scanner.start()
    
    try:
        while True:
            await asyncio.sleep(2)
            tracker.display_devices()
    except KeyboardInterrupt:
        print("\n\nStopping scanner...")
        await scanner.stop()
        
        # Final summary
        print("\n" + "=" * 80)
        print("SCAN SUMMARY")
        print("=" * 80)
        print(f"Total unique Apple devices detected: {len(tracker.devices)}")
        
        if tracker.devices:
            print("\nDevices detected:")
            for address, info in tracker.devices.items():
                print(f"  • {address} (Peak RSSI: {info['rssi']} dBm)")
        
        print("\nScan complete.")

if __name__ == "__main__":
    print("AirTag Detector - Real-Time Mode")
    print("=" * 80)
    print()
    
    try:
        asyncio.run(continuous_scan())
    except KeyboardInterrupt:
        print("\nExiting...")
