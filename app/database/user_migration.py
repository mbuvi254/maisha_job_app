"""Restartable, explicit migration from two account tables to canonical users.

Original account and domain rows are preserved in legacy_*_pre_rbac tables.
Run in maintenance mode: MySQL DDL commits implicitly, so stop all app workers.
"""
import os
import re
import uuid
from collections import defaultdict
from app.database.rbac_schema import SCHEMA_VERSION, ensure_identity_schema, create_compatibility_views

DOMAIN_LINKS = (('jobs', 'employer_id', 'hiring'), ('applications', 'user_id', 'candidate'),
                ('saved_jobs', 'candidate_id', 'candidate'), ('interviews', 'candidate_id', 'candidate'))


class MigrationError(ValueError):
    pass


def connect_database(database=None):
    import pymysql
    return pymysql.connect(host=os.getenv('DB_HOST'), user=os.getenv('DB_USER'),
                           password=os.getenv('DB_PASSWORD'), database=database or os.getenv('DB_NAME'),
                           cursorclass=pymysql.cursors.DictCursor, charset='utf8mb4', connect_timeout=5)


def normalized_email(email):
    email = (email or '').strip().lower()
    if len(email) > 254 or not re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+', email):
        raise MigrationError('An existing account has an invalid email. Correct it before migration.')
    return email


def build_plan(candidates, employers, admins=(), staff=()):
    groups = defaultdict(list)
    for role, rows in [('candidate', candidates), ('hiring', employers)]:
        for row in rows:
            groups[normalized_email(row.get('email'))].append((role, row))
    for role, emails in [('admin', admins), ('staff', staff)]:
        for email in emails:
            if email.strip():
                groups[normalized_email(email)].append((role, {}))
    users, mappings = [], []
    for email, entries in sorted(groups.items()):
        cvs = {row['cv_filename'] for role, row in entries if role == 'candidate' and row.get('cv_filename')}
        if len(cvs) > 1:
            raise MigrationError('Duplicate candidate accounts have different saved CVs. Resolve this conflict before merging.')
        user = dict(id=str(uuid.uuid5(uuid.NAMESPACE_URL, 'maisha:user:' + email)), email=email,
                    first_name='', last_name='', phone='', verified=False,
                    cv_filename=None, cv_name=None, cv_text=None, cv_uploaded_at=None,
                    created_at=None, is_active=True, roles=sorted({role for role, _ in entries}))
        for role, row in entries:
            for field in ('first_name', 'last_name', 'phone', 'cv_filename', 'cv_name', 'cv_text', 'cv_uploaded_at'):
                value = row.get(field) or row.get({'first_name': 'firstName', 'last_name': 'lastName'}.get(field, field))
                if not user[field] and value:
                    user[field] = value
            if row.get('created_at') and (not user['created_at'] or row['created_at'] < user['created_at']):
                user['created_at'] = row['created_at']
            if role == 'hiring':
                user['verified'] = user['verified'] or bool(row.get('verified'))
            if row.get('id'):
                mappings.append(dict(legacy_role=role, legacy_id=str(row['id']), user_id=user['id']))
        if not user['first_name']:
            user['first_name'] = 'Administrator' if 'admin' in user['roles'] else ('Staff' if 'staff' in user['roles'] else '')
        users.append(user)
    return dict(users=users, mappings=mappings, source_accounts=len(candidates) + len(employers),
                merged_emails=sum(1 for entries in groups.values() if sum(bool(row) for _, row in entries) > 1))


def inspect_tables(conn):
    with conn.cursor() as cursor:
        cursor.execute('SELECT TABLE_NAME,TABLE_TYPE FROM information_schema.TABLES WHERE TABLE_SCHEMA=DATABASE()')
        return {row['TABLE_NAME']: row['TABLE_TYPE'] for row in cursor.fetchall()}


def prepare_migration(conn, admins=(), staff=()):
    tables = inspect_tables(conn)
    if 'schema_migrations' in tables:
        with conn.cursor() as cursor:
            cursor.execute('SELECT name FROM schema_migrations WHERE name=%s', (SCHEMA_VERSION,))
            if cursor.fetchone():
                return dict(already_applied=True)
    rows = {}
    with conn.cursor() as cursor:
        for table in ('candidates', 'employers'):
            source = table if tables.get(table) == 'BASE TABLE' else 'legacy_' + table + '_pre_rbac'
            if source not in tables:
                rows[table] = []
                continue
            cursor.execute(f'SELECT * FROM `{source}`')
            rows[table] = cursor.fetchall()
    plan = build_plan(rows['candidates'], rows['employers'], admins, staff)
    mapping = {(item['legacy_role'], item['legacy_id']): item['user_id'] for item in plan['mappings']}
    canonical_ids = {user['id'] for user in plan['users']}
    saved = set()
    plan['archived_orphan_accounts'] = 0
    with conn.cursor() as cursor:
        for table, column, role in DOMAIN_LINKS:
            if table not in tables:
                continue
            cursor.execute(f'SELECT id,`{column}` AS owner' + (',job_id' if table == 'saved_jobs' else '') + f' FROM `{table}`')
            for row in cursor.fetchall():
                owner = str(row['owner']) if row['owner'] is not None else None
                new_id = mapping.get((role, owner), owner)
                if owner is not None and (role, owner) not in mapping and owner not in canonical_ids:
                    archived_id = str(uuid.uuid5(uuid.NAMESPACE_URL,'maisha:archived:'+role+':'+owner))
                    plan['users'].append(dict(id=archived_id,email='archived-'+archived_id.replace('-','')+'@example.invalid',
                        first_name='Archived account',last_name='',phone='',verified=False,is_active=False,
                        cv_filename=None,cv_name=None,cv_text=None,cv_uploaded_at=None,created_at=None,roles=[role]))
                    plan['mappings'].append(dict(legacy_role=role,legacy_id=owner,user_id=archived_id))
                    mapping[(role,owner)] = archived_id
                    canonical_ids.add(archived_id)
                    new_id = archived_id
                    plan['archived_orphan_accounts'] += 1
                if table == 'saved_jobs':
                    key = (new_id, row['job_id'])
                    if key in saved:
                        raise MigrationError('Merged candidate accounts have duplicate bookmarks. Resolve duplicate saved jobs before migration.')
                    saved.add(key)
    plan['already_applied'] = False
    return plan


def apply_migration(conn, plan):
    if plan.get('already_applied'):
        return
    with conn.cursor() as cursor:
        cursor.execute("SELECT GET_LOCK('maisha:unified-user-migration',10) AS acquired")
        if not cursor.fetchone()['acquired']:
            raise MigrationError('Another user migration is already running.')
    try:
        # Recheck under the lock. A previous process may have finished after preflight.
        tables = inspect_tables(conn)
        if 'schema_migrations' in tables:
            with conn.cursor() as cursor:
                cursor.execute('SELECT name FROM schema_migrations WHERE name=%s', (SCHEMA_VERSION,))
                if cursor.fetchone():
                    return
        with conn.cursor() as cursor:
            for table in ('jobs', 'applications', 'saved_jobs', 'interviews'):
                backup = 'legacy_' + table + '_pre_rbac'
                if table in tables and backup not in tables:
                    cursor.execute(f'CREATE TABLE `{backup}` LIKE `{table}`')
                    cursor.execute(f'INSERT INTO `{backup}` SELECT * FROM `{table}`')
            conn.commit()
        ensure_identity_schema(conn)
        with conn.cursor() as cursor:
            for user in plan['users']:
                cursor.execute('''INSERT INTO users (id,email,first_name,last_name,phone,verified,is_active,
                    cv_filename,cv_name,cv_text,cv_uploaded_at,created_at)
                    VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,COALESCE(%s,CURRENT_TIMESTAMP))
                    ON DUPLICATE KEY UPDATE id=id''', tuple(user[field] for field in
                    ('id','email','first_name','last_name','phone','verified','is_active','cv_filename','cv_name','cv_text','cv_uploaded_at','created_at')))
                cursor.execute('SELECT id FROM users WHERE email=%s', (user['email'],))
                actual_id = cursor.fetchone()['id']
                for item in plan['mappings']:
                    if item['user_id'] == user['id']:
                        item['user_id'] = actual_id
                for role in user['roles']:
                    cursor.execute('INSERT IGNORE INTO user_roles VALUES (%s,%s)', (actual_id, role))
            for item in plan['mappings']:
                cursor.execute('INSERT IGNORE INTO user_legacy_ids VALUES (%s,%s,%s)',
                               (item['legacy_role'], item['legacy_id'], item['user_id']))
        conn.commit()
        # Drop only the old account FKs, retaining all other domain constraints.
        with conn.cursor() as cursor:
            cursor.execute("""SELECT TABLE_NAME,CONSTRAINT_NAME FROM information_schema.KEY_COLUMN_USAGE
                WHERE TABLE_SCHEMA=DATABASE() AND REFERENCED_TABLE_NAME IN ('candidates','employers')""")
            for fk in cursor.fetchall():
                if fk['TABLE_NAME'] not in {item[0] for item in DOMAIN_LINKS}:
                    raise MigrationError('An unexpected table references a legacy account. Extend the migration before continuing.')
                table, constraint = (fk[key].replace('`', '``') for key in ('TABLE_NAME','CONSTRAINT_NAME'))
                cursor.execute(f'ALTER TABLE `{table}` DROP FOREIGN KEY `{constraint}`')
        conn.begin()
        with conn.cursor() as cursor:
            for table, column, role in DOMAIN_LINKS:
                if table in tables:
                    cursor.execute(f'''UPDATE `{table}` d JOIN user_legacy_ids m
                        ON m.legacy_id=d.`{column}` AND m.legacy_role=%s
                        SET d.`{column}`=m.user_id''', (role,))
            if 'auth_challenges' in tables:
                cursor.execute('UPDATE auth_challenges SET consumed=1')
        conn.commit()
        with conn.cursor() as cursor:
            for table in ('candidates','employers'):
                if tables.get(table) == 'BASE TABLE':
                    cursor.execute(f'RENAME TABLE `{table}` TO `legacy_{table}_pre_rbac`')
        create_compatibility_views(conn)
        from app.database.review_schema import ensure_review_schema
        ensure_review_schema(conn)
        from app.database.job_terms_schema import ensure_job_terms_schema
        ensure_job_terms_schema(conn)
        from app.database.posting_schema import ensure_posting_schema
        ensure_posting_schema(conn)
        with conn.cursor() as cursor:
            for table, column, role in DOMAIN_LINKS:
                if table not in tables:
                    continue
                cursor.execute('''SELECT CONSTRAINT_NAME FROM information_schema.KEY_COLUMN_USAGE
                    WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME=%s AND COLUMN_NAME=%s
                    AND REFERENCED_TABLE_NAME='users' ''', (table, column))
                if not cursor.fetchone():
                    cursor.execute(f'ALTER TABLE `{table}` ADD CONSTRAINT `fk_{table}_unified_user` FOREIGN KEY (`{column}`) REFERENCES users(id)')
            cursor.execute('INSERT IGNORE INTO schema_migrations (name) VALUES (%s)', (SCHEMA_VERSION,))
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        with conn.cursor() as cursor:
            cursor.execute("SELECT RELEASE_LOCK('maisha:unified-user-migration')")
