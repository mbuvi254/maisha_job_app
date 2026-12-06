"""Employer verification and job moderation are independent of email verification."""

def ensure_review_schema(conn):
    with conn.cursor() as cursor:
        cursor.execute('''CREATE TABLE IF NOT EXISTS employer_kyc (
            user_id CHAR(36) PRIMARY KEY, hiring_type VARCHAR(20) NOT NULL,
            organization_name VARCHAR(255) NOT NULL, registration_number VARCHAR(120) NULL,
            document_filename VARCHAR(255) NOT NULL, document_name VARCHAR(255) NOT NULL,
            status VARCHAR(20) NOT NULL DEFAULT 'pending', revision INT NOT NULL DEFAULT 1,
            submitted_at DATETIME NOT NULL, reviewed_at DATETIME NULL,
            reviewed_by CHAR(36) NULL, review_note TEXT NULL,
            FOREIGN KEY (user_id) REFERENCES users(id)
        ) ENGINE=InnoDB''')
        cursor.execute('''CREATE TABLE IF NOT EXISTS review_events (
            id CHAR(36) PRIMARY KEY, reviewer_id CHAR(36) NOT NULL,
            target_kind VARCHAR(20) NOT NULL, target_id CHAR(36) NOT NULL,
            revision INT NOT NULL, decision VARCHAR(20) NOT NULL, reason TEXT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (reviewer_id) REFERENCES users(id),
            INDEX review_target (target_kind,target_id,created_at)
        ) ENGINE=InnoDB''')
        cursor.execute("SELECT TABLE_NAME FROM information_schema.TABLES WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='jobs'")
        if cursor.fetchone():
            for field, definition in (
                ('moderation_status', "VARCHAR(20) NOT NULL DEFAULT 'pending'"),
                ('moderation_revision', 'INT NOT NULL DEFAULT 1'),
                ('reviewed_by', 'CHAR(36) NULL'), ('reviewed_at','DATETIME NULL'), ('review_note','TEXT NULL')):
                cursor.execute('SHOW COLUMNS FROM jobs LIKE %s', (field,))
                if not cursor.fetchone():
                    cursor.execute(f'ALTER TABLE jobs ADD COLUMN {field} {definition}')
    conn.commit()
