from .employer_bp import employer_bp
from .candidate_bp import candidate_bp
from .jobs_bp import jobs_bp

from .auth_bp import admin_bp, auth_bp as unified_auth_bp

from .review_bp import review_bp
from .posting_bp import posting_bp

from .system_bp import system_bp, register_error_handlers

def register_blueprints(app):
    app.register_blueprint(system_bp)
    register_error_handlers(app)
    app.register_blueprint(unified_auth_bp)
    app.register_blueprint(review_bp)
    app.register_blueprint(posting_bp)
    app.register_blueprint(admin_bp)
    app.register_blueprint(employer_bp)
    app.register_blueprint(candidate_bp)
    app.register_blueprint(jobs_bp)
