"""Extensible terms and occupation categories, including household and casual work."""
import uuid


def ensure_job_terms_schema(conn):
    with conn.cursor() as cursor:
        for field,definition in [('employment_type','VARCHAR(30) NULL'),('work_mode',"VARCHAR(20) NOT NULL DEFAULT 'on_site'"),
            ('pay_period','VARCHAR(20) NULL'),('currency',"CHAR(3) NOT NULL DEFAULT 'KES'"),
            ('pay_min','DECIMAL(12,2) NULL'),('pay_max','DECIMAL(12,2) NULL'),
            ('accommodation',"VARCHAR(30) NOT NULL DEFAULT 'not_applicable'"),('schedule','VARCHAR(255) NULL')]:
            cursor.execute('SHOW COLUMNS FROM jobs LIKE %s',(field,))
            if not cursor.fetchone():
                cursor.execute(f'ALTER TABLE jobs ADD COLUMN {field} {definition}')
        groups = {
            'Domestic & Household Services':['Housekeeping & Cleaning','Childcare & Nannies','Home Cooking','Domestic Driving','Gardening & Groundskeeping','Home Care & Companionship'],
            'Casual & General Work':['General Labour','Moving & Loading','Construction Support','Agricultural Work','Event & Hospitality Support','Security & Caretaking'],
        }
        for industry,categories in groups.items():
            industry_id = str(uuid.uuid5(uuid.NAMESPACE_URL,'maisha:industry:'+industry))
            cursor.execute('INSERT IGNORE INTO industries (id,name) VALUES (%s,%s)',(industry_id,industry))
            cursor.execute('SELECT id FROM industries WHERE name=%s',(industry,))
            industry_id = cursor.fetchone()['id']
            for category in categories:
                category_id=str(uuid.uuid5(uuid.NAMESPACE_URL,'maisha:category:'+industry+':'+category))
                cursor.execute('INSERT IGNORE INTO job_categories (id,industry_id,name) VALUES (%s,%s,%s)',(category_id,industry_id,category))
    conn.commit()
