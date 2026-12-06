"""Shared user identity, role assignments, and permission queries."""
import uuid
from app.database.database import Database
from app.services.rbac_policy import ROLE_PERMISSIONS, PERMISSIONS


class UserRepository:
    def get_connection(self):
        return Database().get_connection()

    @staticmethod
    def _hydrate(cursor, row):
        if not row:
            return None
        cursor.execute('SELECT role_id FROM user_roles WHERE user_id=%s', (row['id'],))
        row['roles'] = [item['role_id'] for item in cursor.fetchall()]
        cursor.execute('''SELECT DISTINCT rp.permission_id FROM role_permissions rp
            JOIN user_roles ur ON ur.role_id=rp.role_id WHERE ur.user_id=%s''', (row['id'],))
        row['permissions'] = [item['permission_id'] for item in cursor.fetchall()]
        return row

    def find_by_email(self, email):
        return self._find('email', email.strip().lower())

    def find_by_id(self, user_id):
        return self._find('id', user_id)

    def _find(self, field, value):
        conn = self.get_connection()
        try:
            with conn.cursor() as cursor:
                cursor.execute(f'SELECT * FROM users WHERE {field}=%s', (value,))
                return self._hydrate(cursor, cursor.fetchone())
        finally:
            conn.close()

    def register_profile(self, data, role):
        # Public registration can create candidate/hiring profiles, never elevated roles.
        if role not in {'candidate', 'hiring'}:
            raise ValueError('This role cannot be registered publicly.')
        email = data['email'].strip().lower()
        conn = self.get_connection()
        try:
            conn.begin()
            with conn.cursor() as cursor:
                # Do not alter an existing identity's name or profile on public registration.
                cursor.execute('''INSERT INTO users (id,email,first_name,last_name,phone)
                    VALUES (%s,%s,%s,%s,%s) ON DUPLICATE KEY UPDATE id=id''',
                    (str(uuid.uuid4()), email, data.get('first_name') or data.get('firstName'),
                     data.get('last_name') or data.get('lastName'), data.get('phone')))
                cursor.execute('SELECT id FROM users WHERE email=%s FOR UPDATE', (email,))
                user_id = cursor.fetchone()['id']
                cursor.execute('INSERT IGNORE INTO user_roles (user_id,role_id) VALUES (%s,%s)', (user_id, role))
            conn.commit()
            return user_id
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def mark_verified(self, user_id):
        conn = self.get_connection()
        try:
            with conn.cursor() as cursor:
                cursor.execute('UPDATE users SET email_verified_at=COALESCE(email_verified_at,NOW()), verified=1 WHERE id=%s', (user_id,))
            conn.commit()
        finally:
            conn.close()

    def list_users(self, query=''):
        conn = self.get_connection()
        try:
            with conn.cursor() as cursor:
                cursor.execute('''SELECT u.id,u.email,u.first_name,u.last_name,u.is_active,
                    GROUP_CONCAT(ur.role_id ORDER BY ur.role_id) AS role_names
                    FROM users u LEFT JOIN user_roles ur ON ur.user_id=u.id
                    WHERE u.email LIKE %s OR u.first_name LIKE %s OR u.last_name LIKE %s
                    GROUP BY u.id ORDER BY u.created_at DESC LIMIT 100''', tuple(['%' + query + '%'] * 3))
                rows = cursor.fetchall()
                for row in rows:
                    row['roles'] = (row.pop('role_names') or '').split(',')
                return rows
        finally:
            conn.close()

    def permission_matrix(self):
        conn = self.get_connection()
        try:
            with conn.cursor() as cursor:
                cursor.execute('SELECT role_id,permission_id FROM role_permissions')
                matrix = {role: [] for role in ROLE_PERMISSIONS}
                for row in cursor.fetchall():
                    matrix[row['role_id']].append(row['permission_id'])
                return matrix
        finally:
            conn.close()

    def set_roles(self, user_id, roles):
        if not set(roles).issubset(ROLE_PERMISSIONS):
            raise ValueError('Unknown account role.')
        conn = self.get_connection()
        try:
            with conn.cursor() as cursor:
                cursor.execute("SELECT GET_LOCK('maisha:role-management',5) AS acquired")
                if not cursor.fetchone()['acquired']:
                    raise ValueError('Account roles are being updated. Try again.')
                conn.begin()
                cursor.execute('SELECT id FROM users WHERE id=%s FOR UPDATE', (user_id,))
                if not cursor.fetchone():
                    raise ValueError('Account not found.')
                if 'admin' not in roles:
                    cursor.execute("SELECT COUNT(*) AS count FROM user_roles ur JOIN users u ON u.id=ur.user_id WHERE ur.role_id='admin' AND u.is_active=1 AND u.id<>%s", (user_id,))
                    other_admins = cursor.fetchone()['count']
                    cursor.execute("SELECT role_id FROM user_roles WHERE user_id=%s AND role_id='admin'", (user_id,))
                    if cursor.fetchone() and not other_admins:
                        raise ValueError('Keep at least one active administrator.')
                # The role grants no ownership of another user's jobs or applications.
                cursor.execute('DELETE FROM user_roles WHERE user_id=%s', (user_id,))
                for role in sorted(set(roles)):
                    cursor.execute('INSERT INTO user_roles VALUES (%s,%s)', (user_id, role))
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            with conn.cursor() as cursor:
                cursor.execute("SELECT RELEASE_LOCK('maisha:role-management')")
            conn.close()

    def set_permissions(self, role, permissions):
        if role not in ROLE_PERMISSIONS or not set(permissions).issubset(PERMISSIONS):
            raise ValueError('Unknown role or permission.')
        # Keep administrative recovery capabilities available to account administrators.
        if role == 'admin' and not {'admin.workspace', 'users.manage', 'roles.manage'}.issubset(permissions):
            raise ValueError('Administrators must retain workspace, user, and role management access.')
        conn = self.get_connection()
        try:
            conn.begin()
            with conn.cursor() as cursor:
                cursor.execute('SELECT id FROM roles WHERE id=%s FOR UPDATE', (role,))
                cursor.execute('DELETE FROM role_permissions WHERE role_id=%s', (role,))
                for permission in sorted(set(permissions)):
                    cursor.execute('INSERT INTO role_permissions VALUES (%s,%s)', (role, permission))
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()
