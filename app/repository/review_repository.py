"""Transactional, auditable staff decisions with stale-review protection."""
import uuid
from app.database.database import Database


class ReviewRepository:
    def own_kyc(self, user_id):
        conn = Database().get_connection()
        try:
            with conn.cursor() as cursor:
                cursor.execute('SELECT * FROM employer_kyc WHERE user_id=%s', (user_id,))
                return cursor.fetchone()
        finally:
            conn.close()

    def submit_kyc(self, user_id, data):
        conn = Database().get_connection()
        try:
            with conn.cursor() as cursor:
                cursor.execute('''INSERT INTO employer_kyc
                    (user_id,hiring_type,organization_name,registration_number,document_filename,document_name,submitted_at)
                    VALUES (%s,%s,%s,%s,%s,%s,NOW()) ON DUPLICATE KEY UPDATE
                    hiring_type=VALUES(hiring_type),organization_name=VALUES(organization_name),
                    registration_number=VALUES(registration_number),document_filename=VALUES(document_filename),
                    document_name=VALUES(document_name),submitted_at=NOW(),status='pending',revision=revision+1,
                    reviewed_by=NULL,reviewed_at=NULL,review_note=NULL''',
                    (user_id, data['hiring_type'], data['organization_name'], data.get('registration_number'),
                     data['document_filename'], data['document_name']))
            conn.commit()
        finally:
            conn.close()

    def queues(self):
        conn = Database().get_connection()
        try:
            with conn.cursor() as cursor:
                cursor.execute('''SELECT k.*,u.first_name,u.last_name,u.email FROM employer_kyc k
                    JOIN users u ON u.id=k.user_id WHERE k.status='pending' ORDER BY k.submitted_at''')
                kyc = cursor.fetchall()
                cursor.execute('''SELECT j.*,u.first_name,u.last_name,u.email,k.status AS kyc_status,
                    (SELECT i.rate_code FROM job_post_invoices i WHERE i.job_id=j.id ORDER BY i.created_at DESC LIMIT 1) AS pricing_category,
                    (SELECT i.duration_days FROM job_post_invoices i WHERE i.job_id=j.id ORDER BY i.created_at DESC LIMIT 1) AS quoted_days
                    FROM jobs j JOIN users u ON u.id=j.employer_id
                    LEFT JOIN employer_kyc k ON k.user_id=u.id
                    WHERE j.moderation_status='pending' AND j.posting_status<>'draft' ORDER BY j.created_at''')
                jobs = cursor.fetchall()
                cursor.execute('''SELECT e.*,u.first_name,u.last_name FROM review_events e
                    JOIN users u ON u.id=e.reviewer_id ORDER BY e.created_at DESC LIMIT 30''')
                events = cursor.fetchall()
            return dict(kyc=kyc,jobs=jobs,events=events)
        finally:
            conn.close()

    def decide(self, kind, target_id, reviewer_id, decision, revision, reason):
        if kind not in {'kyc','job'} or decision not in {'approved','rejected'}:
            raise ValueError('Choose approve or reject.')
        if decision == 'rejected' and not reason.strip():
            raise ValueError('A rejection reason is required.')
        conn = Database().get_connection()
        try:
            conn.begin()
            with conn.cursor() as cursor:
                if kind == 'kyc':
                    cursor.execute('SELECT * FROM employer_kyc WHERE user_id=%s FOR UPDATE', (target_id,))
                    row = cursor.fetchone()
                    owner = target_id
                    version = row['revision'] if row else None
                else:
                    cursor.execute('SELECT employer_id FROM jobs WHERE id=%s', (target_id,))
                    job = cursor.fetchone()
                    if not job:
                        raise ValueError('Job not found.')
                    owner = job['employer_id']
                    cursor.execute('SELECT status FROM employer_kyc WHERE user_id=%s FOR UPDATE', (owner,))
                    kyc = cursor.fetchone()
                    cursor.execute('SELECT * FROM jobs WHERE id=%s FOR UPDATE', (target_id,))
                    row = cursor.fetchone()
                    version = row['moderation_revision'] if row else None
                    if decision == 'approved' and (not kyc or kyc['status'] != 'approved'):
                        raise ValueError('Approve employer KYC before publishing this job.')
                if str(owner) == str(reviewer_id):
                    raise ValueError('You cannot review your own employer verification or job.')
                if not row or int(version) != revision or row['status' if kind == 'kyc' else 'moderation_status'] != 'pending':
                    raise ValueError('This submission has changed or was already reviewed. Refresh the queue.')
                table, key, status = ('employer_kyc','user_id','status') if kind == 'kyc' else ('jobs','id','moderation_status')
                cursor.execute(f'UPDATE {table} SET {status}=%s,reviewed_by=%s,reviewed_at=NOW(),review_note=%s WHERE {key}=%s',
                               (decision,reviewer_id,reason.strip()[:2000],target_id))
                cursor.execute('INSERT INTO review_events (id,reviewer_id,target_kind,target_id,revision,decision,reason) VALUES (%s,%s,%s,%s,%s,%s,%s)',
                               (str(uuid.uuid4()),reviewer_id,kind,target_id,revision,decision,reason.strip()[:2000]))
            from app.services.posting_service import activate_ready
            with conn.cursor() as cursor:
                if kind=='job':
                    activate_ready(cursor,target_id)
                elif decision=='approved':
                    cursor.execute("SELECT id FROM jobs WHERE employer_id=%s AND posting_status='awaiting_approval' ORDER BY id FOR UPDATE",(target_id,))
                    for job in cursor.fetchall():activate_ready(cursor,job['id'])
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()
