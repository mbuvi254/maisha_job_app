import os
from datetime import timedelta

from dotenv import load_dotenv
from flask import Flask
from flask_mail import Mail

load_dotenv()
app = Flask(__name__)
app.secret_key = os.getenv("FLASK_SECRET_KEY")
app.config.update(
    MAIL_SERVER=os.getenv("MAIL_SERVER", "mail.cm.co.ke"),
    MAIL_PORT=int(os.getenv("MAIL_PORT", "587")),
    MAIL_USE_TLS=os.getenv("MAIL_USE_TLS", "true").lower() == "true",
    MAIL_USE_SSL=os.getenv("MAIL_USE_SSL", "false").lower() == "true",
    MAIL_USERNAME=os.getenv("MAIL_USERNAME"),
    MAIL_PASSWORD=os.getenv("MAIL_PASSWORD"),
    MAIL_DEFAULT_SENDER=os.getenv("MAIL_DEFAULT_SENDER") or os.getenv("MAIL_USERNAME"),
    MAIL_TIMEOUT=15,
    ADMIN_EMAILS=[email.strip().lower() for email in os.getenv("ADMIN_EMAILS", "").split(",") if email.strip()],
    STAFF_EMAILS=[email.strip().lower() for email in os.getenv('STAFF_EMAILS','').split(',') if email.strip()],
    KYC_STORAGE_DIRECTORY=os.getenv('KYC_STORAGE_DIRECTORY'),
    CV_STORAGE_DIRECTORY=os.getenv("CV_STORAGE_DIRECTORY"),
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=os.getenv("SESSION_COOKIE_SECURE", "false").lower() == "true",
    PERMANENT_SESSION_LIFETIME=timedelta(days=int(os.getenv("SESSION_LIFETIME_DAYS", "365"))),
)
mail = Mail(app)
from .blueprints import register_blueprints
register_blueprints(app)

from app.services.site_activity_service import install_activity
install_activity(app)

from app.services.job_content_service import render_job_html, editor_job_html
app.add_template_filter(render_job_html, 'job_html')
app.add_template_filter(editor_job_html, 'job_editor_html')

from app.services.rbac_service import install_rbac
install_rbac(app)

@app.context_processor
def job_terms_context():
    from app.services.job_terms_service import EMPLOYMENT_TYPES, WORK_MODES, PAY_PERIODS, ACCOMMODATION
    return dict(job_employment_types=EMPLOYMENT_TYPES,job_work_modes=WORK_MODES,
                job_pay_periods=PAY_PERIODS,job_accommodation=ACCOMMODATION)

from app.user_commands import users_cli
app.cli.add_command(users_cli)

# Posting prices are whole KES amounts, quoted once per invoice.
for _key in ('MPESA_ENVIRONMENT','MPESA_PAYBILL','MPESA_CONSUMER_KEY','MPESA_CONSUMER_SECRET','MPESA_PASSKEY','MPESA_CALLBACK_BASE','MPESA_CALLBACK_TOKEN','JOB_POST_PRICE_1','JOB_POST_PRICE_2','JOB_POST_PRICE_3','JOB_POST_PRICE_4'):
    app.config[_key]=os.getenv(_key,'')
if not app.config['MPESA_ENVIRONMENT']:app.config['MPESA_ENVIRONMENT']='sandbox'
