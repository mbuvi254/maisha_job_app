"""Canonical identity fixtures for existing domain ownership tests."""
from unittest.mock import patch
from app.services.rbac_policy import ROLE_PERMISSIONS


def fake_identity(user_id):
    role = 'admin' if 'admin' in str(user_id) else ('hiring' if 'employer' in str(user_id) else ('staff' if 'staff' in str(user_id) else 'candidate'))
    return dict(id=user_id,email=('employer' if role=='hiring' else role)+'@example.invalid',
                first_name='Amina' if role=='candidate' else role.title(),last_name='Test',phone='',
                is_active=True,verified=True,roles=[role],permissions=list(ROLE_PERMISSIONS[role]))


def enable_rbac(testcase):
    fixture=patch('app.services.rbac_service.repo.find_by_id',side_effect=fake_identity)
    fixture.start()
    testcase.addCleanup(fixture.stop)
