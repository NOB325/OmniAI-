import sqlite3
from datetime import datetime, timedelta
import config

DB_NAME = "ai_bot.db"

def init_db():
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()
    cur.execute("""
        CREATE TABLE IF NOT EXISTS users (
            user_id INTEGER PRIMARY KEY,
            free_left INTEGER DEFAULT 3,
            sub_until TEXT,
            total_requests INTEGER DEFAULT 0
        )
    """)
    conn.commit()
    conn.close()

def add_user(user_id: int):
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()
    cur.execute(
        "INSERT OR IGNORE INTO users (user_id, free_left) VALUES (?, ?)",
        (user_id, config.FREE_REQUESTS_LIMIT)
    )
    conn.commit()
    conn.close()

def get_user_info(user_id: int):
    add_user(user_id)
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()
    cur.execute("SELECT free_left, sub_until, total_requests FROM users WHERE user_id = ?", (user_id,))
    row = cur.fetchone()
    conn.close()
    return row

def has_active_sub(user_id: int) -> bool:
    if user_id == config.ADMIN_ID:
        return True
    _, sub_until, _ = get_user_info(user_id)
    if not sub_until:
        return False
    try:
        dt = datetime.fromisoformat(sub_until)
        return dt > datetime.now()
    except Exception:
        return False

def can_make_request(user_id: int):
    if has_active_sub(user_id):
        return True, "sub"
    free_left, _, _ = get_user_info(user_id)
    if free_left > 0:
        return True, "free"
    return False, "none"

def consume_request(user_id: int, mode: str):
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()
    if mode == "free":
        cur.execute(
            "UPDATE users SET free_left = MAX(0, free_left - 1), total_requests = total_requests + 1 WHERE user_id = ?",
            (user_id,)
        )
    else:
        cur.execute(
            "UPDATE users SET total_requests = total_requests + 1 WHERE user_id = ?",
            (user_id,)
        )
    conn.commit()
    conn.close()

def give_subscription(user_id: int, days: int):
    add_user(user_id)
    _, sub_until, _ = get_user_info(user_id)
    now = datetime.now()
    start_from = now
    if sub_until:
        try:
            current_end = datetime.fromisoformat(sub_until)
            if current_end > now:
                start_from = current_end
        except Exception:
            pass
    new_end = start_from + timedelta(days=days)
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()
    cur.execute("UPDATE users SET sub_until = ? WHERE user_id = ?", (new_end.isoformat(), user_id))
    conn.commit()
    conn.close()
    return new_end.strftime("%d.%m.%Y %H:%M")
