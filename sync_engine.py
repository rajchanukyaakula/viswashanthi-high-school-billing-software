"""
Viswashanthi High School — Offline-First Background Cloud Sync Engine
Push:  Local SQLite sync_queue -> Cloud PostgreSQL (Neon / Supabase) via idempotent upsert.
Pull:  Cloud PostgreSQL rows with updated_at > last_synced_at -> Local SQLite (LWW; preserves voided receipts).
Retry: Exponential backoff on failed items without crashing or losing local data.
"""

import json
import os
import sys
import threading
import time
from datetime import datetime, timedelta

import db

try:
    import psycopg2
    import psycopg2.extras
    HAS_PSYCOPG2 = True
except ImportError:
    HAS_PSYCOPG2 = False

if getattr(sys, "frozen", False):
    BASE_DIR = os.path.dirname(os.path.abspath(sys.executable))
    if BASE_DIR.endswith(".app/Contents/MacOS"):
        BASE_DIR = os.path.dirname(os.path.dirname(os.path.dirname(BASE_DIR)))
    RESOURCE_DIR = getattr(sys, "_MEIPASS", BASE_DIR)
else:
    BASE_DIR = os.path.dirname(os.path.abspath(__file__))
    RESOURCE_DIR = BASE_DIR

CLOUD_SCHEMA_PATH = os.path.join(RESOURCE_DIR, "cloud_schema.sql")

_sync_lock = threading.Lock()
_daemon_started = False
_stop_event = threading.Event()

_state = {
    "online": False,
    "is_syncing": False,
    "cloud_configured": False,
    "last_synced_at": "",
    "last_error": "",
    "last_attempt_at": "",
}

SYNC_INTERVAL_SECONDS = 30


def get_database_url(conn=None) -> str:
    env_url = (os.environ.get("DATABASE_URL") or os.environ.get("SUPABASE_DB_URL") or "").strip()
    if env_url:
        return env_url
    close_after = False
    if conn is None:
        conn = db.get_conn()
        close_after = True
    try:
        return (db.get_setting(conn, "cloud_database_url", "") or "").strip()
    finally:
        if close_after:
            conn.close()


def _connect_pg(dsn: str):
    if not HAS_PSYCOPG2:
        raise RuntimeError("psycopg2 is not installed. Run: pip install psycopg2-binary")
    return psycopg2.connect(dsn, connect_timeout=6)


def _ensure_cloud_schema(pg_conn):
    if not os.path.isfile(CLOUD_SCHEMA_PATH):
        return
    with open(CLOUD_SCHEMA_PATH, "r", encoding="utf-8") as f:
        sql = f.read()
    with pg_conn.cursor() as cur:
        cur.execute(sql)
    pg_conn.commit()


def _backoff_seconds(retry_count: int) -> int:
    return min(3600, 15 * (2 ** max(0, retry_count - 1)))


def _upsert_to_pg(cur, table_name: str, payload: dict):
    """Idempotent PostgreSQL upsert using UUID primary key (`ON CONFLICT (id) DO UPDATE`)."""
    if table_name == "classes":
        cur.execute(
            """
            INSERT INTO classes (id, sort_order, name, tuition_fee, term1_fee, term2_fee, term3_fee, updated_at, sync_status)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,'SYNCED')
            ON CONFLICT (id) DO UPDATE SET
                sort_order=EXCLUDED.sort_order, name=EXCLUDED.name, tuition_fee=EXCLUDED.tuition_fee,
                term1_fee=EXCLUDED.term1_fee, term2_fee=EXCLUDED.term2_fee, term3_fee=EXCLUDED.term3_fee,
                updated_at=EXCLUDED.updated_at, sync_status='SYNCED'
            """,
            (payload["uuid"], payload["sort_order"], payload["name"], payload["tuition_fee"],
             payload["term1_fee"], payload["term2_fee"], payload["term3_fee"], payload["updated_at"]),
        )
    elif table_name == "bus_routes":
        cur.execute(
            """
            INSERT INTO bus_routes (id, route_name, annual_fee, active, created_at, updated_at, sync_status)
            VALUES (%s,%s,%s,%s,%s,%s,'SYNCED')
            ON CONFLICT (id) DO UPDATE SET
                route_name=EXCLUDED.route_name, annual_fee=EXCLUDED.annual_fee,
                active=EXCLUDED.active, updated_at=EXCLUDED.updated_at, sync_status='SYNCED'
            """,
            (payload["uuid"], payload["route_name"], payload["annual_fee"], bool(payload.get("active", 1)),
             payload.get("created_at") or payload["updated_at"], payload["updated_at"]),
        )
    elif table_name == "students":
        cur.execute(
            """
            INSERT INTO students
            (id, unique_code, student_name, parent_name, class_name, phone, bus_route_name,
             status, exit_type, academic_year, tuition_fee_annual, transport_fee_annual,
             aadhar_number, admission_number, concession_tuition, concession_transport,
             concession_reason, concession_status, follow_up_remarks, follow_up_updated_at,
             created_at, updated_at, removed_at, sync_status)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,'SYNCED')
            ON CONFLICT (id) DO UPDATE SET
                unique_code=EXCLUDED.unique_code, student_name=EXCLUDED.student_name,
                parent_name=EXCLUDED.parent_name, class_name=EXCLUDED.class_name,
                phone=EXCLUDED.phone, bus_route_name=EXCLUDED.bus_route_name,
                status=EXCLUDED.status, exit_type=EXCLUDED.exit_type,
                academic_year=EXCLUDED.academic_year, tuition_fee_annual=EXCLUDED.tuition_fee_annual,
                transport_fee_annual=EXCLUDED.transport_fee_annual,
                aadhar_number=EXCLUDED.aadhar_number, admission_number=EXCLUDED.admission_number,
                concession_tuition=EXCLUDED.concession_tuition, concession_transport=EXCLUDED.concession_transport,
                concession_reason=EXCLUDED.concession_reason, concession_status=EXCLUDED.concession_status,
                follow_up_remarks=EXCLUDED.follow_up_remarks, follow_up_updated_at=EXCLUDED.follow_up_updated_at,
                updated_at=EXCLUDED.updated_at, removed_at=EXCLUDED.removed_at, sync_status='SYNCED'
            """,
            (
                payload["uuid"], payload["unique_code"], payload["student_name"], payload["parent_name"],
                payload.get("class_name", ""), payload["phone"], payload.get("bus_route_name", "None"),
                payload.get("status", "Active"), payload.get("exit_type", ""),
                payload.get("academic_year", ""), payload.get("tuition_fee_annual", 0),
                payload.get("transport_fee_annual", 0), payload.get("aadhar_number", ""),
                payload.get("admission_number", ""), int(payload.get("concession_tuition", 0)),
                int(payload.get("concession_transport", 0)), payload.get("concession_reason", ""),
                payload.get("concession_status", "None"), payload.get("follow_up_remarks", ""),
                payload.get("follow_up_updated_at"), payload.get("created_at") or payload["updated_at"],
                payload["updated_at"], payload.get("removed_at"),
            ),
        )
    elif table_name in ("payments", "fee_payments"):
        cur.execute(
            """
            INSERT INTO fee_payments
            (id, receipt_no, student_code, student_name, parent_name, class_name, bus_route_name,
             academic_year, payment_date, payment_time, created_at, fee_type, tuition_paid,
             transport_paid, amount_paid, discount_amount, discount_reason, payment_mode,
             payment_reference, period_label, collected_by_username, collected_by_name,
             status, modified_by, modified_at, modify_note, updated_at, sync_status)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,'SYNCED')
            ON CONFLICT (id) DO UPDATE SET
                fee_type=EXCLUDED.fee_type, tuition_paid=EXCLUDED.tuition_paid,
                transport_paid=EXCLUDED.transport_paid, amount_paid=EXCLUDED.amount_paid,
                discount_amount=EXCLUDED.discount_amount, discount_reason=EXCLUDED.discount_reason,
                payment_mode=EXCLUDED.payment_mode, payment_reference=EXCLUDED.payment_reference,
                status=EXCLUDED.status, modified_by=EXCLUDED.modified_by,
                modified_at=EXCLUDED.modified_at, modify_note=EXCLUDED.modify_note,
                updated_at=EXCLUDED.updated_at, sync_status='SYNCED'
            """,
            (
                payload["uuid"], payload["receipt_no"], payload["student_code"],
                payload["student_name"], payload["parent_name"], payload["class_name"],
                payload.get("bus_route_name", "None"), payload["academic_year"],
                payload["payment_date"], payload["payment_time"], payload["created_at"],
                payload["fee_type"], payload["tuition_paid"], payload["transport_paid"],
                payload["amount_paid"], payload["discount_amount"], payload.get("discount_reason", ""),
                payload["payment_mode"], payload.get("payment_reference", ""), payload.get("period_label", ""),
                payload["collected_by_username"], payload["collected_by_name"],
                payload.get("status", "Active"), payload.get("modified_by"),
                payload.get("modified_at"), payload.get("modify_note"), payload["updated_at"],
            ),
        )
    elif table_name == "follow_up_remarks":
        cur.execute(
            """
            INSERT INTO follow_up_remarks (id, student_code, remarks, updated_by, updated_at, sync_status)
            VALUES (%s,%s,%s,%s,%s,'SYNCED')
            ON CONFLICT (id) DO UPDATE SET
                remarks=EXCLUDED.remarks, updated_by=EXCLUDED.updated_by,
                updated_at=EXCLUDED.updated_at, sync_status='SYNCED'
            """,
            (payload["uuid"], payload["student_code"], payload.get("remarks", ""),
             payload.get("updated_by", ""), payload["updated_at"]),
        )
    elif table_name == "concession_requests":
        cur.execute(
            """
            INSERT INTO concession_requests
            (id, student_code, request_tuition, request_transport, reason, status,
             requested_by, requested_at, decided_by, decided_at, admin_note, updated_at, sync_status)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,'SYNCED')
            ON CONFLICT (id) DO UPDATE SET
                status=EXCLUDED.status, decided_by=EXCLUDED.decided_by,
                decided_at=EXCLUDED.decided_at, admin_note=EXCLUDED.admin_note,
                updated_at=EXCLUDED.updated_at, sync_status='SYNCED'
            """,
            (
                payload["uuid"], payload.get("student_code", ""),
                int(payload.get("request_tuition", 0)), int(payload.get("request_transport", 0)),
                payload.get("reason", ""), payload.get("status", "Pending"),
                payload.get("requested_by", ""), payload.get("requested_at", payload["updated_at"]),
                payload.get("decided_by"), payload.get("decided_at"),
                payload.get("admin_note", ""), payload["updated_at"],
            ),
        )
    elif table_name == "hall_ticket_requests":
        cur.execute(
            """
            INSERT INTO hall_ticket_requests
            (id, student_code, term, term_paid_pct, term_pending_amount, reason, status,
             requested_by, requested_at, decided_by, decided_at, admin_note, updated_at, sync_status)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,'SYNCED')
            ON CONFLICT (id) DO UPDATE SET
                status=EXCLUDED.status, decided_by=EXCLUDED.decided_by,
                decided_at=EXCLUDED.decided_at, admin_note=EXCLUDED.admin_note,
                updated_at=EXCLUDED.updated_at, sync_status='SYNCED'
            """,
            (
                payload["uuid"], payload.get("student_code", ""),
                int(payload.get("term", 1)), float(payload.get("term_paid_pct", 0)),
                float(payload.get("term_pending_amount", 0)), payload.get("reason", ""),
                payload.get("status", "Pending"), payload.get("requested_by", ""),
                payload.get("requested_at", payload["updated_at"]),
                payload.get("decided_by"), payload.get("decided_at"),
                payload.get("admin_note", ""), payload["updated_at"],
            ),
        )
    elif table_name == "audit_logs":
        cur.execute(
            """
            INSERT INTO audit_logs
            (id, action, entity_type, entity_ref, old_value, new_value, reason, performed_by, performed_role, performed_at, updated_at, sync_status)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,'SYNCED')
            ON CONFLICT (id) DO NOTHING
            """,
            (
                payload["uuid"], payload["action"], payload["entity_type"],
                payload.get("entity_ref"), payload.get("old_value"), payload.get("new_value"),
                payload.get("reason", ""), payload["performed_by"], payload["performed_role"],
                payload["performed_at"], payload["updated_at"],
            ),
        )


def _local_mark_synced(conn, table_name: str, rec_uuid: str):
    sql_table = "payments" if table_name == "fee_payments" else table_name
    if sql_table in ("students", "payments", "concession_requests", "hall_ticket_requests", "audit_logs", "classes", "bus_routes"):
        conn.execute(f"UPDATE {sql_table} SET sync_status='SYNCED' WHERE uuid=?", (rec_uuid,))
    elif sql_table == "follow_up_remarks":
        conn.execute("UPDATE students SET sync_status='SYNCED' WHERE unique_code=(SELECT unique_code FROM students WHERE uuid=?)", (rec_uuid,))


def _pull_deltas_from_pg(pg_conn, conn, last_synced_at: str) -> int:
    """Pull newer records from PostgreSQL into local SQLite (Last-Write-Wins, never drops Voided receipts)."""
    since = last_synced_at or "1970-01-01 00:00:00"
    pulled = 0
    with pg_conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
        # Pull students
        cur.execute("SELECT * FROM students WHERE updated_at > %s ORDER BY updated_at ASC", (since,))
        for r in cur.fetchall():
            remote_upd = str(r["updated_at"])[:19]
            local = conn.execute("SELECT id, updated_at FROM students WHERE uuid=? OR unique_code=?", (str(r["id"]), r["unique_code"])).fetchone()
            if local and (local["updated_at"] or "") >= remote_upd:
                continue
            cls = conn.execute("SELECT id FROM classes WHERE name=?", (r.get("class_name"),)).fetchone()
            if not local and cls:
                conn.execute(
                    """
                    INSERT OR IGNORE INTO students
                    (uuid, unique_code, student_name, parent_name, class_id, phone, status, exit_type,
                     academic_year, tuition_fee_annual, transport_fee_annual, aadhar_number,
                     admission_number, concession_tuition, concession_transport, concession_reason,
                     concession_status, follow_up_remarks, created_at, updated_at, sync_status)
                    VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,'SYNCED')
                    """,
                    (
                        str(r["id"]), r["unique_code"], r["student_name"], r["parent_name"], cls["id"],
                        r["phone"], r["status"], r.get("exit_type", ""), r["academic_year"],
                        float(r["tuition_fee_annual"]), float(r["transport_fee_annual"]),
                        r.get("aadhar_number", ""), r.get("admission_number", ""),
                        int(r.get("concession_tuition", 0)), int(r.get("concession_transport", 0)),
                        r.get("concession_reason", ""), r.get("concession_status", "None"),
                        r.get("follow_up_remarks", ""), str(r["created_at"])[:19], remote_upd,
                    ),
                )
                pulled += 1
            elif local:
                conn.execute(
                    """
                    UPDATE students
                    SET student_name=?, parent_name=?, phone=?, status=?, exit_type=?,
                        concession_tuition=?, concession_transport=?, concession_reason=?,
                        concession_status=?, follow_up_remarks=?, updated_at=?, sync_status='SYNCED'
                    WHERE id=?
                    """,
                    (
                        r["student_name"], r["parent_name"], r["phone"], r["status"],
                        r.get("exit_type", ""), int(r.get("concession_tuition", 0)),
                        int(r.get("concession_transport", 0)), r.get("concession_reason", ""),
                        r.get("concession_status", "None"), r.get("follow_up_remarks", ""),
                        remote_upd, local["id"],
                    ),
                )
                pulled += 1

        # Pull fee_payments (never delete Voided receipts!)
        cur.execute("SELECT * FROM fee_payments WHERE updated_at > %s ORDER BY updated_at ASC", (since,))
        for r in cur.fetchall():
            remote_upd = str(r["updated_at"])[:19]
            local = conn.execute("SELECT id, updated_at FROM payments WHERE uuid=? OR receipt_no=?", (str(r["id"]), r["receipt_no"])).fetchone()
            if local and (local["updated_at"] or "") >= remote_upd:
                continue
            stu = conn.execute("SELECT id FROM students WHERE unique_code=?", (r["student_code"],)).fetchone()
            if not local and stu:
                conn.execute(
                    """
                    INSERT OR IGNORE INTO payments
                    (uuid, receipt_no, student_id, student_code, student_name, parent_name, class_name,
                     bus_route_name, academic_year, payment_date, payment_time, created_at,
                     fee_type, tuition_paid, transport_paid, amount_paid, discount_amount,
                     discount_reason, payment_mode, payment_reference, period_label,
                     collected_by_id, collected_by_username, collected_by_name, status,
                     modified_by, modified_at, modify_note, updated_at, sync_status)
                    VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,'SYNCED')
                    """,
                    (
                        str(r["id"]), r["receipt_no"], stu["id"], r["student_code"], r["student_name"],
                        r["parent_name"], r["class_name"], r.get("bus_route_name", "None"),
                        r["academic_year"], r["payment_date"], r["payment_time"], str(r["created_at"])[:19],
                        r["fee_type"], float(r["tuition_paid"]), float(r["transport_paid"]),
                        float(r["amount_paid"]), float(r["discount_amount"]), r.get("discount_reason", ""),
                        r["payment_mode"], r.get("payment_reference", ""), r.get("period_label", ""),
                        1, r["collected_by_username"], r["collected_by_name"], r["status"],
                        r.get("modified_by"), r.get("modified_at"), r.get("modify_note"), remote_upd,
                    ),
                )
                pulled += 1
            elif local:
                conn.execute(
                    """
                    UPDATE payments
                    SET fee_type=?, tuition_paid=?, transport_paid=?, amount_paid=?,
                        discount_amount=?, discount_reason=?, payment_mode=?, payment_reference=?,
                        status=?, modified_by=?, modified_at=?, modify_note=?, updated_at=?, sync_status='SYNCED'
                    WHERE id=?
                    """,
                    (
                        r["fee_type"], float(r["tuition_paid"]), float(r["transport_paid"]),
                        float(r["amount_paid"]), float(r["discount_amount"]), r.get("discount_reason", ""),
                        r["payment_mode"], r.get("payment_reference", ""), r["status"],
                        r.get("modified_by"), r.get("modified_at"), r.get("modify_note"),
                        remote_upd, local["id"],
                    ),
                )
                pulled += 1
    return pulled


def run_sync_once(force: bool = False) -> dict:
    """Executes one complete Push + Pull cycle without ever crashing the app."""
    if not _sync_lock.acquire(blocking=False):
        return get_status()

    conn = db.get_conn()
    try:
        dsn = get_database_url(conn)
        _state["cloud_configured"] = bool(dsn)
        _state["last_attempt_at"] = db.now_iso()
        _state["last_synced_at"] = db.get_setting(conn, "last_synced_at", "")

        if not dsn:
            _state["online"] = False
            _state["is_syncing"] = False
            _state["last_error"] = ""
            return get_status(conn)

        _state["is_syncing"] = True
        pg_conn = None
        try:
            pg_conn = _connect_pg(dsn)
            _ensure_cloud_schema(pg_conn)
            _state["online"] = True
            _state["last_error"] = ""

            now = db.now_iso()
            if force:
                queue_rows = conn.execute(
                    "SELECT * FROM sync_queue WHERE status IN ('PENDING','FAILED') ORDER BY created_at ASC, rowid ASC LIMIT 100"
                ).fetchall()
            else:
                queue_rows = conn.execute(
                    """
                    SELECT * FROM sync_queue
                    WHERE status IN ('PENDING','FAILED')
                      AND (next_retry_at = '' OR next_retry_at <= ?)
                    ORDER BY created_at ASC, rowid ASC LIMIT 100
                    """,
                    (now,),
                ).fetchall()

            pushed = 0
            for item in queue_rows:
                qid = item["id"]
                with db._db_lock:
                    conn.execute("UPDATE sync_queue SET status='SYNCING', updated_at=? WHERE id=?", (db.now_iso(), qid))
                    conn.commit()
                try:
                    payload = json.loads(item["payload"])
                    with pg_conn.cursor() as cur:
                        _upsert_to_pg(cur, item["table_name"], payload)
                    pg_conn.commit()
                    with db._db_lock:
                        conn.execute("UPDATE sync_queue SET status='SYNCED', last_error='', updated_at=? WHERE id=?", (db.now_iso(), qid))
                        _local_mark_synced(conn, item["table_name"], item["record_id"])
                        conn.commit()
                    pushed += 1
                except Exception as item_err:
                    pg_conn.rollback()
                    rc = int(item["retry_count"]) + 1
                    wait_s = _backoff_seconds(rc)
                    next_try = (datetime.now() + timedelta(seconds=wait_s)).strftime("%Y-%m-%d %H:%M:%S")
                    with db._db_lock:
                        conn.execute(
                            "UPDATE sync_queue SET status='FAILED', retry_count=?, last_error=?, next_retry_at=?, updated_at=? WHERE id=?",
                            (rc, str(item_err)[:300], next_try, db.now_iso(), qid),
                        )
                        conn.commit()
                    _state["last_error"] = str(item_err)[:200]

            # Pull phase
            pulled = 0
            with db._db_lock:
                pulled = _pull_deltas_from_pg(pg_conn, conn, _state["last_synced_at"])
                new_ts = db.now_iso()
                db.set_setting(conn, "last_synced_at", new_ts)
                conn.commit()
            _state["last_synced_at"] = new_ts
            return {**get_status(conn), "pushed": pushed, "pulled": pulled}

        except Exception as conn_err:
            _state["online"] = False
            _state["last_error"] = str(conn_err)[:200]
            print(f"[Sync Offline] {conn_err}", file=sys.stderr)
            return get_status(conn)
        finally:
            if pg_conn is not None:
                try:
                    pg_conn.close()
                except Exception:
                    pass
            _state["is_syncing"] = False
    finally:
        conn.close()
        _sync_lock.release()


def get_status(conn=None) -> dict:
    close_after = False
    if conn is None:
        conn = db.get_conn()
        close_after = True
    try:
        pending_cnt = conn.execute("SELECT COUNT(*) FROM sync_queue WHERE status IN ('PENDING','SYNCING')").fetchone()[0]
        failed_cnt = conn.execute("SELECT COUNT(*) FROM sync_queue WHERE status='FAILED'").fetchone()[0]
        synced_cnt = conn.execute("SELECT COUNT(*) FROM sync_queue WHERE status='SYNCED'").fetchone()[0]
        dsn = get_database_url(conn)
        last_synced = db.get_setting(conn, "last_synced_at", "") or _state["last_synced_at"]
        return {
            "cloud_configured": bool(dsn),
            "psycopg2_available": HAS_PSYCOPG2,
            "online": _state["online"] if dsn else False,
            "is_syncing": _state["is_syncing"],
            "pending_count": int(pending_cnt),
            "failed_count": int(failed_cnt),
            "synced_count": int(synced_cnt),
            "unsynced_total": int(pending_cnt + failed_cnt),
            "last_synced_at": last_synced,
            "last_attempt_at": _state["last_attempt_at"],
            "last_error": _state["last_error"],
        }
    finally:
        if close_after:
            conn.close()


def _bg_loop():
    # Initial sync right at app launch
    time.sleep(1.5)
    while not _stop_event.is_set():
        try:
            run_sync_once(force=False)
        except Exception as e:
            print(f"[Sync Daemon Warning] {e}", file=sys.stderr)
        _stop_event.wait(SYNC_INTERVAL_SECONDS)


def start_background_sync():
    global _daemon_started
    if _daemon_started:
        return
    _daemon_started = True
    t = threading.Thread(target=_bg_loop, name="sk-cloud-sync", daemon=True)
    t.start()
