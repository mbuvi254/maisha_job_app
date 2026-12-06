"""Paid posting records: invoices are immutable quotes, payments are unique receipts."""
def ensure_posting_schema(conn):
    with conn.cursor() as c:
        for name,definition in [('posting_status',"VARCHAR(24) NOT NULL DEFAULT 'draft'"),('live_from','DATETIME NULL'),('live_until','DATETIME NULL')]:
            c.execute('SHOW COLUMNS FROM jobs LIKE %s',(name,))
            if not c.fetchone():c.execute(f'ALTER TABLE jobs ADD COLUMN {name} {definition}')
        c.execute('''CREATE TABLE IF NOT EXISTS job_post_invoices (
            id CHAR(36) PRIMARY KEY, number VARCHAR(12) NOT NULL UNIQUE,job_id CHAR(36) NOT NULL,
            employer_id CHAR(36) NOT NULL,months INT NOT NULL,amount DECIMAL(12,2) NOT NULL,
            paybill VARCHAR(20) NOT NULL,status VARCHAR(20) NOT NULL DEFAULT 'unpaid',
            paid_at DATETIME NULL,activated_at DATETIME NULL,created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (job_id) REFERENCES jobs(id),FOREIGN KEY (employer_id) REFERENCES users(id),
            INDEX job_invoice(job_id,created_at)) ENGINE=InnoDB''')
        for field,definition in [('quote_snapshot','LONGTEXT NULL'),('posting_kind',"VARCHAR(20) NOT NULL DEFAULT 'initial'"),('duration_days','INT NULL'),('rate_code','VARCHAR(30) NULL'),('advert_tier','VARCHAR(20) NULL'),('minimum_days_snapshot','INT NULL')]:
            c.execute('SHOW COLUMNS FROM job_post_invoices LIKE %s',(field,))
            if not c.fetchone():c.execute(f'ALTER TABLE job_post_invoices ADD COLUMN {field} {definition}')
        c.execute('''CREATE TABLE IF NOT EXISTS posting_payment_attempts (
            id CHAR(36) PRIMARY KEY,invoice_id CHAR(36) NOT NULL,checkout_id VARCHAR(120) NULL UNIQUE,
            phone VARCHAR(16) NOT NULL,status VARCHAR(24) NOT NULL DEFAULT 'initiating',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,FOREIGN KEY (invoice_id) REFERENCES job_post_invoices(id)) ENGINE=InnoDB''')
        c.execute('''CREATE TABLE IF NOT EXISTS posting_payments (
            receipt VARCHAR(40) PRIMARY KEY,invoice_id CHAR(36) NOT NULL,amount DECIMAL(12,2) NOT NULL,
            source VARCHAR(20) NOT NULL,created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (invoice_id) REFERENCES job_post_invoices(id)) ENGINE=InnoDB''')
    conn.commit()
    from app.database.pricing_schema import ensure_pricing_schema
    ensure_pricing_schema(conn)
