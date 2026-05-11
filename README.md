# Robo Waiter Prototype

![Python](https://img.shields.io/badge/Python-3.10%2B-blue)
![Flask](https://img.shields.io/badge/Flask-local%20web%20app-black)
![Platform](https://img.shields.io/badge/Platform-Raspberry%20Pi%20%2B%20Arduino%20%2B%20PC-green)
![Status](https://img.shields.io/badge/Project-Final%20Year%20Prototype-orange)

A GitHub-ready prototype for a **semi-autonomous robo waiter** that combines:
- overhead-camera localization using an **ArUco marker**
- **Raspberry Pi** motor execution for an L298N-driven robot base
- **Arduino Uno** front ultrasonic sensing with buzzer alert
- **NodeMCU** table-call buttons
- a local **Flask** web system for ordering, kitchen workflow, billing, and admin control

---

## Project Summary

This project is designed for a controlled indoor restaurant prototype. The robot can:
- navigate from base to predefined tables
- stop when an obstacle appears in front
- alert nearby people using a buzzer
- receive table-call requests from NodeMCU buttons
- support simple order-taking, kitchen status updates, and billing through a local website

The system is intentionally **semi-autonomous** and **modular** so it is practical for a student engineering major project.

---

## Features

- Overhead-camera navigation using ArUco marker localization on a PC
- Raspberry Pi motor executor for L298N + 4 DC motors
- Arduino Uno front ultrasonic sensing with buzzer alert
- NodeMCU table-call firmware for Table 1 and Table 2
- Local Flask website for:
  - table ordering page
  - kitchen page
  - billing page
  - admin/reset page
- SQLite storage for menu items, orders, tasks, and table calls
- Simple scheduler with task priority handling
- Obstacle latch logic to prevent creeping forward while blocked
- Direct table-to-table reassignment when it is clearly more efficient than returning via base

---

## Repository Structure

```text
robo-waiter-github/
├── app/
│   ├── app.py
│   ├── db.py
│   ├── static/
│   │   ├── app.js
│   │   └── style.css
│   └── templates/
│       ├── admin.html
│       ├── base.html
│       ├── billing.html
│       ├── kitchen.html
│       └── table.html
├── arduino/
│   └── front_sensor_buzzer.ino
├── nodemcu/
│   └── table_call_button.ino
├── robot/
│   ├── navigation_pc.py
│   └── pi_executor.py
├── config.py
├── requirements.txt
├── .gitignore
└── LICENSE
```

---

## Core Architecture

### PC
- ArUco localization
- waypoint / heading-based navigation
- task selection and scheduling

### Raspberry Pi
- receives movement commands
- drives motors through L298N
- reads obstacle data from Arduino over USB serial
- enforces motor stop on front obstacle

### Arduino Uno
- front ultrasonic sensing
- buzzer alert for obstacle warning

### NodeMCU
- sends table-call requests to backend over LAN

### Flask App
- table ordering interface
- kitchen workflow interface
- billing page
- admin/reset page
- order / task storage in SQLite

---

## Demo Workflow

1. A table calls the robot using a NodeMCU button.
2. The backend creates a table-call task.
3. The PC navigation system sends movement commands to the Raspberry Pi.
4. The robot reaches the table and waits for an order.
5. The order appears on the kitchen page.
6. Kitchen marks the order as `READY`, then `LOADED`.
7. The robot goes to pickup and delivers the order.
8. Billing and admin pages track order status.

---

## Safety Behavior

- One **front ultrasonic sensor** is used.
- If front distance falls below the stop threshold, the Pi latches an obstacle block.
- The robot ignores forward commands while blocked.
- The Arduino buzzer beeps while the obstacle remains present.
- Motion resumes only after multiple safe readings above the clear threshold.

---

## Setup

### 1. Create a Python environment
```bash
python -m venv .venv
source .venv/bin/activate
# Windows PowerShell:
# .venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

### 2. Update configuration
Edit `config.py` and set:
- `PI_HOST`
- backend host/IP
- camera index
- serial port for Arduino on the Pi
- table coordinates
- motor / obstacle thresholds if needed

Also update Wi-Fi credentials and backend URL in:
- `nodemcu/table_call_button.ino`

### 3. Run the backend website
```bash
python app/app.py
```
Default URL:
```text
http://0.0.0.0:5000
```

Open on LAN devices:
- Table UI: `http://<SERVER_IP>:5000/table?table=1`
- Kitchen UI: `http://<SERVER_IP>:5000/kitchen`
- Billing UI: `http://<SERVER_IP>:5000/billing`
- Admin UI: `http://<SERVER_IP>:5000/admin`

### 4. Run the Raspberry Pi motor executor
On the Raspberry Pi:
```bash
python robot/pi_executor.py
```

### 5. Run the PC navigation program
On the PC connected to the overhead camera:
```bash
python robot/navigation_pc.py
```

---

## Hardware Notes

### Raspberry Pi to L298N
Use BCM numbering:
- ENA = GPIO 12
- IN1 = GPIO 22
- IN2 = GPIO 23
- ENB = GPIO 13
- IN3 = GPIO 27
- IN4 = GPIO 17

### Arduino
- HC-SR04 front ultrasonic sensor
- buzzer on configurable digital pin

### NodeMCU
- one button per table or configurable `TABLE_ID`

---

## Screenshots / Demo Images

Add screenshots here after testing:
- `docs/table-page.png`
- `docs/kitchen-page.png`
- `docs/billing-page.png`
- `docs/admin-page.png`
- `docs/robot-photo.jpg`
- `docs/block-diagram.png`

Then update this README with markdown image links.

---

## Recommended GitHub Improvements

Before public submission, you can still add:
- real screenshots of the website
- robot hardware photos
- block diagram image
- flowchart image
- short demo GIF or video link
- test results table in the README or report

---

## Troubleshooting

### Buzzer does not beep
- confirm buzzer wiring and GND
- check whether the buzzer is active or passive
- if passive, use `tone()` / `noTone()` in Arduino code

### Robot creeps forward after obstacle stop
- verify obstacle latch logic in `robot/pi_executor.py`
- increase stop / clear threshold gap
- confirm consecutive safe-reading logic is active

### NodeMCU call not reaching backend
- confirm Wi-Fi SSID/password
- confirm backend IP and route
- make sure all devices are on the same LAN

### Camera not detecting robot
- confirm ArUco marker ID matches config
- improve lighting and camera angle
- verify camera index in `config.py`

---

## License

This repository currently includes an MIT-style license placeholder. Update it if your department requires a specific license or private repository workflow.
