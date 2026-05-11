from __future__ import annotations

import math
import socket
import time
from pathlib import Path
import sys

import cv2
import numpy as np
import requests

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from config import (
    ARUCO_ID,
    BACKEND_PORT,
    BASE_COORD,
    CAMERA_INDEX,
    HEADING_TOLERANCE_DEG,
    PI_HOST,
    PI_PORT,
    PICKUP_COORD,
    TABLE_COORDS,
    WAYPOINT_TOLERANCE,
)

BACKEND = f"http://127.0.0.1:{BACKEND_PORT}"


def send_command(cmd: str):
    try:
        with socket.create_connection((PI_HOST, PI_PORT), timeout=1.0) as sock:
            sock.sendall(cmd.encode())
            sock.recv(1024)
    except OSError:
        pass


def angle_diff_deg(target_deg: float, current_deg: float) -> float:
    diff = (target_deg - current_deg + 180) % 360 - 180
    return diff


def detect_robot_pose(frame, detector):
    corners, ids, _ = detector.detectMarkers(frame)
    if ids is None:
        return None
    for marker_corners, marker_id in zip(corners, ids.flatten()):
        if int(marker_id) != ARUCO_ID:
            continue
        pts = marker_corners[0]
        center = np.mean(pts, axis=0)
        front_mid = (pts[0] + pts[1]) / 2.0
        heading = math.degrees(math.atan2(front_mid[1] - center[1], front_mid[0] - center[0]))
        return (float(center[0]), float(center[1]), heading, pts)
    return None


def choose_target(task):
    if not task:
        return None
    ttype = task["task_type"]
    if ttype == "GO_TO_TABLE_FOR_ORDER":
        return TABLE_COORDS[int(task["related_table"])]
    if ttype == "GO_TO_PICKUP":
        return PICKUP_COORD
    if ttype == "DELIVER_TO_TABLE":
        return TABLE_COORDS[int(task["related_table"])]
    return BASE_COORD


def poll_next_task(current_xy):
    try:
        r = requests.get(f"{BACKEND}/api/robot/next_task", params={"x": current_xy[0], "y": current_xy[1]}, timeout=1.5)
        return r.json().get("task")
    except requests.RequestException:
        return None


def complete_task(task_id, current_xy):
    try:
        requests.post(f"{BACKEND}/api/tasks/{task_id}/complete", json={"current_x": current_xy[0], "current_y": current_xy[1]}, timeout=1.5)
    except requests.RequestException:
        pass


def expire_waiting_orders():
    try:
        requests.post(f"{BACKEND}/api/table_calls/expire", timeout=1.0)
    except requests.RequestException:
        pass


def main():
    cap = cv2.VideoCapture(CAMERA_INDEX)
    if not cap.isOpened():
        raise RuntimeError("Could not open camera")
    dictionary = cv2.aruco.getPredefinedDictionary(cv2.aruco.DICT_4X4_50)
    detector = cv2.aruco.ArucoDetector(dictionary)

    current_task = None
    last_expire = 0.0

    while True:
        ok, frame = cap.read()
        if not ok:
            break
        pose = detect_robot_pose(frame, detector)
        if pose is None:
            send_command("STOP")
            cv2.imshow("Robo Waiter Navigation", frame)
            if cv2.waitKey(1) & 0xFF == ord('q'):
                break
            continue

        x, y, heading_deg, pts = pose
        current_xy = (x, y)
        cv2.polylines(frame, [pts.astype(int)], True, (0, 255, 0), 2)
        cv2.putText(frame, f"({int(x)}, {int(y)}) h={heading_deg:.1f}", (20, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 0, 255), 2)

        now = time.time()
        if now - last_expire > 3:
            expire_waiting_orders()
            last_expire = now

        if current_task is None:
            current_task = poll_next_task(current_xy)

        if current_task is None:
            send_command("STOP")
        else:
            target = choose_target(current_task)
            tx, ty = target
            cv2.circle(frame, (int(tx), int(ty)), 12, (255, 0, 0), 2)
            target_heading = math.degrees(math.atan2(ty - y, tx - x))
            diff = angle_diff_deg(target_heading, heading_deg)
            d = math.dist(current_xy, target)

            cv2.putText(frame, f"Task: {current_task['task_type']} table={current_task['related_table']}", (20, 60), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (20, 20, 20), 2)
            cv2.putText(frame, f"Dist={d:.1f} diff={diff:.1f}", (20, 90), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (20, 20, 20), 2)

            if d <= WAYPOINT_TOLERANCE:
                send_command("STOP")
                complete_task(current_task["id"], current_xy)
                current_task = None
            elif abs(diff) > HEADING_TOLERANCE_DEG:
                send_command("LEFT" if diff < 0 else "RIGHT")
            else:
                send_command("FORWARD")

        cv2.imshow("Robo Waiter Navigation", frame)
        key = cv2.waitKey(1) & 0xFF
        if key == ord('q'):
            break
        if key == ord('s'):
            send_command("STOP")
            current_task = None

    cap.release()
    cv2.destroyAllWindows()


if __name__ == "__main__":
    main()
