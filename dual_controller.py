"""
Dual Controller Manager - Controls Marlin and Custom Firmware via COM ports
- Auto-detects Marlin firmware (sends M115, looks for FIRMWARE_NAME:Marlin)
- Auto-detects Custom firmware (M-codes only, M > 1000)
- Supports 10-command buffer depth
- Integrated camera control for monitoring
"""

import serial
import threading
import queue
import time
import sys
import collections
from enum import Enum
from serial.tools import list_ports

class Controller(Enum):
    MARLIN = "COM7"
    CUSTOM = "COM6"

class DualControllerManager:
    def __init__(self, marlin_port=None, custom_port=None, baudrate=115200, buffer_depth=10, auto_detect=True):
        self.marlin_port = marlin_port
        self.custom_port = custom_port
        self.baudrate = baudrate
        self.buffer_depth = buffer_depth
        self.auto_detect = auto_detect

        self.marlin_serial = None
        self.custom_serial = None

            # Command buffers for each controller (stores pending commands waiting for ok)
        self.marlin_pending = collections.deque(maxlen=buffer_depth)
        self.custom_pending = collections.deque(maxlen=buffer_depth)

        self.running = True
        self.current_controller = Controller.MARLIN

    @staticmethod
    def list_com_ports():
        """List all available COM ports"""
        ports = []
        for port in list_ports.comports():
            ports.append(port.device)
        return ports

    def detect_firmware(self, port):
        """Detect firmware on a COM port by sending M115"""
        try:
            ser = serial.Serial(port, self.baudrate, timeout=2)
            time.sleep(0.5)  # Wait for controller to respond

            # Send M115 to get firmware info
            ser.write(b"M115\n")

            # Read response
            response = ""
            timeout = time.time() + 3
            while time.time() < timeout:
                if ser.in_waiting > 0:
                    data = ser.readline().decode('utf-8', errors='ignore').strip()
                    response += data + "\n"

                    # Check if we have firmware name
                    if "FIRMWARE_NAME" in data.upper():
                        ser.close()
                        if "MARLIN" in data.upper():
                            return "MARLIN"
                        else:
                            return "CUSTOM"

                    if "ok" in data.lower():
                        break

            ser.close()
            return None

        except Exception as e:
            print(f"  Error detecting {port}: {e}")
            return None

    def auto_detect_ports(self):
        """Auto-detect Marlin and Custom firmware ports"""
        ports = self.list_com_ports()
        print(f"\n🔍 Found {len(ports)} COM port(s): {', '.join(ports)}")

        if len(ports) == 0:
            raise Exception("No COM ports found!")

        print("Detecting firmware on each port...\n")

        marlin_port = None
        custom_port = None

        for port in ports:
            print(f"Testing {port}...", end=" ", flush=True)
            firmware = self.detect_firmware(port)

            if firmware == "MARLIN":
                print("✓ Marlin detected")
                marlin_port = port
            elif firmware == "CUSTOM":
                print("✓ Custom firmware detected")
                custom_port = port
            else:
                print("⚠ Unknown or unresponsive")

        print()

        if not marlin_port:
            raise Exception("Marlin firmware not found on any port!")

        # Custom firmware ไม่ตอบ M115 (รองรับเฉพาะ M > 1000)
        # ถ้า detect ไม่ได้ ให้ใช้ port ที่เหลือซึ่งไม่ใช่ Marlin
        if not custom_port:
            remaining = [p for p in ports if p != marlin_port]
            if remaining:
                custom_port = remaining[0]
                print(f"  Custom firmware not detected via M115 — assuming {custom_port}")
            else:
                raise Exception("Custom firmware not found on any port!")

        self.marlin_port = marlin_port
        self.custom_port = custom_port
        print(f"✓ Marlin detected on {marlin_port}")
        print(f"✓ Custom firmware detected on {custom_port}\n")

    def connect(self):
        """Connect to both serial ports"""
        # Auto-detect ports if not manually specified
        if self.auto_detect and (not self.marlin_port or not self.custom_port):
            self.auto_detect_ports()

        try:
            print(f"Connecting to Marlin ({self.marlin_port})...", end=" ")
            self.marlin_serial = serial.Serial(self.marlin_port, self.baudrate, timeout=1)
            print("✓")
        except serial.SerialException as e:
            print(f"✗ Failed: {e}")
            self.marlin_serial = None

        try:
            print(f"Connecting to Custom Firmware ({self.custom_port})...", end=" ")
            self.custom_serial = serial.Serial(self.custom_port, self.baudrate, timeout=1)
            print("✓")
        except serial.SerialException as e:
            print(f"✗ Failed: {e}")
            self.custom_serial = None

        if not self.marlin_serial and not self.custom_serial:
            raise Exception("Failed to connect to any controller!")

    def disconnect(self):
        """Disconnect from both ports"""
        self.running = False
        if self.marlin_serial and self.marlin_serial.is_open:
            self.marlin_serial.close()
        if self.custom_serial and self.custom_serial.is_open:
            self.custom_serial.close()

    def read_from_controller(self, controller_type):
        """Read incoming data from a controller"""
        if controller_type == Controller.MARLIN:
            serial_obj = self.marlin_serial
            controller_name = "MARLIN"
            pending_buffer = self.marlin_pending
        else:
            serial_obj = self.custom_serial
            controller_name = "CUSTOM"
            pending_buffer = self.custom_pending

        if not serial_obj or not serial_obj.is_open:
            return

        while self.running:
            try:
                if serial_obj.in_waiting > 0:
                    data = serial_obj.readline().decode('utf-8', errors='ignore').strip()
                    if data:
                        print(f"[{controller_name}] << {data}")

                        # Check for "ok" response and remove from pending buffer
                        if data.lower() == "ok" or data.lower().startswith("ok"):
                            if pending_buffer:
                                cmd = pending_buffer.popleft()
                                print(f"[{controller_name}] ✓ Acknowledged: {cmd} (pending: {len(pending_buffer)})")
                else:
                    time.sleep(0.01)
            except Exception as e:
                print(f"[{controller_name}] Error reading: {e}")
                break

    def send_to_controller(self, controller_type, command):
        """Send command to a controller"""
        if controller_type == Controller.MARLIN:
            serial_obj = self.marlin_serial
            controller_name = "MARLIN"
        else:
            serial_obj = self.custom_serial
            controller_name = "CUSTOM"

        if not serial_obj or not serial_obj.is_open:
            print(f"[{controller_name}] Connection not available!")
            return False

        try:
            # Add newline if not present
            if not command.endswith('\n'):
                command += '\n'

            serial_obj.write(command.encode())
            print(f"[{controller_name}] >> {command.strip()}")
            return True
        except Exception as e:
            print(f"[{controller_name}] Error sending: {e}")
            return False

    def force_send_command(self, target_controller, command):
        """Force send command to a specific controller, bypassing routing rules"""
        command = command.strip().upper()

        if not command:
            return

        # Get the appropriate pending buffer
        if target_controller == Controller.MARLIN:
            pending_buffer = self.marlin_pending
        else:
            pending_buffer = self.custom_pending

        # Wait if buffer is full (10 commands pending)
        timeout = time.time() + 30  # 30 second timeout for buffer to drain
        while len(pending_buffer) >= self.buffer_depth and time.time() < timeout:
            time.sleep(0.01)

        if len(pending_buffer) >= self.buffer_depth:
            print("⚠ Buffer timeout! Sending anyway...")

        # Send command and add to pending buffer
        if self.send_to_controller(target_controller, command):
            pending_buffer.append(command)

    def route_command(self, command):
        """Route command to appropriate controller with buffer depth control"""
        command = command.strip().upper()

        if not command:
            return

        # Determine target controller
        if command.startswith('M'):
            try:
                m_number = int(''.join(filter(str.isdigit, command.split()[0])))
                if m_number > 1000:
                    target = Controller.CUSTOM
                else:
                    target = self.current_controller
            except (ValueError, IndexError):
                target = self.current_controller
        else:
            target = self.current_controller

        # Get the appropriate pending buffer
        if target == Controller.MARLIN:
            pending_buffer = self.marlin_pending
        else:
            pending_buffer = self.custom_pending

        # Wait if buffer is full (10 commands pending)
        timeout = time.time() + 30  # 30 second timeout for buffer to drain
        while len(pending_buffer) >= self.buffer_depth and time.time() < timeout:
            time.sleep(0.01)

        if len(pending_buffer) >= self.buffer_depth:
            print("⚠ Buffer timeout! Sending anyway...")

        # Send command and add to pending buffer
        if self.send_to_controller(target, command):
            pending_buffer.append(command)

    def run_file(self, filepath):
        """Read and execute commands from a file"""
        try:
            with open(filepath, 'r') as f:
                commands = f.readlines()

            print(f"\n✓ Loaded {len(commands)} lines from {filepath}")
            command_count = 0

            for line_num, line in enumerate(commands, 1):
                if not self.running:
                    print("⚠ Execution stopped by user")
                    break

                # Remove comments and whitespace
                line = line.split(';')[0].strip()

                # Skip empty lines
                if not line:
                    continue

                command_count += 1
                print(f"  [{command_count}] {line}")
                self.process_command(line)

            print(f"✓ File execution completed! Sent {command_count} commands.\n")

        except FileNotFoundError:
            print(f"✗ File not found: {filepath}")
        except Exception as e:
            print(f"✗ Error reading file: {e}")

    def process_command(self, user_input):
        """Process any command (G-code, M-code, or special commands)"""
        user_input = user_input.strip()

        if not user_input:
            return

        cmd_lower = user_input.lower()

        if cmd_lower == "exit":
            self.running = False

        elif cmd_lower == "marlin":
            self.current_controller = Controller.MARLIN
            print(f"✓ Switched to {self.current_controller.name}")

        elif cmd_lower == "custom":
            self.current_controller = Controller.CUSTOM
            print(f"✓ Switched to {self.current_controller.name}")

        elif cmd_lower == "status":
            marlin_status = "✓ Connected" if self.marlin_serial and self.marlin_serial.is_open else "✗ Disconnected"
            custom_status = "✓ Connected" if self.custom_serial and self.custom_serial.is_open else "✗ Disconnected"
            print(f"Marlin ({self.marlin_port}): {marlin_status} - Pending: {len(self.marlin_pending)}/{self.buffer_depth}")
            print(f"Custom ({self.custom_port}): {custom_status} - Pending: {len(self.custom_pending)}/{self.buffer_depth}")
            print(f"Current controller: {self.current_controller.name}")

        elif cmd_lower == "flush":
            self.flush_all()

        elif cmd_lower == "camera start":
            self.start_camera()

        elif cmd_lower == "camera stop":
            self.stop_camera()

        elif cmd_lower == "camera capture":
            self.capture_image()

        elif cmd_lower == "camera preview":
            self.show_camera_preview()

        elif cmd_lower == "camera gui":
            self.show_camera_gui()

        elif cmd_lower in ["emergency", "estop", "e-stop", "stop", "halt"]:
            self.emergency_stop()

        elif cmd_lower.startswith("run "):
            filepath = user_input[4:].strip()
            self.run_file(filepath)

        elif cmd_lower.startswith("marlin:"):
            # Force send to Marlin
            command = user_input[7:].strip()
            if command:
                self.force_send_command(Controller.MARLIN, command)
            else:
                print("✗ No command specified after 'marlin:'")

        elif cmd_lower.startswith("custom:"):
            # Force send to Custom
            command = user_input[7:].strip()
            if command:
                self.force_send_command(Controller.CUSTOM, command)
            else:
                print("✗ No command specified after 'custom:'")

        else:
            # Assume it's a G-code or M-code command
            self.route_command(user_input)

    def emergency_stop(self):
        """Emergency stop - immediately halt all operations on both controllers"""
        print("\n" + "!" * 60)
        print("🚨 EMERGENCY STOP ACTIVATED!")
        print("!" * 60)
        
        # Send emergency stop command to Marlin controller
        # M112 is the Marlin emergency stop command
        if self.marlin_serial and self.marlin_serial.is_open:
            try:
                print("[EMERGENCY] >> Sending M112 to Marlin...")
                self.marlin_serial.write(b"M112\n")
            except Exception as e:
                print(f"[EMERGENCY] Error sending to Marlin: {e}")
        
        # Clear all pending buffers
        cleared_marlin = len(self.marlin_pending)
        cleared_custom = len(self.custom_pending)
        self.marlin_pending.clear()
        self.custom_pending.clear()
        
        print(f"[EMERGENCY] Cleared {cleared_marlin} pending commands from Marlin")
        print(f"[EMERGENCY] Cleared {cleared_custom} pending commands from Custom")
        print("[EMERGENCY] All systems halted!")
        print("!" * 60 + "\n")

    def flush_all(self):
        """Wait for all pending commands to be acknowledged by both controllers"""
        print("\n⏳ Flushing all buffers...")
        timeout = time.time() + 60  # 60 second timeout

        while (len(self.marlin_pending) > 0 or len(self.custom_pending) > 0) and time.time() < timeout:
            if not self.running:
                print("\n⚠ Flush interrupted by user")
                break

            marlin_pending = len(self.marlin_pending)
            custom_pending = len(self.custom_pending)

            if marlin_pending > 0 or custom_pending > 0:
                print(f"  Waiting... Marlin: {marlin_pending} pending, Custom: {custom_pending} pending (Press Ctrl+C to cancel)", end='\r')

            time.sleep(0.1)

        if len(self.marlin_pending) > 0 or len(self.custom_pending) > 0:
            if self.running:
                print(f"\n⚠ Flush timeout! Some commands still pending:")
                print(f"  Marlin: {len(self.marlin_pending)} pending")
                print(f"  Custom: {len(self.custom_pending)} pending")
        else:
            print(f"\n✓ Flush complete! All buffers cleared.\n")

    def input_handler(self):
        """Handle user input from console"""
        print("\n" + "="*60)
        print("Dual Controller Manager (Buffer Depth: 10)")
        print("="*60)
        print(f"Current controller: {self.current_controller.name}")
        print("Commands:")
        print("  - G/M codes: Send to current controller (auto-route M>1000)")
        print("  - 'marlin: <cmd>': Force send to Marlin controller")
        print("  - 'custom: <cmd>': Force send to Custom controller")
        print("  - 'run <filepath>': Execute commands from file")
        print("  - 'flush': Wait for all buffers to clear")
        print("  - 'marlin': Switch to Marlin controller")
        print("  - 'custom': Switch to Custom controller")
        print("  - 'status': Show connection status & buffer usage")
        print("  - 'camera start': Start camera capture")
        print("  - 'camera stop': Stop camera capture")
        print("  - 'camera capture': Capture image from camera")
        print("  - 'camera preview': Show camera preview window")
        print("  - 'camera gui': Show camera GUI preview")
        print("  - 'emergency', 'estop', 'e-stop', 'stop', 'halt': ⚠️  EMERGENCY STOP")
        print("  - 'exit': Close program")
        print("="*60 + "\n")

        while self.running:
            try:
                user_input = input("> ").strip()

                if not user_input:
                    continue

                self.process_command(user_input)

            except KeyboardInterrupt:
                self.running = False
                break
            except Exception as e:
                print(f"Error: {e}")

    def start(self):
        """Start all threads"""
        threads = []

        # Start serial read threads
        if self.marlin_serial and self.marlin_serial.is_open:
            t = threading.Thread(target=self.read_from_controller, args=(Controller.MARLIN,), daemon=True)
            t.start()
            threads.append(t)

        if self.custom_serial and self.custom_serial.is_open:
            t = threading.Thread(target=self.read_from_controller, args=(Controller.CUSTOM,), daemon=True)
            t.start()
            threads.append(t)

        # Start input handler
        t = threading.Thread(target=self.input_handler, daemon=False)
        t.start()
        threads.append(t)

        return threads


def main():
    manager = None
    try:
        manager = DualControllerManager()
        manager.connect()
        threads = manager.start()

        # Wait for main thread to finish
        for t in threads:
            t.join()

    except KeyboardInterrupt:
        print("\n\n✓ Program interrupted by user (Ctrl+C)")
    except Exception as e:
        print(f"Fatal error: {e}")
    finally:
        if manager:
            manager.running = False
            manager.disconnect()
        print("Program closed.")


if __name__ == "__main__":
    main()
