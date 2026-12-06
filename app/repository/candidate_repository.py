"""Candidate profile adapter over the unified users table."""
from app.database.database import Database
from app.repository.user_repository import UserRepository


class CandidateRepository:
    def get_connection(self):
        return Database().get_connection()

    def fetch_by_email(self, email):
        user = UserRepository().find_by_email(email)
        return user if user and 'candidate' in user['roles'] else None

    def fetch_by_id(self, candidate_id):
        user = UserRepository().find_by_id(candidate_id)
        return user if user and 'candidate' in user['roles'] else None

    def insert(self, data):
        return UserRepository().register_profile(data, 'candidate')

    def update_cv(self, candidate_id, data):
        conn = self.get_connection()
        try:
            with conn.cursor() as cursor:
                cursor.execute('''UPDATE users u JOIN user_roles r ON r.user_id=u.id AND r.role_id='candidate'
                    SET u.cv_filename=%s,u.cv_name=%s,u.cv_text=%s,u.cv_uploaded_at=NOW() WHERE u.id=%s''',
                    (data['cv_filename'], data['cv_name'], data['cv_text'], candidate_id))
            conn.commit()
        finally:
            conn.close()
