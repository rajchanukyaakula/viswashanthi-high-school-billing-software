"""
Viswashanthi High School — Fee Billing & Management System
Database layer (SQLite with WAL mode for crash safety & persistence).
Supports 3-Term Fee Waterfall, Percentage Brackets, Aadhar/Admission No.,
Concession Approvals, Class-Wise Subjects, Exams & Hall Ticket Exceptions.
"""

import hashlib
import json
import os
import secrets
import sqlite3
import sys
import threading
import uuid
from datetime import datetime, timedelta

if getattr(sys, "frozen", False):
    BASE_DIR = os.path.dirname(os.path.abspath(sys.executable))
    if BASE_DIR.endswith(".app/Contents/MacOS"):
        BASE_DIR = os.path.dirname(os.path.dirname(os.path.dirname(BASE_DIR)))
else:
    BASE_DIR = os.path.dirname(os.path.abspath(__file__))

DATA_DIR = os.path.join(BASE_DIR, "data")
DB_PATH = os.path.join(DATA_DIR, "school_fees.db")

_db_lock = threading.RLock()

# (sort_order, name, term1_fee, term2_fee, term3_fee)
CLASSES_SEED = [
    (1, "Nursery", 5500, 4000, 2500),       # 12,000
    (2, "LKG", 6000, 4500, 3000),           # 13,500
    (3, "UKG", 6500, 5000, 3000),           # 14,500
    (4, "1st Class", 7000, 5500, 3500),     # 16,000
    (5, "2nd Class", 7500, 5500, 4000),     # 17,000
    (6, "3rd Class", 8000, 6000, 4000),     # 18,000 (matches user's exact example!)
    (7, "4th Class", 8500, 6500, 4000),     # 19,000
    (8, "5th Class", 9000, 7000, 4500),     # 20,500
    (9, "6th Class", 10000, 7000, 5000),    # 22,000
    (10, "7th Class", 10500, 8000, 5500),   # 24,000
    (11, "8th Class", 11500, 8500, 6000),   # 26,000
    (12, "9th Class", 12500, 9500, 6000),   # 28,000
    (13, "10th Class", 14000, 11000, 7000), # 32,000
]

BUS_ROUTES_SEED = [
    ("Route 1 - Town Center", 5000),
    ("Route 2 - Main Road", 7500),
    ("Route 3 - East Colony", 9000),
    ("Route 4 - West Extension", 10500),
]

DEFAULT_SUBJECTS_BY_ORDER = {
    1: ["English", "Telugu", "Mathematics", "Rhymes & Drawing"],
    2: ["English", "Telugu", "Mathematics", "EVS / Drawing"],
    3: ["English", "Telugu", "Hindi", "Mathematics", "EVS"],
    4: ["Telugu", "Hindi", "English", "Mathematics", "EVS"],
    5: ["Telugu", "Hindi", "English", "Mathematics", "EVS"],
    6: ["Telugu", "Hindi", "English", "Mathematics", "Science", "Social Studies"],
    7: ["Telugu", "Hindi", "English", "Mathematics", "Science", "Social Studies"],
    8: ["Telugu", "Hindi", "English", "Mathematics", "Science", "Social Studies"],
    9: ["Telugu", "Hindi", "English", "Mathematics", "General Science", "Social Studies"],
    10: ["Telugu", "Hindi", "English", "Mathematics", "General Science", "Social Studies"],
    11: ["Telugu", "Hindi", "English", "Mathematics", "Physical Science", "Biological Science", "Social Studies"],
    12: ["Telugu", "Hindi", "English", "Mathematics", "Physical Science", "Biological Science", "Social Studies"],
    13: ["Telugu", "Hindi", "English", "Mathematics", "Physical Science", "Biological Science", "Social Studies"],
}


def split_fee_into_terms(total: float) -> tuple[float, float, float]:
    """Splits an existing annual fee into ~45% / 33% / 22% rounded cleanly to nearest 500."""
    t = max(0.0, float(total or 0))
    if t == 0:
        return (0.0, 0.0, 0.0)
    t1 = round((t * 0.45) / 500.0) * 500.0
    t2 = round((t * 0.33) / 500.0) * 500.0
    t3 = max(0.0, t - t1 - t2)
    return (t1, t2, t3)


def now_local():
    return datetime.now()


def now_iso():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def today_str():
    return datetime.now().strftime("%Y-%m-%d")


def hash_password(password: str, salt: str | None = None) -> str:
    if salt is None:
        salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), salt.encode("utf-8"), 120000
    ).hex()
    return f"{salt}${digest}"


def verify_password(password: str, stored_hash: str) -> bool:
    if not stored_hash or "$" not in stored_hash:
        return False
    salt, expected = stored_hash.split("$", 1)
    actual = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), salt.encode("utf-8"), 120000
    ).hex()
    return secrets.compare_digest(actual, expected)


def get_conn():
    os.makedirs(DATA_DIR, exist_ok=True)
    conn = sqlite3.connect(DB_PATH, timeout=30, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA foreign_keys=ON;")
    conn.execute("PRAGMA busy_timeout=10000;")
    return conn


def _table_columns(conn: sqlite3.Connection, table: str) -> set[str]:
    rows = conn.execute(f"PRAGMA table_info({table})").fetchall()
    return {r["name"] for r in rows}


def _ensure_column(conn: sqlite3.Connection, table: str, col: str, ddl: str):
    if col not in _table_columns(conn, table):
        conn.execute(f"ALTER TABLE {table} ADD COLUMN {col} {ddl}")


def init_db():
    with _db_lock:
        conn = get_conn()
        try:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS settings (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS users (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    username TEXT NOT NULL UNIQUE COLLATE NOCASE,
                    display_name TEXT NOT NULL,
                    role TEXT NOT NULL CHECK(role IN ('admin','editor','accountant')),
                    password_hash TEXT NOT NULL,
                    active INTEGER NOT NULL DEFAULT 1,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS sessions (
                    token TEXT PRIMARY KEY,
                    user_id INTEGER NOT NULL,
                    created_at TEXT NOT NULL,
                    expires_at TEXT NOT NULL,
                    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS classes (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    sort_order INTEGER NOT NULL UNIQUE,
                    name TEXT NOT NULL UNIQUE,
                    tuition_fee REAL NOT NULL DEFAULT 0,
                    term1_fee REAL NOT NULL DEFAULT 0,
                    term2_fee REAL NOT NULL DEFAULT 0,
                    term3_fee REAL NOT NULL DEFAULT 0
                );

                CREATE TABLE IF NOT EXISTS bus_routes (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    route_name TEXT NOT NULL UNIQUE COLLATE NOCASE,
                    annual_fee REAL NOT NULL DEFAULT 0,
                    active INTEGER NOT NULL DEFAULT 1,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS students (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    unique_code TEXT NOT NULL UNIQUE COLLATE NOCASE,
                    student_name TEXT NOT NULL,
                    parent_name TEXT NOT NULL,
                    class_id INTEGER NOT NULL,
                    phone TEXT NOT NULL,
                    bus_route_id INTEGER,
                    status TEXT NOT NULL DEFAULT 'Active' CHECK(status IN ('Active','Removed','Graduated')),
                    academic_year TEXT NOT NULL,
                    tuition_fee_annual REAL NOT NULL DEFAULT 0,
                    transport_fee_annual REAL NOT NULL DEFAULT 0,
                    aadhar_number TEXT NOT NULL DEFAULT '',
                    admission_number TEXT NOT NULL DEFAULT '',
                    concession_tuition INTEGER NOT NULL DEFAULT 0,
                    concession_transport INTEGER NOT NULL DEFAULT 0,
                    concession_reason TEXT NOT NULL DEFAULT '',
                    concession_status TEXT NOT NULL DEFAULT 'None',
                    follow_up_remarks TEXT NOT NULL DEFAULT '',
                    follow_up_updated_at TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    removed_at TEXT,
                    FOREIGN KEY (class_id) REFERENCES classes(id),
                    FOREIGN KEY (bus_route_id) REFERENCES bus_routes(id) ON DELETE SET NULL
                );

                CREATE TABLE IF NOT EXISTS payments (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    receipt_no TEXT NOT NULL UNIQUE COLLATE NOCASE,
                    student_id INTEGER NOT NULL,
                    student_code TEXT NOT NULL,
                    student_name TEXT NOT NULL,
                    parent_name TEXT NOT NULL,
                    class_name TEXT NOT NULL,
                    bus_route_name TEXT NOT NULL DEFAULT 'None',
                    academic_year TEXT NOT NULL,
                    payment_date TEXT NOT NULL,
                    payment_time TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    fee_type TEXT NOT NULL CHECK(fee_type IN ('Tuition Fee','Transport Fee','Both')),
                    tuition_paid REAL NOT NULL DEFAULT 0,
                    transport_paid REAL NOT NULL DEFAULT 0,
                    amount_paid REAL NOT NULL DEFAULT 0,
                    discount_amount REAL NOT NULL DEFAULT 0,
                    discount_reason TEXT NOT NULL DEFAULT '',
                    payment_mode TEXT NOT NULL,
                    payment_reference TEXT NOT NULL DEFAULT '',
                    period_label TEXT NOT NULL DEFAULT '',
                    collected_by_id INTEGER NOT NULL,
                    collected_by_username TEXT NOT NULL,
                    collected_by_name TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'Active' CHECK(status IN ('Active','Voided','Recovered')),
                    pdf_path TEXT NOT NULL DEFAULT '',
                    modified_by TEXT,
                    modified_at TEXT,
                    modify_note TEXT,
                    FOREIGN KEY (student_id) REFERENCES students(id)
                );

                CREATE TABLE IF NOT EXISTS concession_requests (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    student_id INTEGER NOT NULL,
                    request_tuition INTEGER NOT NULL DEFAULT 0,
                    request_transport INTEGER NOT NULL DEFAULT 0,
                    reason TEXT NOT NULL DEFAULT '',
                    status TEXT NOT NULL DEFAULT 'Pending' CHECK(status IN ('Pending','Approved','Rejected')),
                    requested_by TEXT NOT NULL,
                    requested_at TEXT NOT NULL,
                    decided_by TEXT,
                    decided_at TEXT,
                    admin_note TEXT NOT NULL DEFAULT '',
                    FOREIGN KEY (student_id) REFERENCES students(id)
                );

                CREATE TABLE IF NOT EXISTS subjects (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    class_id INTEGER NOT NULL,
                    subject_name TEXT NOT NULL,
                    sort_order INTEGER NOT NULL DEFAULT 1,
                    FOREIGN KEY (class_id) REFERENCES classes(id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS exams (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL,
                    term INTEGER NOT NULL CHECK(term IN (1, 2, 3)),
                    academic_year TEXT NOT NULL,
                    start_date TEXT NOT NULL DEFAULT '',
                    created_by TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS exam_schedules (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    exam_id INTEGER NOT NULL,
                    class_id INTEGER NOT NULL,
                    subject_id INTEGER NOT NULL,
                    exam_date TEXT NOT NULL DEFAULT '',
                    exam_time TEXT NOT NULL DEFAULT '09:30 AM - 12:30 PM',
                    FOREIGN KEY (exam_id) REFERENCES exams(id) ON DELETE CASCADE,
                    FOREIGN KEY (class_id) REFERENCES classes(id) ON DELETE CASCADE,
                    FOREIGN KEY (subject_id) REFERENCES subjects(id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS hall_ticket_requests (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    student_id INTEGER NOT NULL,
                    exam_id INTEGER NOT NULL,
                    term INTEGER NOT NULL,
                    term_paid_pct REAL NOT NULL DEFAULT 0,
                    term_pending_amount REAL NOT NULL DEFAULT 0,
                    reason TEXT NOT NULL DEFAULT '',
                    status TEXT NOT NULL DEFAULT 'Pending' CHECK(status IN ('Pending','Approved','Rejected')),
                    requested_by TEXT NOT NULL,
                    requested_at TEXT NOT NULL,
                    decided_by TEXT,
                    decided_at TEXT,
                    admin_note TEXT NOT NULL DEFAULT '',
                    FOREIGN KEY (student_id) REFERENCES students(id),
                    FOREIGN KEY (exam_id) REFERENCES exams(id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS audit_logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    action TEXT NOT NULL,
                    entity_type TEXT NOT NULL,
                    entity_id INTEGER,
                    entity_ref TEXT,
                    old_value TEXT,
                    new_value TEXT,
                    reason TEXT,
                    performed_by TEXT NOT NULL,
                    performed_role TEXT NOT NULL,
                    performed_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS promotions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    from_year TEXT NOT NULL,
                    to_year TEXT NOT NULL,
                    promoted_count INTEGER NOT NULL,
                    graduated_count INTEGER NOT NULL,
                    performed_by TEXT NOT NULL,
                    performed_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS student_history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    student_id INTEGER NOT NULL,
                    unique_code TEXT NOT NULL,
                    academic_year TEXT NOT NULL,
                    class_name TEXT NOT NULL,
                    bus_route_name TEXT NOT NULL,
                    tuition_fee REAL NOT NULL,
                    transport_fee REAL NOT NULL,
                    total_discount REAL NOT NULL,
                    total_paid REAL NOT NULL,
                    closing_balance REAL NOT NULL,
                    archived_reason TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (student_id) REFERENCES students(id)
                );

                CREATE INDEX IF NOT EXISTS idx_students_code ON students(unique_code);
                CREATE INDEX IF NOT EXISTS idx_students_status ON students(status);
                CREATE INDEX IF NOT EXISTS idx_payments_student ON payments(student_id);
                CREATE INDEX IF NOT EXISTS idx_payments_date ON payments(payment_date);
                CREATE INDEX IF NOT EXISTS idx_payments_year ON payments(academic_year);
                CREATE INDEX IF NOT EXISTS idx_payments_receipt ON payments(receipt_no);
                """
            )
            _migrate_existing_schema(conn)
            conn.commit()
            _seed_if_empty(conn)
        finally:
            conn.close()


def new_uuid() -> str:
    return str(uuid.uuid4())


def _user_receipt_prefix(user: dict | None) -> str:
    if not user:
        return "SK"
    pref = (user.get("receipt_prefix") or "").strip().upper()
    if pref:
        return pref
    uname = (user.get("username") or "").lower()
    if uname == "accountant1":
        return "ACC1"
    if uname == "accountant2":
        return "ACC2"
    if uname == "admin":
        return "ADM"
    if uname == "editor":
        return "EDT"
    clean = "".join(ch for ch in uname.upper() if ch.isalnum())[:5]
    return clean or "SK"


def enqueue_sync(conn: sqlite3.Connection, table_name: str, record_uuid: str, operation: str, payload: dict):
    """Queues a local mutation into sync_queue inside the caller's active SQLite transaction."""
    ts = now_iso()
    full_payload = dict(payload)
    full_payload["uuid"] = record_uuid
    full_payload.setdefault("updated_at", ts)
    conn.execute(
        """
        INSERT INTO sync_queue (id, table_name, record_id, operation, payload, status, retry_count, last_error, next_retry_at, created_at, updated_at)
        VALUES (?,?,?,?,?,'PENDING',0,'','',?,?)
        """,
        (new_uuid(), table_name, record_uuid, operation, json.dumps(full_payload, ensure_ascii=False, default=str), ts, ts),
    )


def _migrate_existing_schema(conn: sqlite3.Connection):
    """Safely upgrades an existing DB from v1 to v2/v3 (offline sync) without losing any data."""
    _ensure_column(conn, "classes", "term1_fee", "REAL NOT NULL DEFAULT 0")
    _ensure_column(conn, "classes", "term2_fee", "REAL NOT NULL DEFAULT 0")
    _ensure_column(conn, "classes", "term3_fee", "REAL NOT NULL DEFAULT 0")

    _ensure_column(conn, "students", "aadhar_number", "TEXT NOT NULL DEFAULT ''")
    _ensure_column(conn, "students", "admission_number", "TEXT NOT NULL DEFAULT ''")
    _ensure_column(conn, "students", "concession_tuition", "INTEGER NOT NULL DEFAULT 0")
    _ensure_column(conn, "students", "concession_transport", "INTEGER NOT NULL DEFAULT 0")
    _ensure_column(conn, "students", "concession_reason", "TEXT NOT NULL DEFAULT ''")
    _ensure_column(conn, "students", "concession_status", "TEXT NOT NULL DEFAULT 'None'")
    _ensure_column(conn, "students", "exit_type", "TEXT NOT NULL DEFAULT ''")

    _ensure_column(conn, "users", "receipt_prefix", "TEXT NOT NULL DEFAULT ''")
    conn.execute("UPDATE users SET receipt_prefix='ACC1' WHERE username='accountant1' AND receipt_prefix=''")
    conn.execute("UPDATE users SET receipt_prefix='ACC2' WHERE username='accountant2' AND receipt_prefix=''")
    conn.execute("UPDATE users SET receipt_prefix='ADM' WHERE username='admin' AND receipt_prefix=''")
    conn.execute("UPDATE users SET receipt_prefix='EDT' WHERE username='editor' AND receipt_prefix=''")

    # Ensure sync_queue table exists (local-first queue for cloud PostgreSQL sync)
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS sync_queue (
            id TEXT PRIMARY KEY,
            table_name TEXT NOT NULL,
            record_id TEXT NOT NULL,
            operation TEXT NOT NULL CHECK(operation IN ('INSERT','UPDATE','DELETE')),
            payload TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'PENDING' CHECK(status IN ('PENDING','SYNCING','SYNCED','FAILED')),
            retry_count INTEGER NOT NULL DEFAULT 0,
            last_error TEXT NOT NULL DEFAULT '',
            next_retry_at TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
        """
    )
    conn.execute("CREATE INDEX IF NOT EXISTS idx_sync_queue_status ON sync_queue(status, created_at)")

    # Add uuid, sync_status, updated_at columns to all main synced tables & backfill UUIDs
    synced_tables = [
        "users", "classes", "bus_routes", "students", "payments",
        "concession_requests", "subjects", "exams", "exam_schedules",
        "hall_ticket_requests", "audit_logs", "promotions", "student_history",
    ]
    ts = now_iso()
    for tbl in synced_tables:
        _ensure_column(conn, tbl, "uuid", "TEXT NOT NULL DEFAULT ''")
        _ensure_column(conn, tbl, "sync_status", "TEXT NOT NULL DEFAULT 'PENDING'")
        _ensure_column(conn, tbl, "updated_at", "TEXT NOT NULL DEFAULT ''")
        # Backfill missing UUIDs & updated_at cleanly
        missing = conn.execute(f"SELECT id FROM {tbl} WHERE uuid='' OR uuid IS NULL").fetchall()
        for r in missing:
            conn.execute(
                f"UPDATE {tbl} SET uuid=?, updated_at=CASE WHEN updated_at='' OR updated_at IS NULL THEN ? ELSE updated_at END WHERE id=?",
                (new_uuid(), ts, r["id"]),
            )
        conn.execute(f"UPDATE {tbl} SET updated_at=? WHERE updated_at='' OR updated_at IS NULL", (ts,))
        conn.execute(f"CREATE INDEX IF NOT EXISTS idx_{tbl}_uuid ON {tbl}(uuid)")

    # Backfill term1/2/3 fees on existing classes that still have 0
    classes = conn.execute("SELECT id, sort_order, tuition_fee, term1_fee, term2_fee, term3_fee FROM classes").fetchall()
    seed_by_order = {o: (t1, t2, t3) for o, _, t1, t2, t3 in CLASSES_SEED}
    for c in classes:
        if (c["term1_fee"] + c["term2_fee"] + c["term3_fee"]) <= 0 and c["tuition_fee"] > 0:
            if c["sort_order"] in seed_by_order and sum(seed_by_order[c["sort_order"]]) == float(c["tuition_fee"]):
                t1, t2, t3 = seed_by_order[c["sort_order"]]
            else:
                t1, t2, t3 = split_fee_into_terms(c["tuition_fee"])
            conn.execute(
                "UPDATE classes SET term1_fee=?, term2_fee=?, term3_fee=? WHERE id=?",
                (t1, t2, t3, c["id"]),
            )


def _seed_if_empty(conn: sqlite3.Connection):
    defaults = {
        "school_name": "Viswashanthi High School",
        "school_subtitle": "English Medium • Knowledge Is Power",
        "school_address": "",
        "school_phone": "",
        "academic_year": "2026-27",
        "active_term": "1",
        "receipts_save_dir": "",
        "halltickets_save_dir": "",
        "cloud_database_url": "",
        "last_synced_at": "",
        "next_receipt_seq": "1",
        "last_backup_at": "",
    }
    for k, v in defaults.items():
        conn.execute("INSERT OR IGNORE INTO settings (key, value) VALUES (?, ?)", (k, v))

    if conn.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 0:
        ts = now_iso()
        users = [
            ("admin", "Principal (Admin)", "admin", hash_password("admin123"), ts),
            ("editor", "Data Editor", "editor", hash_password("editor123"), ts),
            ("accountant1", "Accountant 1", "accountant", hash_password("acc123"), ts),
            ("accountant2", "Accountant 2", "accountant", hash_password("acc234"), ts),
        ]
        conn.executemany(
            "INSERT INTO users (username, display_name, role, password_hash, created_at) VALUES (?,?,?,?,?)",
            users,
        )

    if conn.execute("SELECT COUNT(*) FROM classes").fetchone()[0] == 0:
        conn.executemany(
            "INSERT INTO classes (sort_order, name, tuition_fee, term1_fee, term2_fee, term3_fee) VALUES (?,?,?,?,?,?)",
            [(o, n, t1 + t2 + t3, t1, t2, t3) for o, n, t1, t2, t3 in CLASSES_SEED],
        )

    if conn.execute("SELECT COUNT(*) FROM bus_routes").fetchone()[0] == 0:
        ts = now_iso()
        conn.executemany(
            "INSERT INTO bus_routes (route_name, annual_fee, active, created_at) VALUES (?,?,1,?)",
            [(name, fee, ts) for name, fee in BUS_ROUTES_SEED],
        )

    # Seed class-wise subjects if empty
    if conn.execute("SELECT COUNT(*) FROM subjects").fetchone()[0] == 0:
        cls_rows = conn.execute("SELECT id, sort_order FROM classes ORDER BY sort_order").fetchall()
        for cr in cls_rows:
            sub_list = DEFAULT_SUBJECTS_BY_ORDER.get(cr["sort_order"], ["English", "Telugu", "Mathematics", "Science"])
            for idx, sname in enumerate(sub_list, start=1):
                conn.execute(
                    "INSERT INTO subjects (class_id, subject_name, sort_order) VALUES (?,?,?)",
                    (cr["id"], sname, idx),
                )

    # Seed a sample exam if empty
    if conn.execute("SELECT COUNT(*) FROM exams").fetchone()[0] == 0:
        year = get_setting(conn, "academic_year", "2026-27")
        conn.execute(
            "INSERT INTO exams (name, term, academic_year, start_date, created_by, created_at) VALUES (?,?,?,?,?,?)",
            ("Formative Assessment 1 (FA-1)", 1, year, today_str(), "editor", now_iso()),
        )
        conn.execute(
            "INSERT INTO exams (name, term, academic_year, start_date, created_by, created_at) VALUES (?,?,?,?,?,?)",
            ("Summative Assessment 1 (SA-1)", 2, year, "", "editor", now_iso()),
        )

    if conn.execute("SELECT COUNT(*) FROM students").fetchone()[0] == 0:
        _seed_sample_data(conn)

    conn.commit()


def _seed_sample_data(conn: sqlite3.Connection):
    ts = now_iso()
    today = today_str()
    yesterday = (datetime.now() - timedelta(days=1)).strftime("%Y-%m-%d")
    last_week = (datetime.now() - timedelta(days=6)).strftime("%Y-%m-%d")
    year = conn.execute("SELECT value FROM settings WHERE key='academic_year'").fetchone()["value"]

    class_map = {
        r["name"]: (r["id"], r["tuition_fee"])
        for r in conn.execute("SELECT id, name, tuition_fee FROM classes").fetchall()
    }
    route_map = {
        r["route_name"]: (r["id"], r["annual_fee"])
        for r in conn.execute("SELECT id, route_name, annual_fee FROM bus_routes").fetchall()
    }

    r1 = "Route 1 - Town Center"
    r2 = "Route 2 - Main Road"
    r3 = "Route 3 - East Colony"
    r4 = "Route 4 - West Extension"

    sample_students = [
        ("VS-101", "K. Sai Charan", "K. Venkateswarlu", "Nursery", "9848011101", r1, "ADM-2601", "2345 6789 0101", ""),
        ("VS-102", "M. Harshitha", "M. Srinivasulu", "LKG", "9848011102", r2, "ADM-2602", "2345 6789 0102", "Parent promised to pay balance next Friday."),
        ("VS-103", "P. Karthik Reddy", "P. Rami Reddy", "UKG", "9848011103", None, "ADM-2603", "2345 6789 0103", ""),
        ("VS-104", "S. Lakshmi Priya", "S. Narayana", "1st Class", "9848011104", r1, "ADM-2604", "2345 6789 0104", ""),
        ("VS-105", "B. Varun Tej", "B. Subbaiah", "2nd Class", "9848011105", r3, "ADM-2605", "2345 6789 0105", "Called on Monday - requested 10 days time."),
        ("VS-106", "T. Ananya", "T. Ramesh Babu", "3rd Class", "9848011106", None, "ADM-2606", "2345 6789 0106", ""),
        ("VS-107", "R. Mahesh", "R. Prasad", "4th Class", "9848011107", r2, "ADM-2607", "2345 6789 0107", ""),
        ("VS-108", "G. Sneha Latha", "G. Krishna Murthy", "5th Class", "9848011108", r4, "ADM-2608", "2345 6789 0108", "Not reachable. Try evening after 6 PM."),
        ("VS-109", "N. Rohith", "N. Sudhakar", "6th Class", "9848011109", r1, "ADM-2609", "2345 6789 0109", ""),
        ("VS-110", "D. Kavya Sri", "D. Mallikarjuna", "7th Class", "9848011110", r3, "ADM-2610", "2345 6789 0110", ""),
        ("VS-111", "V. Pranav", "V. Nagaraju", "8th Class", "9848011111", None, "ADM-2611", "2345 6789 0111", "Will clear full fee on salary date (5th)."),
        ("VS-112", "Y. Bhavani", "Y. Chandrasekhar", "9th Class", "9848011112", r4, "ADM-2612", "2345 6789 0112", ""),
        ("VS-113", "C. Abhinav", "C. Ravi Kumar", "10th Class", "9848011113", r2, "ADM-2613", "2345 6789 0113", ""),
        ("VS-114", "J. Meghana", "J. Rajasekhar", "10th Class", "9848011114", None, "ADM-2614", "2345 6789 0114", "Board exam student - follow up with father."),
    ]

    student_ids = {}
    for code, sname, pname, cname, phone, rname, adm, aadhar, remark in sample_students:
        cid, tfee = class_map[cname]
        if rname:
            rid, rfee = route_map[rname]
        else:
            rid, rfee = None, 0.0
        cur = conn.execute(
            """
            INSERT INTO students
            (unique_code, student_name, parent_name, class_id, phone, bus_route_id, status,
             academic_year, tuition_fee_annual, transport_fee_annual, admission_number, aadhar_number,
             follow_up_remarks, follow_up_updated_at, created_at, updated_at)
            VALUES (?,?,?,?,?,?, 'Active', ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (code, sname, pname, cid, phone, rid, year, tfee, rfee, adm, aadhar, remark, ts if remark else None, ts, ts),
        )
        student_ids[code] = (cur.lastrowid, sname, pname, cname, rname or "None", tfee, rfee)

    acc1 = conn.execute("SELECT id, username, display_name FROM users WHERE username='accountant1'").fetchone()
    acc2 = conn.execute("SELECT id, username, display_name FROM users WHERE username='accountant2'").fetchone()

    sample_payments = [
        ("VS-101", "Both", 12000, 5000, 0, "", "UPI", "UPI6123987612", today, "09:42:15", acc1, "Annual Fee 2026-27"),
        ("VS-104", "Both", 15500, 5000, 500, "Sibling concession", "Cash", "", today, "10:15:30", acc2, "Annual Fee 2026-27"),
        ("VS-107", "Both", 19000, 7500, 0, "", "Bank Transfer", "NEFT8823110", yesterday, "11:20:00", acc1, "Annual Fee 2026-27"),
        ("VS-110", "Both", 23000, 9000, 1000, "Merit scholarship", "UPI", "UPI5566778899", last_week, "14:05:10", acc2, "Annual Fee 2026-27"),
        ("VS-102", "Tuition Fee", 7000, 0, 0, "", "Cash", "", today, "10:48:22", acc1, "Term 1"),
        ("VS-105", "Both", 8000, 4000, 0, "", "UPI", "UPI4411223344", yesterday, "15:12:40", acc2, "Term 1"),
        ("VS-109", "Tuition Fee", 12000, 0, 0, "", "Cheque", "CHQ-204912", last_week, "12:30:00", acc1, "Term 1"),
        ("VS-113", "Both", 20000, 5000, 1000, "Staff reference discount", "Cash", "", today, "11:05:45", acc2, "Term 1"),
        ("VS-112", "Transport Fee", 0, 10500, 0, "", "UPI", "UPI9900112233", last_week, "16:20:00", acc1, "Transport Annual"),
    ]

    seq = 1
    for code, ftype, tpaid, trpaid, disc, dreason, mode, ref, pdate, ptime, acc, period in sample_payments:
        sid, sname, pname, cname, rname, _, _ = student_ids[code]
        rno = f"RCT-{seq:04d}"
        seq += 1
        conn.execute(
            """
            INSERT INTO payments
            (receipt_no, student_id, student_code, student_name, parent_name, class_name,
             bus_route_name, academic_year, payment_date, payment_time, created_at,
             fee_type, tuition_paid, transport_paid, amount_paid, discount_amount,
             discount_reason, payment_mode, payment_reference, period_label,
             collected_by_id, collected_by_username, collected_by_name, status)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,'Active')
            """,
            (
                rno, sid, code, sname, pname, cname, rname, year,
                pdate, ptime, f"{pdate} {ptime}", ftype,
                tpaid, trpaid, tpaid + trpaid, disc, dreason,
                mode, ref, period, acc["id"], acc["username"], acc["display_name"],
            ),
        )

    conn.execute("UPDATE settings SET value=? WHERE key='next_receipt_seq'", (str(seq),))


def get_setting(conn: sqlite3.Connection, key: str, default: str = "") -> str:
    row = conn.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
    return row["value"] if row else default


def set_setting(conn: sqlite3.Connection, key: str, value: str):
    conn.execute(
        "INSERT INTO settings (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
        (key, value),
    )


def get_all_settings(conn: sqlite3.Connection) -> dict:
    rows = conn.execute("SELECT key, value FROM settings").fetchall()
    return {r["key"]: r["value"] for r in rows}


def log_audit(conn, action, entity_type, entity_id, entity_ref, old_value, new_value, reason, user):
    conn.execute(
        """
        INSERT INTO audit_logs
        (action, entity_type, entity_id, entity_ref, old_value, new_value, reason, performed_by, performed_role, performed_at)
        VALUES (?,?,?,?,?,?,?,?,?,?)
        """,
        (
            action,
            entity_type,
            entity_id,
            entity_ref,
            json.dumps(old_value, ensure_ascii=False) if old_value is not None else None,
            json.dumps(new_value, ensure_ascii=False) if new_value is not None else None,
            reason or "",
            user["username"],
            user["role"],
            now_iso(),
        ),
    )


def allocate_terms_waterfall(t1_due: float, t2_due: float, t3_due: float, payments: list) -> dict:
    """
    Waterfall allocation:
      Every payment's tuition_paid fills Term 1 first, then overflow goes to Term 2, then Term 3.
      Every payment's discount_amount then fills remaining unpaid due in Term 1 -> Term 2 -> Term 3.
    """
    rem_dues = [max(0.0, t1_due), max(0.0, t2_due), max(0.0, t3_due)]
    term_paid = [0.0, 0.0, 0.0]
    term_disc = [0.0, 0.0, 0.0]
    transport_paid_total = 0.0

    for p in payments:
        t_left = max(0.0, float(p["tuition_paid"] or 0))
        d_left = max(0.0, float(p["discount_amount"] or 0))
        transport_paid_total += max(0.0, float(p["transport_paid"] or 0))

        # 1) Apply tuition_paid across terms 1 -> 2 -> 3
        for idx in range(3):
            if t_left <= 0:
                break
            take = min(t_left, rem_dues[idx])
            term_paid[idx] += take
            rem_dues[idx] -= take
            t_left -= take
        # Any tuition overpayment lands on term 3 so totals always reconcile
        if t_left > 0:
            term_paid[2] += t_left

        # 2) Apply discount across remaining term dues 1 -> 2 -> 3
        for idx in range(3):
            if d_left <= 0:
                break
            take = min(d_left, rem_dues[idx])
            term_disc[idx] += take
            rem_dues[idx] -= take
            d_left -= take
        if d_left > 0:
            term_disc[2] += d_left

    def pct(settled: float, due: float) -> float:
        if due <= 0.009:
            return 100.0
        return round(min(100.0, (settled / due) * 100.0), 1)

    t1_s = term_paid[0] + term_disc[0]
    t2_s = term_paid[1] + term_disc[1]
    t3_s = term_paid[2] + term_disc[2]

    return {
        "term1_due": round(t1_due, 2),
        "term1_paid": round(term_paid[0], 2),
        "term1_discount": round(term_disc[0], 2),
        "term1_remaining": round(max(0.0, t1_due - t1_s), 2),
        "term1_pct": pct(t1_s, t1_due),

        "term2_due": round(t2_due, 2),
        "term2_paid": round(term_paid[1], 2),
        "term2_discount": round(term_disc[1], 2),
        "term2_remaining": round(max(0.0, t2_due - t2_s), 2),
        "term2_pct": pct(t2_s, t2_due),

        "term3_due": round(t3_due, 2),
        "term3_paid": round(term_paid[2], 2),
        "term3_discount": round(term_disc[2], 2),
        "term3_remaining": round(max(0.0, t3_due - t3_s), 2),
        "term3_pct": pct(t3_s, t3_due),

        "transport_paid_calc": round(transport_paid_total, 2),
    }


def compute_bracket(pct: float) -> str:
    if pct < 25.0:
        return "below_25"
    if pct < 50.0:
        return "25_50"
    if pct < 75.0:
        return "50_75"
    return "75_100"


def compute_student_ledger_row(conn: sqlite3.Connection, student_row: sqlite3.Row, academic_year: str) -> dict:
    d = dict(student_row)

    # Pull class term fees (fallback to split_fee_into_terms if missing)
    t1_cls = float(d.get("class_term1_fee") or 0)
    t2_cls = float(d.get("class_term2_fee") or 0)
    t3_cls = float(d.get("class_term3_fee") or 0)
    if (t1_cls + t2_cls + t3_cls) <= 0 and float(d.get("tuition_fee_annual") or 0) > 0:
        t1_cls, t2_cls, t3_cls = split_fee_into_terms(d["tuition_fee_annual"])

    conc_tuition = int(d.get("concession_tuition") or 0)
    conc_transport = int(d.get("concession_transport") or 0)

    # Apply approved concessions!
    if conc_tuition == 1:
        t1_due = t2_due = t3_due = 0.0
        tuition_fee = 0.0
    else:
        t1_due, t2_due, t3_due = t1_cls, t2_cls, t3_cls
        tuition_fee = round(t1_due + t2_due + t3_due, 2)

    transport_raw = float(d.get("transport_fee_annual") or 0)
    transport_fee = 0.0 if conc_transport == 1 else transport_raw

    payments = conn.execute(
        """
        SELECT tuition_paid, transport_paid, amount_paid, discount_amount
        FROM payments
        WHERE student_id = ? AND academic_year = ? AND status IN ('Active','Recovered')
        ORDER BY payment_date ASC, id ASC
        """,
        (d["id"], academic_year),
    ).fetchall()

    wf = allocate_terms_waterfall(t1_due, t2_due, t3_due, payments)

    gross_total = round(tuition_fee + transport_fee, 2)
    discount_given = round(sum(float(p["discount_amount"] or 0) for p in payments), 2)
    total_paid = round(sum(float(p["amount_paid"] or 0) for p in payments), 2)
    tuition_paid = round(sum(float(p["tuition_paid"] or 0) for p in payments), 2)
    transport_paid = round(sum(float(p["transport_paid"] or 0) for p in payments), 2)
    net_fee = max(0.0, gross_total - discount_given)
    remaining = max(0.0, gross_total - discount_given - total_paid)

    # Paid percentages (both tuition-only and overall combined!)
    tuition_settled = wf["term1_paid"] + wf["term1_discount"] + wf["term2_paid"] + wf["term2_discount"] + wf["term3_paid"] + wf["term3_discount"]
    if tuition_fee <= 0.009:
        tuition_pct = 100.0
    else:
        tuition_pct = round(min(100.0, (tuition_settled / tuition_fee) * 100.0), 1)

    if gross_total <= 0.009:
        overall_pct = 100.0
    else:
        overall_pct = round(min(100.0, ((total_paid + discount_given) / gross_total) * 100.0), 1)

    if remaining <= 0.009:
        fee_status = "Paid"
    elif total_paid > 0 or discount_given > 0:
        fee_status = "Partial"
    else:
        fee_status = "Pending"

    d.update(
        {
            "tuition_fee_annual": tuition_fee,
            "transport_fee_annual": transport_fee,
            "original_tuition_fee": round(t1_cls + t2_cls + t3_cls, 2),
            "original_transport_fee": transport_raw,
            "gross_total_fee": gross_total,
            "discount_given": discount_given,
            "net_total_fee": net_fee,
            "tuition_paid": tuition_paid,
            "transport_paid": transport_paid,
            "total_paid": total_paid,
            "remaining_balance": remaining,
            "payment_count": len(payments),
            "fee_status": fee_status,
            "tuition_pct": tuition_pct,
            "paid_pct": overall_pct,
            "paid_bracket": compute_bracket(overall_pct),
            "concession_tuition": conc_tuition,
            "concession_transport": conc_transport,
            "concession_reason": d.get("concession_reason") or "",
            "concession_status": d.get("concession_status") or "None",
            "exit_type": d.get("exit_type") or "",
            "display_status": (d.get("exit_type") or "Removed") if d.get("status") == "Removed" else d.get("status"),
            "aadhar_number": d.get("aadhar_number") or "",
            "admission_number": d.get("admission_number") or "",
            "bus_route_name": d.get("bus_route_name") or "None",
            **wf,
        }
    )
    return d


def fetch_students_with_ledger(conn: sqlite3.Connection, status_filter: str = "Active") -> list[dict]:
    year = get_setting(conn, "academic_year", "2026-27")
    query = """
        SELECT s.*, c.name AS class_name, c.sort_order AS class_order,
               c.term1_fee AS class_term1_fee, c.term2_fee AS class_term2_fee, c.term3_fee AS class_term3_fee,
               b.route_name AS bus_route_name
        FROM students s
        JOIN classes c ON c.id = s.class_id
        LEFT JOIN bus_routes b ON b.id = s.bus_route_id
    """
    params = []
    if status_filter == "Dropout":
        query += " WHERE s.status = 'Removed' AND s.exit_type = 'Dropout'"
    elif status_filter == "Long Absent":
        query += " WHERE s.status = 'Removed' AND s.exit_type = 'Long Absent'"
    elif status_filter and status_filter != "All":
        query += " WHERE s.status = ?"
        params.append(status_filter)
    query += " ORDER BY c.sort_order ASC, s.unique_code ASC"
    rows = conn.execute(query, params).fetchall()
    return [compute_student_ledger_row(conn, r, year) for r in rows]


def next_receipt_number(conn: sqlite3.Connection, user: dict | None = None) -> str:
    """
    Conflict-free multi-PC receipt number:
      e.g. ACC1-20261229-001 (Accountant 1)
           ACC2-20261229-001 (Accountant 2)
           ADM-20261229-001  (Admin)
    So two accountants collecting offline at the same time never collide on sync.
    """
    prefix = _user_receipt_prefix(user)
    date_key = datetime.now().strftime("%Y%m%d")
    counter_key = f"rcpt_seq_{prefix}_{date_key}"
    seq = int(get_setting(conn, counter_key, "1"))
    rno = f"{prefix}-{date_key}-{seq:03d}"
    while conn.execute("SELECT 1 FROM payments WHERE receipt_no = ?", (rno,)).fetchone():
        seq += 1
        rno = f"{prefix}-{date_key}-{seq:03d}"
    set_setting(conn, counter_key, str(seq + 1))
    return rno
