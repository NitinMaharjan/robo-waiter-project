import sqlite3
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from config import DB_PATH


def now_iso() -> str:
    return datetime.utcnow().isoformat(timespec="seconds")


def init_db() -> None:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(DB_PATH) as conn:
        conn.row_factory = sqlite3.Row
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS menu_items (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                category TEXT NOT NULL,
                price REAL NOT NULL
            );

            CREATE TABLE IF NOT EXISTS orders (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                table_number INTEGER NOT NULL,
                status TEXT NOT NULL DEFAULT 'ORDER_PLACED',
                total_amount REAL NOT NULL DEFAULT 0,
                payment_status TEXT NOT NULL DEFAULT 'UNPAID',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS order_items (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                order_id INTEGER NOT NULL,
                menu_item_id INTEGER NOT NULL,
                quantity INTEGER NOT NULL,
                unit_price REAL NOT NULL,
                subtotal REAL NOT NULL,
                FOREIGN KEY(order_id) REFERENCES orders(id)
            );

            CREATE TABLE IF NOT EXISTS table_calls (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                table_number INTEGER NOT NULL,
                status TEXT NOT NULL DEFAULT 'CALL_REQUESTED',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS robot_tasks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                task_type TEXT NOT NULL,
                related_table INTEGER,
                related_order_id INTEGER,
                status TEXT NOT NULL DEFAULT 'PENDING',
                priority INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                note TEXT DEFAULT ''
            );

            CREATE TABLE IF NOT EXISTS robot_state (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                state TEXT NOT NULL,
                current_task_id INTEGER,
                current_table INTEGER,
                obstacle_blocked INTEGER NOT NULL DEFAULT 0,
                last_distance_cm INTEGER,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS event_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                level TEXT NOT NULL DEFAULT 'INFO',
                event TEXT NOT NULL,
                details TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL
            );
            """
        )

        existing = conn.execute("SELECT COUNT(*) AS count FROM menu_items").fetchone()[0]
        if existing == 0:
            conn.executemany(
                "INSERT INTO menu_items (name, category, price) VALUES (?, ?, ?)",
                [
                    ("Veg Momo", "Snacks", 120),
                    ("Chicken Momo", "Snacks", 150),
                    ("Chowmein", "Main Course", 180),
                    ("Tea", "Drinks", 40),
                    ("Coffee", "Drinks", 80),
                ],
            )

        row = conn.execute("SELECT id FROM robot_state WHERE id = 1").fetchone()
        if row is None:
            conn.execute(
                "INSERT INTO robot_state (id, state, current_task_id, current_table, obstacle_blocked, last_distance_cm, updated_at) VALUES (1, ?, NULL, NULL, 0, NULL, ?)",
                ("IDLE_AT_BASE", now_iso()),
            )
        conn.commit()


@contextmanager
def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def log_event(event: str, details: str = "", level: str = "INFO") -> None:
    with get_db() as conn:
        conn.execute(
            "INSERT INTO event_logs (level, event, details, created_at) VALUES (?, ?, ?, ?)",
            (level, event, details, now_iso()),
        )
