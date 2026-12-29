"""
Viswashanthi High School — Fee Billing & Management Software
Backend Server (Python 3 stdlib ThreadingHTTPServer + SQLite + openpyxl + reportlab)
"""

import json
import mimetypes
import os
import re
import secrets
import sys
import traceback
from datetime import datetime, timedelta
from http import cookies
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, unquote, urlparse

if getattr(sys, "frozen", False):
    BASE_DIR = os.path.dirname(os.path.abspath(sys.executable))
    if BASE_DIR.endswith(".app/Contents/MacOS"):
        BASE_DIR = os.path.dirname(os.path.dirname(os.path.dirname(BASE_DIR)))
    RESOURCE_DIR = getattr(sys, "_MEIPASS", BASE_DIR)
else:
    BASE_DIR = os.path.dirname(os.path.abspath(__file__))
    RESOURCE_DIR = BASE_DIR
STATIC_DIR = os.path.join(RESOURCE_DIR, "static")

sys.path.insert(0, BASE_DIR)
import db
import excel_backup
import pdf_hallticket
import pdf_receipt
import sync_engine

SESSION_TTL_HOURS = 18
COOKIE_NAME = "sk_session"


def _json_bytes(obj) -> bytes:
    return json.dumps(obj, ensure_ascii=False, default=str).encode("utf-8")


def _safe_float(val, default=0.0) -> float:
    if val is None or val == "":
        return default
    return float(val)


def _next_academic_year(current: str) -> str:
    m = re.match(r"^(\d{4})-(\d{2}|\d{4})$", (current or "").strip())
    if not m:
        y = datetime.now().year
        return f"{y+1}-{str(y+2)[-2:]}"
    y1 = int(m.group(1))
    part2 = m.group(2)
    if len(part2) == 2:
        return f"{y1+1}-{str(y1+2)[-2:]}"
    return f"{y1+1}-{int(part2)+1}"


def _collect_eligible_hall_tickets(conn, exam: dict, cid=None, sid=None) -> list[dict]:
    term = int(exam["term"])
    eid = int(exam["id"])
    students = db.fetch_students_with_ledger(conn, "Active")
    if sid and str(sid).isdigit():
        students = [s for s in students if s["id"] == int(sid)]
    elif cid and str(cid).isdigit():
        students = [s for s in students if s["class_id"] == int(cid)]

    approved_ids = {
        r["student_id"] for r in conn.execute(
            "SELECT student_id FROM hall_ticket_requests WHERE exam_id=? AND status='Approved'", (eid,)
        ).fetchall()
    }
    tickets = []
    for s in students:
        term_due = float(s[f"term{term}_due"])
        term_pct = float(s[f"term{term}_pct"])
        eligible = (s.get("concession_tuition") == 1) or (term_due <= 0.009) or (term_pct >= 75.0) or (s["id"] in approved_ids)
        if not eligible:
            continue
        subjects = conn.execute(
            "SELECT * FROM subjects WHERE class_id=? ORDER BY sort_order, id", (s["class_id"],)
        ).fetchall()
        sched_map = {
            r["subject_id"]: dict(r)
            for r in conn.execute(
                "SELECT * FROM exam_schedules WHERE exam_id=? AND class_id=?", (eid, s["class_id"])
            ).fetchall()
        }
        sub_rows = [
            {
                "subject_name": sub["subject_name"],
                "exam_date": sched_map[sub["id"]]["exam_date"] if sub["id"] in sched_map else "",
                "exam_time": sched_map[sub["id"]]["exam_time"] if sub["id"] in sched_map else "09:30 AM - 12:30 PM",
            }
            for sub in subjects
        ]
        tickets.append({
            "student_id": s["id"],
            "unique_code": s["unique_code"],
            "admission_number": s.get("admission_number", ""),
            "student_name": s["student_name"],
            "parent_name": s["parent_name"],
            "class_id": s["class_id"],
            "class_name": s["class_name"],
            "phone": s["phone"],
            "term_pct": term_pct,
            "approved_exception": s["id"] in approved_ids and term_pct < 75.0,
            "subjects": sub_rows,
        })
    return tickets


def _queue_row(conn, table_name: str, row_id: int, operation: str):
    """Fetch row by integer id and push its latest snapshot into sync_queue."""
    if table_name == "students":
        row = conn.execute(
            """
            SELECT s.*, c.name AS class_name, COALESCE(b.route_name, 'None') AS bus_route_name
            FROM students s JOIN classes c ON c.id=s.class_id LEFT JOIN bus_routes b ON b.id=s.bus_route_id
            WHERE s.id=?
            """,
            (row_id,),
        ).fetchone()
    elif table_name == "concession_requests":
        row = conn.execute(
            "SELECT cr.*, s.unique_code AS student_code FROM concession_requests cr JOIN students s ON s.id=cr.student_id WHERE cr.id=?",
            (row_id,),
        ).fetchone()
    elif table_name == "hall_ticket_requests":
        row = conn.execute(
            "SELECT hr.*, s.unique_code AS student_code FROM hall_ticket_requests hr JOIN students s ON s.id=hr.student_id WHERE hr.id=?",
            (row_id,),
        ).fetchone()
    else:
        row = conn.execute(f"SELECT * FROM {table_name} WHERE id=?", (row_id,)).fetchone()
    if not row:
        return
    d = dict(row)
    rec_uuid = d.get("uuid") or db.new_uuid()
    ts = db.now_iso()
    if not d.get("uuid"):
        conn.execute(f"UPDATE {table_name} SET uuid=? WHERE id=?", (rec_uuid, row_id))
        d["uuid"] = rec_uuid
    conn.execute(f"UPDATE {table_name} SET sync_status='PENDING', updated_at=? WHERE id=?", (ts, row_id))
    d["updated_at"] = ts
    d["sync_status"] = "PENDING"
    db.enqueue_sync(conn, "fee_payments" if table_name == "payments" else table_name, rec_uuid, operation, d)


def _trigger_backup():
    try:
        return excel_backup.generate_excel_backup(save_daily=True)
    except Exception as e:
        print(f"[Backup Warning] {e}", file=sys.stderr)
        return None


def _ensure_receipt_pdf(conn, receipt_no: str) -> tuple[str | None, dict | None, dict | None]:
    pay = conn.execute("SELECT * FROM payments WHERE receipt_no = ?", (receipt_no,)).fetchone()
    if not pay:
        return None, None, None
    pay_d = dict(pay)
    stu = conn.execute(
        """
        SELECT s.*, c.name AS class_name, c.sort_order AS class_order,
               c.term1_fee AS class_term1_fee, c.term2_fee AS class_term2_fee, c.term3_fee AS class_term3_fee,
               b.route_name AS bus_route_name
        FROM students s
        JOIN classes c ON c.id = s.class_id
        LEFT JOIN bus_routes b ON b.id = s.bus_route_id
        WHERE s.id = ?
        """,
        (pay_d["student_id"],),
    ).fetchone()
    ledger = db.compute_student_ledger_row(conn, stu, pay_d["academic_year"]) if stu else {
        "tuition_fee_annual": 0, "transport_fee_annual": 0,
        "total_paid": pay_d["amount_paid"], "remaining_balance": 0,
    }
    settings = db.get_all_settings(conn)
    path = pdf_receipt.generate_dual_receipt_pdf(pay_d, ledger, settings)
    with db._db_lock:
        conn.execute("UPDATE payments SET pdf_path=? WHERE id=?", (path, pay_d["id"]))
        conn.commit()
    return path, pay_d, ledger


def _seed_missing_receipt_pdfs():
    conn = db.get_conn()
    try:
        rows = conn.execute("SELECT receipt_no, pdf_path FROM payments").fetchall()
        for r in rows:
            if not r["pdf_path"] or not os.path.exists(r["pdf_path"]):
                try:
                    _ensure_receipt_pdf(conn, r["receipt_no"])
                except Exception as e:
                    print(f"[PDF Seed Warning] {r['receipt_no']}: {e}", file=sys.stderr)
    finally:
        conn.close()


class AppHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, format, *args):
        sys.stderr.write(f"[{datetime.now().strftime('%H:%M:%S')}] {format % args}\n")

    # ------------------------------------------------------------------
    # Response helpers
    # ------------------------------------------------------------------
    def _send_json(self, data, status=200, extra_headers=None):
        body = _json_bytes(data)
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        if extra_headers:
            for k, v in extra_headers:
                self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def _send_error(self, message, status=400):
        self._send_json({"error": message}, status=status)

    def _send_file(self, path: str, content_type: str | None = None, download_name: str | None = None, cache: bool = False):
        if not os.path.isfile(path):
            self._send_error("File not found", 404)
            return
        with open(path, "rb") as f:
            data = f.read()
        if not content_type:
            content_type, _ = mimetypes.guess_type(path)
            content_type = content_type or "application/octet-stream"
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        if download_name:
            self.send_header("Content-Disposition", f'attachment; filename="{download_name}"')
        self.send_header("Cache-Control", "public, max-age=3600" if cache else "no-store")
        self.end_headers()
        self.wfile.write(data)

    def _read_json(self) -> dict:
        if self._cached_body is not None:
            return json.loads(self._cached_body.decode("utf-8")) if self._cached_body else {}
        length = int(self.headers.get("Content-Length", "0") or 0)
        if length <= 0:
            self._cached_body = b""
            return {}
        raw = self.rfile.read(length)
        self._cached_body = raw
        return json.loads(raw.decode("utf-8"))

    def _drain_body(self):
        """Ensure HTTP/1.1 keep-alive connections never leave unread body bytes."""
        if getattr(self, "_cached_body", None) is not None:
            return
        length = int(self.headers.get("Content-Length", "0") or 0)
        if length > 0:
            self._cached_body = self.rfile.read(length)
        else:
            self._cached_body = b""

    # ------------------------------------------------------------------
    # Auth helpers
    # ------------------------------------------------------------------
    def _extract_token(self) -> str | None:
        auth = self.headers.get("Authorization", "")
        if auth.startswith("Bearer "):
            return auth[7:].strip()
        cookie_header = self.headers.get("Cookie", "")
        if cookie_header:
            jar = cookies.SimpleCookie()
            try:
                jar.load(cookie_header)
                if COOKIE_NAME in jar:
                    return jar[COOKIE_NAME].value
            except Exception:
                pass
        return None

    def _get_current_user(self, conn) -> dict | None:
        token = self._extract_token()
        if not token:
            return None
        row = conn.execute(
            """
            SELECT u.id, u.username, u.display_name, u.role, u.receipt_prefix, u.active, s.expires_at, s.token
            FROM sessions s
            JOIN users u ON u.id = s.user_id
            WHERE s.token = ?
            """,
            (token,),
        ).fetchone()
        if not row or not row["active"]:
            return None
        if row["expires_at"] < db.now_iso():
            conn.execute("DELETE FROM sessions WHERE token=?", (token,))
            conn.commit()
            return None
        return dict(row)

    def _require_auth(self, conn, roles=None) -> dict | None:
        user = self._get_current_user(conn)
        if not user:
            self._send_error("Please login to continue.", 401)
            return None
        if roles and user["role"] not in roles:
            self._send_error("Access denied: you do not have permission for this screen.", 403)
            return None
        return user

    # ------------------------------------------------------------------
    # Routing dispatchers
    # ------------------------------------------------------------------
    def do_GET(self):
        self._dispatch("GET")

    def do_POST(self):
        self._dispatch("POST")

    def do_PUT(self):
        self._dispatch("PUT")

    def do_DELETE(self):
        self._dispatch("DELETE")

    def _dispatch(self, method: str):
        self._cached_body = None
        if method in ("POST", "PUT", "PATCH", "DELETE"):
            self._drain_body()
        parsed = urlparse(self.path)
        path = parsed.path
        query = {k: v[0] for k, v in parse_qs(parsed.query).items()}

        if not path.startswith("/api/"):
            self._serve_static(path)
            return

        conn = db.get_conn()
        try:
            self._route_api(method, path, query, conn)
        except json.JSONDecodeError:
            self._send_error("Invalid JSON payload.", 400)
        except ValueError as e:
            self._send_error(str(e), 400)
        except Exception as e:
            traceback.print_exc()
            self._send_error(f"Server error: {str(e)}", 500)
        finally:
            conn.close()

    def _serve_static(self, path: str):
        if path in ("/", "/login", "/admin", "/editor", "/accountant"):
            self._send_file(os.path.join(STATIC_DIR, "index.html"), "text/html; charset=utf-8")
            return
        rel = unquote(path).lstrip("/")
        full = os.path.normpath(os.path.join(STATIC_DIR, rel))
        if not full.startswith(STATIC_DIR) or not os.path.isfile(full):
            self._send_file(os.path.join(STATIC_DIR, "index.html"), "text/html; charset=utf-8")
            return
        is_asset = rel.startswith("assets/")
        self._send_file(full, cache=is_asset)

    # ------------------------------------------------------------------
    # API Routes
    # ------------------------------------------------------------------
    def _route_api(self, method: str, path: str, query: dict, conn):
        # ---------- Public ----------
        if method == "GET" and path == "/api/public/school":
            s = db.get_all_settings(conn)
            self._send_json({
                "school_name": s.get("school_name", "Viswashanthi High School"),
                "school_subtitle": s.get("school_subtitle", "English Medium • Knowledge Is Power"),
                "academic_year": s.get("academic_year", "2026-27"),
            })
            return

        # ---------- Auth ----------
        if method == "POST" and path == "/api/auth/login":
            body = self._read_json()
            username = (body.get("username") or "").strip()
            password = body.get("password") or ""
            if not username or not password:
                self._send_error("Please enter both username and password.", 400)
                return
            user = conn.execute(
                "SELECT * FROM users WHERE username = ? AND active = 1", (username,)
            ).fetchone()
            if not user or not db.verify_password(password, user["password_hash"]):
                self._send_error("Invalid username or password. Please try again.", 401)
                return
            token = secrets.token_urlsafe(32)
            created = db.now_iso()
            expires = (datetime.now() + timedelta(hours=SESSION_TTL_HOURS)).strftime("%Y-%m-%d %H:%M:%S")
            with db._db_lock:
                conn.execute(
                    "INSERT INTO sessions (token, user_id, created_at, expires_at) VALUES (?,?,?,?)",
                    (token, user["id"], created, expires),
                )
                conn.commit()
            cookie_val = f"{COOKIE_NAME}={token}; Path=/; HttpOnly; SameSite=Lax; Max-Age={SESSION_TTL_HOURS*3600}"
            settings = db.get_all_settings(conn)
            self._send_json(
                {
                    "token": token,
                    "user": {
                        "id": user["id"],
                        "username": user["username"],
                        "display_name": user["display_name"],
                        "role": user["role"],
                    },
                    "settings": settings,
                },
                extra_headers=[("Set-Cookie", cookie_val)],
            )
            return

        if method == "POST" and path == "/api/auth/logout":
            token = self._extract_token()
            if token:
                with db._db_lock:
                    conn.execute("DELETE FROM sessions WHERE token=?", (token,))
                    conn.commit()
            clear_cookie = f"{COOKIE_NAME}=; Path=/; HttpOnly; SameSite=Lax; Max-Age=0"
            self._send_json({"ok": True}, extra_headers=[("Set-Cookie", clear_cookie)])
            return

        if method == "GET" and path == "/api/auth/me":
            user = self._require_auth(conn)
            if not user:
                return
            settings = db.get_all_settings(conn)
            self._send_json({
                "user": {
                    "id": user["id"],
                    "username": user["username"],
                    "display_name": user["display_name"],
                    "role": user["role"],
                },
                "settings": settings,
                "backup_exists": os.path.isfile(excel_backup.LATEST_BACKUP_PATH),
                "last_backup_at": settings.get("last_backup_at", ""),
            })
            return

        # ---------- Classes ----------
        if method == "GET" and path == "/api/classes":
            user = self._require_auth(conn)
            if not user:
                return
            rows = conn.execute(
                """
                SELECT c.*,
                    (SELECT COUNT(*) FROM students s WHERE s.class_id = c.id AND s.status='Active') AS student_count
                FROM classes c ORDER BY c.sort_order ASC
                """
            ).fetchall()
            self._send_json([dict(r) for r in rows])
            return

        m = re.match(r"^/api/classes/(\d+)$", path)
        if method == "PUT" and m:
            user = self._require_auth(conn, ["admin"])
            if not user:
                return
            cid = int(m.group(1))
            body = self._read_json()
            cls = conn.execute("SELECT * FROM classes WHERE id=?", (cid,)).fetchone()
            if not cls:
                self._send_error("Class not found.", 404)
                return
            if any(k in body for k in ("term1_fee", "term2_fee", "term3_fee")):
                t1 = _safe_float(body.get("term1_fee"), float(cls["term1_fee"]))
                t2 = _safe_float(body.get("term2_fee"), float(cls["term2_fee"]))
                t3 = _safe_float(body.get("term3_fee"), float(cls["term3_fee"]))
                if t1 < 0 or t2 < 0 or t3 < 0:
                    self._send_error("Term fees cannot be negative.", 400)
                    return
                fee = round(t1 + t2 + t3, 2)
            else:
                fee = _safe_float(body.get("tuition_fee"), -1)
                if fee < 0:
                    self._send_error("Tuition fee cannot be negative.", 400)
                    return
                t1, t2, t3 = db.split_fee_into_terms(fee)

            old_val = {
                "term1_fee": float(cls["term1_fee"]),
                "term2_fee": float(cls["term2_fee"]),
                "term3_fee": float(cls["term3_fee"]),
                "tuition_fee": float(cls["tuition_fee"]),
            }
            new_val = {"term1_fee": t1, "term2_fee": t2, "term3_fee": t3, "tuition_fee": fee}
            with db._db_lock:
                conn.execute(
                    "UPDATE classes SET tuition_fee=?, term1_fee=?, term2_fee=?, term3_fee=? WHERE id=?",
                    (fee, t1, t2, t3, cid),
                )
                conn.execute(
                    "UPDATE students SET tuition_fee_annual=?, updated_at=? WHERE class_id=? AND status='Active'",
                    (fee, db.now_iso(), cid),
                )
                _queue_row(conn, "classes", cid, "UPDATE")
                db.log_audit(
                    conn, "UPDATE_CLASS_FEE", "class", cid, cls["name"],
                    old_val, new_val,
                    body.get("reason") or "3-term tuition fee update", user
                )
                conn.commit()
            _trigger_backup()
            self._send_json({"ok": True, "id": cid, "tuition_fee": fee, "term1_fee": t1, "term2_fee": t2, "term3_fee": t3})
            return

        # ---------- Bus Routes ----------
        if method == "GET" and path == "/api/routes":
            user = self._require_auth(conn)
            if not user:
                return
            include_inactive = query.get("all") == "1"
            sql = """
                SELECT b.*,
                    (SELECT COUNT(*) FROM students s WHERE s.bus_route_id = b.id AND s.status='Active') AS student_count
                FROM bus_routes b
            """
            if not include_inactive:
                sql += " WHERE b.active = 1"
            sql += " ORDER BY b.route_name ASC"
            self._send_json([dict(r) for r in conn.execute(sql).fetchall()])
            return

        if method == "POST" and path == "/api/routes":
            user = self._require_auth(conn, ["admin"])
            if not user:
                return
            body = self._read_json()
            rname = (body.get("route_name") or "").strip()
            fee = _safe_float(body.get("annual_fee"), -1)
            if not rname:
                self._send_error("Route Name is required.", 400)
                return
            if fee < 0:
                self._send_error("Annual Route Fee cannot be negative.", 400)
                return
            dup = conn.execute("SELECT id, active FROM bus_routes WHERE route_name=?", (rname,)).fetchone()
            with db._db_lock:
                if dup and dup["active"] == 0:
                    conn.execute("UPDATE bus_routes SET annual_fee=?, active=1 WHERE id=?", (fee, dup["id"]))
                    rid = dup["id"]
                elif dup:
                    self._send_error(f"Route '{rname}' already exists.", 409)
                    return
                else:
                    cur = conn.execute(
                        "INSERT INTO bus_routes (route_name, annual_fee, active, created_at) VALUES (?,?,1,?)",
                        (rname, fee, db.now_iso()),
                    )
                    rid = cur.lastrowid
                db.log_audit(conn, "ADD_ROUTE", "bus_route", rid, rname, None, {"route_name": rname, "annual_fee": fee}, "", user)
                _queue_row(conn, "bus_routes", rid, "INSERT")
                conn.commit()
            _trigger_backup()
            self._send_json({"ok": True, "id": rid}, 201)
            return

        m = re.match(r"^/api/routes/(\d+)$", path)
        if m and method == "PUT":
            user = self._require_auth(conn, ["admin"])
            if not user:
                return
            rid = int(m.group(1))
            body = self._read_json()
            rname = (body.get("route_name") or "").strip()
            fee = _safe_float(body.get("annual_fee"), -1)
            if not rname:
                self._send_error("Route Name is required.", 400)
                return
            if fee < 0:
                self._send_error("Annual Route Fee cannot be negative.", 400)
                return
            existing = conn.execute("SELECT * FROM bus_routes WHERE id=?", (rid,)).fetchone()
            if not existing:
                self._send_error("Route not found.", 404)
                return
            dup = conn.execute("SELECT id FROM bus_routes WHERE route_name=? AND id!=?", (rname, rid)).fetchone()
            if dup:
                self._send_error(f"Another route named '{rname}' already exists.", 409)
                return
            with db._db_lock:
                conn.execute("UPDATE bus_routes SET route_name=?, annual_fee=? WHERE id=?", (rname, fee, rid))
                conn.execute(
                    "UPDATE students SET transport_fee_annual=?, updated_at=? WHERE bus_route_id=? AND status='Active'",
                    (fee, db.now_iso(), rid),
                )
                db.log_audit(
                    conn, "UPDATE_ROUTE", "bus_route", rid, rname,
                    {"route_name": existing["route_name"], "annual_fee": existing["annual_fee"]},
                    {"route_name": rname, "annual_fee": fee}, "", user
                )
                _queue_row(conn, "bus_routes", rid, "UPDATE")
                conn.commit()
            _trigger_backup()
            self._send_json({"ok": True})
            return

        if m and method == "DELETE":
            user = self._require_auth(conn, ["admin"])
            if not user:
                return
            rid = int(m.group(1))
            existing = conn.execute("SELECT * FROM bus_routes WHERE id=?", (rid,)).fetchone()
            if not existing:
                self._send_error("Route not found.", 404)
                return
            with db._db_lock:
                conn.execute("UPDATE bus_routes SET active=0 WHERE id=?", (rid,))
                affected = conn.execute(
                    "UPDATE students SET bus_route_id=NULL, transport_fee_annual=0, updated_at=? WHERE bus_route_id=? AND status='Active'",
                    (db.now_iso(), rid),
                ).rowcount
                db.log_audit(
                    conn, "DELETE_ROUTE", "bus_route", rid, existing["route_name"],
                    {"route_name": existing["route_name"], "annual_fee": existing["annual_fee"]},
                    {"active": 0, "cleared_active_students": affected}, "", user
                )
                _queue_row(conn, "bus_routes", rid, "UPDATE")
                conn.commit()
            _trigger_backup()
            self._send_json({"ok": True, "cleared_students": affected})
            return

        # ---------- Students ----------
        if method == "GET" and path == "/api/students/check-code":
            user = self._require_auth(conn, ["editor", "admin"])
            if not user:
                return
            code = (query.get("code") or "").strip()
            exclude_id = query.get("exclude_id")
            if not code:
                self._send_json({"exists": False})
                return
            sql = "SELECT id, student_name, status FROM students WHERE unique_code = ?"
            params = [code]
            if exclude_id and exclude_id.isdigit():
                sql += " AND id != ?"
                params.append(int(exclude_id))
            row = conn.execute(sql, params).fetchone()
            if row:
                self._send_json({"exists": True, "student_name": row["student_name"], "status": row["status"]})
            else:
                self._send_json({"exists": False})
            return

        if method == "GET" and path == "/api/students/lookup":
            user = self._require_auth(conn, ["accountant", "admin"])
            if not user:
                return
            code = (query.get("code") or "").strip()
            if not code:
                self._send_error("Please enter a Unique Student Code.", 400)
                return
            row = conn.execute(
                """
                SELECT s.*, c.name AS class_name, c.sort_order AS class_order,
                       c.term1_fee AS class_term1_fee, c.term2_fee AS class_term2_fee, c.term3_fee AS class_term3_fee,
                       b.route_name AS bus_route_name
                FROM students s
                JOIN classes c ON c.id = s.class_id
                LEFT JOIN bus_routes b ON b.id = s.bus_route_id
                WHERE s.unique_code = ?
                """,
                (code,),
            ).fetchone()
            if not row:
                self._send_error(f"No student found with Unique Code '{code}'.", 404)
                return
            year = db.get_setting(conn, "academic_year", "2026-27")
            ledger = db.compute_student_ledger_row(conn, row, year)
            payments = [
                dict(p) for p in conn.execute(
                    "SELECT * FROM payments WHERE student_id=? ORDER BY id DESC", (row["id"],)
                ).fetchall()
            ]
            history = [
                dict(h) for h in conn.execute(
                    "SELECT * FROM student_history WHERE student_id=? ORDER BY id DESC", (row["id"],)
                ).fetchall()
            ]
            self._send_json({"student": ledger, "payments": payments, "history": history, "academic_year": year})
            return

        if method == "GET" and path == "/api/students":
            user = self._require_auth(conn)
            if not user:
                return
            status_filter = query.get("status", "Active")
            students = db.fetch_students_with_ledger(conn, status_filter)
            cid = query.get("class_id")
            rid = query.get("route_id")
            fee_status = query.get("fee_status")
            bracket = query.get("bracket")
            q = (query.get("q") or "").strip().lower()

            if cid and cid.isdigit():
                cid_i = int(cid)
                students = [s for s in students if s["class_id"] == cid_i]
            if rid == "none":
                students = [s for s in students if not s["bus_route_id"]]
            elif rid and rid.isdigit():
                rid_i = int(rid)
                students = [s for s in students if s["bus_route_id"] == rid_i]
            if fee_status == "unpaid_all":
                students = [s for s in students if s["remaining_balance"] > 0.009]
            elif fee_status in ("Paid", "Partial", "Pending"):
                students = [s for s in students if s["fee_status"] == fee_status]
            if bracket in ("below_25", "25_50", "50_75", "75_100"):
                students = [s for s in students if s["paid_bracket"] == bracket]
            if q:
                students = [
                    s for s in students
                    if q in (s["unique_code"] or "").lower()
                    or q in (s["student_name"] or "").lower()
                    or q in (s["parent_name"] or "").lower()
                    or q in (s["phone"] or "").lower()
                    or q in (s["class_name"] or "").lower()
                    or q in (s.get("admission_number") or "").lower()
                    or q in (s.get("aadhar_number") or "").lower()
                ]
            self._send_json(students)
            return

        if method == "POST" and path == "/api/students":
            user = self._require_auth(conn, ["editor", "admin"])
            if not user:
                return
            body = self._read_json()
            code = (body.get("unique_code") or "").strip().upper()
            sname = (body.get("student_name") or "").strip()
            pname = (body.get("parent_name") or "").strip()
            class_id = body.get("class_id")
            phone = (body.get("phone") or "").strip()
            route_id = body.get("bus_route_id")
            aadhar = (body.get("aadhar_number") or "").strip()
            admission_no = (body.get("admission_number") or "").strip()
            req_tuition_conc = 1 if body.get("request_concession_tuition") else 0
            req_transport_conc = 1 if body.get("request_concession_transport") else 0
            conc_reason = (body.get("concession_reason") or "").strip()

            if (req_tuition_conc or req_transport_conc) and not conc_reason:
                self._send_error("Please write a reason/reference note for the concession request so the Principal can review it.", 400)
                return

            if not code or not sname or not pname or not class_id or not phone:
                self._send_error("Unique Code, Student Name, Parent Name, Class, and Phone Number are required.", 400)
                return
            dup = conn.execute("SELECT id, student_name, status FROM students WHERE unique_code=?", (code,)).fetchone()
            if dup:
                self._send_error(
                    f"Duplicate Unique Code! '{code}' is already assigned to {dup['student_name']} ({dup['status']}).",
                    409,
                )
                return
            cls = conn.execute("SELECT * FROM classes WHERE id=?", (int(class_id),)).fetchone()
            if not cls:
                self._send_error("Selected class is invalid.", 400)
                return
            rid_val = None
            route_fee = 0.0
            route_name = "None"
            if route_id not in (None, "", "none", 0, "0"):
                rt = conn.execute("SELECT * FROM bus_routes WHERE id=? AND active=1", (int(route_id),)).fetchone()
                if not rt:
                    self._send_error("Selected bus route is invalid.", 400)
                    return
                rid_val = rt["id"]
                route_fee = float(rt["annual_fee"])
                route_name = rt["route_name"]

            year = db.get_setting(conn, "academic_year", "2026-27")
            ts = db.now_iso()
            conc_status = "Pending" if (req_tuition_conc or req_transport_conc) else "None"
            with db._db_lock:
                cur = conn.execute(
                    """
                    INSERT INTO students
                    (unique_code, student_name, parent_name, class_id, phone, bus_route_id, status,
                     academic_year, tuition_fee_annual, transport_fee_annual,
                     aadhar_number, admission_number, concession_reason, concession_status,
                     created_at, updated_at)
                    VALUES (?,?,?,?,?,?,'Active',?,?,?,?,?,?,?,?,?)
                    """,
                    (code, sname, pname, cls["id"], phone, rid_val, year, float(cls["tuition_fee"]), route_fee,
                     aadhar, admission_no, conc_reason, conc_status, ts, ts),
                )
                sid = cur.lastrowid
                stu_uuid = db.new_uuid()
                conn.execute("UPDATE students SET uuid=? WHERE id=?", (stu_uuid, sid))
                _queue_row(conn, "students", sid, "INSERT")
                if req_tuition_conc or req_transport_conc:
                    cr_cur = conn.execute(
                        """
                        INSERT INTO concession_requests
                        (uuid, student_id, request_tuition, request_transport, reason, status, requested_by, requested_at, sync_status, updated_at)
                        VALUES (?,?,?,?,?,'Pending',?,?,'PENDING',?)
                        """,
                        (db.new_uuid(), sid, req_tuition_conc, req_transport_conc, conc_reason, user["display_name"], ts, ts),
                    )
                    _queue_row(conn, "concession_requests", cr_cur.lastrowid, "INSERT")
                db.log_audit(
                    conn, "ADD_STUDENT", "student", sid, code, None,
                    {"unique_code": code, "student_name": sname, "class": cls["name"], "route": route_name,
                     "admission_number": admission_no, "concession_requested": conc_status},
                    conc_reason, user
                )
                conn.commit()
            _trigger_backup()
            self._send_json({"ok": True, "id": sid, "unique_code": code, "concession_status": conc_status}, 201)
            return

        m = re.match(r"^/api/students/(\d+)$", path)
        if m and method == "GET":
            user = self._require_auth(conn)
            if not user:
                return
            sid = int(m.group(1))
            row = conn.execute(
                """
                SELECT s.*, c.name AS class_name, c.sort_order AS class_order,
                       c.term1_fee AS class_term1_fee, c.term2_fee AS class_term2_fee, c.term3_fee AS class_term3_fee,
                       b.route_name AS bus_route_name
                FROM students s
                JOIN classes c ON c.id = s.class_id
                LEFT JOIN bus_routes b ON b.id = s.bus_route_id
                WHERE s.id=?
                """,
                (sid,),
            ).fetchone()
            if not row:
                self._send_error("Student not found.", 404)
                return
            year = db.get_setting(conn, "academic_year", "2026-27")
            ledger = db.compute_student_ledger_row(conn, row, year)
            payments = [dict(p) for p in conn.execute("SELECT * FROM payments WHERE student_id=? ORDER BY id DESC", (sid,)).fetchall()]
            history = [dict(h) for h in conn.execute("SELECT * FROM student_history WHERE student_id=? ORDER BY id DESC", (sid,)).fetchall()]
            self._send_json({"student": ledger, "payments": payments, "history": history})
            return

        if m and method == "PUT":
            user = self._require_auth(conn, ["editor", "admin"])
            if not user:
                return
            sid = int(m.group(1))
            existing = conn.execute("SELECT * FROM students WHERE id=?", (sid,)).fetchone()
            if not existing:
                self._send_error("Student not found.", 404)
                return
            body = self._read_json()
            code = (body.get("unique_code") or existing["unique_code"]).strip().upper()
            sname = (body.get("student_name") or existing["student_name"]).strip()
            pname = (body.get("parent_name") or existing["parent_name"]).strip()
            class_id = int(body.get("class_id") or existing["class_id"])
            phone = (body.get("phone") or existing["phone"]).strip()
            route_id = body.get("bus_route_id", existing["bus_route_id"])
            aadhar = (body.get("aadhar_number") if body.get("aadhar_number") is not None else existing["aadhar_number"]).strip()
            admission_no = (body.get("admission_number") if body.get("admission_number") is not None else existing["admission_number"]).strip()

            if not code or not sname or not pname or not phone:
                self._send_error("All required student fields must be filled.", 400)
                return
            dup = conn.execute(
                "SELECT id, student_name FROM students WHERE unique_code=? AND id!=?", (code, sid)
            ).fetchone()
            if dup:
                self._send_error(f"Duplicate Unique Code! '{code}' is already used by {dup['student_name']}.", 409)
                return
            cls = conn.execute("SELECT * FROM classes WHERE id=?", (class_id,)).fetchone()
            if not cls:
                self._send_error("Selected class is invalid.", 400)
                return
            rid_val = None
            route_fee = 0.0
            if route_id not in (None, "", "none", 0, "0"):
                rt = conn.execute("SELECT * FROM bus_routes WHERE id=?", (int(route_id),)).fetchone()
                if rt and rt["active"] == 1:
                    rid_val = rt["id"]
                    route_fee = float(rt["annual_fee"])
                elif rt and rid_val == existing["bus_route_id"]:
                    rid_val = rt["id"]
                    route_fee = float(rt["annual_fee"])

            with db._db_lock:
                conn.execute(
                    """
                    UPDATE students
                    SET unique_code=?, student_name=?, parent_name=?, class_id=?, phone=?,
                        bus_route_id=?, tuition_fee_annual=?, transport_fee_annual=?,
                        aadhar_number=?, admission_number=?, updated_at=?
                    WHERE id=?
                    """,
                    (code, sname, pname, class_id, phone, rid_val, float(cls["tuition_fee"]), route_fee,
                     aadhar, admission_no, db.now_iso(), sid),
                )
                db.log_audit(
                    conn, "UPDATE_STUDENT", "student", sid, code,
                    {"unique_code": existing["unique_code"], "student_name": existing["student_name"], "phone": existing["phone"]},
                    {"unique_code": code, "student_name": sname, "class": cls["name"], "phone": phone},
                    "", user
                )
                _queue_row(conn, "students", sid, "UPDATE")
                conn.commit()
            _trigger_backup()
            self._send_json({"ok": True})
            return

        m = re.match(r"^/api/students/(\d+)/remove$", path)
        if m and method == "POST":
            user = self._require_auth(conn, ["editor", "admin"])
            if not user:
                return
            sid = int(m.group(1))
            body = self._read_json()
            existing = conn.execute("SELECT * FROM students WHERE id=?", (sid,)).fetchone()
            if not existing:
                self._send_error("Student not found.", 404)
                return
            ts = db.now_iso()
            exit_type = (body.get("exit_type") or "Dropout").strip()
            if exit_type not in ("Dropout", "Long Absent"):
                exit_type = "Dropout"
            default_reason = (
                "Student took all certificates (TC issued)"
                if exit_type == "Dropout"
                else "Not attending school (certificates not collected)"
            )
            reason = (body.get("reason") or default_reason).strip()
            with db._db_lock:
                conn.execute(
                    "UPDATE students SET status='Removed', exit_type=?, removed_at=?, updated_at=? WHERE id=?",
                    (exit_type, ts, ts, sid),
                )
                db.log_audit(
                    conn, f"MARK_{exit_type.upper().replace(' ', '_')}", "student", sid, existing["unique_code"],
                    {"status": existing["status"]}, {"status": "Removed", "exit_type": exit_type},
                    reason, user
                )
                _queue_row(conn, "students", sid, "UPDATE")
                conn.commit()
            _trigger_backup()
            self._send_json({"ok": True, "exit_type": exit_type})
            return

        m = re.match(r"^/api/students/(\d+)/restore$", path)
        if m and method == "POST":
            user = self._require_auth(conn, ["editor", "admin"])
            if not user:
                return
            sid = int(m.group(1))
            existing = conn.execute("SELECT * FROM students WHERE id=?", (sid,)).fetchone()
            if not existing:
                self._send_error("Student not found.", 404)
                return
            cls = conn.execute("SELECT tuition_fee FROM classes WHERE id=?", (existing["class_id"],)).fetchone()
            rt_fee = 0.0
            if existing["bus_route_id"]:
                rt = conn.execute("SELECT annual_fee, active FROM bus_routes WHERE id=?", (existing["bus_route_id"],)).fetchone()
                if rt and rt["active"] == 1:
                    rt_fee = float(rt["annual_fee"])
            year = db.get_setting(conn, "academic_year", "2026-27")
            with db._db_lock:
                conn.execute(
                    """
                    UPDATE students SET status='Active', exit_type='', removed_at=NULL, academic_year=?,
                    tuition_fee_annual=?, transport_fee_annual=?, updated_at=? WHERE id=?
                    """,
                    (year, float(cls["tuition_fee"]) if cls else existing["tuition_fee_annual"], rt_fee, db.now_iso(), sid),
                )
                db.log_audit(
                    conn, "RESTORE_STUDENT", "student", sid, existing["unique_code"],
                    {"status": existing["status"]}, {"status": "Active"}, "", user
                )
                _queue_row(conn, "students", sid, "UPDATE")
                conn.commit()
            _trigger_backup()
            self._send_json({"ok": True})
            return

        m = re.match(r"^/api/students/(\d+)/remarks$", path)
        if m and method == "PUT":
            user = self._require_auth(conn, ["accountant", "admin", "editor"])
            if not user:
                return
            sid = int(m.group(1))
            body = self._read_json()
            remarks = (body.get("remarks") or "").strip()
            existing = conn.execute("SELECT * FROM students WHERE id=?", (sid,)).fetchone()
            if not existing:
                self._send_error("Student not found.", 404)
                return
            with db._db_lock:
                conn.execute(
                    "UPDATE students SET follow_up_remarks=?, follow_up_updated_at=?, updated_at=?, sync_status='PENDING' WHERE id=?",
                    (remarks, db.now_iso(), db.now_iso(), sid),
                )
                _queue_row(conn, "students", sid, "UPDATE")
                db.enqueue_sync(conn, "follow_up_remarks", db.new_uuid(), "INSERT", {
                    "student_code": existing["unique_code"],
                    "remarks": remarks,
                    "updated_by": user["display_name"],
                    "updated_at": db.now_iso(),
                })
                conn.commit()
            _trigger_backup()
            self._send_json({"ok": True, "follow_up_remarks": remarks})
            return

        # ---------- Payments & Receipts ----------
        if method == "POST" and path == "/api/payments":
            user = self._require_auth(conn, ["accountant", "admin"])
            if not user:
                return
            body = self._read_json()
            student_id = body.get("student_id")
            if not student_id:
                self._send_error("Student is required.", 400)
                return
            stu = conn.execute(
                """
                SELECT s.*, c.name AS class_name, c.sort_order AS class_order, b.route_name AS bus_route_name
                FROM students s
                JOIN classes c ON c.id = s.class_id
                LEFT JOIN bus_routes b ON b.id = s.bus_route_id
                WHERE s.id=?
                """,
                (int(student_id),),
            ).fetchone()
            if not stu:
                self._send_error("Student not found.", 404)
                return
            if stu["status"] != "Active":
                self._send_error(f"Cannot collect payment for a {stu['status']} student.", 400)
                return

            fee_type = body.get("fee_type") or "Tuition Fee"
            if fee_type not in ("Tuition Fee", "Transport Fee", "Both"):
                self._send_error("Invalid fee type.", 400)
                return

            tuition_paid = _safe_float(body.get("tuition_paid"), 0.0)
            transport_paid = _safe_float(body.get("transport_paid"), 0.0)
            amount_paid = _safe_float(body.get("amount_paid"), 0.0)
            discount = _safe_float(body.get("discount_amount"), 0.0)
            discount_reason = (body.get("discount_reason") or "").strip()
            payment_mode = (body.get("payment_mode") or "Cash").strip()
            payment_ref = (body.get("payment_reference") or "").strip()
            period_label = (body.get("period_label") or "").strip()

            if tuition_paid < 0 or transport_paid < 0 or amount_paid < 0 or discount < 0:
                self._send_error("Negative payment or discount amounts are not allowed.", 400)
                return

            # Derive split cleanly
            if fee_type == "Tuition Fee":
                t_val = tuition_paid if tuition_paid > 0 else amount_paid
                tr_val = 0.0
            elif fee_type == "Transport Fee":
                t_val = 0.0
                tr_val = transport_paid if transport_paid > 0 else amount_paid
            else:
                if tuition_paid > 0 or transport_paid > 0:
                    t_val, tr_val = tuition_paid, transport_paid
                else:
                    # Split total proportionally/remaining if only amount_paid was passed
                    t_val = amount_paid
                    tr_val = 0.0

            total_now = round(t_val + tr_val, 2)
            if total_now <= 0 and discount <= 0:
                self._send_error("Please enter an Amount Paid (or Discount) greater than zero.", 400)
                return

            year = db.get_setting(conn, "academic_year", "2026-27")
            if not period_label:
                period_label = f"Academic Year {year}"
            now = datetime.now()
            pdate = now.strftime("%Y-%m-%d")
            ptime = now.strftime("%H:%M:%S")
            created_at = now.strftime("%Y-%m-%d %H:%M:%S")

            with db._db_lock:
                rno = db.next_receipt_number(conn, user)
                pay_uuid = db.new_uuid()
                cur = conn.execute(
                    """
                    INSERT INTO payments
                    (uuid, receipt_no, student_id, student_code, student_name, parent_name, class_name,
                     bus_route_name, academic_year, payment_date, payment_time, created_at,
                     fee_type, tuition_paid, transport_paid, amount_paid, discount_amount,
                     discount_reason, payment_mode, payment_reference, period_label,
                     collected_by_id, collected_by_username, collected_by_name, status, sync_status, updated_at)
                    VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,'Active','PENDING',?)
                    """,
                    (
                        pay_uuid, rno, stu["id"], stu["unique_code"], stu["student_name"], stu["parent_name"],
                        stu["class_name"], stu["bus_route_name"] or "None", year, pdate, ptime,
                        created_at, fee_type, t_val, tr_val, total_now, discount, discount_reason,
                        payment_mode, payment_ref, period_label,
                        user["id"], user["username"], user["display_name"], created_at,
                    ),
                )
                pid = cur.lastrowid
                _queue_row(conn, "payments", pid, "INSERT")
                db.log_audit(
                    conn, "COLLECT_PAYMENT", "payment", pid, rno, None,
                    {
                        "student_code": stu["unique_code"], "fee_type": fee_type,
                        "amount_paid": total_now, "discount": discount,
                        "mode": payment_mode, "collected_by": user["display_name"],
                    },
                    discount_reason, user
                )
                conn.commit()

            pdf_path, pay_d, ledger = _ensure_receipt_pdf(conn, rno)
            backup_info = _trigger_backup()
            settings = db.get_all_settings(conn)

            self._send_json(
                {
                    "ok": True,
                    "receipt_no": rno,
                    "payment": pay_d,
                    "ledger": ledger,
                    "settings": settings,
                    "pdf_url": f"/api/payments/receipt/{rno}/pdf",
                    "pdf_saved_path": pdf_path,
                    "backup": backup_info,
                },
                201,
            )
            return

        if method == "GET" and path == "/api/payments/daily":
            user = self._require_auth(conn, ["accountant", "admin"])
            if not user:
                return
            pdate = query.get("date") or db.today_str()
            acc_filter = (query.get("accountant") or "").strip()

            all_rows = conn.execute(
                """
                SELECT * FROM payments
                WHERE payment_date = ?
                ORDER BY id DESC
                """,
                (pdate,),
            ).fetchall()
            all_list = [dict(r) for r in all_rows]
            active_list = [p for p in all_list if p["status"] in ("Active", "Recovered")]

            # Per-accountant breakdown (always computed for all staff on that date)
            by_acc = {}
            for p in active_list:
                uname = p["collected_by_username"]
                if uname not in by_acc:
                    by_acc[uname] = {
                        "username": uname,
                        "display_name": p["collected_by_name"],
                        "tuition_total": 0.0,
                        "transport_total": 0.0,
                        "discount_total": 0.0,
                        "grand_total": 0.0,
                        "receipt_count": 0,
                    }
                by_acc[uname]["tuition_total"] += float(p["tuition_paid"])
                by_acc[uname]["transport_total"] += float(p["transport_paid"])
                by_acc[uname]["discount_total"] += float(p["discount_amount"])
                by_acc[uname]["grand_total"] += float(p["amount_paid"])
                by_acc[uname]["receipt_count"] += 1

            # Filtered table
            shown = [p for p in all_list if not acc_filter or p["collected_by_username"] == acc_filter]
            shown_active = [p for p in shown if p["status"] in ("Active", "Recovered")]

            tuition_tot = sum(float(p["tuition_paid"]) for p in shown_active)
            transport_tot = sum(float(p["transport_paid"]) for p in shown_active)
            discount_tot = sum(float(p["discount_amount"]) for p in shown_active)
            grand_tot = sum(float(p["amount_paid"]) for p in shown_active)

            self._send_json({
                "date": pdate,
                "accountant_filter": acc_filter,
                "tuition_total": tuition_tot,
                "transport_total": transport_tot,
                "discount_total": discount_tot,
                "grand_total": grand_tot,
                "receipt_count": len(shown_active),
                "by_accountant": list(by_acc.values()),
                "payments": shown,
            })
            return

        if method == "GET" and path == "/api/payments":
            user = self._require_auth(conn, ["accountant", "admin"])
            if not user:
                return
            sql = "SELECT * FROM payments WHERE 1=1"
            params = []
            if query.get("date"):
                sql += " AND payment_date = ?"
                params.append(query["date"])
            if query.get("collected_by"):
                sql += " AND collected_by_username = ?"
                params.append(query["collected_by"])
            if query.get("status"):
                sql += " AND status = ?"
                params.append(query["status"])
            if query.get("q"):
                qv = f"%{query['q'].strip()}%"
                sql += " AND (receipt_no LIKE ? OR student_code LIKE ? OR student_name LIKE ?)"
                params.extend([qv, qv, qv])
            sql += " ORDER BY id DESC LIMIT ?"
            params.append(min(int(query.get("limit", 250)), 1000))
            self._send_json([dict(r) for r in conn.execute(sql, params).fetchall()])
            return

        m = re.match(r"^/api/payments/receipt/([^/]+)/pdf$", path)
        if m and method == "GET":
            user = self._require_auth(conn, ["accountant", "admin"])
            if not user:
                return
            rno = unquote(m.group(1)).strip().upper()
            pdf_path, pay_d, _ = _ensure_receipt_pdf(conn, rno)
            if not pdf_path:
                self._send_error(f"Receipt '{rno}' not found.", 404)
                return
            dl = query.get("download") == "1"
            self._send_file(
                pdf_path,
                content_type="application/pdf",
                download_name=f"{rno}_Viswashanthi_Receipt.pdf" if dl else None,
            )
            return

        m = re.match(r"^/api/payments/receipt/([^/]+)/void$", path)
        if m and method == "POST":
            user = self._require_auth(conn, ["admin"])
            if not user:
                return
            rno = unquote(m.group(1)).strip().upper()
            body = self._read_json()
            reason = (body.get("reason") or "Voided by Admin").strip()
            pay = conn.execute("SELECT * FROM payments WHERE receipt_no=?", (rno,)).fetchone()
            if not pay:
                self._send_error(f"Receipt '{rno}' not found.", 404)
                return
            if pay["status"] == "Voided":
                self._send_error("This receipt is already voided.", 400)
                return
            old_val = {
                "status": pay["status"], "amount_paid": pay["amount_paid"],
                "discount_amount": pay["discount_amount"], "payment_mode": pay["payment_mode"],
            }
            new_val = {
                "status": "Voided", "amount_paid": pay["amount_paid"],
                "discount_amount": pay["discount_amount"], "payment_mode": pay["payment_mode"],
            }
            with db._db_lock:
                conn.execute(
                    "UPDATE payments SET status='Voided', modified_by=?, modified_at=?, modify_note=?, updated_at=?, sync_status='PENDING' WHERE id=?",
                    (user["display_name"], db.now_iso(), reason, db.now_iso(), pay["id"]),
                )
                _queue_row(conn, "payments", pay["id"], "UPDATE")
                db.log_audit(conn, "VOID_RECEIPT", "payment", pay["id"], rno, old_val, new_val, reason, user)
                conn.commit()
            _ensure_receipt_pdf(conn, rno)
            _trigger_backup()
            self._send_json({"ok": True, "receipt_no": rno, "status": "Voided"})
            return

        m = re.match(r"^/api/payments/receipt/([^/]+)$", path)
        if m and method == "GET":
            user = self._require_auth(conn, ["accountant", "admin"])
            if not user:
                return
            rno = unquote(m.group(1)).strip().upper()
            pay = conn.execute("SELECT * FROM payments WHERE receipt_no=?", (rno,)).fetchone()
            if not pay:
                self._send_error(f"Receipt '{rno}' not found.", 404)
                return
            pay_d = dict(pay)
            stu = conn.execute(
                """
                SELECT s.*, c.name AS class_name, c.sort_order AS class_order,
                       c.term1_fee AS class_term1_fee, c.term2_fee AS class_term2_fee, c.term3_fee AS class_term3_fee,
                       b.route_name AS bus_route_name
                FROM students s
                JOIN classes c ON c.id = s.class_id
                LEFT JOIN bus_routes b ON b.id = s.bus_route_id
                WHERE s.id=?
                """,
                (pay_d["student_id"],),
            ).fetchone()
            ledger = db.compute_student_ledger_row(conn, stu, pay_d["academic_year"]) if stu else {}
            audits = [
                dict(a) for a in conn.execute(
                    "SELECT * FROM audit_logs WHERE entity_type='payment' AND entity_ref=? ORDER BY id DESC", (rno,)
                ).fetchall()
            ]
            self._send_json({
                "payment": pay_d,
                "ledger": ledger,
                "settings": db.get_all_settings(conn),
                "audit_logs": audits,
                "pdf_url": f"/api/payments/receipt/{rno}/pdf",
            })
            return

        if m and method == "PUT":
            user = self._require_auth(conn, ["admin"])
            if not user:
                return
            rno = unquote(m.group(1)).strip().upper()
            pay = conn.execute("SELECT * FROM payments WHERE receipt_no=?", (rno,)).fetchone()
            if not pay:
                self._send_error(f"Receipt '{rno}' not found.", 404)
                return
            body = self._read_json()
            fee_type = body.get("fee_type") or pay["fee_type"]
            t_paid = _safe_float(body.get("tuition_paid"), pay["tuition_paid"])
            tr_paid = _safe_float(body.get("transport_paid"), pay["transport_paid"])
            disc = _safe_float(body.get("discount_amount"), pay["discount_amount"])
            d_reason = (body.get("discount_reason") if body.get("discount_reason") is not None else pay["discount_reason"]).strip()
            mode = (body.get("payment_mode") or pay["payment_mode"]).strip()
            ref = (body.get("payment_reference") if body.get("payment_reference") is not None else pay["payment_reference"]).strip()
            note = (body.get("modify_note") or "Corrected by Admin").strip()
            if t_paid < 0 or tr_paid < 0 or disc < 0:
                self._send_error("Amounts cannot be negative.", 400)
                return
            amt_paid = round(t_paid + tr_paid, 2)
            old_val = {
                "status": pay["status"], "fee_type": pay["fee_type"],
                "tuition_paid": pay["tuition_paid"], "transport_paid": pay["transport_paid"],
                "amount_paid": pay["amount_paid"], "discount_amount": pay["discount_amount"],
                "payment_mode": pay["payment_mode"],
            }
            new_val = {
                "status": "Recovered", "fee_type": fee_type,
                "tuition_paid": t_paid, "transport_paid": tr_paid,
                "amount_paid": amt_paid, "discount_amount": disc,
                "payment_mode": mode,
            }
            with db._db_lock:
                conn.execute(
                    """
                    UPDATE payments
                    SET fee_type=?, tuition_paid=?, transport_paid=?, amount_paid=?,
                        discount_amount=?, discount_reason=?, payment_mode=?, payment_reference=?,
                        status='Recovered', modified_by=?, modified_at=?, modify_note=?,
                        updated_at=?, sync_status='PENDING'
                    WHERE id=?
                    """,
                    (fee_type, t_paid, tr_paid, amt_paid, disc, d_reason, mode, ref,
                     user["display_name"], db.now_iso(), note, db.now_iso(), pay["id"]),
                )
                _queue_row(conn, "payments", pay["id"], "UPDATE")
                db.log_audit(conn, "EDIT_RECEIPT", "payment", pay["id"], rno, old_val, new_val, note, user)
                conn.commit()
            _, updated_pay, ledger = _ensure_receipt_pdf(conn, rno)
            _trigger_backup()
            self._send_json({"ok": True, "payment": updated_pay, "ledger": ledger})
            return

        # ---------- Admin Overview & Actions ----------
        if method == "GET" and path == "/api/admin/overview":
            user = self._require_auth(conn, ["admin"])
            if not user:
                return
            settings = db.get_all_settings(conn)
            year = settings.get("academic_year", "2026-27")
            active_students = db.fetch_students_with_ledger(conn, "Active")

            total_tuition_due = sum(s["tuition_fee_annual"] for s in active_students)
            total_transport_due = sum(s["transport_fee_annual"] for s in active_students)
            gross_total_due = total_tuition_due + total_transport_due
            total_discount = sum(s["discount_given"] for s in active_students)
            total_collected = sum(s["total_paid"] for s in active_students)
            total_pending = sum(s["remaining_balance"] for s in active_students)
            tuition_collected = sum(s["tuition_paid"] for s in active_students)
            transport_collected = sum(s["transport_paid"] for s in active_students)

            paid_count = sum(1 for s in active_students if s["fee_status"] == "Paid")
            partial_count = sum(1 for s in active_students if s["fee_status"] == "Partial")
            pending_count = sum(1 for s in active_students if s["fee_status"] == "Pending")

            today = db.today_str()
            today_rows = conn.execute(
                "SELECT * FROM payments WHERE payment_date=? AND status IN ('Active','Recovered')",
                (today,),
            ).fetchall()
            acc_summary = {}
            for u in conn.execute("SELECT username, display_name FROM users WHERE role='accountant' ORDER BY username").fetchall():
                acc_summary[u["username"]] = {"username": u["username"], "display_name": u["display_name"], "today_total": 0.0, "today_count": 0}
            for p in today_rows:
                un = p["collected_by_username"]
                if un not in acc_summary:
                    acc_summary[un] = {"username": un, "display_name": p["collected_by_name"], "today_total": 0.0, "today_count": 0}
                acc_summary[un]["today_total"] += float(p["amount_paid"])
                acc_summary[un]["today_count"] += 1

            # Class-wise summary
            class_rows = conn.execute("SELECT id, name, sort_order, tuition_fee, term1_fee, term2_fee, term3_fee FROM classes ORDER BY sort_order").fetchall()
            class_summary = []
            for cr in class_rows:
                stus = [s for s in active_students if s["class_id"] == cr["id"]]
                class_summary.append({
                    "class_id": cr["id"],
                    "class_name": cr["name"],
                    "tuition_fee": float(cr["tuition_fee"]),
                    "term1_fee": float(cr["term1_fee"]),
                    "term2_fee": float(cr["term2_fee"]),
                    "term3_fee": float(cr["term3_fee"]),
                    "students": len(stus),
                    "total_due": sum(s["gross_total_fee"] for s in stus),
                    "discount": sum(s["discount_given"] for s in stus),
                    "collected": sum(s["total_paid"] for s in stus),
                    "pending": sum(s["remaining_balance"] for s in stus),
                })

            # 3-Term financial breakdown (Term 1, Term 2, Term 3)
            term_summary = []
            for tnum in (1, 2, 3):
                exp = sum(float(s[f"term{tnum}_due"]) for s in active_students)
                col = sum(float(s[f"term{tnum}_paid"]) for s in active_students)
                disc = sum(float(s[f"term{tnum}_discount"]) for s in active_students)
                rem = sum(float(s[f"term{tnum}_remaining"]) for s in active_students)
                # Use (expected - remaining) so an overpayment/over-discount on one student
                # never artificially inflates the whole school's Term N settled %.
                effective_settled = max(0.0, exp - rem)
                pct = round(min(100.0, (effective_settled / exp) * 100.0), 1) if exp > 0.009 else 100.0
                col_pct = round(min(100.0, (col / exp) * 100.0), 1) if exp > 0.009 else 100.0
                term_summary.append({
                    "term": tnum,
                    "label": f"Term {tnum}",
                    "expected": round(exp, 2),
                    "collected": round(col, 2),
                    "discount": round(disc, 2),
                    "remaining": round(rem, 2),
                    "settled_pct": pct,
                    "collected_pct": col_pct,
                })

            # Percentage bracket counts
            brackets = {
                "below_25": sum(1 for s in active_students if s["paid_bracket"] == "below_25"),
                "25_50": sum(1 for s in active_students if s["paid_bracket"] == "25_50"),
                "50_75": sum(1 for s in active_students if s["paid_bracket"] == "50_75"),
                "75_100": sum(1 for s in active_students if s["paid_bracket"] == "75_100"),
                "full_paid": paid_count,
            }

            pending_concessions = conn.execute("SELECT COUNT(*) FROM concession_requests WHERE status='Pending'").fetchone()[0]
            pending_hall_tickets = conn.execute("SELECT COUNT(*) FROM hall_ticket_requests WHERE status='Pending'").fetchone()[0]
            active_term = int(settings.get("active_term", "1") or 1)

            removed_count = conn.execute("SELECT COUNT(*) FROM students WHERE status='Removed'").fetchone()[0]
            dropout_count = conn.execute("SELECT COUNT(*) FROM students WHERE status='Removed' AND exit_type='Dropout'").fetchone()[0]
            long_absent_count = conn.execute("SELECT COUNT(*) FROM students WHERE status='Removed' AND exit_type='Long Absent'").fetchone()[0]
            graduated_count = conn.execute("SELECT COUNT(*) FROM students WHERE status='Graduated'").fetchone()[0]
            promotions = [dict(r) for r in conn.execute("SELECT * FROM promotions ORDER BY id DESC LIMIT 10").fetchall()]

            self._send_json({
                "academic_year": year,
                "active_term": active_term,
                "next_suggested_year": _next_academic_year(year),
                "total_active_students": len(active_students),
                "removed_count": removed_count,
                "dropout_count": dropout_count,
                "long_absent_count": long_absent_count,
                "graduated_count": graduated_count,
                "total_tuition_due": total_tuition_due,
                "total_transport_due": total_transport_due,
                "gross_total_due": gross_total_due,
                "total_discount": total_discount,
                "total_collected": total_collected,
                "tuition_collected": tuition_collected,
                "transport_collected": transport_collected,
                "total_pending": total_pending,
                "paid_count": paid_count,
                "partial_count": partial_count,
                "pending_count": pending_count,
                "brackets": brackets,
                "term_summary": term_summary,
                "pending_concessions": pending_concessions,
                "pending_hall_tickets": pending_hall_tickets,
                "today_date": today,
                "today_total": sum(float(p["amount_paid"]) for p in today_rows),
                "today_count": len(today_rows),
                "today_by_accountant": list(acc_summary.values()),
                "class_summary": class_summary,
                "promotions": promotions,
                "last_backup_at": settings.get("last_backup_at", ""),
            })
            return

        if method == "PUT" and path == "/api/admin/active-term":
            user = self._require_auth(conn, ["admin"])
            if not user:
                return
            body = self._read_json()
            term = int(body.get("active_term", 1))
            if term not in (1, 2, 3):
                self._send_error("Active term must be 1, 2, or 3.", 400)
                return
            with db._db_lock:
                db.set_setting(conn, "active_term", str(term))
                db.log_audit(conn, "SET_ACTIVE_TERM", "settings", None, f"Term {term}", None, {"active_term": term}, "", user)
                conn.commit()
            self._send_json({"ok": True, "active_term": term})
            return

        # ---------- Concession Requests (Editor -> Admin Approval) ----------
        if method == "GET" and path == "/api/concessions":
            user = self._require_auth(conn, ["admin", "editor"])
            if not user:
                return
            rows = conn.execute(
                """
                SELECT cr.*, s.unique_code, s.student_name, s.parent_name, s.phone,
                       s.admission_number, s.aadhar_number, s.tuition_fee_annual, s.transport_fee_annual,
                       c.name AS class_name, b.route_name AS bus_route_name
                FROM concession_requests cr
                JOIN students s ON s.id = cr.student_id
                JOIN classes c ON c.id = s.class_id
                LEFT JOIN bus_routes b ON b.id = s.bus_route_id
                ORDER BY CASE WHEN cr.status='Pending' THEN 0 ELSE 1 END, cr.id DESC
                """
            ).fetchall()
            self._send_json([dict(r) for r in rows])
            return

        m = re.match(r"^/api/students/(\d+)/concession-request$", path)
        if m and method == "POST":
            user = self._require_auth(conn, ["editor", "admin"])
            if not user:
                return
            sid = int(m.group(1))
            body = self._read_json()
            req_t = 1 if body.get("request_tuition") else 0
            req_tr = 1 if body.get("request_transport") else 0
            reason = (body.get("reason") or "").strip()
            if not req_t and not req_tr:
                self._send_error("Please tick Free Tuition and/or Free Transport concession box.", 400)
                return
            if not reason:
                self._send_error("Please write a reason/reference note for the Principal.", 400)
                return
            stu = conn.execute("SELECT * FROM students WHERE id=?", (sid,)).fetchone()
            if not stu:
                self._send_error("Student not found.", 404)
                return
            ts = db.now_iso()
            with db._db_lock:
                conn.execute(
                    "UPDATE concession_requests SET status='Rejected', admin_note='Replaced by newer request', decided_by=?, decided_at=? WHERE student_id=? AND status='Pending'",
                    (user["display_name"], ts, sid),
                )
                cur = conn.execute(
                    """
                    INSERT INTO concession_requests
                    (student_id, request_tuition, request_transport, reason, status, requested_by, requested_at)
                    VALUES (?,?,?,?,'Pending',?,?)
                    """,
                    (sid, req_t, req_tr, reason, user["display_name"], ts),
                )
                conn.execute(
                    "UPDATE students SET concession_status='Pending', concession_reason=?, updated_at=? WHERE id=?",
                    (reason, ts, sid),
                )
                db.log_audit(conn, "REQUEST_CONCESSION", "concession", cur.lastrowid, stu["unique_code"], None,
                             {"tuition": req_t, "transport": req_tr}, reason, user)
                _queue_row(conn, "concession_requests", cur.lastrowid, "INSERT")
                _queue_row(conn, "students", sid, "UPDATE")
                conn.commit()
            _trigger_backup()
            self._send_json({"ok": True, "id": cur.lastrowid}, 201)
            return

        m = re.match(r"^/api/concessions/(\d+)/decide$", path)
        if m and method == "POST":
            user = self._require_auth(conn, ["admin"])
            if not user:
                return
            req_id = int(m.group(1))
            body = self._read_json()
            action = (body.get("action") or "").strip().lower()
            admin_note = (body.get("admin_note") or "").strip()
            if action not in ("approve", "reject"):
                self._send_error("Action must be 'approve' or 'reject'.", 400)
                return
            cr = conn.execute("SELECT * FROM concession_requests WHERE id=?", (req_id,)).fetchone()
            if not cr:
                self._send_error("Concession request not found.", 404)
                return
            if cr["status"] != "Pending":
                self._send_error(f"This request was already {cr['status']}.", 400)
                return
            stu = conn.execute("SELECT * FROM students WHERE id=?", (cr["student_id"],)).fetchone()
            ts = db.now_iso()
            new_status = "Approved" if action == "approve" else "Rejected"
            with db._db_lock:
                conn.execute(
                    "UPDATE concession_requests SET status=?, decided_by=?, decided_at=?, admin_note=? WHERE id=?",
                    (new_status, user["display_name"], ts, admin_note, req_id),
                )
                if action == "approve":
                    conn.execute(
                        """
                        UPDATE students
                        SET concession_tuition = CASE WHEN ?=1 THEN 1 ELSE concession_tuition END,
                            concession_transport = CASE WHEN ?=1 THEN 1 ELSE concession_transport END,
                            concession_status='Approved', concession_reason=?, updated_at=?
                        WHERE id=?
                        """,
                        (cr["request_tuition"], cr["request_transport"], cr["reason"], ts, cr["student_id"]),
                    )
                else:
                    conn.execute(
                        "UPDATE students SET concession_status='Rejected', updated_at=? WHERE id=?",
                        (ts, cr["student_id"]),
                    )
                db.log_audit(
                    conn, f"{action.upper()}_CONCESSION", "concession", req_id,
                    stu["unique_code"] if stu else str(cr["student_id"]),
                    {"status": "Pending"},
                    {"status": new_status, "tuition_free": cr["request_tuition"], "transport_free": cr["request_transport"]},
                    admin_note or cr["reason"], user
                )
                _queue_row(conn, "concession_requests", req_id, "UPDATE")
                _queue_row(conn, "students", cr["student_id"], "UPDATE")
                conn.commit()
            _trigger_backup()
            self._send_json({"ok": True, "status": new_status})
            return

        # ---------- Class-Wise Subjects ----------
        if method == "GET" and path == "/api/subjects":
            user = self._require_auth(conn, ["editor", "admin"])
            if not user:
                return
            cid = query.get("class_id")
            if cid and cid.isdigit():
                rows = conn.execute(
                    "SELECT sub.*, c.name AS class_name FROM subjects sub JOIN classes c ON c.id=sub.class_id WHERE sub.class_id=? ORDER BY sub.sort_order, sub.id",
                    (int(cid),),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT sub.*, c.name AS class_name FROM subjects sub JOIN classes c ON c.id=sub.class_id ORDER BY c.sort_order, sub.sort_order, sub.id"
                ).fetchall()
            self._send_json([dict(r) for r in rows])
            return

        if method == "POST" and path == "/api/subjects":
            user = self._require_auth(conn, ["editor", "admin"])
            if not user:
                return
            body = self._read_json()
            cid = body.get("class_id")
            name = (body.get("subject_name") or "").strip()
            if not cid or not name:
                self._send_error("Class and Subject Name are required.", 400)
                return
            max_ord = conn.execute("SELECT COALESCE(MAX(sort_order),0) FROM subjects WHERE class_id=?", (int(cid),)).fetchone()[0]
            with db._db_lock:
                cur = conn.execute(
                    "INSERT INTO subjects (class_id, subject_name, sort_order) VALUES (?,?,?)",
                    (int(cid), name, int(max_ord) + 1),
                )
                conn.commit()
            self._send_json({"ok": True, "id": cur.lastrowid}, 201)
            return

        m = re.match(r"^/api/subjects/(\d+)$", path)
        if m and method == "DELETE":
            user = self._require_auth(conn, ["editor", "admin"])
            if not user:
                return
            sub_id = int(m.group(1))
            with db._db_lock:
                conn.execute("DELETE FROM subjects WHERE id=?", (sub_id,))
                conn.commit()
            self._send_json({"ok": True})
            return

        # ---------- Exams & Exam Timetables ----------
        if method == "GET" and path == "/api/exams":
            user = self._require_auth(conn, ["editor", "admin"])
            if not user:
                return
            rows = conn.execute("SELECT * FROM exams ORDER BY id DESC").fetchall()
            self._send_json([dict(r) for r in rows])
            return

        if method == "POST" and path == "/api/exams":
            user = self._require_auth(conn, ["editor", "admin"])
            if not user:
                return
            body = self._read_json()
            name = (body.get("name") or "").strip()
            term = int(body.get("term") or db.get_setting(conn, "active_term", "1"))
            start_date = (body.get("start_date") or "").strip()
            if not name:
                self._send_error("Exam Name is required (e.g. Formative Assessment 1).", 400)
                return
            if term not in (1, 2, 3):
                self._send_error("Exam Term must be 1, 2, or 3.", 400)
                return
            year = db.get_setting(conn, "academic_year", "2026-27")
            with db._db_lock:
                cur = conn.execute(
                    "INSERT INTO exams (name, term, academic_year, start_date, created_by, created_at) VALUES (?,?,?,?,?,?)",
                    (name, term, year, start_date, user["display_name"], db.now_iso()),
                )
                conn.commit()
            self._send_json({"ok": True, "id": cur.lastrowid}, 201)
            return

        m = re.match(r"^/api/exams/(\d+)$", path)
        if m and method == "DELETE":
            user = self._require_auth(conn, ["editor", "admin"])
            if not user:
                return
            eid = int(m.group(1))
            with db._db_lock:
                conn.execute("DELETE FROM exams WHERE id=?", (eid,))
                conn.commit()
            self._send_json({"ok": True})
            return

        m = re.match(r"^/api/exams/(\d+)/schedule$", path)
        if m and method == "GET":
            user = self._require_auth(conn, ["editor", "admin"])
            if not user:
                return
            eid = int(m.group(1))
            cid = int(query.get("class_id") or 0)
            if not cid:
                self._send_error("class_id is required.", 400)
                return
            subjects = conn.execute(
                "SELECT * FROM subjects WHERE class_id=? ORDER BY sort_order, id", (cid,)
            ).fetchall()
            sched_map = {
                r["subject_id"]: dict(r)
                for r in conn.execute(
                    "SELECT * FROM exam_schedules WHERE exam_id=? AND class_id=?", (eid, cid)
                ).fetchall()
            }
            out = []
            for sub in subjects:
                sc = sched_map.get(sub["id"])
                out.append({
                    "subject_id": sub["id"],
                    "subject_name": sub["subject_name"],
                    "exam_date": sc["exam_date"] if sc else "",
                    "exam_time": sc["exam_time"] if sc else "09:30 AM - 12:30 PM",
                })
            self._send_json(out)
            return

        if m and method == "PUT":
            user = self._require_auth(conn, ["editor", "admin"])
            if not user:
                return
            eid = int(m.group(1))
            body = self._read_json()
            cid = int(body.get("class_id") or 0)
            items = body.get("items") or []
            if not cid:
                self._send_error("class_id is required.", 400)
                return
            with db._db_lock:
                conn.execute("DELETE FROM exam_schedules WHERE exam_id=? AND class_id=?", (eid, cid))
                for it in items:
                    conn.execute(
                        "INSERT INTO exam_schedules (exam_id, class_id, subject_id, exam_date, exam_time) VALUES (?,?,?,?,?)",
                        (eid, cid, int(it["subject_id"]), (it.get("exam_date") or "").strip(), (it.get("exam_time") or "09:30 AM - 12:30 PM").strip()),
                    )
                conn.commit()
            self._send_json({"ok": True})
            return

        # ---------- Hall Tickets (75% Term Fee Gate + Exception Requests) ----------
        if method == "GET" and path == "/api/hall-tickets":
            user = self._require_auth(conn, ["editor", "admin"])
            if not user:
                return
            eid = query.get("exam_id")
            if not eid or not eid.isdigit():
                self._send_error("Please select an exam.", 400)
                return
            exam = conn.execute("SELECT * FROM exams WHERE id=?", (int(eid),)).fetchone()
            if not exam:
                self._send_error("Exam not found.", 404)
                return
            term = int(exam["term"])
            cid = query.get("class_id")
            students = db.fetch_students_with_ledger(conn, "Active")
            if cid and cid.isdigit():
                students = [s for s in students if s["class_id"] == int(cid)]

            req_rows = conn.execute(
                "SELECT * FROM hall_ticket_requests WHERE exam_id=? ORDER BY id DESC", (exam["id"],)
            ).fetchall()
            latest_req = {}
            for r in req_rows:
                if r["student_id"] not in latest_req:
                    latest_req[r["student_id"]] = dict(r)

            items = []
            for s in students:
                term_due = float(s[f"term{term}_due"])
                term_paid = float(s[f"term{term}_paid"])
                term_disc = float(s[f"term{term}_discount"])
                term_rem = float(s[f"term{term}_remaining"])
                term_pct = float(s[f"term{term}_pct"])
                req = latest_req.get(s["id"])

                if s.get("concession_tuition") == 1 or term_due <= 0.009:
                    eligibility = "Eligible (Free Concession)"
                    can_print = True
                elif term_pct >= 75.0:
                    eligibility = "Eligible"
                    can_print = True
                elif req and req["status"] == "Approved":
                    eligibility = "Approved Exception"
                    can_print = True
                elif req and req["status"] == "Pending":
                    eligibility = "Request Pending"
                    can_print = False
                elif req and req["status"] == "Rejected":
                    eligibility = "Rejected"
                    can_print = False
                else:
                    eligibility = "Blocked (<75%)"
                    can_print = False

                items.append({
                    "student_id": s["id"],
                    "unique_code": s["unique_code"],
                    "admission_number": s.get("admission_number", ""),
                    "student_name": s["student_name"],
                    "parent_name": s["parent_name"],
                    "phone": s["phone"],
                    "class_id": s["class_id"],
                    "class_name": s["class_name"],
                    "term": term,
                    "term_due": term_due,
                    "term_paid": term_paid,
                    "term_discount": term_disc,
                    "term_remaining": term_rem,
                    "term_pct": term_pct,
                    "concession_tuition": s.get("concession_tuition", 0),
                    "eligibility": eligibility,
                    "can_print": can_print,
                    "request": req,
                })

            self._send_json({
                "exam": dict(exam),
                "active_term": int(db.get_setting(conn, "active_term", "1") or 1),
                "students": items,
            })
            return

        if method == "POST" and path == "/api/hall-tickets/request":
            user = self._require_auth(conn, ["editor", "admin"])
            if not user:
                return
            body = self._read_json()
            sid = int(body.get("student_id") or 0)
            eid = int(body.get("exam_id") or 0)
            reason = (body.get("reason") or "").strip()
            if not sid or not eid:
                self._send_error("Student and Exam are required.", 400)
                return
            if not reason:
                self._send_error("Please enter the parent's request / payment promise reason for the Principal.", 400)
                return
            exam = conn.execute("SELECT * FROM exams WHERE id=?", (eid,)).fetchone()
            if not exam:
                self._send_error("Exam not found.", 404)
                return
            term = int(exam["term"])
            stu = conn.execute(
                """
                SELECT s.*, c.name AS class_name, c.sort_order AS class_order,
                       c.term1_fee AS class_term1_fee, c.term2_fee AS class_term2_fee, c.term3_fee AS class_term3_fee,
                       b.route_name AS bus_route_name
                FROM students s
                JOIN classes c ON c.id = s.class_id
                LEFT JOIN bus_routes b ON b.id = s.bus_route_id
                WHERE s.id=?
                """,
                (sid,),
            ).fetchone()
            if not stu:
                self._send_error("Student not found.", 404)
                return
            year = db.get_setting(conn, "academic_year", "2026-27")
            ledger = db.compute_student_ledger_row(conn, stu, year)
            ts = db.now_iso()
            with db._db_lock:
                conn.execute(
                    "UPDATE hall_ticket_requests SET status='Rejected', admin_note='Replaced by newer request', decided_by=?, decided_at=? WHERE student_id=? AND exam_id=? AND status='Pending'",
                    (user["display_name"], ts, sid, eid),
                )
                cur = conn.execute(
                    """
                    INSERT INTO hall_ticket_requests
                    (student_id, exam_id, term, term_paid_pct, term_pending_amount, reason, status, requested_by, requested_at)
                    VALUES (?,?,?,?,?,?,'Pending',?,?)
                    """,
                    (sid, eid, term, float(ledger[f"term{term}_pct"]), float(ledger[f"term{term}_remaining"]), reason, user["display_name"], ts),
                )
                db.log_audit(conn, "REQUEST_HALL_TICKET", "hall_ticket", cur.lastrowid, f"{stu['unique_code']} / {exam['name']}",
                             None, {"term": term, "term_pct": ledger[f"term{term}_pct"]}, reason, user)
                _queue_row(conn, "hall_ticket_requests", cur.lastrowid, "INSERT")
                conn.commit()
            self._send_json({"ok": True, "id": cur.lastrowid}, 201)
            return

        if method == "GET" and path == "/api/hall-tickets/requests":
            user = self._require_auth(conn, ["admin", "editor"])
            if not user:
                return
            rows = conn.execute(
                """
                SELECT hr.*, s.unique_code, s.student_name, s.parent_name, s.phone,
                       c.name AS class_name, e.name AS exam_name
                FROM hall_ticket_requests hr
                JOIN students s ON s.id = hr.student_id
                JOIN classes c ON c.id = s.class_id
                JOIN exams e ON e.id = hr.exam_id
                ORDER BY CASE WHEN hr.status='Pending' THEN 0 ELSE 1 END, hr.id DESC
                """
            ).fetchall()
            self._send_json([dict(r) for r in rows])
            return

        m = re.match(r"^/api/hall-tickets/requests/(\d+)/decide$", path)
        if m and method == "POST":
            user = self._require_auth(conn, ["admin"])
            if not user:
                return
            rid = int(m.group(1))
            body = self._read_json()
            action = (body.get("action") or "").strip().lower()
            admin_note = (body.get("admin_note") or "").strip()
            if action not in ("approve", "reject"):
                self._send_error("Action must be 'approve' or 'reject'.", 400)
                return
            hr = conn.execute("SELECT * FROM hall_ticket_requests WHERE id=?", (rid,)).fetchone()
            if not hr:
                self._send_error("Hall ticket request not found.", 404)
                return
            new_status = "Approved" if action == "approve" else "Rejected"
            with db._db_lock:
                conn.execute(
                    "UPDATE hall_ticket_requests SET status=?, decided_by=?, decided_at=?, admin_note=? WHERE id=?",
                    (new_status, user["display_name"], db.now_iso(), admin_note, rid),
                )
                db.log_audit(conn, f"{action.upper()}_HALL_TICKET", "hall_ticket", rid, str(rid),
                             {"status": hr["status"]}, {"status": new_status}, admin_note or hr["reason"], user)
                _queue_row(conn, "hall_ticket_requests", rid, "UPDATE")
                conn.commit()
            self._send_json({"ok": True, "status": new_status})
            return

        if method == "GET" and path == "/api/hall-tickets/print-data":
            user = self._require_auth(conn, ["editor", "admin"])
            if not user:
                return
            eid = int(query.get("exam_id") or 0)
            cid = query.get("class_id")
            sid = query.get("student_id")
            exam = conn.execute("SELECT * FROM exams WHERE id=?", (eid,)).fetchone()
            if not exam:
                self._send_error("Exam not found.", 404)
                return
            exam_d = dict(exam)
            settings = db.get_all_settings(conn)
            tickets = _collect_eligible_hall_tickets(conn, exam_d, cid=cid, sid=sid)
            self._send_json({
                "exam": exam_d,
                "settings": settings,
                "tickets": tickets,
                "halltickets_dir": pdf_hallticket.get_halltickets_dir(settings),
            })
            return

        if method == "POST" and path == "/api/hall-tickets/save-pdf":
            user = self._require_auth(conn, ["editor", "admin"])
            if not user:
                return
            body = self._read_json()
            eid = int(body.get("exam_id") or 0)
            cid = body.get("class_id")
            sid = body.get("student_id")
            exam = conn.execute("SELECT * FROM exams WHERE id=?", (eid,)).fetchone()
            if not exam:
                self._send_error("Exam not found.", 404)
                return
            exam_d = dict(exam)
            settings = db.get_all_settings(conn)
            target_dir = pdf_hallticket.get_halltickets_dir(settings)
            tickets = _collect_eligible_hall_tickets(conn, exam_d, cid=cid, sid=sid)
            if not tickets:
                self._send_error("No eligible students found to generate Hall Ticket PDFs.", 400)
                return

            saved_files = []
            if sid and str(sid).isdigit():
                t = tickets[0]
                label = f"{t['class_name']} - {exam_d['name']} - {t['unique_code']}"
                fpath = pdf_hallticket.generate_hall_tickets_pdf([t], exam_d, settings, label, save_dir=target_dir)
                saved_files.append({"class_name": t["class_name"], "count": 1, "path": fpath, "filename": os.path.basename(fpath)})
            else:
                # Group separately by class so ALL 10th Class Hall Tickets save together in
                # "10th Class - <Exam Name>.pdf", 9th Class in "9th Class - <Exam Name>.pdf", etc.!
                by_class: dict[str, list[dict]] = {}
                for t in tickets:
                    by_class.setdefault(t["class_name"], []).append(t)
                for cname, cl_tickets in by_class.items():
                    label = f"{cname} - {exam_d['name']}"
                    fpath = pdf_hallticket.generate_hall_tickets_pdf(cl_tickets, exam_d, settings, label, save_dir=target_dir)
                    saved_files.append({"class_name": cname, "count": len(cl_tickets), "path": fpath, "filename": os.path.basename(fpath)})

            self._send_json({
                "ok": True,
                "folder": target_dir,
                "files": saved_files,
                "total_tickets": len(tickets),
            })
            return

        if method == "GET" and path == "/api/hall-tickets/download-pdf":
            user = self._require_auth(conn, ["editor", "admin"])
            if not user:
                return
            eid = int(query.get("exam_id") or 0)
            cid = query.get("class_id")
            sid = query.get("student_id")
            exam = conn.execute("SELECT * FROM exams WHERE id=?", (eid,)).fetchone()
            if not exam:
                self._send_error("Exam not found.", 404)
                return
            exam_d = dict(exam)
            settings = db.get_all_settings(conn)
            tickets = _collect_eligible_hall_tickets(conn, exam_d, cid=cid, sid=sid)
            if not tickets:
                self._send_error("No eligible students found.", 404)
                return
            if sid and str(sid).isdigit():
                label = f"{tickets[0]['class_name']} - {exam_d['name']} - {tickets[0]['unique_code']}"
            elif cid and str(cid).isdigit():
                label = f"{tickets[0]['class_name']} - {exam_d['name']}"
            else:
                label = f"All Classes - {exam_d['name']}"
            fpath = pdf_hallticket.generate_hall_tickets_pdf(tickets, exam_d, settings, label)
            self._send_file(fpath, content_type="application/pdf", download_name=os.path.basename(fpath))
            return

        if method == "GET" and path == "/api/storage/info":
            user = self._require_auth(conn)
            if not user:
                return
            settings = db.get_all_settings(conn)
            r_custom = (settings.get("receipts_save_dir") or "").strip()
            h_custom = (settings.get("halltickets_save_dir") or "").strip()
            r_dir = pdf_receipt.get_receipts_dir(settings)
            h_dir = pdf_hallticket.get_halltickets_dir(settings)
            r_count = len([f for f in os.listdir(r_dir) if f.lower().endswith(".pdf")]) if os.path.isdir(r_dir) else 0
            h_count = len([f for f in os.listdir(h_dir) if f.lower().endswith(".pdf")]) if os.path.isdir(h_dir) else 0
            self._send_json({
                "receipts_dir": r_dir,
                "receipts_is_custom": bool(r_custom),
                "receipts_pdf_count": r_count,
                "halltickets_dir": h_dir,
                "halltickets_is_custom": bool(h_custom),
                "halltickets_pdf_count": h_count,
            })
            return

        if method == "POST" and path == "/api/admin/settings/test-folder":
            user = self._require_auth(conn, ["admin"])
            if not user:
                return
            body = self._read_json()
            raw_path = (body.get("path") or "").strip()
            if not raw_path:
                self._send_error("Please enter a folder path first.", 400)
                return
            expanded = os.path.expanduser(raw_path)
            try:
                os.makedirs(expanded, exist_ok=True)
                probe = os.path.join(expanded, ".sk_write_test")
                with open(probe, "w") as f:
                    f.write("ok")
                os.remove(probe)
                self._send_json({"ok": True, "resolved_path": expanded})
            except Exception as e:
                self._send_error(f"Cannot write to folder '{expanded}': {e}", 400)
            return

        if method == "POST" and path == "/api/admin/promote":
            user = self._require_auth(conn, ["admin"])
            if not user:
                return
            body = self._read_json()
            if not body.get("confirm"):
                self._send_error("Confirmation required before promoting all students.", 400)
                return
            from_year = db.get_setting(conn, "academic_year", "2026-27")
            to_year = (body.get("new_academic_year") or _next_academic_year(from_year)).strip()
            if not to_year:
                self._send_error("Please enter the new academic year.", 400)
                return

            classes = conn.execute("SELECT * FROM classes ORDER BY sort_order ASC").fetchall()
            by_order = {c["sort_order"]: c for c in classes}
            by_id = {c["id"]: c for c in classes}
            max_order = max(by_order.keys())

            active_ledger = db.fetch_students_with_ledger(conn, "Active")
            ts = db.now_iso()
            promoted_cnt = 0
            graduated_cnt = 0

            with db._db_lock:
                for s in active_ledger:
                    conn.execute(
                        """
                        INSERT INTO student_history
                        (student_id, unique_code, academic_year, class_name, bus_route_name,
                         tuition_fee, transport_fee, total_discount, total_paid, closing_balance,
                         archived_reason, created_at)
                        VALUES (?,?,?,?,?,?,?,?,?,?, 'Annual Promotion', ?)
                        """,
                        (
                            s["id"], s["unique_code"], from_year, s["class_name"], s["bus_route_name"],
                            s["tuition_fee_annual"], s["transport_fee_annual"],
                            s["discount_given"], s["total_paid"], s["remaining_balance"], ts,
                        ),
                    )
                    curr_cls = by_id[s["class_id"]]
                    if curr_cls["sort_order"] >= max_order:
                        conn.execute(
                            "UPDATE students SET status='Graduated', updated_at=? WHERE id=?",
                            (ts, s["id"]),
                        )
                        graduated_cnt += 1
                    else:
                        next_cls = by_order[curr_cls["sort_order"] + 1]
                        conn.execute(
                            """
                            UPDATE students
                            SET class_id=?, academic_year=?, tuition_fee_annual=?, updated_at=?
                            WHERE id=?
                            """,
                            (next_cls["id"], to_year, float(next_cls["tuition_fee"]), ts, s["id"]),
                        )
                        promoted_cnt += 1

                db.set_setting(conn, "academic_year", to_year)
                conn.execute(
                    """
                    INSERT INTO promotions (from_year, to_year, promoted_count, graduated_count, performed_by, performed_at)
                    VALUES (?,?,?,?,?,?)
                    """,
                    (from_year, to_year, promoted_cnt, graduated_cnt, user["display_name"], ts),
                )
                db.log_audit(
                    conn, "PROMOTE_ALL_STUDENTS", "system", None, f"{from_year} -> {to_year}",
                    {"academic_year": from_year, "active_students": len(active_ledger)},
                    {"academic_year": to_year, "promoted": promoted_cnt, "graduated": graduated_cnt},
                    "Annual class upgrade", user
                )
                conn.commit()
            _trigger_backup()
            self._send_json({
                "ok": True,
                "from_year": from_year,
                "to_year": to_year,
                "promoted_count": promoted_cnt,
                "graduated_count": graduated_cnt,
            })
            return

        if method == "GET" and path == "/api/admin/audit-logs":
            user = self._require_auth(conn, ["admin"])
            if not user:
                return
            rows = conn.execute("SELECT * FROM audit_logs ORDER BY id DESC LIMIT 200").fetchall()
            self._send_json([dict(r) for r in rows])
            return

        if method == "GET" and path == "/api/admin/users":
            user = self._require_auth(conn, ["admin"])
            if not user:
                return
            rows = conn.execute(
                "SELECT id, username, display_name, role, active, created_at FROM users ORDER BY id ASC"
            ).fetchall()
            self._send_json([dict(r) for r in rows])
            return

        m = re.match(r"^/api/admin/users/(\d+)$", path)
        if m and method == "PUT":
            user = self._require_auth(conn, ["admin"])
            if not user:
                return
            uid = int(m.group(1))
            body = self._read_json()
            target = conn.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()
            if not target:
                self._send_error("User not found.", 404)
                return
            display_name = (body.get("display_name") or target["display_name"]).strip()
            new_pw = (body.get("password") or "").strip()
            with db._db_lock:
                if new_pw:
                    if len(new_pw) < 4:
                        self._send_error("Password must be at least 4 characters.", 400)
                        return
                    conn.execute(
                        "UPDATE users SET display_name=?, password_hash=? WHERE id=?",
                        (display_name, db.hash_password(new_pw), uid),
                    )
                else:
                    conn.execute("UPDATE users SET display_name=? WHERE id=?", (display_name, uid))
                db.log_audit(
                    conn, "UPDATE_USER", "user", uid, target["username"],
                    {"display_name": target["display_name"]},
                    {"display_name": display_name, "password_changed": bool(new_pw)},
                    "", user
                )
                conn.commit()
            self._send_json({"ok": True})
            return

        if method == "PUT" and path == "/api/admin/settings":
            user = self._require_auth(conn, ["admin"])
            if not user:
                return
            body = self._read_json()
            allowed = [
                "school_name", "school_subtitle", "school_address",
                "school_phone", "academic_year", "receipts_save_dir", "halltickets_save_dir",
            ]
            # Validate custom folders if supplied
            for fk in ("receipts_save_dir", "halltickets_save_dir"):
                val = (body.get(fk) or "").strip() if fk in body else ""
                if val:
                    exp = os.path.expanduser(val)
                    try:
                        os.makedirs(exp, exist_ok=True)
                    except Exception as e:
                        self._send_error(f"Could not create folder '{exp}': {e}", 400)
                        return
            with db._db_lock:
                for k in allowed:
                    if k in body and body[k] is not None:
                        db.set_setting(conn, k, str(body[k]).strip())
                db.log_audit(conn, "UPDATE_SETTINGS", "settings", None, "school", None, {k: body.get(k) for k in allowed if k in body}, "", user)
                conn.commit()
            _trigger_backup()
            self._send_json({"ok": True, "settings": db.get_all_settings(conn)})
            return

        # ---------- Cloud Sync Engine APIs ----------
        if method == "GET" and path == "/api/sync/status":
            user = self._require_auth(conn)
            if not user:
                return
            self._send_json(sync_engine.get_status(conn))
            return

        if method == "POST" and path == "/api/sync/now":
            user = self._require_auth(conn)
            if not user:
                return
            self._send_json(sync_engine.run_sync_once(force=True))
            return

        if method == "GET" and path == "/api/sync/queue":
            user = self._require_auth(conn, ["admin"])
            if not user:
                return
            rows = conn.execute(
                "SELECT id, table_name, record_id, operation, status, retry_count, last_error, next_retry_at, created_at, updated_at FROM sync_queue ORDER BY created_at DESC LIMIT 100"
            ).fetchall()
            self._send_json([dict(r) for r in rows])
            return

        if method == "PUT" and path == "/api/sync/config":
            user = self._require_auth(conn, ["admin"])
            if not user:
                return
            body = self._read_json()
            dsn = (body.get("cloud_database_url") or "").strip()
            with db._db_lock:
                db.set_setting(conn, "cloud_database_url", dsn)
                conn.commit()
            res = sync_engine.run_sync_once(force=True) if dsn else sync_engine.get_status(conn)
            self._send_json({"ok": True, **res})
            return

        # ---------- Excel Backup ----------
        if method == "GET" and path == "/api/backup/status":
            user = self._require_auth(conn)
            if not user:
                return
            exists = os.path.isfile(excel_backup.LATEST_BACKUP_PATH)
            size = os.path.getsize(excel_backup.LATEST_BACKUP_PATH) if exists else 0
            self._send_json({
                "exists": exists,
                "last_backup_at": db.get_setting(conn, "last_backup_at", ""),
                "size_bytes": size,
                "filename": os.path.basename(excel_backup.LATEST_BACKUP_PATH),
            })
            return

        if method == "POST" and path == "/api/backup/generate":
            user = self._require_auth(conn, ["accountant", "admin"])
            if not user:
                return
            info = _trigger_backup()
            if not info:
                self._send_error("Failed to generate Excel backup.", 500)
                return
            self._send_json({"ok": True, **info})
            return

        if method == "GET" and path == "/api/backup/download":
            user = self._require_auth(conn, ["accountant", "admin"])
            if not user:
                return
            if not os.path.isfile(excel_backup.LATEST_BACKUP_PATH):
                _trigger_backup()
            self._send_file(
                excel_backup.LATEST_BACKUP_PATH,
                content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                download_name=f"Viswashanthi_Fee_Backup_{db.today_str()}.xlsx",
            )
            return

        self._send_error(f"API endpoint not found: {method} {path}", 404)


def run(port: int = 8787):
    db.init_db()
    _seed_missing_receipt_pdfs()
    _trigger_backup()
    sync_engine.start_background_sync()
    server = ThreadingHTTPServer(("0.0.0.0", port), AppHandler)
    print(f"\n========================================================")
    print(f"  Viswashanthi High School — Fee Management Software")
    print(f"  Running at: http://localhost:{port}")
    print(f"  Database:   {db.DB_PATH}")
    print(f"  Backup:     {excel_backup.LATEST_BACKUP_PATH}")
    print(f"========================================================\n")
    if getattr(sys, "frozen", False):
        import threading, webbrowser
        threading.Timer(1.2, lambda: webbrowser.open(f"http://localhost:{port}")).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down cleanly...")
        server.server_close()


if __name__ == "__main__":
    p = int(os.environ.get("PORT", "8787"))
    if len(sys.argv) > 1 and sys.argv[1].isdigit():
        p = int(sys.argv[1])
    run(p)
