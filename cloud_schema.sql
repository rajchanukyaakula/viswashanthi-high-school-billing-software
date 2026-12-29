-- =========================================================================
-- Viswashanthi High School — Cloud PostgreSQL Schema (Neon / Supabase)
-- Offline-First Sync Target Schema (UUID Primary Keys + Idempotent Upserts)
-- =========================================================================

CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    sync_status TEXT NOT NULL DEFAULT 'SYNCED'
);

CREATE TABLE IF NOT EXISTS users (
    id UUID PRIMARY KEY,
    username TEXT NOT NULL UNIQUE,
    display_name TEXT NOT NULL,
    role TEXT NOT NULL CHECK(role IN ('admin','editor','accountant')),
    receipt_prefix TEXT NOT NULL DEFAULT 'SK',
    password_hash TEXT NOT NULL,
    active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    sync_status TEXT NOT NULL DEFAULT 'SYNCED'
);

CREATE TABLE IF NOT EXISTS classes (
    id UUID PRIMARY KEY,
    sort_order INTEGER NOT NULL UNIQUE,
    name TEXT NOT NULL UNIQUE,
    tuition_fee NUMERIC(12,2) NOT NULL DEFAULT 0,
    term1_fee NUMERIC(12,2) NOT NULL DEFAULT 0,
    term2_fee NUMERIC(12,2) NOT NULL DEFAULT 0,
    term3_fee NUMERIC(12,2) NOT NULL DEFAULT 0,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    sync_status TEXT NOT NULL DEFAULT 'SYNCED'
);

CREATE TABLE IF NOT EXISTS bus_routes (
    id UUID PRIMARY KEY,
    route_name TEXT NOT NULL UNIQUE,
    annual_fee NUMERIC(12,2) NOT NULL DEFAULT 0,
    active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    sync_status TEXT NOT NULL DEFAULT 'SYNCED'
);

CREATE TABLE IF NOT EXISTS students (
    id UUID PRIMARY KEY,
    unique_code TEXT NOT NULL UNIQUE,
    student_name TEXT NOT NULL,
    parent_name TEXT NOT NULL,
    class_id UUID REFERENCES classes(id),
    class_name TEXT NOT NULL DEFAULT '',
    phone TEXT NOT NULL,
    bus_route_id UUID REFERENCES bus_routes(id) ON DELETE SET NULL,
    bus_route_name TEXT NOT NULL DEFAULT 'None',
    status TEXT NOT NULL DEFAULT 'Active',
    exit_type TEXT NOT NULL DEFAULT '',
    academic_year TEXT NOT NULL,
    tuition_fee_annual NUMERIC(12,2) NOT NULL DEFAULT 0,
    transport_fee_annual NUMERIC(12,2) NOT NULL DEFAULT 0,
    aadhar_number TEXT NOT NULL DEFAULT '',
    admission_number TEXT NOT NULL DEFAULT '',
    concession_tuition INTEGER NOT NULL DEFAULT 0,
    concession_transport INTEGER NOT NULL DEFAULT 0,
    concession_reason TEXT NOT NULL DEFAULT '',
    concession_status TEXT NOT NULL DEFAULT 'None',
    follow_up_remarks TEXT NOT NULL DEFAULT '',
    follow_up_updated_at TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    removed_at TEXT,
    sync_status TEXT NOT NULL DEFAULT 'SYNCED'
);

CREATE TABLE IF NOT EXISTS fee_payments (
    id UUID PRIMARY KEY,
    receipt_no TEXT NOT NULL UNIQUE,
    student_id UUID REFERENCES students(id),
    student_code TEXT NOT NULL,
    student_name TEXT NOT NULL,
    parent_name TEXT NOT NULL,
    class_name TEXT NOT NULL,
    bus_route_name TEXT NOT NULL DEFAULT 'None',
    academic_year TEXT NOT NULL,
    payment_date TEXT NOT NULL,
    payment_time TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    fee_type TEXT NOT NULL,
    tuition_paid NUMERIC(12,2) NOT NULL DEFAULT 0,
    transport_paid NUMERIC(12,2) NOT NULL DEFAULT 0,
    amount_paid NUMERIC(12,2) NOT NULL DEFAULT 0,
    discount_amount NUMERIC(12,2) NOT NULL DEFAULT 0,
    discount_reason TEXT NOT NULL DEFAULT '',
    payment_mode TEXT NOT NULL,
    payment_reference TEXT NOT NULL DEFAULT '',
    period_label TEXT NOT NULL DEFAULT '',
    collected_by_username TEXT NOT NULL,
    collected_by_name TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'Active',
    modified_by TEXT,
    modified_at TEXT,
    modify_note TEXT,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    sync_status TEXT NOT NULL DEFAULT 'SYNCED'
);

CREATE TABLE IF NOT EXISTS follow_up_remarks (
    id UUID PRIMARY KEY,
    student_id UUID REFERENCES students(id),
    student_code TEXT NOT NULL,
    remarks TEXT NOT NULL DEFAULT '',
    updated_by TEXT NOT NULL DEFAULT '',
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    sync_status TEXT NOT NULL DEFAULT 'SYNCED'
);

CREATE TABLE IF NOT EXISTS concession_requests (
    id UUID PRIMARY KEY,
    student_id UUID REFERENCES students(id),
    student_code TEXT NOT NULL DEFAULT '',
    request_tuition INTEGER NOT NULL DEFAULT 0,
    request_transport INTEGER NOT NULL DEFAULT 0,
    reason TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'Pending',
    requested_by TEXT NOT NULL,
    requested_at TEXT NOT NULL,
    decided_by TEXT,
    decided_at TEXT,
    admin_note TEXT NOT NULL DEFAULT '',
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    sync_status TEXT NOT NULL DEFAULT 'SYNCED'
);

CREATE TABLE IF NOT EXISTS subjects (
    id UUID PRIMARY KEY,
    class_id UUID REFERENCES classes(id) ON DELETE CASCADE,
    class_name TEXT NOT NULL DEFAULT '',
    subject_name TEXT NOT NULL,
    sort_order INTEGER NOT NULL DEFAULT 1,
    is_deleted BOOLEAN NOT NULL DEFAULT FALSE,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    sync_status TEXT NOT NULL DEFAULT 'SYNCED'
);

CREATE TABLE IF NOT EXISTS exams (
    id UUID PRIMARY KEY,
    name TEXT NOT NULL,
    term INTEGER NOT NULL CHECK(term IN (1,2,3)),
    academic_year TEXT NOT NULL,
    start_date TEXT NOT NULL DEFAULT '',
    created_by TEXT NOT NULL,
    created_at TEXT NOT NULL,
    is_deleted BOOLEAN NOT NULL DEFAULT FALSE,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    sync_status TEXT NOT NULL DEFAULT 'SYNCED'
);

CREATE TABLE IF NOT EXISTS hall_ticket_requests (
    id UUID PRIMARY KEY,
    student_id UUID REFERENCES students(id),
    student_code TEXT NOT NULL DEFAULT '',
    exam_id UUID REFERENCES exams(id) ON DELETE CASCADE,
    term INTEGER NOT NULL,
    term_paid_pct NUMERIC(6,2) NOT NULL DEFAULT 0,
    term_pending_amount NUMERIC(12,2) NOT NULL DEFAULT 0,
    reason TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'Pending',
    requested_by TEXT NOT NULL,
    requested_at TEXT NOT NULL,
    decided_by TEXT,
    decided_at TEXT,
    admin_note TEXT NOT NULL DEFAULT '',
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    sync_status TEXT NOT NULL DEFAULT 'SYNCED'
);

CREATE TABLE IF NOT EXISTS audit_logs (
    id UUID PRIMARY KEY,
    action TEXT NOT NULL,
    entity_type TEXT NOT NULL,
    entity_ref TEXT,
    old_value TEXT,
    new_value TEXT,
    reason TEXT,
    performed_by TEXT NOT NULL,
    performed_role TEXT NOT NULL,
    performed_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    sync_status TEXT NOT NULL DEFAULT 'SYNCED'
);

-- Indexes for fast incremental delta pulls
CREATE INDEX IF NOT EXISTS idx_pg_students_updated ON students(updated_at);
CREATE INDEX IF NOT EXISTS idx_pg_payments_updated ON fee_payments(updated_at);
CREATE INDEX IF NOT EXISTS idx_pg_payments_receipt ON fee_payments(receipt_no);
CREATE INDEX IF NOT EXISTS idx_pg_remarks_updated ON follow_up_remarks(updated_at);
CREATE INDEX IF NOT EXISTS idx_pg_concessions_updated ON concession_requests(updated_at);
CREATE INDEX IF NOT EXISTS idx_pg_ht_requests_updated ON hall_ticket_requests(updated_at);
CREATE INDEX IF NOT EXISTS idx_pg_audit_updated ON audit_logs(updated_at);
