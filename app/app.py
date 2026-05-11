from __future__ import annotations

from datetime import datetime, timedelta
from math import dist
from pathlib import Path
import sys

from flask import Flask, jsonify, redirect, render_template, request, url_for

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from config import (
    BACKEND_HOST,
    BACKEND_PORT,
    BASE_COORD,
    DIRECT_REASSIGN_RATIO,
    ORDER_TIMEOUT_SECONDS,
    PICKUP_COORD,
    TABLE_CALL_COOLDOWN_SECONDS,
    TABLE_COORDS,
)
from app.db import get_db, init_db, log_event, now_iso

app = Flask(__name__)
init_db()


def iso_to_dt(value: str) -> datetime:
    return datetime.fromisoformat(value)


def get_robot_state(conn):
    return conn.execute("SELECT * FROM robot_state WHERE id = 1").fetchone()


def update_robot_state(conn, state: str | None = None, **kwargs):
    fields = []
    values = []
    if state is not None:
        fields.append("state = ?")
        values.append(state)
    for key, value in kwargs.items():
        fields.append(f"{key} = ?")
        values.append(value)
    fields.append("updated_at = ?")
    values.append(now_iso())
    values.append(1)
    conn.execute(f"UPDATE robot_state SET {', '.join(fields)} WHERE id = ?", values)


def create_task(conn, task_type: str, related_table=None, related_order_id=None, priority=0, note=""):
    ts = now_iso()
    cur = conn.execute(
        "INSERT INTO robot_tasks (task_type, related_table, related_order_id, status, priority, created_at, updated_at, note) VALUES (?, ?, ?, 'PENDING', ?, ?, ?, ?)",
        (task_type, related_table, related_order_id, priority, ts, ts, note),
    )
    log_event("TASK_CREATED", f"{task_type} table={related_table} order={related_order_id}")
    return cur.lastrowid


def mark_table_call_status(conn, table_number: int, status: str):
    conn.execute(
        "UPDATE table_calls SET status = ?, updated_at = ? WHERE table_number = ? AND status IN ('CALL_REQUESTED', 'ROBOT_ASSIGNED', 'ROBOT_EN_ROUTE', 'WAITING_FOR_ORDER')",
        (status, now_iso(), table_number),
    )


def next_pending_ready_task(conn):
    return conn.execute(
        "SELECT * FROM robot_tasks WHERE status = 'PENDING' AND task_type IN ('GO_TO_PICKUP', 'DELIVER_TO_TABLE') ORDER BY priority DESC, created_at ASC LIMIT 1"
    ).fetchone()


def next_pending_table_call(conn):
    return conn.execute(
        "SELECT * FROM table_calls WHERE status = 'CALL_REQUESTED' ORDER BY created_at ASC LIMIT 1"
    ).fetchone()


def scheduler_select_next(conn, current_xy=None):
    ready_task = next_pending_ready_task(conn)
    if ready_task:
        return dict(source="task", row=ready_task)

    pending_call = next_pending_table_call(conn)
    if not pending_call:
        return None

    # direct reassignment decision only matters once a service action has just completed
    if current_xy is not None:
        next_table = int(pending_call["table_number"])
        direct_distance = dist(current_xy, TABLE_COORDS[next_table])
        via_base_distance = dist(current_xy, BASE_COORD) + dist(BASE_COORD, TABLE_COORDS[next_table])
        if direct_distance < via_base_distance * DIRECT_REASSIGN_RATIO:
            return dict(source="table_call", row=pending_call, direct=True)
    return dict(source="table_call", row=pending_call, direct=False)


@app.route("/")
def index():
    return redirect(url_for("table_page"))


@app.route("/table")
def table_page():
    table = int(request.args.get("table", 1))
    with get_db() as conn:
        menu_items = conn.execute("SELECT * FROM menu_items ORDER BY category, name").fetchall()
        latest_order = conn.execute(
            "SELECT * FROM orders WHERE table_number = ? ORDER BY id DESC LIMIT 1", (table,)
        ).fetchone()
        robot_state = get_robot_state(conn)
    return render_template("table.html", table=table, menu_items=menu_items, latest_order=latest_order, robot_state=robot_state)


@app.route("/kitchen")
def kitchen_page():
    with get_db() as conn:
        orders = conn.execute("SELECT * FROM orders ORDER BY created_at DESC").fetchall()
    return render_template("kitchen.html", orders=orders)


@app.route("/billing")
def billing_page():
    with get_db() as conn:
        orders = conn.execute("SELECT * FROM orders ORDER BY created_at DESC").fetchall()
    return render_template("billing.html", orders=orders)


@app.route("/admin")
def admin_page():
    with get_db() as conn:
        robot_state = get_robot_state(conn)
        tasks = conn.execute("SELECT * FROM robot_tasks ORDER BY created_at DESC LIMIT 20").fetchall()
        calls = conn.execute("SELECT * FROM table_calls ORDER BY created_at DESC LIMIT 20").fetchall()
        logs = conn.execute("SELECT * FROM event_logs ORDER BY created_at DESC LIMIT 30").fetchall()
    return render_template("admin.html", robot_state=robot_state, tasks=tasks, calls=calls, logs=logs)


@app.route("/api/menu")
def api_menu():
    with get_db() as conn:
        items = [dict(row) for row in conn.execute("SELECT * FROM menu_items ORDER BY category, name").fetchall()]
    return jsonify(items)


@app.route("/api/call/table/<int:table_number>", methods=["POST"])
def api_call_table(table_number: int):
    if table_number not in TABLE_COORDS:
        return jsonify({"error": "Unknown table"}), 404
    with get_db() as conn:
        active = conn.execute(
            "SELECT * FROM table_calls WHERE table_number = ? AND status IN ('CALL_REQUESTED','ROBOT_ASSIGNED','ROBOT_EN_ROUTE','WAITING_FOR_ORDER') ORDER BY id DESC LIMIT 1",
            (table_number,),
        ).fetchone()
        if active:
            age = datetime.utcnow() - iso_to_dt(active["updated_at"])
            if age.total_seconds() < TABLE_CALL_COOLDOWN_SECONDS:
                log_event("DUPLICATE_CALL_IGNORED", f"table={table_number}")
                return jsonify({"ok": True, "message": "Duplicate ignored"})

        ts = now_iso()
        conn.execute(
            "INSERT INTO table_calls (table_number, status, created_at, updated_at) VALUES (?, 'CALL_REQUESTED', ?, ?)",
            (table_number, ts, ts),
        )
        log_event("TABLE_CALL_RECEIVED", f"table={table_number}")
    return jsonify({"ok": True})


@app.route("/api/orders", methods=["POST"])
def api_create_order():
    payload = request.get_json(force=True)
    table_number = int(payload["table_number"])
    items = payload.get("items", [])
    if not items:
        return jsonify({"error": "No items"}), 400

    with get_db() as conn:
        menu_by_id = {
            row["id"]: row
            for row in conn.execute("SELECT * FROM menu_items").fetchall()
        }
        total = 0.0
        for item in items:
            menu_item = menu_by_id.get(int(item["menu_item_id"]))
            if not menu_item:
                return jsonify({"error": "Invalid menu item"}), 400
            total += menu_item["price"] * int(item["quantity"])

        ts = now_iso()
        cur = conn.execute(
            "INSERT INTO orders (table_number, status, total_amount, payment_status, created_at, updated_at) VALUES (?, 'ORDER_PLACED', ?, 'UNPAID', ?, ?)",
            (table_number, total, ts, ts),
        )
        order_id = cur.lastrowid
        for item in items:
            menu_item = menu_by_id[int(item["menu_item_id"])]
            qty = int(item["quantity"])
            subtotal = menu_item["price"] * qty
            conn.execute(
                "INSERT INTO order_items (order_id, menu_item_id, quantity, unit_price, subtotal) VALUES (?, ?, ?, ?, ?)",
                (order_id, menu_item["id"], qty, menu_item["price"], subtotal),
            )
        mark_table_call_status(conn, table_number, "CALL_COMPLETED")
        log_event("ORDER_PLACED", f"order={order_id} table={table_number}")
    return jsonify({"ok": True, "order_id": order_id})


@app.route("/api/orders/<int:order_id>/status", methods=["POST"])
def api_update_order_status(order_id: int):
    payload = request.get_json(force=True)
    status = payload["status"]
    valid = {"PREPARING", "READY", "LOADED", "DELIVERING", "DELIVERED", "BILLED", "PAID", "CANCELLED"}
    if status not in valid:
        return jsonify({"error": "Invalid status"}), 400
    with get_db() as conn:
        order = conn.execute("SELECT * FROM orders WHERE id = ?", (order_id,)).fetchone()
        if order is None:
            return jsonify({"error": "Order not found"}), 404
        conn.execute("UPDATE orders SET status = ?, updated_at = ? WHERE id = ?", (status, now_iso(), order_id))
        if status == "READY":
            create_task(conn, "GO_TO_PICKUP", related_table=order["table_number"], related_order_id=order_id, priority=4)
        elif status == "LOADED":
            create_task(conn, "DELIVER_TO_TABLE", related_table=order["table_number"], related_order_id=order_id, priority=5)
        log_event("ORDER_STATUS_UPDATED", f"order={order_id} status={status}")
    return jsonify({"ok": True})


@app.route("/api/orders/<int:order_id>/received", methods=["POST"])
def api_mark_received(order_id: int):
    with get_db() as conn:
        order = conn.execute("SELECT * FROM orders WHERE id = ?", (order_id,)).fetchone()
        if order is None:
            return jsonify({"error": "Order not found"}), 404
        if order["status"] == "DELIVERED":
            return jsonify({"ok": True, "message": "Already received"})
        conn.execute("UPDATE orders SET status = 'DELIVERED', updated_at = ? WHERE id = ?", (now_iso(), order_id))
        log_event("ORDER_RECEIVED", f"order={order_id}")
    return jsonify({"ok": True})


@app.route("/api/orders/<int:order_id>/pay", methods=["POST"])
def api_mark_paid(order_id: int):
    with get_db() as conn:
        conn.execute("UPDATE orders SET payment_status = 'PAID', status = CASE WHEN status = 'DELIVERED' THEN 'PAID' ELSE status END, updated_at = ? WHERE id = ?", (now_iso(), order_id))
        log_event("ORDER_PAID", f"order={order_id}")
    return jsonify({"ok": True})


@app.route("/api/robot/tasks/current")
def api_robot_current_task():
    with get_db() as conn:
        robot = get_robot_state(conn)
        task = None
        if robot["current_task_id"]:
            task = conn.execute("SELECT * FROM robot_tasks WHERE id = ?", (robot["current_task_id"],)).fetchone()
        return jsonify({
            "robot_state": dict(robot),
            "task": dict(task) if task else None,
        })


@app.route("/api/robot/next_task")
def api_robot_next_task():
    current_x = request.args.get("x", type=float)
    current_y = request.args.get("y", type=float)
    current_xy = (current_x, current_y) if current_x is not None and current_y is not None else None
    with get_db() as conn:
        selected = scheduler_select_next(conn, current_xy=current_xy)
        if selected is None:
            return jsonify({"task": None})
        row = selected["row"]
        if selected["source"] == "task":
            conn.execute("UPDATE robot_tasks SET status = 'ASSIGNED', updated_at = ? WHERE id = ?", (now_iso(), row["id"]))
            update_robot_state(conn, current_task_id=row["id"], current_table=row["related_table"])
            return jsonify({"task": dict(row), "direct": False})
        conn.execute(
            "UPDATE table_calls SET status = 'ROBOT_ASSIGNED', updated_at = ? WHERE id = ?",
            (now_iso(), row["id"]),
        )
        task_id = create_task(conn, "GO_TO_TABLE_FOR_ORDER", related_table=row["table_number"], priority=2, note="direct" if selected.get("direct") else "via_base")
        update_robot_state(conn, current_task_id=task_id, current_table=row["table_number"])
        task = conn.execute("SELECT * FROM robot_tasks WHERE id = ?", (task_id,)).fetchone()
        return jsonify({"task": dict(task), "direct": bool(selected.get("direct", False))})


@app.route("/api/robot/status", methods=["POST"])
def api_robot_status():
    payload = request.get_json(force=True)
    with get_db() as conn:
        state = payload.get("state")
        kwargs = {}
        for key in ["current_task_id", "current_table", "obstacle_blocked", "last_distance_cm"]:
            if key in payload:
                kwargs[key] = payload[key]
        update_robot_state(conn, state=state, **kwargs)
        if state:
            log_event("ROBOT_STATE", f"state={state}")
    return jsonify({"ok": True})


@app.route("/api/tasks/<int:task_id>/complete", methods=["POST"])
def api_complete_task(task_id: int):
    payload = request.get_json(force=True, silent=True) or {}
    current_x = payload.get("current_x")
    current_y = payload.get("current_y")
    current_xy = (float(current_x), float(current_y)) if current_x is not None and current_y is not None else None
    with get_db() as conn:
        task = conn.execute("SELECT * FROM robot_tasks WHERE id = ?", (task_id,)).fetchone()
        if task is None:
            return jsonify({"error": "Task not found"}), 404
        conn.execute("UPDATE robot_tasks SET status = 'DONE', updated_at = ? WHERE id = ?", (now_iso(), task_id))
        if task["task_type"] == "GO_TO_TABLE_FOR_ORDER":
            conn.execute(
                "UPDATE table_calls SET status = 'WAITING_FOR_ORDER', updated_at = ? WHERE table_number = ? AND status IN ('ROBOT_ASSIGNED','ROBOT_EN_ROUTE','CALL_REQUESTED')",
                (now_iso(), task["related_table"]),
            )
            update_robot_state(conn, state="WAITING_FOR_ORDER", current_task_id=None, current_table=task["related_table"])
        elif task["task_type"] == "GO_TO_PICKUP":
            update_robot_state(conn, state="WAITING_FOR_LOAD")
        elif task["task_type"] == "DELIVER_TO_TABLE":
            update_robot_state(conn, state="NAVIGATING_TO_BASE", current_task_id=None)
        log_event("TASK_COMPLETED", f"task={task_id} type={task['task_type']}")
        selected = scheduler_select_next(conn, current_xy=current_xy)
    return jsonify({"ok": True, "next_available": bool(selected)})


@app.route("/api/table_calls/expire", methods=["POST"])
def api_expire_waiting_orders():
    with get_db() as conn:
        waiting = conn.execute(
            "SELECT * FROM table_calls WHERE status = 'WAITING_FOR_ORDER'"
        ).fetchall()
        expired = []
        for row in waiting:
            if datetime.utcnow() - iso_to_dt(row["updated_at"]) > timedelta(seconds=ORDER_TIMEOUT_SECONDS):
                conn.execute(
                    "UPDATE table_calls SET status = 'CALL_TIMEOUT', updated_at = ? WHERE id = ?",
                    (now_iso(), row["id"]),
                )
                expired.append(row["table_number"])
        if expired:
            log_event("ORDER_TIMEOUT", f"tables={expired}")
    return jsonify({"expired_tables": expired})


@app.route("/api/admin/reset", methods=["POST"])
def api_admin_reset():
    with get_db() as conn:
        conn.execute("DELETE FROM robot_tasks WHERE status IN ('DONE','CANCELLED')")
        update_robot_state(conn, state="IDLE_AT_BASE", current_task_id=None, current_table=None, obstacle_blocked=0)
        log_event("ADMIN_RESET", "robot state reset")
    return jsonify({"ok": True})


@app.route("/api/admin/emergency_stop", methods=["POST"])
def api_admin_emergency_stop():
    with get_db() as conn:
        update_robot_state(conn, state="MANUAL_STOP")
        log_event("EMERGENCY_STOP", "manual stop requested", level="WARN")
    return jsonify({"ok": True})


if __name__ == "__main__":
    app.run(host=BACKEND_HOST, port=BACKEND_PORT, debug=True)
