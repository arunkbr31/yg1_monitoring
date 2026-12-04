from extensions import db
from flask_login import UserMixin
from werkzeug.security import generate_password_hash, check_password_hash
from datetime import datetime
import json


class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False, index=True)
    email = db.Column(db.String(120), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(256), nullable=False)
    role = db.Column(db.String(20), nullable=False, default='coordinator')
    is_active = db.Column(db.Boolean, default=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)

    def __repr__(self):
        return f'<User {self.username}>'


class Rule(db.Model):
    rule_name = db.Column(db.String(120), nullable=False)
    item = db.Column(db.String(100), nullable=False)
    required_location = db.Column(db.String(200), nullable=False)
    description = db.Column(db.Text)
    file_attachment = db.Column(db.String(200))

    id = db.Column(db.Integer, primary_key=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    def __repr__(self):
        return f'<Rule {self.rule_name}>'


class Audit(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    audit_date = db.Column(db.Date, nullable=False)
    ygct_plant1 = db.Column(db.String(100), nullable=False)
    ygct_plant2 = db.Column(db.String(100), nullable=False, default='')
    ygct_plant3 = db.Column(db.String(100), nullable=False, default='')
    zone = db.Column(db.String(100), nullable=False, default='')
    zonal_leader = db.Column(db.String(100), nullable=False)
    nc_category = db.Column(db.String(100), nullable=False)
    description = db.Column(db.Text, nullable=False)
    before_image = db.Column(db.String(200))
    after_image = db.Column(db.String(200))
    action_taken_details = db.Column(db.Text)
    responsible_hod = db.Column(db.String(100), nullable=False)
    responsible_email = db.Column(db.String(120), nullable=False)
    target_date = db.Column(db.Date)
    status = db.Column(db.String(20), nullable=False, default='open')
    audit_type = db.Column(db.String(20), nullable=False, default='5S Audit')
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    notifications = db.relationship('Notification', backref='audit', lazy=True, cascade='all, delete-orphan')

    @property
    def plant(self):
        return self.ygct_plant1 or self.ygct_plant2 or self.ygct_plant3 or ''

    @plant.setter
    def plant(self, value):
        value = (value or '').strip()
        index = {'Plant 1': 'ygct_plant1', 'Plant 2': 'ygct_plant2', 'Plant 3': 'ygct_plant3'}.get(value)
        if not index:
            return
        for column in ('ygct_plant1', 'ygct_plant2', 'ygct_plant3'):
            setattr(self, column, value if column == index else '')

    def __repr__(self):
        return f'<Audit {self.id} - {self.nc_category}>'


class Notification(db.Model):
    __tablename__ = 'notification'
    id = db.Column(db.Integer, primary_key=True)
    audit_id = db.Column(db.Integer, db.ForeignKey('audit.id'), nullable=False)
    subject = db.Column(db.String(200), nullable=False)
    message = db.Column(db.Text, nullable=False)
    responsible_email = db.Column(db.String(120), nullable=False)
    sent_at = db.Column(db.DateTime, default=datetime.utcnow)
    acknowledged = db.Column(db.Boolean, default=False)
    reminder_sent_at = db.Column(db.DateTime, nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    def __repr__(self):
        return f'<Notification {self.id} - {self.subject}>'


class Alert(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    audit_id = db.Column(db.Integer, db.ForeignKey('audit.id'), nullable=False)
    subject = db.Column(db.String(200), nullable=False)
    message = db.Column(db.Text, nullable=False)
    responsible_email = db.Column(db.String(120), nullable=False)
    sent_at = db.Column(db.DateTime, default=datetime.utcnow)
    acknowledged = db.Column(db.Boolean, default=False)
    reminder_sent_at = db.Column(db.DateTime, nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    def __repr__(self):
        return f'<Alert {self.id} - {self.subject}>'


class MailLog(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    recipient = db.Column(db.String(120), nullable=False)
    subject = db.Column(db.String(200), nullable=False)
    body = db.Column(db.Text)
    status = db.Column(db.String(20), nullable=False)  # sent / failed
    error = db.Column(db.Text)
    sent_at = db.Column(db.DateTime, default=datetime.utcnow)

    def __repr__(self):
        return f'<MailLog {self.id} - {self.recipient} - {self.status}>'


class NCR(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    document_no = db.Column(db.String(50), nullable=False, unique=True)
    date_of_creation = db.Column(db.Date, nullable=False)
    product = db.Column(db.String(100), nullable=False)
    tool_type = db.Column(db.String(100), nullable=False)
    issued_by = db.Column(db.String(100), nullable=False)
    issued_dept = db.Column(db.String(100), nullable=False)
    wo_no = db.Column(db.String(50), nullable=False)
    edp_no = db.Column(db.String(50), nullable=False)
    date_of_submission = db.Column(db.Date, nullable=False)
    as_on_date_days = db.Column(db.Integer, nullable=False, default=0)
    four_m = db.Column(db.String(200), nullable=False)
    type_of_defect = db.Column(db.String(100), nullable=False)
    defect_reason = db.Column(db.Text, nullable=False)
    wo_quantity = db.Column(db.Integer, nullable=False, default=0)
    problem_quantity = db.Column(db.Integer, nullable=False, default=0)
    problem_rate = db.Column(db.Float, nullable=False, default=0.0)
    process_generated = db.Column(db.String(200), nullable=False)
    operator = db.Column(db.String(100), nullable=False)
    processing_result = db.Column(db.Text, nullable=False)
    final_result = db.Column(db.Text, nullable=False)
    status = db.Column(db.String(20), nullable=False, default='open')
    reminder_1 = db.Column(db.String(200))
    completed_date = db.Column(db.Date)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    # --- NCR Form extended fields ---
    date_of_release = db.Column(db.Date)
    prepared_by = db.Column(db.String(100))
    verified_by = db.Column(db.String(100))
    quality_prepared_by = db.Column(db.String(100))
    quality_verified_by = db.Column(db.String(100))
    production_prepared_by = db.Column(db.String(100))
    production_verified_by = db.Column(db.String(100))
    quality_head = db.Column(db.String(100))
    plant_head = db.Column(db.String(100))
    occurrence_department = db.Column(db.String(100))
    nature_of_defect = db.Column(db.Text)
    defective_parameter = db.Column(db.String(200))
    decision_processing = db.Column(db.String(50))  # special_allowance / rework / scrap / lot_conversion
    problem_identified_by = db.Column(db.String(100))  # process / inspection / self_inspection
    cause_man = db.Column(db.String(200))
    cause_machine = db.Column(db.String(200))
    cause_method = db.Column(db.String(200))
    cause_material = db.Column(db.String(200))
    cause_tooling = db.Column(db.String(200))
    immediate_action = db.Column(db.Text)
    immediate_responsibility = db.Column(db.String(100))
    immediate_target_date = db.Column(db.Date)
    immediate_status = db.Column(db.String(50))
    essential_countermeasure = db.Column(db.Text)
    essential_responsibility = db.Column(db.String(100))
    essential_target_date = db.Column(db.Date)
    essential_status = db.Column(db.String(50))
    preventive_action = db.Column(db.Text)
    preventive_responsibility = db.Column(db.String(100))
    preventive_target_date = db.Column(db.Date)
    preventive_status = db.Column(db.String(50))
    final_result_decision = db.Column(db.String(10))  # 1 / 2 / 3 / 4
    operator_commitment = db.Column(db.String(200))
    operator_signature = db.Column(db.String(200))
    trainer_signature = db.Column(db.String(200))
    quality_verification_status = db.Column(db.String(50))
    quality_verified_by = db.Column(db.String(100))
    quality_verification_date = db.Column(db.Date)
    quality_signature = db.Column(db.String(200))
    # Decision responsible
    decision_date = db.Column(db.Date)
    decision_responsible = db.Column(db.String(100))
    decision_signature = db.Column(db.String(200))
    # Cause check / manager columns
    check_man = db.Column(db.String(200))
    check_machine = db.Column(db.String(200))
    check_method = db.Column(db.String(200))
    check_material = db.Column(db.String(200))
    check_tooling = db.Column(db.String(200))
    dept_manager_man = db.Column(db.String(200))
    dept_manager_machine = db.Column(db.String(200))
    dept_manager_method = db.Column(db.String(200))
    dept_manager_material = db.Column(db.String(200))
    dept_manager_tooling = db.Column(db.String(200))
    prod_manager_man = db.Column(db.String(200))
    prod_manager_machine = db.Column(db.String(200))
    prod_manager_method = db.Column(db.String(200))
    prod_manager_material = db.Column(db.String(200))
    prod_manager_tooling = db.Column(db.String(200))
    # History
    history_work_date = db.Column(db.Date)
    history_machine_no = db.Column(db.String(100))
    history_worker = db.Column(db.String(100))
    # Basic rules compliance
    rule_setup = db.Column(db.String(20))
    rule_initial = db.Column(db.String(20))
    rule_double = db.Column(db.String(20))
    rule_self = db.Column(db.String(20))
    # Problem identified by (comma-separated checkboxes)
    problem_identified_process = db.Column(db.String(20))
    problem_identified_inspection = db.Column(db.String(20))
    problem_identified_inprocess = db.Column(db.String(20))
    problem_identified_final = db.Column(db.String(20))
    problem_identified_self = db.Column(db.String(20))
    confirm_operator = db.Column(db.String(20))
    confirm_inspector = db.Column(db.String(20))
    self_inspection_executed = db.Column(db.String(20))
    self_inspection_not_executed = db.Column(db.String(20))

    # --- Approval Workflow fields ---
    approval_status = db.Column(db.String(40), default='draft')  # draft, investigation, prod_head_review, quality_verify, qh_review, ph_review, approved, rejected
    
    # Step 1: Quality Engineer/Supervisor raises NCR (handled at form creation)
    qe_raised_by = db.Column(db.String(100))
    qe_raised_date = db.Column(db.Date)
    
    # Step 2: Production/Main/Technician Investigation (within 3 days)
    investigation_by = db.Column(db.String(100))  # Production/Main/Technician
    investigation_email = db.Column(db.String(120))
    investigation_date = db.Column(db.Date)
    investigation_signature = db.Column(db.String(200))
    investigation_method = db.Column(db.String(100))  # fishbone, 5_why, etc.
    investigation_root_cause = db.Column(db.Text)
    investigation_corrective_action = db.Column(db.Text)
    investigation_preventive_action = db.Column(db.Text)
    
    # Step 3: Production Head Review
    prod_head_approver_name = db.Column(db.String(100))
    prod_head_approver_date = db.Column(db.Date)
    prod_head_approver_signature = db.Column(db.String(200))
    prod_head_comments = db.Column(db.Text)
    prod_head_decision = db.Column(db.String(20))  # approved / rejected
    
    # Step 4: Quality Team Verification (within 1 day)
    quality_verify_by = db.Column(db.String(100))
    quality_verify_date = db.Column(db.Date)
    quality_verify_signature = db.Column(db.String(200))
    quality_verify_comments = db.Column(db.Text)
    quality_verify_decision = db.Column(db.String(20))  # approved / send_back
    
    # Step 5: Quality Head Review (if no defect from quality verification)
    qh_approver_name = db.Column(db.String(100))
    qh_approver_date = db.Column(db.Date)
    qh_approver_signature = db.Column(db.String(200))
    qh_comments = db.Column(db.Text)
    qh_decision = db.Column(db.String(20))  # approved / rejected
    
    # Step 6: Plant Head Final Approval (within 1 day)
    ph_approver_name = db.Column(db.String(100))
    ph_approver_date = db.Column(db.Date)
    ph_approver_signature = db.Column(db.String(200))
    ph_comments = db.Column(db.Text)
    ph_decision = db.Column(db.String(20))  # approved / rejected

    def __repr__(self):
        return f'<NCR {self.id} - {self.document_no}>'


class FiveSAudit(db.Model):
    __tablename__ = 'five_s_audit'
    id = db.Column(db.Integer, primary_key=True)
    audit_date = db.Column(db.Date, nullable=False)
    plant = db.Column(db.String(100), nullable=False, default='')
    auditor = db.Column(db.String(100), nullable=False)
    zone = db.Column(db.String(100), nullable=False)
    status = db.Column(db.String(20), nullable=False, default='open')
    scores = db.Column(db.Text, nullable=False, default='')
    remarks = db.Column(db.Text, nullable=False, default='')
    auditee = db.Column(db.String(100), nullable=False, default='')
    responses = db.Column(db.Text, nullable=False, default='{}')
    total_score = db.Column(db.Float, default=0.0)
    max_score = db.Column(db.Float, default=0.0)
    percentage = db.Column(db.Float, default=0.0)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    def get_responses(self):
        return json.loads(self.responses or '{}')

    def __repr__(self):
        return f'<FiveSAudit {self.id} - {self.zone} - {self.audit_date}>'


class GembaCheckSheet(db.Model):
    __tablename__ = 'gemba_check_sheet'
    id = db.Column(db.Integer, primary_key=True)
    organizer_name = db.Column(db.String(120), nullable=False, default='')
    agenda = db.Column(db.Text, nullable=False, default='')
    rows_json = db.Column(db.Text, nullable=False, default='[]')
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    def get_rows(self):
        try:
            return json.loads(self.rows_json or '[]')
        except Exception:
            return []

    def __repr__(self):
        return f'<GembaCheckSheet {self.id} - {self.organizer_name}>'
