from __future__ import annotations

import json
import socket
import threading
import time
from pathlib import Path
import sys

import requests
import serial

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from config import (
    ARDUINO_BAUD,
    ARDUINO_SERIAL_PORT,
    BACKEND_PORT,
    DEFAULT_PWM_DUTY,
    ENA,
    ENB,
    IN1,
    IN2,
    IN3,
    IN4,
    OBSTACLE_CLEAR_CM,
    OBSTACLE_CLEAR_READS,
    OBSTACLE_MAX_WAIT_SECONDS,
    OBSTACLE_STOP_CM,
    PI_HOST,
    PI_PORT,
    RIGHT_TRIM,
    TURN_PWM_DUTY,
)

try:
    import RPi.GPIO as GPIO
except Exception:  # pragma: no cover
    GPIO = None

COMMANDS = {"FORWARD", "BACKWARD", "LEFT", "RIGHT", "STOP"}
BACKEND_URL = f"http://127.0.0.1:{BACKEND_PORT}/api/robot/status"


class PiExecutor:
    def __init__(self):
        self.current_command = "STOP"
        self.last_distance_cm = None
        self.obstacle_blocked = False
        self.clear_count = 0
        self.blocked_since = None
        self.lock = threading.Lock()
        self.running = True
        self.ser = None
        self.pwm_a = None
        self.pwm_b = None
        self._setup_gpio()

    def _setup_gpio(self):
        if GPIO is None:
            return
        GPIO.setmode(GPIO.BCM)
        for pin in [ENA, ENB, IN1, IN2, IN3, IN4]:
            GPIO.setup(pin, GPIO.OUT)
        self.pwm_a = GPIO.PWM(ENA, 1000)
        self.pwm_b = GPIO.PWM(ENB, 1000)
        self.pwm_a.start(0)
        self.pwm_b.start(0)
        self.stop_motors()

    def _apply(self, left_forward: bool, right_forward: bool, duty: int):
        if GPIO is None:
            return
        GPIO.output(IN1, GPIO.HIGH if left_forward else GPIO.LOW)
        GPIO.output(IN2, GPIO.LOW if left_forward else GPIO.HIGH)
        GPIO.output(IN3, GPIO.HIGH if right_forward else GPIO.LOW)
        GPIO.output(IN4, GPIO.LOW if right_forward else GPIO.HIGH)
        self.pwm_a.ChangeDutyCycle(max(0, min(100, duty)))
        self.pwm_b.ChangeDutyCycle(max(0, min(100, duty + RIGHT_TRIM)))

    def stop_motors(self):
        if GPIO is None:
            return
        GPIO.output(IN1, GPIO.LOW)
        GPIO.output(IN2, GPIO.LOW)
        GPIO.output(IN3, GPIO.LOW)
        GPIO.output(IN4, GPIO.LOW)
        self.pwm_a.ChangeDutyCycle(0)
        self.pwm_b.ChangeDutyCycle(0)

    def execute_command(self, command: str):
        with self.lock:
            if self.obstacle_blocked and command == "FORWARD":
                self.stop_motors()
                self.current_command = "STOP"
                return
            self.current_command = command
            if command == "FORWARD":
                self._apply(True, True, DEFAULT_PWM_DUTY)
            elif command == "BACKWARD":
                self._apply(False, False, DEFAULT_PWM_DUTY)
            elif command == "LEFT":
                self._apply(False, True, TURN_PWM_DUTY)
            elif command == "RIGHT":
                self._apply(True, False, TURN_PWM_DUTY)
            else:
                self.stop_motors()

    def update_obstacle_state(self, distance_cm: int | None):
        with self.lock:
            self.last_distance_cm = distance_cm
            if distance_cm is None or distance_cm < 0:
                return
            if distance_cm < OBSTACLE_STOP_CM:
                self.obstacle_blocked = True
                self.blocked_since = self.blocked_since or time.time()
                self.clear_count = 0
                self.stop_motors()
            elif self.obstacle_blocked and distance_cm > OBSTACLE_CLEAR_CM:
                self.clear_count += 1
                if self.clear_count >= OBSTACLE_CLEAR_READS:
                    self.obstacle_blocked = False
                    self.blocked_since = None
                    self.clear_count = 0
            elif self.obstacle_blocked:
                self.clear_count = 0

    def post_status(self):
        while self.running:
            state = "OBSTACLE_PAUSED" if self.obstacle_blocked else "EXECUTING"
            if self.obstacle_blocked and self.blocked_since and (time.time() - self.blocked_since) > OBSTACLE_MAX_WAIT_SECONDS:
                state = "MANUAL_RECOVERY_REQUIRED"
            try:
                requests.post(BACKEND_URL, json={
                    "state": state,
                    "obstacle_blocked": int(self.obstacle_blocked),
                    "last_distance_cm": self.last_distance_cm,
                }, timeout=1.5)
            except requests.RequestException:
                pass
            time.sleep(1.0)

    def serial_loop(self):
        try:
            self.ser = serial.Serial(ARDUINO_SERIAL_PORT, ARDUINO_BAUD, timeout=1)
        except serial.SerialException:
            print("Could not open Arduino serial port")
            return
        while self.running:
            try:
                raw = self.ser.readline().decode(errors="ignore").strip()
                if raw.startswith("DIST:"):
                    value = int(raw.split(":", 1)[1])
                    self.update_obstacle_state(value)
            except Exception:
                continue

    def socket_loop(self):
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind((PI_HOST, PI_PORT))
        sock.listen(5)
        print(f"Pi executor listening on {PI_HOST}:{PI_PORT}")
        while self.running:
            conn, _ = sock.accept()
            with conn:
                data = conn.recv(1024).decode().strip().upper()
                if data in COMMANDS:
                    self.execute_command(data)
                    conn.sendall(json.dumps({"ok": True, "command": data}).encode())
                else:
                    conn.sendall(json.dumps({"ok": False, "error": "invalid command"}).encode())

    def cleanup(self):
        self.running = False
        self.stop_motors()
        if self.ser:
            self.ser.close()
        if GPIO is not None:
            GPIO.cleanup()


def main():
    executor = PiExecutor()
    threads = [
        threading.Thread(target=executor.serial_loop, daemon=True),
        threading.Thread(target=executor.post_status, daemon=True),
    ]
    for t in threads:
        t.start()
    try:
        executor.socket_loop()
    except KeyboardInterrupt:
        pass
    finally:
        executor.cleanup()


if __name__ == "__main__":
    main()
