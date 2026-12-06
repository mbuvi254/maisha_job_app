from app.database.database import Database
import uuid


class JobRepository:

    def get_connection(self):
        return Database().get_connection()

    def fetch_by_employer_id(self, employer_id):
        conn = self.get_connection()
        cursor = conn.cursor()

        cursor.execute(
            """
            SELECT
                j.*,
                jc.name AS category_name,
                jc.industry_id AS industry_id,
                i.name AS industry_name,
                k.status AS employer_kyc_status
            FROM jobs j
            LEFT JOIN job_categories jc ON jc.id = j.category_id
            LEFT JOIN industries i ON i.id = jc.industry_id
            LEFT JOIN employer_kyc k ON k.user_id = j.employer_id
            WHERE j.employer_id=%s
            ORDER BY j.created_at DESC
            """,
            (employer_id,)
        )
        rows = cursor.fetchall()

        cursor.close()
        conn.close()
        return rows

    def fetch_by_id(self, job_id):
        conn = self.get_connection()
        cursor = conn.cursor()

        cursor.execute(
            """
            SELECT
                j.*,
                jc.name AS category_name,
                jc.industry_id AS industry_id,
                i.name AS industry_name,
                k.status AS employer_kyc_status
            FROM jobs j
            LEFT JOIN job_categories jc ON jc.id = j.category_id
            LEFT JOIN industries i ON i.id = jc.industry_id
            LEFT JOIN employer_kyc k ON k.user_id = j.employer_id
            WHERE j.id=%s
            LIMIT 1
            """,
            (job_id,),
        )
        row = cursor.fetchone()

        cursor.close()
        conn.close()
        return row

    JOB_FIELDS = ('employer_id','category_id','title','description','skills','experience_level',
        'ai_enabled','is_technical','resume_required','deadline','responsibilities','requirements',
        'who_should_apply','salary_insight','location','employment_type','work_mode','pay_period',
        'currency','pay_min','pay_max','accommodation','schedule')

    def insert(self, data):
        conn = self.get_connection()
        job_id = str(uuid.uuid4())
        try:
            with conn.cursor() as cursor:
                columns = ('id','moderation_status') + self.JOB_FIELDS
                cursor.execute('INSERT INTO jobs (' + ','.join(columns) + ') VALUES (' + ','.join(['%s']*len(columns)) + ')',
                               (job_id,'draft') + tuple(data.get(field) for field in self.JOB_FIELDS))
            conn.commit()
            return job_id
        finally:
            conn.close()

    def update(self, job_id, data):
        conn = self.get_connection()
        try:
            with conn.cursor() as cursor:
                fields = tuple(field for field in self.JOB_FIELDS if field != 'employer_id')
                cursor.execute('UPDATE jobs SET ' + ','.join(field+'=%s' for field in fields) +
                    ",moderation_status=IF(posting_status='draft','draft','pending'),moderation_revision=moderation_revision+1,reviewed_by=NULL,reviewed_at=NULL,review_note=NULL WHERE id=%s AND employer_id=%s",
                    tuple(data.get(field) for field in fields) + (job_id,data.get('employer_id')))
                updated = cursor.rowcount > 0
            conn.commit()
            return updated
        finally:
            conn.close()

    def fetch_all(self, industry_id=None, category_id=None, experience_level=None, hide_expired=True, employment_type=None, work_mode=None, accommodation=None):
        conn = self.get_connection()
        cursor = conn.cursor()

        query = """
            SELECT
                j.*,
                jc.name AS category_name,
                jc.industry_id AS industry_id,
                i.name AS industry_name,
                k.status AS employer_kyc_status
            FROM jobs j
            LEFT JOIN job_categories jc ON jc.id = j.category_id
            LEFT JOIN industries i ON i.id = jc.industry_id
            LEFT JOIN employer_kyc k ON k.user_id = j.employer_id
        """
        params = []
        conditions = []
        if hide_expired:
            conditions.append("(j.deadline IS NULL OR j.deadline > NOW())")
            conditions.append("j.moderation_status='approved'")
            conditions.append("k.status='approved'")
            conditions.append("j.posting_status='live' AND j.live_from<=UTC_TIMESTAMP() AND j.live_until>UTC_TIMESTAMP()")
        for field,value in [('employment_type',employment_type),('work_mode',work_mode),('accommodation',accommodation)]:
            if value:
                conditions.append(f'j.{field}=%s')
                params.append(value)
        if industry_id:
            conditions.append("i.id=%s")
            params.append(industry_id)
        if category_id:
            conditions.append("jc.id=%s")
            params.append(category_id)
        if experience_level:
            conditions.append("j.experience_level=%s")
            params.append(experience_level)
        if conditions:
            query += " WHERE " + " AND ".join(conditions)
        query += " ORDER BY j.created_at DESC"

        cursor.execute(query, tuple(params))
        rows = cursor.fetchall()

        cursor.close()
        conn.close()
        return rows
