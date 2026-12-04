import os
import resend
import threading
import time
import uuid
import json
from datetime import datetime, date, timedelta
from functools import wraps
from io import BytesIO
from extensions import db, migrate

from flask import (
    Flask, render_template, request, redirect, url_for,
    flash, session, jsonify, abort, send_file
)
from flask_login import (
    LoginManager, login_user, logout_user,
    login_required, current_user
)
from dotenv import load_dotenv

from extensions import db
from models import User, Rule, Audit, Notification, MailLog, NCR, FiveSAudit, GembaCheckSheet
from sqlalchemy import case





basedir = os.path.abspath(os.path.dirname(__file__))

# Ensure the directory holding the SQLite file exists so the database can
# be created on first deploy (gunicorn/WSGI imports the app, it does not
# run `python app.py`).
db_path = os.path.join(basedir, 'instance', 'database.db')
os.makedirs(os.path.dirname(db_path), exist_ok=True)


load_dotenv()

app = Flask(__name__)

database_url = os.getenv("DATABASE_URL")

if not database_url:
    raise RuntimeError("DATABASE_URL is not configured")

if database_url.startswith("postgres://"):
    database_url = database_url.replace(
        "postgres://",
        "postgresql://",
        1
    )

app.config["SQLALCHEMY_DATABASE_URI"] = database_url

app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False

app.config["SQLALCHEMY_ENGINE_OPTIONS"] = {
    "pool_pre_ping": True,
    "pool_recycle": 300,
    "pool_size": 5,
    "max_overflow": 2
}

app.config['SECRET_KEY'] = os.getenv('SECRET_KEY', 'dev-secret-key-change-in-production')
app.config['UPLOAD_FOLDER'] = os.path.join('static', 'uploads')
app.config['MAX_CONTENT_LENGTH'] = 16 * 1024 * 1024
app.config['PERMANENT_SESSION_LIFETIME'] = timedelta(minutes=30)
app.config['REMEMBER_COOKIE_DURATION'] = timedelta(hours=12)

IDLE_TIMEOUT_SECONDS = 30 * 60

os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)

ALLOWED_EXTENSIONS = {'png', 'jpg', 'jpeg', 'gif', 'webp'}
ALLOWED_RULE_EXTENSIONS = {'csv', 'json', 'txt'}
ALLOWED_ATTACHMENT_EXTENSIONS = {'pdf', 'docx', 'doc', 'txt', 'csv', 'json', 'png', 'jpg', 'jpeg', 'gif', 'webp'}

PLANTS = ['Plant 1', 'Plant 2', 'Plant 3']

# Zone names can be replaced here once the final list is confirmed.
ZONES = [f'Zone {i}' for i in range(1, 21)]

# Zonal leader names can be replaced here once the final list is confirmed.
ZONAL_LEADERS = [
    'Mr. Jigar Paramar',
    'Mr. Srikanth S',
    'Mr. Vishwanath shetty',
    'Mr. Jinesh.R',
    'Mr. Vijaymoorthy',
    'Mr. Pavankumar',
    'Mr. Avinash P',
    'Mr. Ajay & Mr. Reguram',
    'Mr. Ajay & Mr. Darmachari',
    'Mr. Sethuraman',
    'Mr. Surendra',
    'Mr. Rajendra',
]

STATUS_OPTIONS = ['open', 'closed']

AUDIT_TYPES = ['5S Audit', 'HOD Audit']


# 5S audit check sheet - identical format for every zone/section.
FIVE_S_CHECKLIST = [
    (
        '1. Sort (Seiri) - Remove Unnecessary Items',
        [
            ('1-1-1', 'Red Tagging/Scrap tag', 'No unnecessary items are left or stored in the workplace.'),
            ('1-1-2', 'Workstation Clearance', 'Are only the tools/materials necessary for the current job present at the machine?'),
            ('1-1-3', 'Floor Clutter', 'Are the areas around machines free from unnecessary items, old machinery parts, toolings or excess raw material?'),
            ('1-1-4', 'Document Control', 'Are old, revised, or non-essential production drawings, inspection reports, work instructions, checklists removed?'),
        ],
    ),
    (
        '2. Set in Order (Seiton) - Organize and Arrange',
        [
            ('2-1-1', 'Tool Organization', 'Are required toolings, instruments, wheels or wheel packs stored in labeled containers/racks or shadow boards at the point of use?'),
            ('2-1-2', 'Workstation Layout', 'Are tools arranged in order of use to minimize operator motion?'),
            ('2-1-3', 'Material Flow', 'Are raw materials, work-in-progress (WIP), and finished tools clearly segregated and labelled to avoid mixing?'),
            ('2-1-4', 'Safety Accessibility', 'Are fire extinguishers, first-aid kits, and electrical panels easily accessible and not blocked by tooling or materials?'),
            ('2-1-5', 'Floor Markings', 'Are aisles, walkways, and hazard zones clearly marked and respected?'),
        ],
    ),
    (
        '3. Shine (Seiso) - Clean and Inspect',
        [
            ('3-1-1', 'Machine & racks Cleanliness', 'Are all machines free of excess oil, swarf (metal shavings), and coolant buildup? Are racks, cabinets and shelves kept clean. Stored items, materials & products are kept clean'),
            ('3-1-2', 'Cleaning Responsibilities', 'Is it clear who is responsible for cleaning each machine, workstation, and shared area?'),
            ('3-1-3', 'Hazardous Materials', 'Are coolants, oils, and solvents stored properly and free from leaks?'),
            ('3-1-4', 'Lighting and Visibility', 'Are light fixtures clean and working, ensuring adequate light for inspection?'),
            ('3-1-5', 'Inspection Routine', 'Are daily cleaning routines combined with maintenance inspections to identify leaks, wear, or damaged parts?'),
        ],
    ),
    (
        '4. Standardize (Seiketsu) - Create Standards',
        [
            ('4-1-1', 'SOP Visibility', 'Are standard operating procedures, including cleaning schedules, posted at workstations?'),
            ('4-1-2', 'Visual Controls', 'Are color-coding systems for tools or materials consistently applied?'),
            ('4-1-3', 'Audit Frequency', 'Are regular 5S audits (Daily/weekly/monthly) scheduled and performed?'),
            ('4-1-4', 'Measurement Tools', 'Are precision instruments (calipers, micrometers) stored according to a defined, protected standard?'),
        ],
    ),
    (
        '5. Sustain (Shitsuke) - Maintain and Improve',
        [
            ('5-1-1', 'Training', 'Are all employees trained on 5S procedures and understand their responsibilities?'),
            ('5-1-2', 'Follow-up on Audits', 'Are the actions identified in the previous audit completed?'),
            ('5-1-3', 'Employee Participation', 'Do employees participate in improvement ideas for their own workstations?'),
            ('5-1-4', 'Culture', 'Is 5S treated as a daily habit rather than just an audit activity?'),
        ],
    ),
    (
        '6. Safety (6th S) - Often Integrated',
        [
            ('6-1-1', 'PPE Compliance', 'Are operators wearing proper PPE (safety glasses, hearing protection, gloves, mask) when handling tools and coolant?'),
            ('6-1-2', 'Machine Guards', 'Are all guards and safety devices on grinding/cutting machines in place and functional?'),
            ('6-1-3', 'Chemical Safety', 'Are MSDS (Material Safety Data Sheets) readily available for cutting oils and chemicals?'),
        ],
    ),
]

SCORING_SYSTEM = [
    ('5', 'Excellent', 'Fully compliant, standard achieved.'),
    ('4', 'Good', 'Minor issues present.'),
    ('3', 'Average', 'Significant inconsistencies.'),
    ('2', 'Poor', 'Major gaps, non-compliant.'),
    ('1', 'Very Poor', 'No adherence.'),
]


def allowed_file(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS


def allowed_rule_file(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_RULE_EXTENSIONS


def save_upload(file_storage):
    if not file_storage or file_storage.filename == '':
        return None
    if not allowed_file(file_storage.filename):
        return None
    ext = file_storage.filename.rsplit('.', 1)[1].lower()
    filename = f"{uuid.uuid4().hex}.{ext}"
    file_storage.save(os.path.join(app.config['UPLOAD_FOLDER'], filename))
    return filename


def save_rule_upload(file_storage):
    if not file_storage or file_storage.filename == '':
        return None
    if not allowed_rule_file(file_storage.filename):
        return None
    ext = file_storage.filename.rsplit('.', 1)[1].lower()
    filename = f"{uuid.uuid4().hex}.{ext}"
    file_storage.save(os.path.join(app.config['UPLOAD_FOLDER'], filename))
    return filename


def allowed_attachment_file(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_ATTACHMENT_EXTENSIONS


def save_attachment(file_storage):
    if not file_storage or file_storage.filename == '':
        return None
    if not allowed_attachment_file(file_storage.filename):
        return None
    ext = file_storage.filename.rsplit('.', 1)[1].lower()
    filename = f"{uuid.uuid4().hex}.{ext}"
    file_storage.save(os.path.join(app.config['UPLOAD_FOLDER'], filename))
    return filename


def parse_date(value):
    if not value:
        return None
    for fmt in ('%d-%m-%Y', '%Y-%m-%d'):
        try:
            return datetime.strptime(value, fmt).date()
        except (ValueError, TypeError):
            continue
    return None


db.init_app(app)
migrate.init_app(app, db)

login_manager = LoginManager()
login_manager.init_app(app)
login_manager.login_view = 'login'
login_manager.login_message = 'Please log in to access this page.'
login_manager.login_message_category = 'warning'


@login_manager.user_loader
def load_user(user_id):
    return db.session.get(User, int(user_id))


@app.after_request
def set_security_headers(response):
    if response.headers.get('Content-Type', '').startswith('text/html'):
        response.headers['Cache-Control'] = 'no-cache, no-store, must-revalidate'
        response.headers['Pragma'] = 'no-cache'
        response.headers['Expires'] = '0'
    return response


def send_email(to_email, subject, body_text, body_html=None):
    resend_api_key = os.getenv('RESEND_API_KEY', '').strip()
    from_email = os.getenv('RESEND_FROM_EMAIL', 'onboarding@resend.dev').strip()

    log_entry = MailLog(
        recipient=to_email,
        subject=subject,
        body=body_text,
        status='failed',
        error=None,
    )

    if not resend_api_key:
        error_msg = 'RESEND_API_KEY not configured in .env'
        log_entry.error = error_msg
        db.session.add(log_entry)
        db.session.commit()
        print(f"[EMAIL LOGGED] To: {to_email} | Subject: {subject}")
        print(f"  Body: {body_text}")
        return False, error_msg

    try:
        import resend
        resend.api_key = resend_api_key
        params = {
            "from": from_email,
            "to": [to_email],
            "subject": subject,
            "text": body_text,
        }
        if body_html:
            params["html"] = body_html
        resend.Emails.send(params)
        log_entry.status = 'sent'
        db.session.add(log_entry)
        db.session.commit()
        print(f"[EMAIL SENT] To: {to_email} | Subject: {subject}")
        return True, None
    except Exception as e:
        error_msg = str(e)
        log_entry.error = error_msg
        db.session.add(log_entry)
        db.session.commit()
        print(f"[EMAIL FAILED] {error_msg}")
        return False, error_msg


NOTIFICATION_REMINDER_DAYS = int(os.getenv('NOTIFICATION_REMINDER_DAYS', '6'))
REMINDER_CHECK_INTERVAL = int(os.getenv('NOTIFICATION_REMINDER_INTERVAL_SECONDS', '300'))
_scheduler_started = False


def send_due_notification_reminders():
    """Send one reminder email for each notification that is still open (not
    acknowledged) and was created at least NOTIFICATION_REMINDER_DAYS ago.
    Each notification is reminded only once, stamped via reminder_sent_at, and
    only the responsible_email on record receives it."""
    with app.app_context():
        cutoff = datetime.utcnow() - timedelta(days=NOTIFICATION_REMINDER_DAYS)
        due = (Notification.query
               .filter(Notification.acknowledged.is_(False),
                       Notification.reminder_sent_at.is_(None),
                       Notification.created_at <= cutoff)
               .all())
        for notification in due:
            audit = db.session.get(Audit, notification.audit_id)
            if not audit:
                notification.reminder_sent_at = datetime.utcnow()
                db.session.commit()
                continue
            subject = f"[Reminder] Overdue: {notification.subject}"
            created_str = notification.created_at.strftime('%Y-%m-%d %H:%M:%S')
            body_text = (
                f"REMINDER: This notification is still OPEN and overdue "
                f"(opened {NOTIFICATION_REMINDER_DAYS} day(s) ago).\n\n"
                f"Subject: {notification.subject}\n"
                f"Responsible HOD: {audit.responsible_hod}\n"
                f"Responsible Email: {notification.responsible_email}\n"
                f"Created: {created_str}\n"
                f"Audit Status: {audit.status}\n\n"
                f"Details:\n{notification.message}\n\n"
                "Please take immediate action and acknowledge this notification once resolved."
            )
            body_html = (
                f"<h3>REMINDER: {notification.subject}</h3>"
                f"<p>This notification is still <strong>OPEN</strong> and overdue "
                f"(opened {NOTIFICATION_REMINDER_DAYS} day(s) ago).</p>"
                f"<p><strong>Responsible HOD:</strong> {audit.responsible_hod}<br>"
                f"<strong>Email:</strong> {notification.responsible_email}<br>"
                f"<strong>Created:</strong> {created_str}<br>"
                f"<strong>Audit Status:</strong> {audit.status}</p>"
                f"<p>{notification.message.replace(chr(10), '<br>')}</p>"
                f"<p>Please take immediate action and acknowledge this notification once resolved.</p>"
            )
            sent, error_msg = send_email(notification.responsible_email, subject, body_text, body_html)
            if sent:
                notification.reminder_sent_at = datetime.utcnow()
                db.session.commit()
            status = 'sent' if sent else f'failed: {error_msg}'
            print(f"[REMINDER] notification#{notification.id} -> {notification.responsible_email} ({status})")


def _notification_loop():
    while True:
        try:
            send_due_notification_reminders()
        except Exception as e:
            print(f"[REMINDER] check failed: {e}")
        time.sleep(REMINDER_CHECK_INTERVAL)


def _start_notification_reminder_scheduler():
    global _scheduler_started
    if _scheduler_started:
        return
    _scheduler_started = True
    threading.Thread(target=_notification_loop, daemon=True).start()


def normalize_choice(value, options):
    import re

    value = (value or '').strip()
    if value in options:
        return value
    match = re.fullmatch(r'([A-Za-z ]*?)(\d+)', value)
    if match:
        candidate = f"{match.group(1).strip()} {int(match.group(2))}"
        if candidate in options:
            return candidate
    return value


def run_migrations():
    from sqlalchemy import inspect, text

    inspector = inspect(db.engine)
    if 'audit' not in inspector.get_table_names():
        return

    columns = {c['name'] for c in inspector.get_columns('audit')}
    if 'zone' not in columns:
        with db.engine.begin() as conn:
            conn.execute(text("ALTER TABLE audit ADD COLUMN zone VARCHAR(100) DEFAULT ''"))
        print('[OK] Migration: added audit.zone column')

    legacy_zone_columns = [f'zone{i}' for i in range(1, 21) if f'zone{i}' in columns]
    if legacy_zone_columns:
        coalesce_expr = "COALESCE(" + ", ".join("NULLIF(%s, '')" % c for c in legacy_zone_columns) + ")"
        with db.engine.begin() as conn:
            conn.execute(text(
                f"UPDATE audit SET zone = {coalesce_expr} "
                f"WHERE COALESCE(NULLIF(zone, ''), '') = ''"
            ))
        print(f"[OK] Migration: backfilled audit.zone from {legacy_zone_columns}")

    with db.session.begin():
        for audit in Audit.query.all():
            zone = normalize_choice(audit.zone, ZONES)
            if zone != audit.zone and zone in ZONES:
                audit.zone = zone
            plant = normalize_choice(audit.plant, PLANTS)
            if plant != audit.plant and plant in PLANTS:
                audit.plant = plant
            leader = normalize_choice(audit.zonal_leader, ZONAL_LEADERS)
            if leader != audit.zonal_leader and leader in ZONAL_LEADERS:
                audit.zonal_leader = leader

    if 'notification' in inspector.get_table_names():
        notif_cols = {c['name'] for c in inspector.get_columns('notification')}
        if 'reminder_sent_at' not in notif_cols:
            with db.engine.begin() as conn:
                conn.execute(text("ALTER TABLE notification ADD COLUMN reminder_sent_at DATETIME"))
            print('[OK] Migration: added notification.reminder_sent_at column')

    if 'rule' in inspector.get_table_names():
        rule_cols = {c['name'] for c in inspector.get_columns('rule')}
        if 'file_attachment' not in rule_cols:
            with db.engine.begin() as conn:
                conn.execute(text("ALTER TABLE rule ADD COLUMN file_attachment VARCHAR(200)"))
            print('[OK] Migration: added rule.file_attachment column')

    # NCR form extended columns migration
    if 'ncr' in inspector.get_table_names():
        ncr_cols = {c['name'] for c in inspector.get_columns('ncr')}
        ncr_columns = {
            'date_of_release': 'DATE',
            'prepared_by': 'VARCHAR(100)',
            'verified_by': 'VARCHAR(100)',
            'quality_prepared_by': 'VARCHAR(100)',
            'quality_verified_by': 'VARCHAR(100)',
            'production_prepared_by': 'VARCHAR(100)',
            'production_verified_by': 'VARCHAR(100)',
            'quality_head': 'VARCHAR(100)',
            'plant_head': 'VARCHAR(100)',
            'occurrence_department': 'VARCHAR(100)',
            'nature_of_defect': 'TEXT',
            'defective_parameter': 'VARCHAR(200)',
            'decision_processing': 'VARCHAR(50)',
            'problem_identified_by': 'VARCHAR(100)',
            'cause_man': 'VARCHAR(200)',
            'cause_machine': 'VARCHAR(200)',
            'cause_method': 'VARCHAR(200)',
            'cause_material': 'VARCHAR(200)',
            'cause_tooling': 'VARCHAR(200)',
            'immediate_action': 'TEXT',
            'immediate_responsibility': 'VARCHAR(100)',
            'immediate_target_date': 'DATE',
            'immediate_status': 'VARCHAR(50)',
            'essential_countermeasure': 'TEXT',
            'essential_responsibility': 'VARCHAR(100)',
            'essential_target_date': 'DATE',
            'essential_status': 'VARCHAR(50)',
            'preventive_action': 'TEXT',
            'preventive_responsibility': 'VARCHAR(100)',
            'preventive_target_date': 'DATE',
            'preventive_status': 'VARCHAR(50)',
            'final_result_decision': 'VARCHAR(10)',
            'operator_commitment': 'VARCHAR(200)',
            'operator_signature': 'VARCHAR(200)',
            'trainer_signature': 'VARCHAR(200)',
            'quality_verification_status': 'VARCHAR(50)',
            'quality_verified_by': 'VARCHAR(100)',
            'quality_verification_date': 'DATE',
            'quality_signature': 'VARCHAR(200)',
            # Decision responsible
            'decision_date': 'DATE',
            'decision_responsible': 'VARCHAR(100)',
            'decision_signature': 'VARCHAR(200)',
            # Cause check / manager columns
            'check_man': 'VARCHAR(200)',
            'check_machine': 'VARCHAR(200)',
            'check_method': 'VARCHAR(200)',
            'check_material': 'VARCHAR(200)',
            'check_tooling': 'VARCHAR(200)',
            'dept_manager_man': 'VARCHAR(200)',
            'dept_manager_machine': 'VARCHAR(200)',
            'dept_manager_method': 'VARCHAR(200)',
            'dept_manager_material': 'VARCHAR(200)',
            'dept_manager_tooling': 'VARCHAR(200)',
            'prod_manager_man': 'VARCHAR(200)',
            'prod_manager_machine': 'VARCHAR(200)',
            'prod_manager_method': 'VARCHAR(200)',
            'prod_manager_material': 'VARCHAR(200)',
            'prod_manager_tooling': 'VARCHAR(200)',
            # History
            'history_work_date': 'DATE',
            'history_machine_no': 'VARCHAR(100)',
            'history_worker': 'VARCHAR(100)',
            # Basic rules compliance
            'rule_setup': 'VARCHAR(20)',
            'rule_initial': 'VARCHAR(20)',
            'rule_double': 'VARCHAR(20)',
            'rule_self': 'VARCHAR(20)',
            # Problem identified by
            'problem_identified_process': 'VARCHAR(20)',
            'problem_identified_inspection': 'VARCHAR(20)',
            'problem_identified_inprocess': 'VARCHAR(20)',
            'problem_identified_final': 'VARCHAR(20)',
            'problem_identified_self': 'VARCHAR(20)',
            'confirm_operator': 'VARCHAR(20)',
            'confirm_inspector': 'VARCHAR(20)',
            'self_inspection_executed': 'VARCHAR(20)',
            'self_inspection_not_executed': 'VARCHAR(20)',
            # Approval workflow columns
            'approval_status': 'VARCHAR(40)',
            # Step 1: QE raises NCR
            'qe_raised_by': 'VARCHAR(100)',
            'qe_raised_date': 'DATE',
            # Step 2: Investigation by Production/Main/Technician
            'investigation_by': 'VARCHAR(100)',
            'investigation_email': 'VARCHAR(120)',
            'investigation_date': 'DATE',
            'investigation_signature': 'VARCHAR(200)',
            'investigation_method': 'VARCHAR(100)',
            'investigation_root_cause': 'TEXT',
            'investigation_corrective_action': 'TEXT',
            'investigation_preventive_action': 'TEXT',
            # Step 3: Production Head Review
            'prod_head_approver_name': 'VARCHAR(100)',
            'prod_head_approver_date': 'DATE',
            'prod_head_approver_signature': 'VARCHAR(200)',
            'prod_head_comments': 'TEXT',
            'prod_head_decision': 'VARCHAR(20)',
            # Step 4: Quality Team Verification
            'quality_verify_by': 'VARCHAR(100)',
            'quality_verify_date': 'DATE',
            'quality_verify_signature': 'VARCHAR(200)',
            'quality_verify_comments': 'TEXT',
            'quality_verify_decision': 'VARCHAR(20)',
            # Step 5: Quality Head Review
            'qh_approver_name': 'VARCHAR(100)',
            'qh_approver_date': 'DATE',
            'qh_approver_signature': 'VARCHAR(200)',
            'qh_comments': 'TEXT',
            'qh_decision': 'VARCHAR(20)',
            # Step 6: Plant Head Final Approval
            'ph_approver_name': 'VARCHAR(100)',
            'ph_approver_date': 'DATE',
            'ph_approver_signature': 'VARCHAR(200)',
            'ph_comments': 'TEXT',
            'ph_decision': 'VARCHAR(20)',
        }
        for col, coltype in ncr_columns.items():
            if col not in ncr_cols:
                with db.engine.begin() as conn:
                    conn.execute(text(f'ALTER TABLE ncr ADD COLUMN {col} {coltype}'))
                print(f'[OK] Migration: added ncr.{col} column')

        # Fix columns that were created as JSON/JSONB/BOOLEAN but should be plain
        # text/varchar. The form stores plain choice/text strings, but an older schema
        # created these as JSON/boolean, causing "invalid input syntax" errors.
        json_to_text = {
            'decision_processing': 'VARCHAR(50)',
            'problem_identified_by': 'VARCHAR(100)',
            'essential_countermeasure': 'TEXT',
            'preventive_action': 'TEXT',
            'quality_verification': 'TEXT',
            'four_m_analysis': 'TEXT',
            'history_verification': 'TEXT',
            'containment_action': 'TEXT',
            'final_commitment': 'TEXT',
            'approvals': 'TEXT',
            'self_inspection_executed': 'VARCHAR(20)',
            'self_inspection_not_executed': 'VARCHAR(20)',
            'set_up': 'VARCHAR(20)',
            'initial_inspection': 'VARCHAR(20)',
            'double_check': 'VARCHAR(20)',
            'self_inspection': 'VARCHAR(20)',
        }
        for col, coltype in json_to_text.items():
            if col in ncr_cols:
                with db.engine.begin() as conn:
                    conn.execute(text(
                        f'ALTER TABLE ncr ALTER COLUMN {col} TYPE {coltype} USING {col}::text'
                    ))
                print(f'[OK] Migration: converted ncr.{col} to {coltype}')

        # Legacy NOT NULL columns (from an older schema) that the current model/form
        # does not populate. Give them defaults so inserts without them succeed.
        legacy_defaults = {
            'workflow_status': "'draft'",
        }
        for col, default in legacy_defaults.items():
            if col in ncr_cols:
                with db.engine.begin() as conn:
                    conn.execute(text(
                        f'ALTER TABLE ncr ALTER COLUMN {col} SET DEFAULT {default}'
                    ))
                print(f'[OK] Migration: set default for ncr.{col}')

        # Fix existing records: approved NCRs should have status='closed'
        with db.engine.begin() as conn:
            conn.execute(text(
                "UPDATE ncr SET status='closed', completed_date=COALESCE(completed_date, CURRENT_DATE) "
                "WHERE approval_status='approved' AND status != 'closed'"
            ))
        print('[OK] Migration: fixed approved NCRs with non-closed status')

    # Ensure the ygct_plant* columns exist (added in a later schema version).
    if 'audit' in inspector.get_table_names():
        audit_cols = {c['name'] for c in inspector.get_columns('audit')}
        for plant_col in ('ygct_plant1', 'ygct_plant2', 'ygct_plant3'):
            if plant_col not in audit_cols:
                with db.engine.begin() as conn:
                    conn.execute(text(
                        f"ALTER TABLE audit ADD COLUMN {plant_col} VARCHAR(100) DEFAULT ''"
                    ))
                print(f'[OK] Migration: added audit.{plant_col} column')

    # Ensure the audit_type column exists (HOD Audit / 5S Audit sub-types).
    if 'audit' in inspector.get_table_names():
        audit_cols = {c['name'] for c in inspector.get_columns('audit')}
        if 'audit_type' not in audit_cols:
            with db.engine.begin() as conn:
                conn.execute(text("ALTER TABLE audit ADD COLUMN audit_type VARCHAR(20) DEFAULT '5S Audit'"))
            print('[OK] Migration: added audit.audit_type column')

    # Ensure the 5S audit check sheet table has the columns used by FiveSAudit.
    if 'five_s_audit' in inspector.get_table_names():
        five_s_cols = {c['name'] for c in inspector.get_columns('five_s_audit')}
        with db.engine.begin() as conn:
            if 'responses' not in five_s_cols:
                conn.execute(text("ALTER TABLE five_s_audit ADD COLUMN responses TEXT DEFAULT '{}'"))
                print('[OK] Migration: added five_s_audit.responses column')
            if 'percentage' not in five_s_cols:
                conn.execute(text("ALTER TABLE five_s_audit ADD COLUMN percentage FLOAT DEFAULT 0"))
                print('[OK] Migration: added five_s_audit.percentage column')


def get_status_counts(audit_type=None):
    query = Audit.query
    if audit_type:
        query = query.filter(Audit.audit_type == audit_type)
    total = query.count()
    open_count = query.filter_by(status='open').count()
    closed_count = query.filter_by(status='closed').count()
    return {
        'total': total,
        'open': open_count,
        'closed': closed_count,
    }


def get_notification_counts(audit_type=None):
    """Pending notification counts for the dashboard.

    `open`     -> notifications still pending (not acknowledged)
    `overdue`  -> pending notifications older than NOTIFICATION_REMINDER_DAYS (i.e. due a reminder)
    `acknowledged` -> resolved notifications
    """
    cutoff = datetime.utcnow() - timedelta(days=NOTIFICATION_REMINDER_DAYS)
    base = Notification.query
    if audit_type:
        base = base.join(Audit, Notification.audit_id == Audit.id).filter(
            Audit.audit_type == audit_type
        )
    open_count = base.filter(Notification.acknowledged.is_(False)).count()
    overdue_count = base.filter(
        Notification.acknowledged.is_(False),
        Notification.created_at <= cutoff,
    ).count()
    acknowledged_count = base.filter(Notification.acknowledged.is_(True)).count()
    return {
        'open': open_count,
        'overdue': overdue_count,
        'acknowledged': acknowledged_count,
    }


@app.before_request
def enforce_idle_timeout():
    if not current_user.is_authenticated:
        return None
    if request.endpoint in ('static', 'login'):
        return None
    now = time.time()
    last_seen = session.get('last_seen')
    if last_seen is not None and now - last_seen > IDLE_TIMEOUT_SECONDS:
        logout_user()
        session.clear()
        flash('Your session expired due to inactivity. Please sign in again.', 'warning')
        return redirect(url_for('login'))
    session['last_seen'] = now
    return None


@app.errorhandler(404)
def not_found(e):
    return render_template('404.html'), 404


@app.errorhandler(403)
def forbidden(e):
    return render_template('403.html'), 403


@app.route('/login', methods=['GET', 'POST'])
def login():
    if current_user.is_authenticated:
        return redirect(url_for('hod_audit'))

    if request.method == 'POST':
        user_id = request.form.get('id', '').strip()
        password = request.form.get('password', '')

        if not user_id or not password:
            flash('Please enter both ID and password.', 'error')
            return render_template('login.html')

        user = User.query.filter_by(username=user_id).first()
        if not user or not user.check_password(password):
            flash('Invalid ID or password.', 'error')
            return render_template('login.html')

        if not user.is_active:
            flash('Your account has been deactivated. Contact an administrator.', 'error')
            return render_template('login.html')

        login_user(user, remember=request.form.get('remember') == 'on')
        session['last_login'] = datetime.utcnow().isoformat()
        session['last_seen'] = time.time()
        flash('Login successful!', 'success')

        next_page = request.args.get('next')
        if next_page and next_page.startswith('/'):
            return redirect(next_page)
        return redirect(url_for('hod_audit'))

    return render_template('login.html')


@app.route('/register', methods=['GET', 'POST'])
def register():
    return redirect(url_for('login'))


@app.route('/logout')
def logout():
    logout_user()
    session.clear()
    flash('You have been logged out.', 'info')
    return redirect(url_for('login'))


@app.route('/')
@login_required
def dashboard():
    """The dashboard page was retired - / now forwards to the HOD Audit overview."""
    return redirect(url_for('hod_audit'))


@app.route('/hod-audit')
@login_required
def hod_audit():
    """HOD Audit view - shows the same overview the dashboard shows."""
    audits = Audit.query.order_by(Audit.created_at.desc()).limit(10).all()
    notifications = Notification.query.order_by(Notification.sent_at.desc()).limit(10).all()
    counts = get_status_counts(audit_type='HOD Audit')

    return render_template(
        'hod_audit.html',
        audits=audits,
        notifications=notifications,
        counts=counts,
        notification_counts=get_notification_counts(audit_type='HOD Audit'),
        audit_types=AUDIT_TYPES,
        current_audit_type='HOD Audit',
        now=datetime.utcnow()
    )


@app.route('/hod-audit-summary')
@app.route('/hod-audit/check-sheet')
@app.route('/hod-audit-summary/')
@login_required
def hod_audit_summary():
    """HOD Audit Summary - shows the full audit record table for HOD audits."""
    hod_query = request.args.get('hod', '').strip()
    query = Audit.query.filter(Audit.audit_type == 'HOD Audit').order_by(Audit.created_at.desc())
    if hod_query:
        query = query.filter(Audit.responsible_hod.ilike(f'%{hod_query}%'))
    all_audits = query.all()
    return render_template(
        'hod_audit_summary.html',
        audits=all_audits,
        plants=PLANTS,
        zones=ZONES,
        zonal_leaders=ZONAL_LEADERS,
        audit_types=AUDIT_TYPES,
        hod_query=hod_query,
    )


@app.route('/5s-audit')
@login_required
def five_s_audit():
    audits = []
    notifications = Notification.query.order_by(Notification.sent_at.desc()).limit(10).all()
    counts = get_status_counts(audit_type='5S Audit')
    zone_query = request.args.get('zone', '').strip()

    return render_template(
        'five_s_audit.html',
        audits=audits,
        notifications=notifications,
        counts=counts,
        notification_counts=get_notification_counts(audit_type='5S Audit'),
        audit_types=AUDIT_TYPES,
        current_audit_type='5S Audit',
        zones=ZONES,
        zone_query=zone_query,
        now=datetime.utcnow()
    )


@app.route('/5s-audit-check-sheet/<int:record_id>')
@login_required
def five_s_check_sheet_detail(record_id):
    record = db.session.get(FiveSAudit, record_id)
    if not record:
        flash('5S audit record not found.', 'error')
        return redirect(url_for('five_s_audit_summary'))
    responses = json.loads(record.responses or '{}')
    checklist = FIVE_S_CHECKLIST
    scoring = SCORING_SYSTEM
    return render_template(
        'five_s_check_sheet_detail.html',
        record=record,
        responses=responses,
        checklist=checklist,
        scoring=scoring,
    )


@app.route('/5s-audit-summary')
@login_required
def five_s_audit_summary():
    """5S Audit Summary - lists saved 5S audit check sheets."""
    hod_query = request.args.get('hod', '').strip()
    zone_query = request.args.get('zone', '').strip()
    query = FiveSAudit.query.order_by(FiveSAudit.created_at.desc())
    if zone_query:
        query = query.filter(FiveSAudit.zone == zone_query)
    all_audits = query.all()
    return render_template(
        'five_s_audit_summary.html',
        audits=all_audits,
        zones=ZONES,
        hod_query=hod_query,
        zone_query=zone_query,
    )


@app.route('/5s-audit-check-sheet')
@login_required
def five_s_check_sheet():
    """5S Audit Check Sheet form - identical format for every zone."""
    return render_template(
        'five_s_check_sheet.html',
        zones=ZONES,
        checklist=FIVE_S_CHECKLIST,
        scoring=SCORING_SYSTEM,
        now=datetime.utcnow(),
    )



@app.route('/5s-audit-check-sheet/save', methods=['POST'])
@login_required
def save_five_s_check_sheet():
    is_ajax = request.headers.get('X-Requested-With') == 'XMLHttpRequest'

    try:
        # Read form fields
        audit_date = parse_date(request.form.get('audit_date', ''))
        auditor = request.form.get('auditor', '').strip()
        plant = request.form.get('plant', '').strip()
        zone = request.form.get('zone', '').strip()
        auditee = request.form.get('auditee', '').strip()

        # Validate required fields
        errors = []

        if not audit_date:
            errors.append('Date is required.')

        if not auditor:
            errors.append('Auditor is required.')

        if zone not in ZONES:
            errors.append('Please select a valid Zone/Section.')

        if not auditee:
            errors.append('Auditee is required.')

        if errors:
            if is_ajax:
                return jsonify({
                    'ok': False,
                    'message': 'Please correct the following errors.',
                    'errors': errors
                }), 400

            for error in errors:
                flash(error, 'error')

            return redirect(url_for('five_s_check_sheet'))

        # Collect checklist responses and calculate score
        responses = {}
        total_score = 0
        max_score = 0

        for section_name, items in FIVE_S_CHECKLIST:
            for item_id, item_name, question in items:
                score_raw = request.form.get(
                    f'score_{item_id}', ''
                ).strip()

                score = int(score_raw) if score_raw.isdigit() else 0

                # Keep the score within the expected 0–5 range
                if score < 0 or score > 5:
                    errors.append(
                        f'Invalid score for checklist item: {item_name}'
                    )
                    continue

                remarks = request.form.get(
                    f'remark_{item_id}', ''
                ).strip()

                responses[item_id] = {
                    'score': score,
                    'remarks': remarks
                }

                total_score += score
                max_score += 5

        if errors:
            if is_ajax:
                return jsonify({
                    'ok': False,
                    'message': 'Please correct the invalid checklist scores.',
                    'errors': errors
                }), 400

            for error in errors:
                flash(error, 'error')

            return redirect(url_for('five_s_check_sheet'))

        # Calculate percentage
        percentage = (
            round((total_score / max_score) * 100, 1)
            if max_score else 0.0
        )

        # Create database record
        record = FiveSAudit(
            audit_date=audit_date,
            plant=plant,
            auditor=auditor,
            zone=zone,
            status='open',
            scores='',
            remarks='',
            auditee=auditee,
            responses=json.dumps(responses),
            total_score=float(total_score),
            max_score=float(max_score),
            percentage=percentage,
        )

        db.session.add(record)

        # Commit must succeed before returning a success response
        db.session.commit()

        message = '5S audit check sheet saved successfully!'

        if is_ajax:
            return jsonify({
                'ok': True,
                'message': message,
                'id': record.id
            }), 200

        flash(message, 'success')
        return redirect(url_for('five_s_audit_summary'))

    except Exception:
        # Undo any incomplete database transaction
        db.session.rollback()

        if is_ajax:
            return jsonify({
                'ok': False,
                'message': (
                    'Unable to save the 5S audit. '
                    'Please try again.'
                )
            }), 500

        flash(
            'Unable to save the 5S audit. Please try again.',
            'error'
        )
        return redirect(url_for('five_s_check_sheet'))


@app.route('/process-audit')
@login_required
def process_audit():
    """Process Audit Dashboard - placeholder."""
    return render_template('process_audit.html', now=datetime.utcnow())


@app.route('/process-audit-check-sheet')
@login_required
def process_audit_check_sheet():
    """Process Audit Check Sheet - placeholder."""
    return render_template('process_audit_check_sheet.html', now=datetime.utcnow())


@app.route('/product-audit')
@login_required
def product_audit():
    """Product Audit Dashboard - placeholder."""
    return render_template('product_audit.html', now=datetime.utcnow())


@app.route('/product-audit-check-sheet')
@login_required
def product_audit_check_sheet():
    """Product Audit Check Sheet - placeholder."""
    return render_template('product_audit_check_sheet.html', now=datetime.utcnow())


@app.route('/gemba')
@login_required
def gemba():
    """Gemba Dashboard - shows saved Gemba check sheet records."""
    sheets = GembaCheckSheet.query.order_by(GembaCheckSheet.id.desc()).all()
    saved_records = []
    idx = 1
    for sheet in sheets:
        for row in sheet.get_rows():
            saved_records.append({
                'id': idx,
                'organizer_name': sheet.organizer_name,
                'agenda': sheet.agenda,
                'row': row
            })
            idx += 1
    return render_template('gemba.html', now=datetime.utcnow(), saved_records=saved_records)


@app.route('/gemba-check-sheet')
@login_required
def gemba_check_sheet():
    """Gemba Check Sheet."""
    sheets = GembaCheckSheet.query.order_by(GembaCheckSheet.id.desc()).all()
    saved_records = []
    idx = 1
    for sheet in sheets:
        for row in sheet.get_rows():
            saved_records.append({
                'id': idx,
                'organizer_name': sheet.organizer_name,
                'agenda': sheet.agenda,
                'row': row
            })
            idx += 1
    return render_template(
        'gemba_check_sheet.html',
        now=datetime.utcnow(),
        saved_records=saved_records
    )


@app.route('/gemba-check-sheet/save', methods=['POST'])
@login_required
def save_gemba_check_sheet():
    is_ajax = request.headers.get('X-Requested-With') == 'XMLHttpRequest'
    try:
        organizer_name = (request.form.get('organizer_name') or '').strip()
        agenda = (request.form.get('agenda') or '').strip()

        row = {
            'date': (request.form.get('date') or '').strip(),
            'type_sc_tap': (request.form.get('type_sc_tap') or '').strip(),
            'items': (request.form.get('items') or '').strip(),
            'work_order_no': (request.form.get('work_order_no') or '').strip(),
            'edp': (request.form.get('edp') or '').strip(),
            'tools_descriptions': (request.form.get('tools_descriptions') or '').strip(),
            'scrap_rework_qty': (request.form.get('scrap_rework_qty') or '').strip(),
            'scrap_rework_reasons': (request.form.get('scrap_rework_reasons') or '').strip(),
            'machine_no': (request.form.get('machine_no') or '').strip(),
            'operator_name': (request.form.get('operator_name') or '').strip(),
            'possible_causes': (request.form.get('possible_causes') or '').strip(),
            'counter_measures': (request.form.get('counter_measures') or '').strip(),
            'responsible': (request.form.get('responsible') or '').strip(),
            'target_date': (request.form.get('target_date') or '').strip(),
            'status': (request.form.get('status') or '').strip(),
            'confirmed_by': (request.form.get('confirmed_by') or '').strip(),
        }

        errors = []
        if not organizer_name:
            errors.append('Organizer Name is required.')
        if not agenda:
            errors.append('Agenda is required.')
        if not any(v for v in row.values()):
            errors.append('Please fill in the entry fields before saving.')

        if errors:
            msg = ' '.join(errors)
            if is_ajax:
                return jsonify({'ok': False, 'message': msg, 'errors': errors}), 400
            flash(msg, 'error')
            return redirect(url_for('gemba_check_sheet'))

        sheet = GembaCheckSheet(
            organizer_name=organizer_name,
            agenda=agenda,
            rows_json=json.dumps([row], ensure_ascii=False),
            created_at=datetime.utcnow(),
            updated_at=datetime.utcnow()
        )
        db.session.add(sheet)
        db.session.commit()

        msg = 'Gemba check sheet saved successfully.'
        if is_ajax:
            return jsonify({'ok': True, 'message': msg, 'id': sheet.id})
        flash(msg, 'success')
        return redirect(url_for('gemba_check_sheet'))
    except Exception:
        db.session.rollback()
        msg = 'Unable to save Gemba check sheet. Please try again.'
        if is_ajax:
            return jsonify({'ok': False, 'message': msg}), 500
        flash(msg, 'error')
        return redirect(url_for('gemba_check_sheet'))


@app.route('/ncr-dashboard')
@login_required
def ncr_dashboard():
    """NCR Dashboard - shows monthly open/closed NCRs and reminders."""
    today = date.today()
    reminder_ahead = today + timedelta(days=1)

    # Status counts
    total = NCR.query.count()
    open_count = NCR.query.filter_by(status='open').count()
    closed_count = NCR.query.filter_by(status='closed').count()

    # Pending approval (NCRs still in approval workflow)
    pending_approval = NCR.query.filter(
        NCR.approval_status.notin_(['approved', 'rejected'])
    ).count() if total else 0

    # Monthly stats (current year), based on date_of_creation
    target_year = today.year
    monthly_results = db.session.query(
        db.func.to_char(NCR.date_of_creation, 'YYYY-MM').label('month'),
        db.func.count(NCR.id).label('total'),
        db.func.sum(db.case((NCR.status == 'open', 1), else_=0)).label('open'),
        db.func.sum(db.case((NCR.status == 'closed', 1), else_=0)).label('closed')
    ).filter(
        db.extract('year', NCR.date_of_creation) == target_year,
    ).group_by('month').order_by('month').all()

    monthly_map = {}
    for r in monthly_results:
        monthly_map[r.month] = {
            'total': r.total or 0,
            'open': r.open or 0,
            'closed': r.closed or 0
        }

    start_month = date(target_year, 1, 1)
    end_month = date(target_year, today.month, 1) if target_year == today.year else date(target_year, 12, 1)
    monthly_stats = []
    current = start_month
    while current <= end_month:
        month_key = current.strftime('%Y-%m')
        month_label = current.strftime('%b %Y')
        stats = monthly_map.get(month_key, {'total': 0, 'open': 0, 'closed': 0})
        monthly_stats.append({
            'month': month_label,
            'total': stats['total'],
            'open': stats['open'],
            'closed': stats['closed']
        })
        if current.month == 12:
            current = date(current.year + 1, 1, 1)
        else:
            current = date(current.year, current.month + 1, 1)

    upcoming = []
    for n in NCR.query.filter_by(status='open').order_by(NCR.created_at.desc()).all():
        if n.reminder_1:
            rdate = parse_date(n.reminder_1)
            if rdate and rdate <= reminder_ahead:
                upcoming.append({
                    'id': n.id,
                    'doc': n.document_no,
                    'date': n.reminder_1,
                    'product': n.product,
                    'issued_by': n.issued_by,
                })
    return render_template(
        'ncr_dashboard.html',
        now=datetime.utcnow(),
        upcoming_reminders=upcoming,
        counts={
            'total': total,
            'open': open_count,
            'closed': closed_count,
            'pending_approval': pending_approval,
        },
        monthly_stats=monthly_stats,
    )


@app.route('/ncr')
@login_required
def ncr():
    """NCR view - shows the inline-editable Non-Conformance Report table."""
    document_no_query = request.args.get('document_no', '').strip()
    query = NCR.query.order_by(NCR.created_at.desc())
    if document_no_query:
        query = query.filter(NCR.document_no.ilike(f'%{document_no_query}%'))
    ncrs = query.all()

    today = date.today()
    reminder_ahead = today + timedelta(days=1)
    due_reminders = []
    for n in ncrs:
        if n.status == 'open' and n.reminder_1:
            rdate = parse_date(n.reminder_1)
            if rdate and rdate <= reminder_ahead:
                due_reminders.append(n)
    if due_reminders:
        docs = ', '.join(n.document_no for n in due_reminders)
        flash(f"Reminder: {len(due_reminders)} NCR(s) reminder date reached or within 1 day: {docs}", 'warning')

    return render_template(
        'ncr.html',
        ncrs=ncrs,
        document_no_query=document_no_query,
        now=datetime.utcnow(),
        due_reminder_ids={n.id for n in due_reminders},
        due_reminders=[{'id': n.id, 'doc': n.document_no, 'date': n.reminder_1} for n in due_reminders],
    )


@app.route('/ncr/save', methods=['POST'])
@login_required
def save_ncr():
    ncr_id = request.form.get('ncr_id', type=int)
    ncr = db.session.get(NCR, ncr_id) if ncr_id else None
    if ncr_id and not ncr:
        flash('NCR record not found.', 'error')
        return redirect(url_for('ncr'))

    document_no = request.form.get('document_no', '').strip()
    date_of_creation = parse_date(request.form.get('date_of_creation', ''))
    product = request.form.get('product', '').strip()
    tool_type = request.form.get('tool_type', '').strip()
    issued_by = request.form.get('issued_by', '').strip()
    issued_dept = request.form.get('issued_dept', '').strip()
    wo_no = request.form.get('wo_no', '').strip()
    edp_no = request.form.get('edp_no', '').strip()
    date_of_submission = parse_date(request.form.get('date_of_submission', ''))
    as_on_date_days = request.form.get('as_on_date_days', '').strip()
    four_m = request.form.get('four_m', '').strip()
    type_of_defect = request.form.get('type_of_defect', '').strip()
    defect_reason = request.form.get('defect_reason', '').strip()
    wo_quantity = request.form.get('wo_quantity', '').strip()
    problem_quantity = request.form.get('problem_quantity', '').strip()
    problem_rate = request.form.get('problem_rate', '').strip()
    process_generated = request.form.get('process_generated', '').strip()
    operator = request.form.get('operator', '').strip()
    processing_result = request.form.get('processing_result', '').strip()
    final_result = request.form.get('final_result', '').strip()
    status = request.form.get('status', 'open')
    # If the NCR was closed via the approval workflow, preserve the closed status
    # (don't let the track sheet overwrite it back to 'open').
    if ncr and ncr.approval_status == 'approved':
        status = 'closed'
    reminder_1 = request.form.get('reminder_1', '').strip()
    completed_date = parse_date(request.form.get('completed_date', ''))

    errors = []
    if not document_no:
        errors.append('Document No is required.')
    if not date_of_creation:
        errors.append('Date of Creation is required.')
    if not product:
        errors.append('Product is required.')
    if not tool_type:
        errors.append('Tool Type is required.')
    if not issued_by:
        errors.append('Issued By is required.')
    if not issued_dept:
        errors.append('Issued Dept is required.')
    if not wo_no:
        errors.append('WO No is required.')
    if not edp_no:
        errors.append('EDP No is required.')
    if not date_of_submission:
        errors.append('Date of Submission is required.')
    if not four_m:
        errors.append('4M is required.')
    if not type_of_defect:
        errors.append('Type of Defect is required.')
    if not defect_reason:
        errors.append('Defect Reason is required.')
    if not wo_quantity:
        errors.append('WO Quantity is required.')
    if not problem_quantity:
        errors.append('Problem Quantity is required.')
    if not process_generated:
        errors.append('Process Generated is required.')
    if not operator:
        errors.append('Operator is required.')
    if not processing_result:
        errors.append('Processing Result is required.')
    if not final_result:
        errors.append('Final Result is required.')
    if status not in ['open', 'closed']:
        errors.append('Invalid status.')

    # Check for duplicate document number
    if document_no:
        existing_ncr = NCR.query.filter_by(document_no=document_no).first()
        if existing_ncr and (not ncr or existing_ncr.id != ncr.id):
            errors.append('Document No already exists.')

    if errors:
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            return jsonify({'ok': False, 'message': errors[0], 'errors': errors}), 400
        for e in errors:
            flash(e, 'error')
        return redirect(url_for('ncr'))
    if not product:
        errors.append('Product is required.')
    if not tool_type:
        errors.append('Tool Type is required.')
    if not issued_by:
        errors.append('Issued By is required.')
    if not issued_dept:
        errors.append('Issued Dept is required.')
    if not wo_no:
        errors.append('WO No is required.')
    if not edp_no:
        errors.append('EDP No is required.')
    if not date_of_submission:
        errors.append('Date of Submission is required.')
    if not four_m:
        errors.append('4M is required.')
    if not type_of_defect:
        errors.append('Type of Defect is required.')
    if not defect_reason:
        errors.append('Defect Reason is required.')
    if not operator:
        errors.append('Operator is required.')
    if not processing_result:
        errors.append('Processing Result is required.')
    if not final_result:
        errors.append('Final Result is required.')
    if status not in STATUS_OPTIONS:
        errors.append('Please select a valid Status.')

    if errors:
        for e in errors:
            flash(e, 'error')
        return redirect(url_for('ncr'))

    try:
        as_on_days_val = int(as_on_date_days) if as_on_date_days else 0
    except ValueError:
        as_on_days_val = 0
    try:
        wo_qty_val = int(wo_quantity) if wo_quantity else 0
    except ValueError:
        wo_qty_val = 0
    try:
        prob_qty_val = int(problem_quantity) if problem_quantity else 0
    except ValueError:
        prob_qty_val = 0
    try:
        prob_rate_val = round((prob_qty_val / wo_qty_val) * 100, 2) if wo_qty_val > 0 else 0.0
    except (ValueError, ZeroDivisionError):
        prob_rate_val = 0.0

    if not ncr:
        ncr = NCR(
            document_no=document_no,
            date_of_creation=date_of_creation,
            product=product,
            tool_type=tool_type,
            issued_by=issued_by,
            issued_dept=issued_dept,
            wo_no=wo_no,
            edp_no=edp_no,
            date_of_submission=date_of_submission,
            as_on_date_days=int(as_on_date_days) if as_on_date_days.isdigit() else as_on_date_days,
            four_m=four_m,
            type_of_defect=type_of_defect,
            defect_reason=defect_reason,
            wo_quantity=wo_quantity,
            problem_quantity=problem_quantity,
            problem_rate=prob_rate_val,
            process_generated=process_generated,
            operator=operator,
            processing_result=processing_result,
            final_result=final_result,
            status=status,
            reminder_1=reminder_1,
            completed_date=completed_date,
        )
        db.session.add(ncr)
        msg = 'NCR record created successfully.'
    else:
        ncr.document_no = document_no
        ncr.date_of_creation = date_of_creation
        ncr.product = product
        ncr.tool_type = tool_type
        ncr.issued_by = issued_by
        ncr.issued_dept = issued_dept
        ncr.wo_no = wo_no
        ncr.edp_no = edp_no
        ncr.date_of_submission = date_of_submission
        ncr.as_on_date_days = int(as_on_date_days) if as_on_date_days.isdigit() else as_on_date_days
        ncr.four_m = four_m
        ncr.type_of_defect = type_of_defect
        ncr.defect_reason = defect_reason
        ncr.wo_quantity = wo_quantity
        ncr.problem_quantity = problem_quantity
        ncr.problem_rate = prob_rate_val
        ncr.process_generated = process_generated
        ncr.operator = operator
        ncr.processing_result = processing_result
        ncr.final_result = final_result
        ncr.status = status
        ncr.reminder_1 = reminder_1
        ncr.completed_date = completed_date
        ncr.updated_at = datetime.utcnow()
        msg = 'NCR record updated successfully.'

    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            return jsonify({'ok': False, 'message': 'Document No already exists or duplicate entry.'}), 400
        flash('Document No already exists or duplicate entry.', 'error')
        return redirect(url_for('ncr'))

    if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
        return jsonify({'ok': True, 'message': msg})
    flash(msg, 'success')
    return redirect(url_for('ncr'))


@app.route('/ncr/close/<int:ncr_id>', methods=['POST'])
@login_required
def close_ncr(ncr_id):
    ncr = db.session.get(NCR, ncr_id)
    if ncr:
        ncr.status = 'closed'
        ncr.completed_date = datetime.utcnow().date()
        ncr.updated_at = datetime.utcnow()
        db.session.commit()
        flash('NCR record marked as closed.', 'success')
    else:
        flash('NCR record not found.', 'error')
    return redirect(url_for('ncr'))


@app.route('/ncr/reopen/<int:ncr_id>', methods=['POST'])
@login_required
def reopen_ncr(ncr_id):
    ncr = db.session.get(NCR, ncr_id)
    if ncr:
        ncr.status = 'open'
        ncr.updated_at = datetime.utcnow()
        db.session.commit()
        flash('NCR record reopened.', 'info')
    else:
        flash('NCR record not found.', 'error')
    return redirect(url_for('ncr'))


@app.route('/ncr/delete/<int:ncr_id>', methods=['POST'])
@login_required
def delete_ncr(ncr_id):
    ncr = db.session.get(NCR, ncr_id)
    if ncr:
        db.session.delete(ncr)
        db.session.commit()
        flash('NCR record deleted.', 'info')
    else:
        flash('NCR record not found.', 'error')
    return redirect(url_for('ncr'))


@app.route('/ncr-form', methods=['GET', 'POST'])
@login_required
def ncr_form():
    """NCR Form - full Non Conformance Report format with approval workflow."""
    ncr_id = request.args.get('id', type=int)
    ncr = db.session.get(NCR, ncr_id) if ncr_id else None
    if ncr_id and not ncr:
        flash('NCR record not found.', 'error')
        return redirect(url_for('ncr'))
    return render_template('ncr_form.html', ncr=ncr, now=datetime.utcnow())


@app.route('/ncr-form/save', methods=['POST'])
@login_required
def save_ncr_form():
    ncr_id = request.form.get('ncr_id', type=int)
    ncr = db.session.get(NCR, ncr_id) if ncr_id else None
    if ncr_id and not ncr:
        flash('NCR record not found.', 'error')
        return redirect(url_for('ncr_form'))

    def f(name):
        return request.form.get(name, '').strip()

    def fd(name):
        return parse_date(request.form.get(name, ''))

    def fi(name):
        v = request.form.get(name, '').strip()
        try:
            return int(v) if v else 0
        except ValueError:
            return 0

    def ff(name):
        v = request.form.get(name, '').strip()
        try:
            return float(v) if v else 0.0
        except ValueError:
            return 0.0

    document_no = f('document_no')
    date_of_creation = fd('date_of_creation')
    product = f('product')
    tool_type = f('tool_type')
    issued_by = f('issued_by')
    issued_dept = f('issued_dept')
    wo_no = f('wo_no')
    edp_no = f('edp_no')
    date_of_submission = fd('date_of_submission')
    as_on_date_days = fi('as_on_date_days')
    four_m = f('four_m')
    type_of_defect = f('type_of_defect')
    defect_reason = f('defect_reason')
    wo_quantity = fi('wo_quantity')
    problem_quantity = fi('problem_quantity')
    problem_rate = ff('problem_rate')
    process_generated = f('process_generated')
    operator = f('operator')
    processing_result = f('processing_result')
    final_result = f('final_result')
    status = f('status') or 'open'
    reminder_1 = f('reminder_1')
    completed_date = fd('completed_date')

    errors = []
    if not document_no:
        errors.append('Document No is required.')
    if not date_of_creation:
        errors.append('Date of Creation is required.')
    if not product:
        errors.append('Product is required.')
    if not tool_type:
        errors.append('Tool Type is required.')
    if not issued_by:
        errors.append('Issued By is required.')
    if not issued_dept:
        errors.append('Issued Dept is required.')
    if not wo_no:
        errors.append('WO No is required.')
    if not edp_no:
        errors.append('EDP No is required.')
    if not date_of_submission:
        errors.append('Date of Submission is required.')
    if status not in ['open', 'closed']:
        errors.append('Invalid status.')

    # Duplicate check
    if document_no:
        existing = NCR.query.filter_by(document_no=document_no).first()
        if existing and (not ncr or existing.id != ncr.id):
            errors.append('Document No already exists.')

    if errors:
        for e in errors:
            flash(e, 'error')
        return redirect(url_for('ncr_form', id=ncr_id if ncr_id else None))

    try:
        prob_rate_val = round((problem_quantity / wo_quantity) * 100, 2) if wo_quantity > 0 else 0.0
    except (ValueError, ZeroDivisionError):
        prob_rate_val = 0.0

    is_new = ncr is None
    if is_new:
        ncr = NCR(
            document_no=document_no,
            date_of_creation=date_of_creation,
            product=product,
            tool_type=tool_type,
            issued_by=issued_by,
            issued_dept=issued_dept,
            wo_no=wo_no,
            edp_no=edp_no,
            date_of_submission=date_of_submission,
            as_on_date_days=as_on_date_days,
            four_m=four_m,
            type_of_defect=type_of_defect,
            defect_reason=defect_reason,
            wo_quantity=wo_quantity,
            problem_quantity=problem_quantity,
            problem_rate=prob_rate_val,
            process_generated=process_generated,
            operator=operator,
            processing_result=processing_result,
            final_result=final_result,
            status=status,
            reminder_1=reminder_1,
            completed_date=completed_date,
            date_of_release=fd('date_of_release'),
            prepared_by=f('prepared_by'),
            verified_by=f('verified_by'),
            quality_prepared_by=f('quality_prepared_by'),
            quality_verified_by=f('quality_verified_by'),
            production_prepared_by=f('production_prepared_by'),
            production_verified_by=f('production_verified_by'),
            quality_head=f('quality_head'),
            plant_head=f('plant_head'),
            occurrence_department=f('occurrence_department'),
            nature_of_defect=f('nature_of_defect'),
            defective_parameter=f('defective_parameter'),
            decision_processing=f('decision_processing'),
            problem_identified_by=f('problem_identified_by'),
            cause_man=f('cause_man_text') or f('cause_man'),
            cause_machine=f('cause_machine_text') or f('cause_machine'),
            cause_method=f('cause_method_text') or f('cause_method'),
            cause_material=f('cause_material_text') or f('cause_material'),
            cause_tooling=f('cause_tooling_text') or f('cause_tooling'),
            check_man=f('check_man'),
            check_machine=f('check_machine'),
            check_method=f('check_method'),
            check_material=f('check_material'),
            check_tooling=f('check_tooling'),
            dept_manager_man=f('dept_manager_man'),
            dept_manager_machine=f('dept_manager_machine'),
            dept_manager_method=f('dept_manager_method'),
            dept_manager_material=f('dept_manager_material'),
            dept_manager_tooling=f('dept_manager_tooling'),
            prod_manager_man=f('prod_manager_man'),
            prod_manager_machine=f('prod_manager_machine'),
            prod_manager_method=f('prod_manager_method'),
            prod_manager_material=f('prod_manager_material'),
            prod_manager_tooling=f('prod_manager_tooling'),
            decision_date=fd('decision_date'),
            decision_responsible=f('decision_responsible'),
            decision_signature=f('decision_signature'),
            history_work_date=fd('history_work_date'),
            history_machine_no=f('history_machine_no'),
            history_worker=f('history_worker'),
            rule_setup=f('rule_setup'),
            rule_initial=f('rule_initial'),
            rule_double=f('rule_double'),
            rule_self=f('rule_self'),
            problem_identified_process=f('problem_identified_process'),
            problem_identified_inspection=f('problem_identified_inspection'),
            problem_identified_inprocess=f('problem_identified_inprocess'),
            problem_identified_final=f('problem_identified_final'),
            problem_identified_self=f('problem_identified_self'),
            confirm_operator=f('confirm_operator'),
            confirm_inspector=f('confirm_inspector'),
            self_inspection_executed=f('self_inspection_executed'),
            self_inspection_not_executed=f('self_inspection_not_executed'),
            immediate_action=f('immediate_action'),
            immediate_responsibility=f('immediate_responsibility'),
            immediate_target_date=fd('immediate_target_date'),
            immediate_status=f('immediate_status'),
            essential_countermeasure=f('essential_countermeasure'),
            essential_responsibility=f('essential_responsibility'),
            essential_target_date=fd('essential_target_date'),
            essential_status=f('essential_status'),
            preventive_action=f('preventive_action'),
            preventive_responsibility=f('preventive_responsibility'),
            preventive_target_date=fd('preventive_target_date'),
            preventive_status=f('preventive_status'),
            final_result_decision=f('final_result_decision'),
            operator_commitment=f('operator_commitment'),
            operator_signature=f('operator_signature'),
            trainer_signature=f('trainer_signature'),
            quality_verification_status=f('quality_verification_status'),
            quality_verification_date=fd('quality_verification_date'),
            quality_signature=f('quality_signature'),
            # Step 1: QE raises NCR - auto-fill with current user
            qe_raised_by=current_user.username,
            qe_raised_date=date.today(),
            approval_status='investigation',  # Start at investigation step
        )
        db.session.add(ncr)
        msg = 'NCR form created successfully.'
    else:
        ncr.document_no = document_no
        ncr.date_of_creation = date_of_creation
        ncr.product = product
        ncr.tool_type = tool_type
        ncr.issued_by = issued_by
        ncr.issued_dept = issued_dept
        ncr.wo_no = wo_no
        ncr.edp_no = edp_no
        ncr.date_of_submission = date_of_submission
        ncr.as_on_date_days = as_on_date_days
        ncr.four_m = four_m
        ncr.type_of_defect = type_of_defect
        ncr.defect_reason = defect_reason
        ncr.wo_quantity = wo_quantity
        ncr.problem_quantity = problem_quantity
        ncr.problem_rate = prob_rate_val
        ncr.process_generated = process_generated
        ncr.operator = operator
        ncr.processing_result = processing_result
        ncr.final_result = final_result
        ncr.status = status
        ncr.reminder_1 = reminder_1
        ncr.completed_date = completed_date
        ncr.date_of_release = fd('date_of_release')
        ncr.prepared_by = f('prepared_by')
        ncr.verified_by = f('verified_by')
        ncr.quality_prepared_by = f('quality_prepared_by')
        ncr.quality_verified_by = f('quality_verified_by')
        ncr.production_prepared_by = f('production_prepared_by')
        ncr.production_verified_by = f('production_verified_by')
        ncr.quality_head = f('quality_head')
        ncr.plant_head = f('plant_head')
        ncr.occurrence_department = f('occurrence_department')
        ncr.nature_of_defect = f('nature_of_defect')
        ncr.defective_parameter = f('defective_parameter')
        ncr.decision_processing = f('decision_processing')
        ncr.problem_identified_by = f('problem_identified_by')
        ncr.cause_man = f('cause_man_text') or f('cause_man')
        ncr.cause_machine = f('cause_machine_text') or f('cause_machine')
        ncr.cause_method = f('cause_method_text') or f('cause_method')
        ncr.cause_material = f('cause_material_text') or f('cause_material')
        ncr.cause_tooling = f('cause_tooling_text') or f('cause_tooling')
        ncr.check_man = f('check_man')
        ncr.check_machine = f('check_machine')
        ncr.check_method = f('check_method')
        ncr.check_material = f('check_material')
        ncr.check_tooling = f('check_tooling')
        ncr.dept_manager_man = f('dept_manager_man')
        ncr.dept_manager_machine = f('dept_manager_machine')
        ncr.dept_manager_method = f('dept_manager_method')
        ncr.dept_manager_material = f('dept_manager_material')
        ncr.dept_manager_tooling = f('dept_manager_tooling')
        ncr.prod_manager_man = f('prod_manager_man')
        ncr.prod_manager_machine = f('prod_manager_machine')
        ncr.prod_manager_method = f('prod_manager_method')
        ncr.prod_manager_material = f('prod_manager_material')
        ncr.prod_manager_tooling = f('prod_manager_tooling')
        ncr.decision_date = fd('decision_date')
        ncr.decision_responsible = f('decision_responsible')
        ncr.decision_signature = f('decision_signature')
        ncr.history_work_date = fd('history_work_date')
        ncr.history_machine_no = f('history_machine_no')
        ncr.history_worker = f('history_worker')
        ncr.rule_setup = f('rule_setup')
        ncr.rule_initial = f('rule_initial')
        ncr.rule_double = f('rule_double')
        ncr.rule_self = f('rule_self')
        ncr.problem_identified_process = f('problem_identified_process')
        ncr.problem_identified_inspection = f('problem_identified_inspection')
        ncr.problem_identified_inprocess = f('problem_identified_inprocess')
        ncr.problem_identified_final = f('problem_identified_final')
        ncr.problem_identified_self = f('problem_identified_self')
        ncr.confirm_operator = f('confirm_operator')
        ncr.confirm_inspector = f('confirm_inspector')
        ncr.self_inspection_executed = f('self_inspection_executed')
        ncr.self_inspection_not_executed = f('self_inspection_not_executed')
        ncr.immediate_action = f('immediate_action')
        ncr.immediate_responsibility = f('immediate_responsibility')
        ncr.immediate_target_date = fd('immediate_target_date')
        ncr.immediate_status = f('immediate_status')
        ncr.essential_countermeasure = f('essential_countermeasure')
        ncr.essential_responsibility = f('essential_responsibility')
        ncr.essential_target_date = fd('essential_target_date')
        ncr.essential_status = f('essential_status')
        ncr.preventive_action = f('preventive_action')
        ncr.preventive_responsibility = f('preventive_responsibility')
        ncr.preventive_target_date = fd('preventive_target_date')
        ncr.preventive_status = f('preventive_status')
        ncr.final_result_decision = f('final_result_decision')
        ncr.operator_commitment = f('operator_commitment')
        ncr.operator_signature = f('operator_signature')
        ncr.trainer_signature = f('trainer_signature')
        ncr.quality_verification_status = f('quality_verification_status')
        ncr.quality_verified_by = f('quality_verified_by')
        ncr.quality_verification_date = fd('quality_verification_date')
        ncr.quality_signature = f('quality_signature')
        ncr.updated_at = datetime.utcnow()
        msg = 'NCR form updated successfully.'

    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        print(f"[NCR SAVE ERROR] {e}")
        flash(f'Unable to save NCR: {e}', 'error')
        return redirect(url_for('ncr_form', id=ncr_id if ncr_id else None))

    flash(msg, 'success')
    return redirect(url_for('ncr_form', id=ncr.id))


@app.route('/ncr-approval/<int:ncr_id>')
@login_required
def ncr_approval(ncr_id):
    """NCR Approval workflow page - step-by-step approval."""
    ncr = db.session.get(NCR, ncr_id)
    if not ncr:
        flash('NCR record not found.', 'error')
        return redirect(url_for('ncr'))
    return render_template('ncr_approval.html', ncr=ncr, now=datetime.utcnow())


@app.route('/ncr-approval/action/<int:ncr_id>', methods=['POST'])
@login_required
def ncr_approval_action(ncr_id):
    """Process a step in the NCR approval workflow."""
    ncr = db.session.get(NCR, ncr_id)
    if not ncr:
        flash('NCR record not found.', 'error')
        return redirect(url_for('ncr'))

    step = request.form.get('step', '').strip()
    person = request.form.get('person', '').strip()
    signature = request.form.get('signature', '').strip()
    decision = request.form.get('decision', '').strip()
    comments = request.form.get('comments', '').strip()

    today = date.today()

    if step == 'investigation':
        # Step 2: Production/Main/Technician Investigation (within 3 days)
        investigation_method = request.form.get('investigation_method', '').strip()
        investigation_email = request.form.get('investigation_email', '').strip()
        root_cause = request.form.get('root_cause', '').strip()
        corrective_action = request.form.get('corrective_action', '').strip()
        preventive_action = request.form.get('preventive_action', '').strip()

        if not investigation_method or not root_cause or not corrective_action or not preventive_action:
            flash('All investigation fields are required.', 'error')
            return redirect(url_for('ncr_approval', ncr_id=ncr_id))

        ncr.investigation_by = person
        ncr.investigation_email = investigation_email
        ncr.investigation_date = today
        ncr.investigation_signature = signature
        ncr.investigation_method = investigation_method
        ncr.investigation_root_cause = root_cause
        ncr.investigation_corrective_action = corrective_action
        ncr.investigation_preventive_action = preventive_action
        ncr.approval_status = 'prod_head_review'
        msg = 'Investigation submitted. Moving to Production Head review.'

    elif step == 'prod_head':
        # Step 3: Production Head Review
        ncr.prod_head_approver_name = person
        ncr.prod_head_approver_date = today
        ncr.prod_head_approver_signature = signature
        ncr.prod_head_comments = comments
        ncr.prod_head_decision = decision
        if decision == 'approved':
            ncr.approval_status = 'quality_verify'
            msg = 'Production Head approved. Moving to Quality Team verification.'
        else:
            ncr.approval_status = 'investigation'  # return to investigation
            msg = 'Production Head rejected. Returned to Production/Technician for correction.'
            # Email the investigator about the rejection/return
            to_email = (ncr.investigation_email or '').strip()
            if not to_email and ncr.investigation_by:
                u = User.query.filter_by(username=ncr.investigation_by).first()
                if u:
                    to_email = u.email
            if to_email:
                subj = f'NCR {ncr.document_no} returned for correction'
                body = (
                    f"Dear {ncr.investigation_by or 'Investigator'},\n\n"
                    f"The Production Head has returned NCR {ncr.document_no} (Product: {ncr.product}) "
                    f"for correction.\n\n"
                    f"Comments: {comments or 'No comments provided.'}\n\n"
                    f"Please re-do the investigation and resubmit.\n"
                )
                send_email(to_email, subj, body)
                msg += ' Notification email sent to the investigator.'

    elif step == 'quality_verify':
        # Step 4: Quality Team Verification (within 1 day)
        ncr.quality_verify_by = person
        ncr.quality_verify_date = today
        ncr.quality_verify_signature = signature
        ncr.quality_verify_comments = comments
        ncr.quality_verify_decision = decision
        if decision == 'approved':
            ncr.approval_status = 'qh_review'
            msg = 'Quality Team verified. Moving to Quality Head review.'
        else:
            ncr.approval_status = 'investigation'  # send back to investigation
            msg = 'Quality Team sent back. Returned to Production/Technician for correction.'
            # Email the investigator about the send-back
            to_email = (ncr.investigation_email or '').strip()
            if not to_email and ncr.investigation_by:
                u = User.query.filter_by(username=ncr.investigation_by).first()
                if u:
                    to_email = u.email
            if to_email:
                subj = f'NCR {ncr.document_no} sent back for correction'
                body = (
                    f"Dear {ncr.investigation_by or 'Investigator'},\n\n"
                    f"The Quality Team has sent back NCR {ncr.document_no} (Product: {ncr.product}) "
                    f"for correction.\n\n"
                    f"Comments: {comments or 'No comments provided.'}\n\n"
                    f"Please re-do the investigation and resubmit.\n"
                )
                send_email(to_email, subj, body)
                msg += ' Notification email sent to the investigator.'

    elif step == 'qh':
        # Step 5: Quality Head Review
        ncr.qh_approver_name = person
        ncr.qh_approver_date = today
        ncr.qh_approver_signature = signature
        ncr.qh_comments = comments
        ncr.qh_decision = decision
        if decision == 'approved':
            ncr.approval_status = 'ph_review'
            msg = 'Quality Head approved. Moving to Plant Head final approval.'
        else:
            ncr.approval_status = 'qh_review'  # return to quality head level
            msg = 'Quality Head rejected. Returned for correction.'

    elif step == 'ph':
        # Step 6: Plant Head Final Approval (within 1 day)
        ncr.ph_approver_name = person
        ncr.ph_approver_date = today
        ncr.ph_approver_signature = signature
        ncr.ph_comments = comments
        ncr.ph_decision = decision
        if decision == 'approved':
            ncr.approval_status = 'approved'
            ncr.status = 'closed'
            ncr.completed_date = today
            # Auto-fill track sheet fields when NCR is closed via final approval
            # The track sheet fields (status, completed_date) are already updated above
            msg = 'Plant Head approved. NCR approval process complete. NCR is now closed.'
        else:
            ncr.approval_status = 'ph_review'
            msg = 'Plant Head rejected. Returned for correction.'
            # Email the investigator about the rejection/return
            to_email = (ncr.investigation_email or '').strip()
            if not to_email and ncr.investigation_by:
                u = User.query.filter_by(username=ncr.investigation_by).first()
                if u:
                    to_email = u.email
            if to_email:
                subj = f'NCR {ncr.document_no} rejected by Plant Head'
                body = (
                    f"Dear {ncr.investigation_by or 'Investigator'},\n\n"
                    f"The Plant Head has rejected NCR {ncr.document_no} (Product: {ncr.product}) "
                    f"and returned it for correction.\n\n"
                    f"Comments: {comments or 'No comments provided.'}\n\n"
                    f"Please re-do the investigation and resubmit.\n"
                )
                send_email(to_email, subj, body)
                msg += ' Notification email sent to the investigator.'

    else:
        flash('Invalid approval step.', 'error')
        return redirect(url_for('ncr_approval', ncr_id=ncr_id))

    ncr.updated_at = datetime.utcnow()
    db.session.commit()
    flash(msg, 'success')
    return redirect(url_for('ncr_approval', ncr_id=ncr_id))


@app.route('/kaizen')
@login_required
def kaizen():
    """Kaizen view - content will be added later."""
    return render_template('kaizen.html', now=datetime.utcnow())


@app.route('/suggestions')
@login_required
def suggestions():
    """Suggestions view - content will be added later."""
    return render_template('suggestions.html', now=datetime.utcnow())


@app.route('/internal-audit/ygct')
@login_required
def ygct_internal_audit():
    """YGCT Internal Audit view."""
    return render_template('ygct_internal_audit.html', now=datetime.utcnow())

@app.route('/internal-audit/ygit')
@login_required
def ygit_internal_audit():
    """YGIT Internal Audit view."""
    return render_template('ygit_internal_audit.html', now=datetime.utcnow())


@app.route('/api/charts')
@login_required
def charts_data():
    audit_type = request.args.get('audit_type', '5S Audit')
    if audit_type not in AUDIT_TYPES:
        audit_type = '5S Audit'
    year = request.args.get('year', type=int)
    counts = get_status_counts(audit_type=audit_type)

    base = Audit.query.filter(Audit.audit_type == audit_type)

    plant1_query = db.session.query(
        Audit.responsible_hod,
        db.func.count(Audit.id).label('total'),
        db.func.sum(db.case((Audit.status == 'open', 1), else_=0)).label('open'),
        db.func.sum(db.case((Audit.status == 'closed', 1), else_=0)).label('closed')
    ).filter(Audit.ygct_plant1 != '').filter(Audit.audit_type == audit_type)
    if year:
        plant1_query = plant1_query.filter(db.extract('year', Audit.audit_date) == year)
    plant1_results = plant1_query.group_by(Audit.responsible_hod).order_by(Audit.responsible_hod).all()

    plant1_stats = []
    for r in plant1_results:
        plant1_stats.append({
            'hod': r.responsible_hod or 'Unknown',
            'total': r.total or 0,
            'open': r.open or 0,
            'closed': r.closed or 0
        })

    plant2_query = db.session.query(
        Audit.responsible_hod,
        db.func.count(Audit.id).label('total'),
        db.func.sum(db.case((Audit.status == 'open', 1), else_=0)).label('open'),
        db.func.sum(db.case((Audit.status == 'closed', 1), else_=0)).label('closed')
    ).filter(Audit.ygct_plant2 != '').filter(Audit.audit_type == audit_type)
    if year:
        plant2_query = plant2_query.filter(db.extract('year', Audit.audit_date) == year)
    plant2_results = plant2_query.group_by(Audit.responsible_hod).order_by(Audit.responsible_hod).all()

    plant2_stats = []
    for r in plant2_results:
        plant2_stats.append({
            'hod': r.responsible_hod or 'Unknown',
            'total': r.total or 0,
            'open': r.open or 0,
            'closed': r.closed or 0
        })

    plant3_query = db.session.query(
        Audit.responsible_hod,
        db.func.count(Audit.id).label('total'),
        db.func.sum(db.case((Audit.status == 'open', 1), else_=0)).label('open'),
        db.func.sum(db.case((Audit.status == 'closed', 1), else_=0)).label('closed')
    ).filter(Audit.ygct_plant3 != '').filter(Audit.audit_type == audit_type)
    if year:
        plant3_query = plant3_query.filter(db.extract('year', Audit.audit_date) == year)
    plant3_results = plant3_query.group_by(Audit.responsible_hod).order_by(Audit.responsible_hod).all()

    plant3_stats = []
    for r in plant3_results:
        plant3_stats.append({
            'hod': r.responsible_hod or 'Unknown',
            'total': r.total or 0,
            'open': r.open or 0,
            'closed': r.closed or 0
        })

    today = date.today()
    target_year = year if year else today.year
    monthly_results = db.session.query(
        db.func.to_char(Audit.audit_date, 'YYYY-MM').label('month'),
        db.func.count(Audit.id).label('total'),
        db.func.sum(db.case((Audit.status == 'open', 1), else_=0)).label('open'),
        db.func.sum(db.case((Audit.status == 'closed', 1), else_=0)).label('closed')
    ).filter(
        db.extract('year', Audit.audit_date) == target_year,
        Audit.audit_type == audit_type,
    ).group_by('month').order_by('month').all()

    monthly_map = {}
    for r in monthly_results:
        monthly_map[r.month] = {
            'total': r.total or 0,
            'open': r.open or 0,
            'closed': r.closed or 0
        }

    start_month = date(target_year, 1, 1)
    end_month = date(today.year, today.month, 1) if target_year == today.year else date(target_year, 12, 1)
    monthly_stats = []
    current = start_month
    while current <= end_month:
        month_key = current.strftime('%Y-%m')
        month_label = current.strftime('%b %Y')
        stats = monthly_map.get(month_key, {'total': 0, 'open': 0, 'closed': 0})
        monthly_stats.append({
            'month': month_label,
            'total': stats['total'],
            'open': stats['open'],
            'closed': stats['closed']
        })
        if current.month == 12:
            current = date(current.year + 1, 1, 1)
        else:
            current = date(current.year, current.month + 1, 1)

    years_query = db.session.query(db.extract('year', Audit.audit_date).label('year')).filter(Audit.audit_type == audit_type).distinct().order_by(db.extract('year', Audit.audit_date).desc())
    years = [int(r.year) for r in years_query.all() if r.year]

    return jsonify({
        'counts': counts,
        'plant1_stats': plant1_stats,
        'plant2_stats': plant2_stats,
        'plant3_stats': plant3_stats,
        'monthly_stats': monthly_stats,
        'years': years,
        'selected_year': target_year,
    })


@app.route('/api/charts/5s')
@login_required
def five_s_charts_data():
    """Chart data for the 5S Audit dashboard.

    Returns month-wise totals (open/closed/total) and zone-wise totals.
    A `zone` query parameter filters the month-wise series to that zone only.
    """
    selected_zone = request.args.get('zone', '').strip()

    base = FiveSAudit.query

    # Zone-wise totals (always unfiltered so the selector shows every zone)
    zone_results = db.session.query(
        FiveSAudit.zone,
        db.func.count(FiveSAudit.id).label('total'),
        db.func.sum(db.case((FiveSAudit.percentage >= 70, 1), else_=0)).label('good'),
        db.func.sum(db.case((FiveSAudit.percentage < 70, 1), else_=0)).label('poor'),
    ).group_by(FiveSAudit.zone).order_by(FiveSAudit.zone).all()

    zone_stats = []
    for r in zone_results:
        zone_stats.append({
            'zone': r.zone or 'Unknown',
            'total': r.total or 0,
            'good': r.good or 0,
            'poor': r.poor or 0,
        })

    # Month-wise totals for the current year
    today = date.today()
    month_query = db.session.query(
        db.func.to_char(FiveSAudit.audit_date, 'YYYY-MM').label('month'),
        db.func.count(FiveSAudit.id).label('total'),
        db.func.sum(db.case((FiveSAudit.percentage >= 70, 1), else_=0)).label('good'),
        db.func.sum(db.case((FiveSAudit.percentage < 70, 1), else_=0)).label('poor'),
    ).filter(FiveSAudit.audit_date >= date(today.year, 1, 1))

    if selected_zone:
        month_query = month_query.filter(FiveSAudit.zone == selected_zone)

    month_results = month_query.group_by('month').order_by('month').all()

    monthly_map = {}
    for r in month_results:
        monthly_map[r.month] = {
            'total': r.total or 0,
            'good': r.good or 0,
            'poor': r.poor or 0,
        }

    monthly_stats = []
    current = date(today.year, 1, 1)
    while current <= today:
        month_key = current.strftime('%Y-%m')
        month_label = current.strftime('%b %Y')
        stats = monthly_map.get(month_key, {'total': 0, 'good': 0, 'poor': 0})
        monthly_stats.append({
            'month': month_label,
            'total': stats['total'],
            'good': stats['good'],
            'poor': stats['poor'],
        })
        if current.month == 12:
            current = date(current.year + 1, 1, 1)
        else:
            current = date(current.year, current.month + 1, 1)

    return jsonify({
        'zone_stats': zone_stats,
        'monthly_stats': monthly_stats,
        'selected_zone': selected_zone,
    })


@app.route('/rules')
@login_required
def rules():
    all_rules = Rule.query.order_by(Rule.created_at.desc()).all()
    return render_template('rules.html', rules=all_rules)


@app.route('/rules/add', methods=['GET', 'POST'])
@login_required
def add_rule():
    if request.method == 'POST':
        rule_name = request.form.get('rule_name', '').strip()
        item = request.form.get('item', '').strip()
        required_location = request.form.get('required_location', '').strip()
        description = request.form.get('description', '').strip()

        errors = []
        if not rule_name:
            errors.append('Rule Name is required.')
        if not item:
            errors.append('Item is required.')
        if not required_location:
            errors.append('Required Location is required.')

        if errors:
            for e in errors:
                flash(e, 'error')
            return render_template('rule_form.html', form=request.form)

        attachment_file = request.files.get('file_attachment')
        attachment_name = save_attachment(attachment_file)

        rule = Rule(
            rule_name=rule_name,
            item=item,
            required_location=required_location,
            description=description,
            file_attachment=attachment_name,
        )
        db.session.add(rule)
        db.session.commit()
        flash('Rule created successfully!', 'success')
        return redirect(url_for('rules'))

    return render_template('rule_form.html')


@app.route('/rules/edit/<int:rule_id>', methods=['GET', 'POST'])
@login_required
def edit_rule(rule_id):
    rule = db.session.get(Rule, rule_id)
    if not rule:
        flash('Rule not found.', 'error')
        return redirect(url_for('rules'))

    if request.method == 'POST':
        rule.rule_name = request.form.get('rule_name', '').strip()
        rule.item = request.form.get('item', '').strip()
        rule.required_location = request.form.get('required_location', '').strip()
        rule.description = request.form.get('description', '').strip()
        rule.updated_at = datetime.utcnow()

        errors = []
        if not rule.rule_name:
            errors.append('Rule Name is required.')
        if not rule.item:
            errors.append('Item is required.')
        if not rule.required_location:
            errors.append('Required Location is required.')

        if errors:
            for e in errors:
                flash(e, 'error')
            return render_template('rule_form.html', rule=rule, form=request.form)

        attachment_file = request.files.get('file_attachment')
        if attachment_file and attachment_file.filename:
            old_attachment = rule.file_attachment
            if old_attachment:
                old_path = os.path.join(app.config['UPLOAD_FOLDER'], old_attachment)
                try:
                    os.remove(old_path)
                except OSError:
                    pass
            new_attachment = save_attachment(attachment_file)
            if new_attachment:
                rule.file_attachment = new_attachment

        db.session.commit()
        flash('Rule updated successfully!', 'success')
        return redirect(url_for('rules'))

    return render_template('rule_form.html', rule=rule)


@app.route('/rules/delete/<int:rule_id>', methods=['POST'])
@login_required
def delete_rule(rule_id):
    rule = db.session.get(Rule, rule_id)
    if rule:
        db.session.delete(rule)
        db.session.commit()
        flash('Rule deleted.', 'info')
    return redirect(url_for('rules'))


ALLOWED_PREVIEW_EXTENSIONS = {'pdf', 'png', 'jpg', 'jpeg', 'gif', 'webp'}


@app.route('/rules/attachment/<int:rule_id>')
@login_required
def rule_attachment(rule_id):
    rule = db.session.get(Rule, rule_id)
    if not rule or not rule.file_attachment:
        flash('Attachment not found.', 'error')
        return redirect(url_for('rules'))
    filepath = os.path.join(app.config['UPLOAD_FOLDER'], rule.file_attachment)
    if not os.path.exists(filepath):
        flash('Attachment file is missing on disk.', 'error')
        return redirect(url_for('rules'))
    ext = rule.file_attachment.rsplit('.', 1)[1].lower() if '.' in rule.file_attachment else ''
    mimetype = {
        'pdf': 'application/pdf',
        'docx': 'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
        'doc': 'application/msword',
        'txt': 'text/plain',
        'csv': 'text/csv',
        'json': 'application/json',
        'png': 'image/png',
        'jpg': 'image/jpeg',
        'jpeg': 'image/jpeg',
        'gif': 'image/gif',
        'webp': 'image/webp',
    }.get(ext, 'application/octet-stream')
    return send_file(filepath, as_attachment=False, mimetype=mimetype)


@app.route('/rules/attachment/download/<int:rule_id>')
@login_required
def rule_attachment_download(rule_id):
    rule = db.session.get(Rule, rule_id)
    if not rule or not rule.file_attachment:
        flash('Attachment not found.', 'error')
        return redirect(url_for('rules'))
    filepath = os.path.join(app.config['UPLOAD_FOLDER'], rule.file_attachment)
    if not os.path.exists(filepath):
        flash('Attachment file is missing on disk.', 'error')
        return redirect(url_for('rules'))
    return send_file(filepath, as_attachment=True, download_name=rule.file_attachment)


@app.route('/rules/upload', methods=['GET', 'POST'])
@login_required
def upload_rules():
    # Only allow admin users to upload rules
    if current_user.role != 'admin':
        flash('Access denied. Admin privileges required.', 'error')
        return redirect(url_for('rules'))
    
    if request.method == 'POST':
        if 'rule_file' not in request.files:
            flash('No file part', 'error')
            return redirect(request.url)
        
        file = request.files['rule_file']
        if file.filename == '':
            flash('No selected file', 'error')
            return redirect(request.url)
        
        if file and allowed_rule_file(file.filename):
            filename = save_rule_upload(file)
            if filename:
                filepath = os.path.join(app.config['UPLOAD_FOLDER'], filename)
                try:
                    rules_created = 0
                    errors = []
                    
                    # Parse CSV file
                    if filename.endswith('.csv'):
                        import csv
                        with open(filepath, 'r', encoding='utf-8') as f:
                            reader = csv.DictReader(f)
                            for row_num, row in enumerate(reader, start=2):  # start at 2 since header is row 1
                                try:
                                    rule_name = row.get('rule_name', '').strip()
                                    item = row.get('item', '').strip()
                                    required_location = row.get('required_location', '').strip()
                                    description = row.get('description', '').strip()
                                    
                                    if not rule_name:
                                        errors.append(f'Row {row_num}: Rule Name is required.')
                                        continue
                                    if not item:
                                        errors.append(f'Row {row_num}: Item is required.')
                                        continue
                                    if not required_location:
                                        errors.append(f'Row {row_num}: Required Location is required.')
                                        continue
                                    
                                    rule = Rule(
                                        rule_name=rule_name,
                                        item=item,
                                        required_location=required_location,
                                        description=description,
                                    )
                                    db.session.add(rule)
                                    rules_created += 1
                                except Exception as e:
                                    errors.append(f'Row {row_num}: Error processing row - {str(e)}')
                    
                    # Parse JSON file
                    elif filename.endswith('.json'):
                        import json
                        with open(filepath, 'r', encoding='utf-8') as f:
                            data = json.load(f)
                            if not isinstance(data, list):
                                errors.append('JSON file must contain an array of rule objects')
                            else:
                                for index, item in enumerate(data):
                                    try:
                                        rule_name = item.get('rule_name', '').strip()
                                        item_name = item.get('item', '').strip()
                                        required_location = item.get('required_location', '').strip()
                                        description = item.get('description', '').strip()
                                        
                                        if not rule_name:
                                            errors.append(f'Item {index + 1}: Rule Name is required.')
                                            continue
                                        if not item_name:
                                            errors.append(f'Item {index + 1}: Item is required.')
                                            continue
                                        if not required_location:
                                            errors.append(f'Item {index + 1}: Required Location is required.')
                                            continue
                                            
                                        rule = Rule(
                                            rule_name=rule_name,
                                            item=item_name,
                                            required_location=required_location,
                                            description=description,
                                        )
                                        db.session.add(rule)
                                        rules_created += 1
                                    except Exception as e:
                                        errors.append(f'Item {index + 1}: Error processing item - {str(e)}')
                    
                    # Parse TXT file (simple format: rule_name|item|required_location|description per line)
                    elif filename.endswith('.txt'):
                        with open(filepath, 'r', encoding='utf-8') as f:
                            for line_num, line in enumerate(f, start=1):
                                line = line.strip()
                                if not line:
                                    continue
                                parts = line.split('|')
                                if len(parts) < 3:
                                    errors.append(f'Line {line_num}: Invalid format. Expected: rule_name|item|required_location|description')
                                    continue
                                
                                rule_name = parts[0].strip()
                                item_name = parts[1].strip()
                                required_location = parts[2].strip()
                                description = parts[3].strip() if len(parts) > 3 else ''
                                
                                if not rule_name:
                                    errors.append(f'Line {line_num}: Rule Name is required.')
                                    continue
                                if not item_name:
                                    errors.append(f'Line {line_num}: Item is required.')
                                    continue
                                if not required_location:
                                    errors.append(f'Line {line_num}: Required Location is required.')
                                    continue
                                
                                rule = Rule(
                                    rule_name=rule_name,
                                    item=item_name,
                                    required_location=required_location,
                                    description=description,
                                )
                                db.session.add(rule)
                                rules_created += 1
                    
                    if errors:
                        for error in errors[:5]:  # Show first 5 errors
                            flash(error, 'error')
                        if len(errors) > 5:
                            flash(f'And {len(errors) - 5} more errors...', 'error')
                        db.session.rollback()
                    else:
                        db.session.commit()
                        flash(f'Successfully created {rules_created} rules from {filename}', 'success')
                        return redirect(url_for('rules'))
                        
                except Exception as e:
                    flash(f'Error processing file: {str(e)}', 'error')
                    db.session.rollback()
                finally:
                    # Clean up uploaded file
                    try:
                        os.remove(filepath)
                    except:
                        pass
            else:
                flash('Invalid file type', 'error')
        else:
            flash('Allowed file types are: csv, json, txt', 'error')
        
        return redirect(request.url)
    
    return render_template('rule_upload.html')


@app.route('/audits')
@login_required
def audits():
    all_audits = []
    return render_template(
        'audits.html',
        audits=all_audits,
        plants=PLANTS,
        zones=ZONES,
        zonal_leaders=ZONAL_LEADERS,
        audit_types=AUDIT_TYPES,
    )


def _audit_export_rows(hod_query):
    query = Audit.query.order_by(Audit.created_at.desc())
    if hod_query:
        query = query.filter(Audit.responsible_hod.ilike(f'%{hod_query}%'))
    return query.all()


def _audit_export_columns(audit):
    return [
        audit.id,
        audit.audit_date.strftime('%d-%m-%Y') if audit.audit_date else '',
        audit.plant or '',
        audit.zone or '',
        audit.zonal_leader or '',
        audit.audit_type or '',
        audit.nc_category or '',
        audit.description or '',
        audit.action_taken_details or '',
        audit.responsible_hod or '',
        audit.responsible_email or '',
        audit.target_date.strftime('%d-%m-%Y') if audit.target_date else '',
        (audit.status or '').capitalize(),
    ]


EXPORT_HEADERS = [
    'ID', 'Audit Date', 'Plant', 'Zone', 'Zonal Leader',
    'Audit Type', 'NC Category', 'Description of NC', 'Action Taken',
    'Responsible HOD', 'Responsible Email', 'Target Date', 'Status',
]


@app.route('/audits/export/pdf')
@login_required
def export_audits_pdf():
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib import colors
    from reportlab.platypus import (
        SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer,
    )
    from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.lib.enums import TA_CENTER, TA_LEFT

    hod_query = request.args.get('hod', '').strip()
    audits = _audit_export_rows(hod_query)

    buffer = BytesIO()
    page_width, page_height = landscape(A4)

    doc = SimpleDocTemplate(
        buffer,
        pagesize=landscape(A4),
        rightMargin=15 * mm,
        leftMargin=15 * mm,
        topMargin=28 * mm,
        bottomMargin=18 * mm,
    )

    logo_path = os.path.join(app.static_folder, 'images', 'yg1_images.png')
    export_time = datetime.utcnow().strftime('%d-%m-%Y %H:%M')

    def add_header_footer(canvas, doc_obj):
        canvas.saveState()
        canvas.setFillColor(colors.white)
        canvas.rect(0, page_height - 28 * mm, page_width, 28 * mm, fill=1)
        canvas.setFillColor(colors.HexColor('#2563eb'))
        canvas.setFont('Helvetica-Bold', 15)
        canvas.drawString(doc_obj.leftMargin, page_height - 16 * mm, 'YG1')
        canvas.setFillColor(colors.HexColor('#f5c520'))
        canvas.drawString(doc_obj.leftMargin + 34, page_height - 16 * mm, 'Monitoring')
        canvas.setFillColor(colors.HexColor('#64748b'))
        canvas.setFont('Helvetica', 8)
        filter_note = f'Filtered by HOD: {hod_query}' if hod_query else 'All Records'
        canvas.drawString(doc_obj.leftMargin, page_height - 23, filter_note)
        canvas.setFillColor(colors.HexColor('#94a3b8'))
        canvas.setFont('Helvetica', 7)
        canvas.drawRightString(page_width - doc_obj.rightMargin, page_height - 23, f'Records: {len(audits)}')
        if os.path.exists(logo_path):
            canvas.drawImage(
                logo_path, page_width - doc_obj.rightMargin - 24, page_height - 18 * mm,
                width=24, height=24, preserveAspectRatio=True, mask='auto',
            )
        canvas.setStrokeColor(colors.HexColor('#e2e8f0'))
        canvas.setLineWidth(0.5)
        canvas.line(doc_obj.leftMargin, 18 * mm, page_width - doc_obj.rightMargin, 18 * mm)
        canvas.setFillColor(colors.HexColor('#94a3b8'))
        canvas.setFont('Helvetica', 8)
        canvas.drawString(doc_obj.leftMargin, 8, f'Exported on {export_time}')
        canvas.drawRightString(page_width - doc_obj.rightMargin, 8, f'Page {canvas.getPageNumber()}')
        canvas.restoreState()

    styles = getSampleStyleSheet()
    summary_style = ParagraphStyle(
        'Summary',
        parent=styles['Normal'],
        fontSize=8,
        leading=10,
        alignment=TA_CENTER,
        textColor=colors.HexColor('#64748b'),
        spaceAfter=12,
    )

    elements = []
    filter_str = f' (Filtered by HOD: {hod_query})' if hod_query else ''
    elements.append(Paragraph(
        f'<b style="color:#1e293b; font-size:18px;">YG1 Audit Records{filter_str}</b>',
        ParagraphStyle('H1', parent=styles['Title'], alignment=TA_CENTER, spaceAfter=4),
    ))
    elements.append(Paragraph(
        f'{export_time} &nbsp;|&nbsp; Total Records: {len(audits)}',
        summary_style,
    ))

    cell_style = ParagraphStyle(
        'Cell',
        parent=styles['Normal'],
        fontSize=7,
        leading=9,
        alignment=TA_LEFT,
        textColor=colors.HexColor('#334155'),
        wordWrap='LTR',
    )
    header_style = ParagraphStyle(
        'Header',
        parent=cell_style,
        fontSize=7,
        fontName='Helvetica-Bold',
        textColor=colors.white,
        alignment=TA_CENTER,
        wordWrap='LTR',
    )

    pdf_headers = ['S.No'] + EXPORT_HEADERS[1:]
    table_data = [[Paragraph(h, header_style) for h in pdf_headers]]
    for serial_no, audit in enumerate(audits, start=1):
        cols = _audit_export_columns(audit)
        cols[0] = serial_no
        table_data.append([Paragraph(str(c), cell_style) for c in cols])

    col_widths = [
        10 * mm, 16 * mm, 16 * mm, 16 * mm, 20 * mm, 17 * mm,
        28 * mm, 28 * mm, 22 * mm, 28 * mm, 28 * mm, 18 * mm, 16 * mm,
    ]
    table = Table(table_data, colWidths=col_widths, repeatRows=1, hAlign='LEFT')

    # Color-code the Status column: green for Closed, red for Open
    status_col_index = len(pdf_headers) - 1  # last column
    table_style_commands = [
        ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#2563eb')),
        ('TEXTCOLOR', (0, 0), (-1, 0), colors.white),
        ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
        ('FONTSIZE', (0, 0), (-1, -1), 7),
        ('ALIGN', (0, 0), (-1, -1), 'LEFT'),
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ('GRID', (0, 0), (-1, -1), 0.25, colors.HexColor('#e2e8f0')),
        ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, colors.HexColor('#f8fafc')]),
        ('LEFTPADDING', (0, 0), (-1, -1), 5),
        ('RIGHTPADDING', (0, 0), (-1, -1), 5),
        ('TOPPADDING', (0, 0), (-1, -1), 4),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 4),
    ]
    for row_idx in range(1, len(table_data)):
        status_value = str(table_data[row_idx][status_col_index])
        if status_value.lower() == 'closed':
            table_style_commands.append(('TEXTCOLOR', (status_col_index, row_idx), (status_col_index, row_idx), colors.HexColor('#16a34a')))
            table_style_commands.append(('FONTNAME', (status_col_index, row_idx), (status_col_index, row_idx), 'Helvetica-Bold'))
        elif status_value.lower() == 'open':
            table_style_commands.append(('TEXTCOLOR', (status_col_index, row_idx), (status_col_index, row_idx), colors.HexColor('#dc2626')))
            table_style_commands.append(('FONTNAME', (status_col_index, row_idx), (status_col_index, row_idx), 'Helvetica-Bold'))

    table.setStyle(TableStyle(table_style_commands))
    elements.append(table)

    doc.build(elements, onFirstPage=add_header_footer, onLaterPages=add_header_footer)

    buffer.seek(0)
    return send_file(
        buffer,
        as_attachment=True,
        download_name=f'yg1_audits_{datetime.utcnow().strftime("%Y%m%d_%H%M")}.pdf',
        mimetype='application/pdf',
    )


@app.route('/audits/export/excel')
@login_required
def export_audits_excel():
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill, Alignment, Border, Side

    hod_query = request.args.get('hod', '').strip()
    audits = _audit_export_rows(hod_query)

    wb = Workbook()
    ws = wb.active
    ws.title = 'Audit Records'

    header_font = Font(bold=True, color='FFFFFF', size=11)
    header_fill = PatternFill(start_color='2563EB', end_color='2563EB', fill_type='solid')
    thin_border = Border(
        left=Side(style='thin'), right=Side(style='thin'),
        top=Side(style='thin'), bottom=Side(style='thin'),
    )
    wrap_alignment = Alignment(wrap_text=True, vertical='top', horizontal='left')

    ws.append(EXPORT_HEADERS)
    for cell in ws[1]:
        cell.font = header_font
        cell.fill = header_fill
        cell.alignment = wrap_alignment
        cell.border = thin_border

    for audit in audits:
        row = _audit_export_columns(audit)
        ws.append(row)
        for cell in ws[ws.max_row]:
            cell.border = thin_border
            cell.alignment = wrap_alignment

    column_widths = [10, 14, 14, 14, 16, 14, 30, 26, 20, 24, 14, 12, 14]
    for col_idx, width in enumerate(column_widths, 1):
        ws.column_dimensions[ws.cell(row=1, column=col_idx).column_letter].width = width

    buffer = BytesIO()
    wb.save(buffer)
    buffer.seek(0)

    return send_file(
        buffer,
        as_attachment=True,
        download_name=f'yg1_audits_{datetime.utcnow().strftime("%Y%m%d_%H%M")}.xlsx',
        mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
    )


@app.route('/audits/save', methods=['POST'])
@login_required
def save_audit():
    is_ajax = request.headers.get('X-Requested-With') == 'XMLHttpRequest'
    audit_id = request.form.get('audit_id', type=int)
    audit = db.session.get(Audit, audit_id) if audit_id else None
    if audit_id and not audit:
        if is_ajax:
            return jsonify({'ok': False, 'message': 'Audit record not found.'}), 404
        flash('Audit record not found.', 'error')
        return redirect(url_for('audits'))

    plant = request.form.get('plant', '').strip()
    zone = request.form.get('zone', '').strip()
    zonal_leader = request.form.get('zonal_leader', '').strip()
    nc_category = request.form.get('nc_category', '').strip()
    description = request.form.get('description', '').strip()
    action_taken_details = request.form.get('action_taken_details', '').strip()
    responsible_hod = request.form.get('responsible_hod', '').strip()
    responsible_email = request.form.get('responsible_email', '').strip()
    audit_date = parse_date(request.form.get('audit_date', ''))
    target_date = parse_date(request.form.get('target_date', ''))
    status = request.form.get('status', 'open')
    audit_type = request.form.get('audit_type', '5S Audit')

    errors = []
    if not audit_date:
        errors.append('Audit Date is required.')

    current_plant = audit.plant if audit else ''
    current_zone = audit.zone if audit else ''
    current_leader = audit.zonal_leader if audit else ''
    current_audit_type = audit.audit_type if audit else '5S Audit'
    dropdowns = (
        ('Plant', plant, PLANTS, current_plant),
        ('Zone', zone, ZONES, current_zone),
        ('Zonal Leader', zonal_leader, ZONAL_LEADERS, current_leader),
        ('Audit Type', audit_type, AUDIT_TYPES, current_audit_type),
    )
    for label, value, options, current in dropdowns:
        if value not in options and value != current:
            errors.append(f'Please select a {label} from the dropdown.')

    if not nc_category:
        errors.append('NC Category is required.')
    if not description:
        errors.append('Description of Non Conformity is required.')
    if not responsible_hod:
        errors.append('Responsible HOD is required.')
    if not responsible_email:
        errors.append('Responsible Email is required.')
    if status not in STATUS_OPTIONS:
        errors.append('Please select a valid Status.')

    # Before image is mandatory for new records
    before_file = request.files.get('before_image')
    if not audit_id and (not before_file or not before_file.filename):
        errors.append('Before image is required.')

    if errors:
        if is_ajax:
            return jsonify({'ok': False, 'errors': errors}), 400
        for e in errors:
            flash(e, 'error')
        return redirect(url_for('audits'))

    after_file = request.files.get('after_image')

    if not audit:
        audit = Audit(audit_date=audit_date, zone=zone, zonal_leader=zonal_leader)
        db.session.add(audit)
    else:
        audit.audit_date = audit_date
        audit.updated_at = datetime.utcnow()

    audit.plant = plant
    audit.zone = zone
    audit.zonal_leader = zonal_leader
    audit.nc_category = nc_category
    audit.description = description
    audit.action_taken_details = action_taken_details
    audit.responsible_hod = responsible_hod
    audit.responsible_email = responsible_email
    audit.target_date = target_date
    audit.status = status
    audit.audit_type = audit_type
    if before_file and before_file.filename:
        audit.before_image = save_upload(before_file) or audit.before_image
    if after_file and after_file.filename:
        uploaded_after = save_upload(after_file)
        if uploaded_after:
            audit.after_image = uploaded_after
            audit.status = 'closed'

    db.session.commit()

    if not audit_id:
        create_audit_notification(audit)

        # Target date notifications: overdue or 6 days before
        if audit.target_date:
            today = date.today()
            days_diff = (audit.target_date - today).days
            if days_diff < 0:
                create_target_date_notification(audit, 'overdue')
            elif days_diff <= NOTIFICATION_REMINDER_DAYS:
                create_target_date_notification(audit, 'due_soon')

        msg = 'Audit record saved successfully!'
    else:
        msg = 'Audit record updated successfully!'

    if is_ajax:
        return jsonify({'ok': True, 'message': msg, 'id': audit.id})
    flash(msg, 'success')
    return redirect(url_for('hod_audit_summary') if audit_type == 'HOD Audit' else url_for('five_s_audit_summary'))


@app.route('/audits/add')
@login_required
def add_audit():
    return redirect(url_for('audits'))


@app.route('/audits/edit/<int:audit_id>')
@login_required
def edit_audit(audit_id):
    return redirect(url_for('audits'))



@app.route('/audits/close/<int:audit_id>', methods=['POST'])
@login_required
def close_audit(audit_id):
    audit = db.session.get(Audit, audit_id)
    if audit:
        audit.status = 'closed'
        audit.updated_at = datetime.utcnow()
        db.session.commit()
        flash('Audit record marked as closed.', 'success')
    else:
        flash('Audit record not found.', 'error')
    return redirect(url_for('audits'))


@app.route('/audits/reopen/<int:audit_id>', methods=['POST'])
@login_required
def reopen_audit(audit_id):
    audit = db.session.get(Audit, audit_id)
    if audit:
        audit.status = 'open'
        audit.updated_at = datetime.utcnow()
        db.session.commit()
        flash('Audit record reopened.', 'info')
    else:
        flash('Audit record not found.', 'error')
    return redirect(url_for('audits'))


@app.route('/audits/delete/<int:audit_id>', methods=['POST'])
@login_required
def delete_audit(audit_id):
    audit = db.session.get(Audit, audit_id)
    if audit:
        db.session.delete(audit)
        db.session.commit()
        flash('Audit record deleted.', 'info')
    else:
        flash('Audit record not found.', 'error')
    return redirect(url_for('audits'))


@app.route('/hod-summary')
@login_required
def hod_summary():
    hod_data = db.session.query(
        Audit.responsible_hod,
        db.func.count(Audit.id).label('total'),
        db.func.sum(db.case((Audit.status == 'open', 1), else_=0)).label('open_count'),
        db.func.sum(db.case((Audit.status == 'closed', 1), else_=0)).label('closed_count')
    ).group_by(Audit.responsible_hod).order_by(Audit.responsible_hod).all()
    return render_template('hod_summary.html', hod_data=hod_data)


@app.route('/hod-summary/<path:hod>')
@login_required
def hod_detail(hod):
    selected_date_str = request.args.get('date')
    selected_date = parse_date(selected_date_str)

    base_query = Audit.query.filter(
        Audit.responsible_hod == hod
    ).order_by(Audit.audit_date.desc(), Audit.created_at.desc())

    available_dates = db.session.query(Audit.audit_date).filter(
        Audit.responsible_hod == hod
    ).distinct().order_by(Audit.audit_date.desc()).all()
    available_dates = [d.audit_date for d in available_dates]

    if selected_date:
        audits = base_query.filter(Audit.audit_date == selected_date).all()
    else:
        audits = base_query.all()

    return render_template(
        'hod_detail.html',
        hod=hod,
        audits=audits,
        available_dates=available_dates,
        selected_date=selected_date,
    )


def create_audit_notification(audit):
    subject = f"New Audit Notification: {audit.nc_category} - {audit.plant}"
    plant_info = f"Plant: {audit.plant}\nZone: {audit.zone}"
    body_text = (
        f"A new audit record has been created.\n\n"
        f"Audit Date: {audit.audit_date}\n"
        f"{plant_info}\n"
        f"Zonal Leader: {audit.zonal_leader}\n"
        f"NC Category: {audit.nc_category}\n"
        f"Description: {audit.description}\n"
        f"Responsible HOD: {audit.responsible_hod}\n"
        f"Target Date: {audit.target_date or 'Not set'}\n"
        f"Status: {audit.status}\n\n"
        f"Please take necessary action."
    )
    body_html = (
        f"<h3>New Audit Notification: {audit.nc_category}</h3>"
        f"<p><strong>Plant:</strong> {audit.plant}</p>"
        f"<p><strong>Zone:</strong> {audit.zone}</p>"
        f"<p><strong>Audit Date:</strong> {audit.audit_date}</p>"
        f"<p><strong>Zonal Leader:</strong> {audit.zonal_leader}</p>"
        f"<p><strong>NC Category:</strong> {audit.nc_category}</p>"
        f"<p><strong>Description:</strong> {audit.description}</p>"
        f"<p><strong>Responsible HOD:</strong> {audit.responsible_hod}</p>"
        f"<p><strong>Target Date:</strong> {audit.target_date or 'Not set'}</p>"
        f"<p><strong>Status:</strong> {audit.status}</p>"
        f"<p>Please take necessary action.</p>"
    )

    notification = Notification(
        audit_id=audit.id,
        subject=subject,
        message=body_text,
        responsible_email=audit.responsible_email,
        sent_at=datetime.utcnow(),
    )
    db.session.add(notification)
    db.session.commit()

    sent, error_msg = send_email(audit.responsible_email, subject, body_text, body_html)
    if sent:
        flash(f"Notification email sent to {audit.responsible_email}.", 'success')
    else:
        flash(f"Email failed: {error_msg}", 'error')

    return notification


def create_target_date_notification(audit, kind):
    """Create a notification when a HOD audit target date is overdue or due soon."""
    today = date.today()
    days_diff = (audit.target_date - today).days
    if kind == 'overdue':
        subject = f"Target Date Overdue: {audit.nc_category} - {audit.plant}"
        body_text = (
            f"The target date for this audit has passed.\n\n"
            f"Audit Date: {audit.audit_date}\n"
            f"Plant: {audit.plant}\nZone: {audit.zone}\n"
            f"Zonal Leader: {audit.zonal_leader}\n"
            f"NC Category: {audit.nc_category}\n"
            f"Description: {audit.description}\n"
            f"Responsible HOD: {audit.responsible_hod}\n"
            f"Target Date: {audit.target_date} (overdue by {abs(days_diff)} day(s))\n"
            f"Status: {audit.status}\n\n"
            f"Please take immediate action."
        )
        body_html = (
            f"<h3>Target Date Overdue: {audit.nc_category}</h3>"
            f"<p><strong>Plant:</strong> {audit.plant}</p>"
            f"<p><strong>Zone:</strong> {audit.zone}</p>"
            f"<p><strong>Audit Date:</strong> {audit.audit_date}</p>"
            f"<p><strong>Zonal Leader:</strong> {audit.zonal_leader}</p>"
            f"<p><strong>NC Category:</strong> {audit.nc_category}</p>"
            f"<p><strong>Description:</strong> {audit.description}</p>"
            f"<p><strong>Responsible HOD:</strong> {audit.responsible_hod}</p>"
            f"<p><strong>Target Date:</strong> {audit.target_date} (overdue by {abs(days_diff)} day(s))</p>"
            f"<p><strong>Status:</strong> {audit.status}</p>"
            f"<p>Please take immediate action.</p>"
        )
    else:
        subject = f"Target Date Due Soon: {audit.nc_category} - {audit.plant}"
        body_text = (
            f"The target date for this audit is approaching.\n\n"
            f"Audit Date: {audit.audit_date}\n"
            f"Plant: {audit.plant}\nZone: {audit.zone}\n"
            f"Zonal Leader: {audit.zonal_leader}\n"
            f"NC Category: {audit.nc_category}\n"
            f"Description: {audit.description}\n"
            f"Responsible HOD: {audit.responsible_hod}\n"
            f"Target Date: {audit.target_date} (in {days_diff} day(s))\n"
            f"Status: {audit.status}\n\n"
            f"Please take necessary action before the target date."
        )
        body_html = (
            f"<h3>Target Date Due Soon: {audit.nc_category}</h3>"
            f"<p><strong>Plant:</strong> {audit.plant}</p>"
            f"<p><strong>Zone:</strong> {audit.zone}</p>"
            f"<p><strong>Audit Date:</strong> {audit.audit_date}</p>"
            f"<p><strong>Zonal Leader:</strong> {audit.zonal_leader}</p>"
            f"<p><strong>NC Category:</strong> {audit.nc_category}</p>"
            f"<p><strong>Description:</strong> {audit.description}</p>"
            f"<p><strong>Responsible HOD:</strong> {audit.responsible_hod}</p>"
            f"<p><strong>Target Date:</strong> {audit.target_date} (in {days_diff} day(s))</p>"
            f"<p><strong>Status:</strong> {audit.status}</p>"
            f"<p>Please take necessary action before the target date.</p>"
        )

    notification = Notification(
        audit_id=audit.id,
        subject=subject,
        message=body_text,
        responsible_email=audit.responsible_email,
        sent_at=datetime.utcnow(),
    )
    db.session.add(notification)
    db.session.commit()

    sent, error_msg = send_email(audit.responsible_email, subject, body_text, body_html)
    if sent:
        flash(f"Target date notification email sent to {audit.responsible_email}.", 'success')
    else:
        flash(f"Email failed: {error_msg}", 'error')

    return notification


@app.route('/mail-logs')
@login_required
def mail_logs():
    logs = MailLog.query.order_by(MailLog.sent_at.desc()).limit(100).all()
    return render_template('mail_logs.html', logs=logs)


@app.route('/notifications')
@login_required
def notifications():
    all_notifications = Notification.query.order_by(Notification.sent_at.desc()).all()
    return render_template('notifications.html', notifications=all_notifications)


@app.route('/notifications/acknowledge/<int:notification_id>', methods=['POST'])
@login_required
def acknowledge_notification(notification_id):
    notification = db.session.get(Notification, notification_id)
    if notification:
        notification.acknowledged = True
        db.session.commit()
        flash('Notification acknowledged.', 'success')
    else:
        flash('Notification not found.', 'error')
    return redirect(url_for('notifications'))


@app.route('/notifications/resend/<int:notification_id>', methods=['POST'])
@login_required
def resend_notification(notification_id):
    notification = db.session.get(Notification, notification_id)
    if notification:
        audit = db.session.get(Audit, notification.audit_id)
        if audit:
            sent, error_msg = send_email(
                notification.responsible_email,
                notification.subject,
                notification.message,
                f"<h3>{notification.subject}</h3><p>{notification.message.replace(chr(10), '<br>')}</p>"
            )
            if sent:
                flash(f"Notification resent to {notification.responsible_email}.", 'success')
            else:
                flash(f"Email failed: {error_msg}", 'error')
        else:
            flash('Associated audit not found.', 'error')
    else:
        flash('Notification not found.', 'error')
    return redirect(url_for('notifications'))


@app.route('/test-email')
@login_required
def test_email():
    try:
        resend.api_key = os.getenv('RESEND_API_KEY')

        if not resend.api_key:
            return 'RESEND_API_KEY is missing in .env file', 500

        recipient = request.args.get('email', '').strip()

        if not recipient:
            return 'Usage: /test-email?email=your@email.com', 400

        params = {
            "from": os.getenv('RESEND_FROM_EMAIL', 'onboarding@resend.dev'),
            "to": [recipient],
            "subject": "YG1 Monitoring - Test Email",
            "html": """
                <h2>YG1 Monitoring System</h2>
                <p>Hello,</p>
                <p>This is a test email from the YG1 Monitoring System.</p>
                <p>Resend email integration is working successfully.</p>
            """
        }

        response = resend.Emails.send(params)

        return f"Email sent successfully to {recipient}! Response: {response}", 200

    except Exception as e:
        return f"Email failed: {str(e)}", 500


def _initialize_app():
    """Create tables, run migrations, and seed the default admin user.

    Runs on import so the DB is ready under gunicorn/WSGI too, not only
    when launched with `python app.py`."""
    with app.app_context():
        # Skip create_all in flask CLI mode (flask db commands handle schema)
        import sys
        if 'flask' not in sys.argv[0].lower() and 'migrate' not in ' '.join(sys.argv):
            try:
                db.create_all()
            except Exception as e:
                print(f'[WARN] create_all skipped: {e}')
        run_migrations()

        try:
            if not User.query.filter_by(username='admin').first():
                admin = User(username='admin', email='admin@company.com', role='admin')
                admin.set_password('Admin@123')
                db.session.add(admin)
                db.session.commit()
                print('[OK] Default admin created: username="admin" password="Admin@123"')
        except Exception as e:
            print(f'[WARN] Admin seed skipped: {e}')
            db.session.rollback()


_initialize_app()


@app.context_processor
def inject_notification_count():
    """Make unacknowledged notification count available to all templates."""
    try:
        count = Notification.query.filter_by(acknowledged=False).count()
    except Exception:
        count = 0
    return dict(notification_count=count)


if __name__ == '__main__':
    if os.environ.get('WERKZEUG_RUN_MAIN') == 'true':
        _start_notification_reminder_scheduler()
        print('[OK] Notification reminder scheduler started (checks every %ds)' % REMINDER_CHECK_INTERVAL)

    app.run(debug=True)
    
    
