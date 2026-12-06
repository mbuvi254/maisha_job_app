"""Private hiring verification submissions and staff review queues."""
import uuid
from pathlib import Path
from flask import Blueprint, abort, current_app, flash, redirect, render_template, request, send_from_directory, url_for
from werkzeug.utils import secure_filename
from app.repository.review_repository import ReviewRepository
from app.services.rbac_service import identity, can
from app.blueprints.auth_bp import check_csrf

review_bp = Blueprint('review_bp',__name__)
repo = ReviewRepository()


def kyc_directory():
    path = Path(current_app.config.get('KYC_STORAGE_DIRECTORY') or Path(current_app.instance_path) / 'employer_kyc')
    path.mkdir(parents=True,exist_ok=True)
    return path


@review_bp.route('/hiring/verification',methods=['GET','POST'])
def submit_kyc():
    user = identity()
    if request.method == 'POST':
        check_csrf()
        hiring_type = request.form.get('hiring_type','')
        name = request.form.get('organization_name','').strip()
        registration = request.form.get('registration_number','').strip()
        upload = request.files.get('document')
        filename = secure_filename(upload.filename or '') if upload else ''
        extension = Path(filename).suffix.lower()
        error = None
        if hiring_type not in {'business','household','agency','nonprofit'} or not name or len(name)>255 or len(registration)>120:
            error = 'Choose your hiring type and provide a valid organization or household name.'
        elif hiring_type in {'business','agency','nonprofit'} and not registration:
            error = 'Add your organization registration number.'
        elif not filename or extension not in {'.pdf','.png','.jpg','.jpeg'}:
            error = 'Choose a PDF, PNG, or JPEG verification document.'
        if error:
            flash(error,'warning')
            return redirect(url_for('review_bp.submit_kyc'))
        data = upload.stream.read(5*1024*1024+1)
        valid = ((extension=='.pdf' and data.startswith(b'%PDF-')) or
                 (extension=='.png' and data.startswith(b'\x89PNG\r\n\x1a\n')) or
                 (extension in {'.jpg','.jpeg'} and data.startswith(b'\xff\xd8\xff')))
        if not data or len(data)>5*1024*1024 or not valid:
            flash('Use a valid PDF or image up to 5 MB.','warning')
            return redirect(url_for('review_bp.submit_kyc'))
        stored = uuid.uuid4().hex + extension
        path = kyc_directory()/stored
        path.write_bytes(data)
        try:
            repo.submit_kyc(user['id'],dict(hiring_type=hiring_type,organization_name=name,
                registration_number=registration,document_filename=stored,document_name=filename))
        except Exception:
            path.unlink(missing_ok=True)
            raise
        flash('Verification submitted. Staff will review it before your jobs can be published.','success')
        return redirect(url_for('review_bp.submit_kyc'))
    return render_template('employer/verification.html',kyc=repo.own_kyc(user['id']),employer=dict(
        firstName=user.get('first_name'),lastName=user.get('last_name'),email=user['email'],verified=user.get('verified')))


@review_bp.get('/staff/verification')
def kyc_queue():
    return render_template('staff/reviews.html',queue='kyc',**repo.queues())


@review_bp.get('/staff/jobs')
def job_queue():
    return render_template('staff/reviews.html',queue='jobs',**repo.queues())


@review_bp.get('/staff/verification/<user_id>/document')
def kyc_document(user_id):
    row = repo.own_kyc(user_id)
    if not row:
        abort(404)
    path = kyc_directory()/Path(row['document_filename']).name
    if not path.is_file():
        abort(404)
    # Download prevents uploaded documents from becoming same-origin active content.
    response=send_from_directory(path.parent,path.name,as_attachment=True,download_name=row['document_name'])
    response.headers['Cache-Control']='private, no-store'
    response.headers['X-Content-Type-Options']='nosniff'
    return response


def decide(kind,target_id):
    check_csrf()
    try:
        repo.decide(kind,target_id,identity()['id'],request.form.get('decision',''),
                    int(request.form.get('revision','0')),request.form.get('reason',''))
    except ValueError as error:
        flash(str(error),'warning')
    else:
        flash('Review decision saved.','success')
    return redirect(url_for('review_bp.kyc_queue' if kind=='kyc' else 'review_bp.job_queue'))


@review_bp.post('/staff/verification/<user_id>/decision')
def decide_kyc(user_id):
    return decide('kyc',user_id)


@review_bp.post('/staff/jobs/<job_id>/decision')
def decide_job(job_id):
    return decide('job',job_id)
