"""Canonical identity schema and read-only compatibility views for domain reports."""
from app.services.rbac_policy import PERMISSIONS, ROLE_PERMISSIONS, ROLE_LABELS

SCHEMA_VERSION = '20261206_unified_users'
TABLES = (
    """CREATE TABLE IF NOT EXISTS users (
        id CHAR(36) PRIMARY KEY, email VARCHAR(254) CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci NOT NULL,
        first_name TEXT, last_name TEXT, phone TEXT,
        is_active BOOLEAN NOT NULL DEFAULT 1,
        verified BOOLEAN NOT NULL DEFAULT 0, email_verified_at DATETIME NULL,
        cv_filename VARCHAR(255) NULL, cv_name VARCHAR(255) NULL,
        cv_text LONGTEXT NULL, cv_uploaded_at DATETIME NULL,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        UNIQUE KEY users_email (email)
    ) ENGINE=InnoDB""",
    """CREATE TABLE IF NOT EXISTS roles (
        id VARCHAR(20) PRIMARY KEY, name VARCHAR(60) NOT NULL
    ) ENGINE=InnoDB""",
    """CREATE TABLE IF NOT EXISTS permissions (
        id VARCHAR(80) PRIMARY KEY
    ) ENGINE=InnoDB""",
    """CREATE TABLE IF NOT EXISTS user_roles (
        user_id CHAR(36) NOT NULL, role_id VARCHAR(20) NOT NULL,
        PRIMARY KEY (user_id, role_id),
        FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
        FOREIGN KEY (role_id) REFERENCES roles(id) ON DELETE CASCADE
    ) ENGINE=InnoDB""",
    """CREATE TABLE IF NOT EXISTS role_permissions (
        role_id VARCHAR(20) NOT NULL, permission_id VARCHAR(80) NOT NULL,
        PRIMARY KEY (role_id, permission_id),
        FOREIGN KEY (role_id) REFERENCES roles(id) ON DELETE CASCADE,
        FOREIGN KEY (permission_id) REFERENCES permissions(id) ON DELETE CASCADE
    ) ENGINE=InnoDB""",
    """CREATE TABLE IF NOT EXISTS user_legacy_ids (
        legacy_role VARCHAR(20) NOT NULL, legacy_id CHAR(36) NOT NULL,
        user_id CHAR(36) NOT NULL, PRIMARY KEY (legacy_role, legacy_id),
        FOREIGN KEY (user_id) REFERENCES users(id)
    ) ENGINE=InnoDB""",
    """CREATE TABLE IF NOT EXISTS schema_migrations (
        name VARCHAR(100) PRIMARY KEY, applied_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    ) ENGINE=InnoDB""",
)


def ensure_identity_schema(connection):
    with connection.cursor() as cursor:
        for statement in TABLES:
            cursor.execute(statement)
        for role_id, name in ROLE_LABELS.items():
            cursor.execute('INSERT IGNORE INTO roles (id, name) VALUES (%s,%s)', (role_id, name))
        for permission in PERMISSIONS:
            cursor.execute('INSERT IGNORE INTO permissions (id) VALUES (%s)', (permission,))
        # Seed each role only once. Subsequent requests must preserve admin edits.
        for role_id, permissions in ROLE_PERMISSIONS.items():
            marker = 'seed_permissions_' + role_id
            cursor.execute('SELECT name FROM schema_migrations WHERE name=%s', (marker,))
            if not cursor.fetchone():
                for permission in sorted(permissions):
                    cursor.execute('INSERT IGNORE INTO role_permissions VALUES (%s,%s)', (role_id, permission))
                cursor.execute('INSERT INTO schema_migrations (name) VALUES (%s)', (marker,))
    connection.commit()


def create_compatibility_views(connection):
    with connection.cursor() as cursor:
        cursor.execute("""CREATE OR REPLACE VIEW candidates AS
            SELECT u.id, u.first_name, u.last_name, u.email, u.phone, u.created_at,
                u.cv_filename, u.cv_name, u.cv_text, u.cv_uploaded_at
            FROM users u JOIN user_roles r ON r.user_id=u.id AND r.role_id='candidate'""")
        cursor.execute("""CREATE OR REPLACE VIEW employers AS
            SELECT u.id, u.first_name AS firstName, u.last_name AS lastName,
                u.email, u.phone, u.verified, u.created_at
            FROM users u JOIN user_roles r ON r.user_id=u.id AND r.role_id='hiring'""")
    connection.commit()
