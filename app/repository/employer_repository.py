"""Hiring profile adapter. All account data lives in users."""
from app.database.database import Database
from app.repository.user_repository import UserRepository


def hiring_profile(user):
    if not user or 'hiring' not in user['roles']:
        return None
    from app.repository.review_repository import ReviewRepository
    kyc=ReviewRepository().own_kyc(user['id'])
    return {**user, 'kyc_status':kyc['status'] if kyc else 'not_submitted', 'firstName': user.get('first_name'), 'lastName': user.get('last_name')}


class EmployerRepository:
    def get_connection(self):
        return Database().get_connection()

    def fetch_all(self):
        conn = self.get_connection()
        try:
            with conn.cursor() as cursor:
                cursor.execute("SELECT u.*,u.first_name AS firstName,u.last_name AS lastName,COALESCE(k.status,'not_submitted') AS kyc_status FROM users u JOIN user_roles r ON r.user_id=u.id AND r.role_id='hiring' LEFT JOIN employer_kyc k ON k.user_id=u.id")
                return cursor.fetchall()
        finally:
            conn.close()

    def fetch_by_id(self, employer_id):
        return hiring_profile(UserRepository().find_by_id(employer_id))

    def fetch_by_email(self, email):
        return hiring_profile(UserRepository().find_by_email(email))

    def insert(self, data):
        return UserRepository().register_profile(data, 'hiring')

    def update(self, employer_id, data):
        conn = self.get_connection()
        try:
            with conn.cursor() as cursor:
                cursor.execute("""UPDATE users u JOIN user_roles r ON r.user_id=u.id AND r.role_id='hiring'
                    SET u.first_name=%s,u.last_name=%s,u.phone=%s WHERE u.id=%s""",
                    (data['firstName'], data['lastName'], data['phone'], employer_id))
                updated = cursor.rowcount > 0
            conn.commit()
            return updated
        finally:
            conn.close()

    def set_verified_status(self, employer_id, verified=True):
        conn = self.get_connection()
        try:
            with conn.cursor() as cursor:
                cursor.execute('UPDATE users SET verified=%s WHERE id=%s', (bool(verified), employer_id))
                updated = cursor.rowcount > 0
            conn.commit()
            return updated
        finally:
            conn.close()

    def delete(self, employer_id):
        # Remove only hiring membership; keep the shared identity and historical records.
        user = UserRepository().find_by_id(employer_id)
        if not user or 'hiring' not in user['roles']:
            return False
        UserRepository().set_roles(employer_id, [role for role in user['roles'] if role != 'hiring'])
        return True
