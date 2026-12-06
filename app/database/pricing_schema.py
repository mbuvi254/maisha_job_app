"""Editable commercial catalog. Seeding never overwrites an operator's price edits."""
JOB_RATES=[
 ('casual','Casual labour',50,150,7),('domestic','Domestic workers',100,250,14),
 ('farm','Farm workers',100,250,14),('artisan','Skilled artisans',150,350,14),
 ('construction','Construction workers',200,500,14),('internship','Internship',0,300,30),
 ('attachment','Attachment',0,200,30),('hospitality','Hospitality',300,750,30),
 ('retail','Retail and shop attendants',300,750,30),('transport','Transport and logistics',500,1000,30),
 ('sme','SME jobs',500,1000,30),('professional','Professional jobs',1000,2000,30),
 ('corporate','Corporate jobs',1500,3000,45),('healthcare','Healthcare jobs',1500,3000,45),
 ('ngo','NGO jobs',2500,5000,45),('government','Government jobs',0,5000,45),
 ('executive','Executive jobs',5000,10000,60),('international','International jobs',5000,10000,60),
 ('volunteer','Volunteer opportunities',0,300,30)]
SUBSCRIPTIONS=[('individual','Individual',299,5,'domestic,casual'),('small_business','Small Business',1499,5,'sme'),
 ('business_pro','Business Pro',4999,10,'professional'),('corporate','Corporate',9999,15,'corporate'),
 ('agency','Recruitment Agency',19999,50,'standard'),('enterprise','Enterprise',49999,150,'standard'),
 ('institution','Government & Institutions',None,None,'custom')]
ADDONS=[('featured_boost','Featured advertisement boost',200,2000,'per_advert'),
 ('urgent_badge','Urgent hiring badge',100,500,'per_advert'),('sms','SMS candidate notifications',100,100,'50_sms'),
 ('ai_description','AI job description generation',50,50,'per_job'),('ai_screening','AI candidate screening',300,300,'per_job'),
 ('ai_interview','AI interview assessment',500,500,'per_candidate'),('cv_improvement','Optional AI CV improvement',100,100,'per_cv'),
 ('background_check','Employer background verification',500,500,'per_employer'),('managed_recruitment','Managed recruitment',None,None,'custom'),
 ('careers_page','Branded company careers page',3000,3000,'per_month'),('api_access','Recruitment API access',10000,10000,'per_month')]


def ensure_pricing_schema(conn):
    with conn.cursor() as c:
        c.execute('''CREATE TABLE IF NOT EXISTS job_advert_rates (
            code VARCHAR(30) PRIMARY KEY,label VARCHAR(100) NOT NULL,standard_price DECIMAL(12,2) NOT NULL,
            featured_price DECIMAL(12,2) NOT NULL,duration_days INT NOT NULL,currency CHAR(3) NOT NULL DEFAULT 'KES',
            active BOOLEAN NOT NULL DEFAULT 1,updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP) ENGINE=InnoDB''')
        c.execute('''CREATE TABLE IF NOT EXISTS employer_subscription_plans (
            code VARCHAR(30) PRIMARY KEY,label VARCHAR(100) NOT NULL,monthly_price DECIMAL(12,2) NULL,
            job_credits INT NULL,eligible_categories VARCHAR(255) NOT NULL,currency CHAR(3) NOT NULL DEFAULT 'KES',
            available BOOLEAN NOT NULL DEFAULT 0) ENGINE=InnoDB''')
        c.execute('''CREATE TABLE IF NOT EXISTS recruitment_addons (
            code VARCHAR(30) PRIMARY KEY,label VARCHAR(100) NOT NULL,min_price DECIMAL(12,2) NULL,
            max_price DECIMAL(12,2) NULL,billing_unit VARCHAR(40) NOT NULL,currency CHAR(3) NOT NULL DEFAULT 'KES',
            available BOOLEAN NOT NULL DEFAULT 0) ENGINE=InnoDB''')
        c.execute('''CREATE TABLE IF NOT EXISTS employer_subscriptions (
            id CHAR(36) PRIMARY KEY,employer_id CHAR(36) NOT NULL,plan_code VARCHAR(30) NOT NULL,
            status VARCHAR(20) NOT NULL DEFAULT 'pending',price_snapshot DECIMAL(12,2) NOT NULL,
            credits_granted INT NOT NULL,credits_used INT NOT NULL DEFAULT 0,
            starts_at DATETIME NULL,ends_at DATETIME NULL,
            FOREIGN KEY (employer_id) REFERENCES users(id),FOREIGN KEY (plan_code) REFERENCES employer_subscription_plans(code)) ENGINE=InnoDB''')
        c.execute('''CREATE TABLE IF NOT EXISTS employer_credit_ledger (
            id CHAR(36) PRIMARY KEY,subscription_id CHAR(36) NOT NULL,invoice_id CHAR(36) NOT NULL UNIQUE,
            credits INT NOT NULL,created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (subscription_id) REFERENCES employer_subscriptions(id),
            FOREIGN KEY (invoice_id) REFERENCES job_post_invoices(id)) ENGINE=InnoDB''')
        c.execute('''CREATE TABLE IF NOT EXISTS posting_invoice_items (
            id CHAR(36) PRIMARY KEY,invoice_id CHAR(36) NOT NULL,product_code VARCHAR(40) NOT NULL,
            description VARCHAR(255) NOT NULL,quantity INT NOT NULL,unit_price DECIMAL(12,2) NOT NULL,
            FOREIGN KEY (invoice_id) REFERENCES job_post_invoices(id)) ENGINE=InnoDB''')
        c.execute('SHOW COLUMNS FROM job_advert_rates LIKE %s',('extra_day_price',))
        new_extension_rules=not c.fetchone()
        for field,definition in [('extra_day_price','DECIMAL(12,2) NOT NULL DEFAULT 0'),('maximum_days','INT NOT NULL DEFAULT 120'),('discount_7','DECIMAL(5,2) NOT NULL DEFAULT 10'),('discount_14','DECIMAL(5,2) NOT NULL DEFAULT 20'),('discount_30','DECIMAL(5,2) NOT NULL DEFAULT 30')]:
            c.execute('SHOW COLUMNS FROM job_advert_rates LIKE %s',(field,))
            if not c.fetchone():c.execute(f'ALTER TABLE job_advert_rates ADD COLUMN {field} {definition}')
        for row in JOB_RATES:c.execute('INSERT IGNORE INTO job_advert_rates (code,label,standard_price,featured_price,duration_days) VALUES (%s,%s,%s,%s,%s)',row)
        if new_extension_rules:
            # Approved launch rates, rounded to practical KES 5 units.
            for code,daily in [('casual',5),('domestic',5),('farm',5),('artisan',10),('construction',10),('hospitality',15),('retail',15),('transport',25),('sme',25),('professional',50),('corporate',75),('healthcare',75),('ngo',125),('executive',250),('international',250)]:
                c.execute('UPDATE job_advert_rates SET extra_day_price=%s WHERE code=%s',(daily,code))
        for row in SUBSCRIPTIONS:c.execute('INSERT IGNORE INTO employer_subscription_plans (code,label,monthly_price,job_credits,eligible_categories) VALUES (%s,%s,%s,%s,%s)',row)
        for row in ADDONS:c.execute('INSERT IGNORE INTO recruitment_addons (code,label,min_price,max_price,billing_unit) VALUES (%s,%s,%s,%s,%s)',row)
    conn.commit()
