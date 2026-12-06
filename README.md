# Maisha Jobs Platform

Maisha Jobs is a Flask-based job board and hiring portal with candidate applications, employer dashboards, AI-assisted interview flows, resume analysis, and PWA support.

## Features

- Candidate job browsing, application, and profile management
- Employer dashboard with:
  - overview stats
  - `Your Jobs` management page
  - applications and candidate detail views
  - taxonomy management for industries and categories
- AI interview generation and answer evaluation powered by OpenRouter
- Resume upload and AI resume fit analysis
- Email verification and interview invitation emails
- PWA manifest and service worker support
- Responsive layout for desktop and mobile

## Project Structure

- `app/blueprints/` - Flask route groups for candidates, jobs, and employers
- `app/services/` - business logic, AI helpers, verification, resume analysis
- `app/repository/` - database access layer
- `app/templates/` - Jinja templates for the UI
- `app/static/` - icons, resumes, and PWA assets
- `run.py` - local development entry point

## Requirements

- Python 3.13+
- Flask
- MySQL or MariaDB database
- Mail server access for OTP and notification emails
- OpenRouter API key for AI interview features

## Environment Variables

Create a `.env` file with the following values:

```env
FLASK_SECRET_KEY=your-secret-key

DB_HOST=localhost
DB_USER=root
DB_PASSWORD=your-password
DB_NAME=maisha_jobs

MAIL_USERNAME=your-mail-username
MAIL_PASSWORD=your-mail-password
MAIL_DEFAULT_SENDER=accounts@cm.co.ke

OPEN_ROUTER_API_KEY=your-openrouter-key
# or
OPENROUTER_API_KEY=your-openrouter-key

YOUR_SITE_URL=https://your-domain.example
YOUR_SITE_NAME=Maisha Jobs
```

## Local Setup

1. Create and activate a virtual environment.
2. Install dependencies:

```bash
pip install -r requirements.txt
```

3. Make sure your database is available and the schema is loaded.
4. Add your `.env` file.
5. Run the app:

```bash
python run.py
```

## Key Employer Pages

- `/employers/dashboard` - overview dashboard
- `/employers/jobs` - `Your Jobs` page
- `/employers/jobs/new` - create a job
- `/employers/jobs/<job_id>` - job detail
- `/employers/jobs/<job_id>/applications` - applications for a job
- `/employers/jobs/<job_id>/applications/<application_id>` - application detail
- `/employers/candidates/<candidate_id>` - candidate detail
- `/employers/taxonomy` - industries and categories

## Key Candidate Pages

- `/` - job listings
- `/jobs/<job_id>` - job detail
- `/jobs/<job_id>/apply` - standard application
- `/jobs/<job_id>/easy-apply` - logged-in candidate application
- `/jobs/<job_id>/interview` - AI interview entry point

## PWA

The app includes:

- `app/static/pwa/manifest.json`
- `app/static/pwa/sw.js`

The shared layouts load the manifest and register the service worker automatically.

## Notes

- AI interview prompts now use the full job details, including title, description, skills, experience level, and taxonomy.
- Resume uploads are stored under `app/static/resumes/`.
- The employer UI uses a fixed dashboard shell with a collapsible sidebar and internal scrolling content.

## Branding

Footer branding points to:

- [Cybermaisha](https://cybermaisha.co.ke)


## Passwordless sign-in

All three portals use email OTPs:

- `/candidates/login` — existing candidate accounts; registration is available.
- `/employers/login` — existing employer accounts; registration is available.
- `/admin/login` — restricted to the comma-separated `ADMIN_EMAILS` allowlist in the environment.

Set `ADMIN_EMAILS` to your administrator email addresses and restart the app. Admin access is disabled when this value is empty; public registration cannot create an administrator. The admin overview lists employer accounts and role totals.

Mail settings are read from the environment, including `MAIL_SERVER`, `MAIL_PORT`, `MAIL_USE_TLS`, `MAIL_USE_SSL`, `MAIL_USERNAME`, `MAIL_PASSWORD`, and `MAIL_DEFAULT_SENDER`. Use an email address for the sender. See `.env.example`. Set `SESSION_COOKIE_SECURE=true` for HTTPS deployments. Install with `pip install -r requirements.txt` (this includes `req.txt`).

The existing database initializer creates the `auth_challenges` table automatically. Codes are stored as keyed hashes, isolated by account role, expire after 10 minutes, and allow five attempts. Resends require a 60-second cooldown and invalidate the previous code. Verification consumes a code atomically, establishes an eight-hour session, and clears other role sessions. Failed mail delivery does not establish a pending login. Resend and authentication forms use CSRF tokens. The service worker caches only public static assets; authenticated pages use the network.

Run authentication and template checks with `python -m unittest discover -s tests -v`. To also run repository integration tests against the configured MySQL database, set `AUTH_TEST_MYSQL=1`. These tests use temporary `example.invalid` identities and never send real email.

The refreshed UI draws inspiration from [Nearskill](https://nearskill.in/): a light grid background, indigo accents, a search-led jobs page, consistent role cards, and shared role-specific sign-in screens. Keyword search combines with industry, category, and experience filters.


## Interview coverage and coding challenges

Interviews now save a 15-question plan on first start and reuse it when candidates
resume. Every description item and listed skill is allocated to a coverage slot;
the AI receives the full job context and a distinct focus for each slot. Valid AI questions are retained even when the provider adds prose or truncates
its response. Missing, invalid, or repeated questions are replaced with distinct
prepared questions tailored to each coverage slot before the plan is saved.
Prepared technical challenges include examples, constraints, and required tests.
Existing interviews keep their submitted answers and receive a plan for the
remaining questions. Candidates must answer all questions before finishing, and
duplicate submissions cannot increment scores.

In the employer job form, enable **Technical job — include coding challenges**
alongside **AI Enabled** to include three coding challenges. Each challenge asks
for inputs, outputs, constraints, examples, and edge-case tests. Candidates submit
code, their language, and an explanation with test cases. The AI reviews the code
statically; this version does not execute submissions or provide sandboxed test runs.
Code and explanations appear in the existing employer interview response review.

The database initializer adds `jobs.is_technical` (default false) and
`interviews.question_plan` automatically. Existing jobs must be explicitly marked
technical to receive coding challenges in new interview plans; saved plans stay
unchanged. Run regression checks with `python -m unittest discover -s tests -v`.

## Structured job postings

Employer create/edit forms and job detail pages now separate Overview, What you
will do, Requirements, Who should apply, Salary insight, and Location. Overview
uses the existing `description` field so older postings retain their content.
Salary insight is employer-provided text: include currency, range, and pay period.
Posted date comes from `created_at` and remains unchanged when a job is edited;
the application deadline remains editable. Missing fields display clear placeholders.
The database initializer adds the new nullable text columns automatically.
Responsibilities, requirements, and applicant guidance also feed interview planning
and resume fit analysis. Keyword search includes the new role content and location.

## Candidate workspace, CV matching, and feedback

The candidate workspace groups applied jobs, pending interviews, saved jobs, and CV
matches. Start/Continue Interview opens the next unanswered question directly.
Posting deadlines stop new applications; existing applicants can still complete
their interview. Missing-job interview pages render an error without loading the
interview script.

Candidates can upload a text-based PDF or DOCX CV (up to 5 MB) from My CV. Install
the updated requirements for PDF parsing. Profile CV files live under
`app/private/candidate_resumes/`; their metadata and extracted text are stored in
the candidate record. Matches rank open, unapplied roles by shared skills and
terms, and refresh when the workspace opens. Scores represent text overlap.
Applications can reuse a saved CV, and replacing it does not change earlier
applications. New saved-CV downloads are restricted to the candidate, authorized
employer for an application, or an allowlisted administrator.

New interview evaluations save a score, feedback, suggested strong answer, and
question number. Candidates can review submitted responses from each application.
Answers are locked after submission, with row locking and a unique database index
preventing concurrent retries from saving or scoring twice. Older responses
without a suggested answer show an explicit historical-data placeholder.

The admin dashboard adds active-role and candidate counts, an application
pipeline, recent applications, employer verification totals, and interview metrics.
Public, candidate, employer, and admin screens share the refreshed responsive
workspace stylesheet. Database migrations are additive and run through the
existing initializer.

Run standard checks with `python -m unittest discover -s tests -v`. Run isolated
job/CV persistence and concurrent interview submission checks with
`INTERVIEW_TEST_MYSQL=1 python -m unittest discover -s tests -p test_interview_repository.py -v`.
These create temporary records, delete them afterward, and send no email or AI requests.

The public top navigation includes Home, Browse Jobs, Categories, AI Job Match,
and Find Jobs, with the same destinations in the mobile menu. Categories show
open-role counts and link to filtered searches. AI Job Match opens the CV matching
workspace for signed-in candidates and a sign-in/upload introduction for guests.
The light/dark toggle persists the preference across public and employer pages.


## Reliable answer submission

Interview answers are committed and locked before AI evaluation. Provider failures
or malformed output leave a nullable score and `evaluation_status=pending`, allowing
the candidate to continue and finish without a zero grade. The application average
remains pending until every answer is graded. Candidates can retry feedback from
the saved application review; this evaluates the existing immutable answer and
cannot add the score twice.

Feedback uses a strict JSON schema for score, feedback, and suggested answer.
The default model order is `openai/gpt-4o-mini,openai/gpt-4.1-mini`, configurable
with `OPENROUTER_MODEL` or comma-separated `OPENROUTER_MODELS`. A failed request
tries the next configured model. Model availability or account limits can still
delay evaluation, while saved answers remain available.

### Admin analytics, guest resumes and persistent sign-in

- `/admin/dashboard` includes 30-day charts, searchable paginated directories, private profile CV downloads, and the latest website request logs. `/admin/data/candidates`, `/admin/data/employers`, `/admin/data/jobs`, `/admin/data/resumes`, and `/admin/data/applications` require an authenticated allowlisted administrator.
- Registration and job charts use existing database creation dates. Profile resume charts use the most recent CV upload date on each candidate; they do not reconstruct replaced CVs. Upload event charts begin with this release. Request logs exclude static assets and admin pages and retain 90 days of route patterns, method, status, duration, and role. No query strings, form values, IP addresses or OTPs are stored. Dates in request logs and upload events are UTC.
- Activity and temporary guest metadata are stored in `instance/activity.sqlite3`. Keep this directory writable and persistent alongside the application's MySQL database and `app/private/candidate_resumes`. All workers on one server must share these paths. Multi-server hosting requires shared storage or migration of activity/guest state to the shared database.
- `/candidates/matches` accepts private PDF/DOCX resumes up to 5 MB without login. A random token in the signed session identifies the guest resume; resume text is never put in cookies. Guest access expires after 24 hours; expired guest files are removed on subsequent guest uploads. Signing in or completing registration transfers the guest CV to the candidate profile. Guest matching is based on shared terms and skills, not a hiring decision.
- Candidate pages show a matches panel. Successful sign-in creates a persistent cookie renewed on activity, with a default lifetime of 365 days. Set `SESSION_LIFETIME_DAYS` to change it. Sign-out and clearing cookies still end access; keep `FLASK_SECRET_KEY` stable across restarts. Use `SESSION_COOKIE_SECURE=true` when serving over HTTPS.

### Employer job editor

Add Job and Edit Job use Summernote Lite 0.9.0 for the overview, responsibilities, requirements, applicant guidance, and salary sections. The toolbar supports headings, bold/italic/underline, lists, links, rules, undo/redo, and fullscreen. Plain textarea entry remains available if the editor CDN cannot load. Job content is sanitized using `nh3` when saved and displayed; scripts, embedded media, styles, event handlers and unsafe link protocols are removed. Existing plain text postings retain line breaks, and matching extracts plain text from formatted postings. Run `pip install -r requirements.txt` before restarting after this update.

### Interview feedback and coding answers

Live feedback and saved candidate/employer reviews display the opening assessment, strengths and areas for improvement as separate sections. Older inline feedback and numbered points are formatted automatically; model text is rendered as text rather than trusted HTML. Coding questions use Ace 1.36.2 with language-aware syntax highlighting, line numbers, indentation, theme support and a plain-text fallback. Escape moves focus out of the editor. Answers retain code whitespace and become read-only while submitting and after saving. Code is reviewed by AI and is not executed. The editor and language modes load from jsDelivr; the textarea remains usable if loading fails. Run `node tests/test_interview_feedback.js` for feedback rendering checks.

Written interview answers and coding explanations use Summernote Lite with headings, lists, links, and inline formatting. Code answers continue to use Ace. The database initializer adds the nullable `interview_responses.answer_html` column on startup/database initialization; existing answers remain readable. The original `answer` field contains plain text for AI evaluation, while the optional HTML copy is sanitized before storage and rendering. Summernote falls back to the original textarea if its CDN is unavailable.

### Persistent resume files

Set `CV_STORAGE_DIRECTORY` to an absolute, private directory outside the deployed source/release folder, writable by the app and shared by all its workers. Back up this directory with the database. New profile, guest, and application uploads use it; without this setting they use `instance/candidate_resumes`. Downloads also check `app/private/candidate_resumes` for older profile uploads and `app/static/resumes` for older application uploads, using only the exact stored filename. Move older files to the configured persistent directory when deploying; retain their filenames. Never replace another application's missing file with an unrelated or newer CV.

The database stores CV metadata/text separately from the original file. If deployment removed the original, text and matches may remain but the original PDF/DOCX cannot be downloaded. Profile links guide the owner to upload again; application resume links explain the missing original and require a backup restore or a new candidate submission. PDFs open inline; DOC/DOCX downloads remain attachments. Candidate ownership and employer job ownership checks still apply.

### Installed PWA navigation and recovery

Installed/standalone app windows show Back, Forward, Refresh, and Home controls across candidate, employer and admin pages. The bar is hidden in regular browser tabs. History availability follows the Navigation API where supported, with browser-history fallback on older devices. Branded HTTP recovery pages are available at `/errors/400`, `/errors/401`, `/errors/403`, `/errors/404`, `/errors/405`, `/errors/410`, `/errors/413`, `/errors/429`, `/errors/500`, `/errors/502`, `/errors/503`, and `/errors/504`, each returning the corresponding status. JSON requests keep JSON errors and HTTP metadata such as Allow.

The service worker is served from `/service-worker.js` with root scope. Its public `/offline` fallback and navigation assets are precached. Network failures on GET page navigation show the fallback; actual server error responses remain visible. Private pages and API responses are not cached, and failed uploads or submissions are not queued. After deployment, open the installed app online once so the updated worker and offline page can install, then reopen it. Run `node tests/test_pwa.js` for navigation/cache behavior checks.

## Unified accounts and workspaces

All accounts now live in `users`. `user_roles` assigns candidate, hiring, staff,
and administrator roles; `role_permissions` supplies the server-enforced access
for those roles. `roles` and `permissions` describe the available assignments.
The `candidates` and `employers` names are read-only reporting views, not account
storage. Domain records use the canonical user ID.

Sign in at `/login` with an email address, then verify the emailed code. No role
is accepted from the login form. The default workspace priority is administrator,
staff, hiring, then candidate. Accounts with multiple authorized roles can switch
workspaces from the sidebar. Permissions and account status are reloaded from the
database on every authenticated request, so revocations apply immediately.

### Migrating an existing database

1. Stop **all** app workers and scheduled writers. MySQL/MariaDB schema changes
   commit implicitly; do not run this migration against an actively written database.
2. Take and verify a full database backup and back up private uploaded files.
3. Run the read-only preflight:

   ```bash
   .venv/bin/python -m flask --app app users migrate
   ```

4. Review the counts, then apply:

   ```bash
   .venv/bin/python -m flask --app app users migrate --apply
   ```

5. Provision the first administrator explicitly if one was not bootstrapped:

   ```bash
   .venv/bin/python -m flask --app app users grant admin@example.com admin --create
   ```

   Replace the example address with the authorized administrator's email.
   Existing `ADMIN_EMAILS` and `STAFF_EMAILS` configuration values are used **only
   during migration** to bootstrap roles. They do not grant runtime access.

6. Restart the app and sign in again. Old sessions and outstanding codes cannot
   authenticate the new identities. Assign staff through **Users & access** or
   the `users grant` command.

The migration normalizes email addresses and combines matching candidate/hiring
accounts. It remaps jobs, applications, saved jobs, and interviews. Original rows
are retained in `legacy_*_pre_rbac` backup tables. Historical domain references
with no remaining account are preserved under disabled archival identities;
those accounts cannot sign in. Conflicting saved CVs and duplicate bookmarks
require resolution before migration. The migration is restartable and records
completion in `schema_migrations`.

If migration fails, keep the app stopped. Do not manually drop the backup tables.
Fix the reported conflict and rerun, or restore the full pre-migration database
backup. Keep uploaded documents alongside database backups.

### Staff review and hiring verification

Staff have employer-KYC and job-approval queues. Email verification establishes
email ownership; it does **not** approve employer KYC. Households/individuals,
businesses, agencies, and nonprofit employers can submit private verification
evidence. Authorized reviewers download that evidence through protected routes.

Every new or edited job starts pending. A public listing requires both approved
employer KYC and an approved job. Review decisions record the reviewer, reason,
submission revision, and time. Rejections require a reason, stale reviews are
rejected, and reviewers cannot approve their own KYC or jobs. Replacing a KYC
submission returns it to review and hides that employer's jobs until reapproved.
Existing jobs also require review after migration; they are not grandfathered in.

Set `KYC_STORAGE_DIRECTORY` to private persistent storage outside the release
folder. Default storage is `instance/employer_kyc`. Files are not publicly served.
The current implementation performs file-size and file-signature checks, not
malware scanning or automated document-authenticity checks.

### Job types and terms

Occupation categories and employment terms are separate. Domestic/household
services and casual/general work are included alongside existing industries.
Posters can choose full-time, part-time, casual/day work, temporary, fixed-term,
permanent, contract, freelance, seasonal, one-off, internship, apprenticeship, or
volunteer work. Work location, live-in/live-out arrangements, pay currency, pay
range, pay period, and schedule/duration are recorded separately.

Examples: a live-in nanny paid monthly; a casual cleaner paid daily; a gardener
paid per task; a remote developer on contract. CVs and AI interviews remain
optional per job, so domestic/casual applications do not need an office-style
resume. Public search supports employment type, work location, and accommodation.

## Production-readiness audit

The dashboard, unified identity, permission, review, and job-term work is a
foundation, not a declaration that this application is ready for public launch.
The following gaps remain after this change:

| Priority | Missing feature or function | What a complete implementation should do |
| --- | --- | --- |
| Launch blocker | Production deployment and secrets | Disable Flask debug mode; run a managed WSGI service behind HTTPS; validate required secrets/configuration; use least-privilege database and storage credentials. |
| Launch blocker | Migration operations and recovery | Test against a production-sized copy, take verified backups, document rollback, and rehearse restoring both database and private uploads. Runtime schema initialization should move to versioned deployment migrations. |
| Launch blocker | Central abuse protection | Add shared rate limits for OTP requests/verification, signup, applications, uploads, search, and review actions; monitor enumeration and abuse without logging codes or documents. |
| Launch blocker | Hiring/scam reporting | Let candidates report suspicious jobs or employers; give staff takedown, suspension, appeal, and escalation tools with an audit trail. |
| Launch blocker | Document security and retention | Add malware scanning, secure object storage, expiring authorized download links, retention/deletion policies, access logs, and a KYC authenticity-review process. File signatures alone are insufficient. |
| Launch blocker | Privacy and account lifecycle | Add consent notices, terms acceptance, account deletion/export, verified email-change flow, data minimization, and rules for retaining application/KYC evidence. |
| Launch blocker | Authorization regression coverage | Expand ownership, cross-role, upload, CSRF, and permission-revocation tests across every endpoint; run database concurrency and browser-flow tests in CI. |
| High | Staff operations | Add reviewer assignment, escalation, suspension/reverification, duplicate/fraud detection, review SLAs, and employer/candidate appeals. The current queues cover manual KYC and job decisions. |
| High | Household/casual worker safety | Separate public area from private household address; add safe contact/messaging, scam alerts, employer/worker blocking, and clear duties, hours, rest days, accommodation, and agreed terms. |
| High | Skills-first applications | Add a short profile with practical skills, availability, languages, service area, references, and optional consent-based checks, plus assisted/low-literacy application flows. |
| High | Hiring workflow | Add configurable stages, shortlisting, interview scheduling, offers/rejections, notes, candidate communications, and auditable team memberships rather than shared employer accounts. |
| High | Search and location | Add indexed/full-text search, normalized locations/service radius, salary and pay-period filters, availability/shift filters, deduplication, and relevance sorting. Current keyword search filters loaded rows in Python. |
| High | Job lifecycle | Add drafts, preview, unpublish/close/reopen, vacancy counts, expiry reminders, job renewal, and structured reasons for closure. Edits currently return postings to review. |
| High | Reliable notifications | Queue OTP/application/review notifications, retry delivery, deduplicate sends, handle bounces, and provide in-app notification history/preferences. |
| High | Background processing | Move AI evaluation, matching, resume parsing, speech generation, and email delivery into bounded jobs with retries, timeouts, quotas, and status tracking. |
| High | Monitoring and incident response | Add structured logs, error tracking, health/readiness checks, alerts, query/queue monitoring, and incident procedures. Local SQLite request analytics are not a full monitoring stack. |
| High | Accessibility and inclusion | Complete keyboard/screen-reader testing, contrast checks, localization, plain-language content, low-bandwidth support, optional voice guidance, and mobile field testing with domestic/casual applicants. |
| Later | Marketplace operations | Add organization/team accounts, trusted agencies, moderation-quality reports, saved searches/job alerts, employer analytics, integrations, and billing only if the business model requires them. |

Local wage, employment, recruitment, privacy, and safeguarding requirements need
a separately defined, jurisdiction-specific policy and review process. They are
not implemented by the employment-type selectors or manual KYC queue.

### Validation commands

```bash
.venv/bin/python -m unittest discover -s tests -q
node tests/test_speech_reader.js
node tests/test_interview_feedback.js
# Creates and drops isolated test databases; requires corresponding DB privileges:
RBAC_TEST_MYSQL=1 .venv/bin/python -m unittest discover -s tests -p 'test_rbac_database.py' -v
```


## Paid posting workflow and pricing catalog

New jobs are private drafts. Employers can edit them before choosing **Request
posting**. The current monthly posting flow supports 1–4 calendar months, creates
an immutable KES invoice, and uses the 12-character invoice number as the M-Pesa
Paybill account reference. Repeated posting requests reuse an open invoice.

The approved category pricing proposal is stored separately in `job_advert_rates`
(19 categories, Standard/Featured prices, and 7–60-day base durations). Administrators
can maintain it under **Pricing catalog** (`/admin/pricing`). Subscription plans,
subscription/credit ledger records, invoice line items, and add-on catalogs have
separate tables. Subscription and add-on products are unavailable for purchase
until fulfillment and recurring billing are implemented. This catalog does not
charge job seekers for registration, browsing, or standard applications.

Category base durations and the earlier 1–4-month duration choice are distinct
pricing policies. No multiplier or longer-period prices are inferred. Until the
launch duration policy is settled, monthly posting requires explicit
`JOB_POST_PRICE_1` through `JOB_POST_PRICE_4` whole-KES configuration. Missing prices
disable that option instead of making up an amount. Free catalog rates are
preserved as zero; they are not converted into minimum M-Pesa charges. The proposed
first-standard-ad-free promotion and subscription redemption are not enabled yet.

M-Pesa configuration: `MPESA_ENVIRONMENT`, `MPESA_PAYBILL`, consumer key/secret,
passkey, public HTTPS `MPESA_CALLBACK_BASE`, and a random callback token of at least
32 characters. Configure the Daraja STK callback and register the tokenized C2B
confirmation URL for the business Paybill. Localhost cannot receive provider
callbacks. Keep callback URLs out of access logs and restrict callback ingress
at the deployment edge. Do not put payment credentials or callback tokens in
browser code or the repository.

STK callbacks are matched to stored checkout IDs, expected phone and amount, then
queried server-to-server before settling. Manual Paybill payments are recorded
through the protected C2B confirmation URL and matched to the invoice account,
Paybill, and exact amount. **Confirm payment** checks the recorded payment; a user
click cannot mark an unpaid invoice paid. Duplicate receipts cannot pay another
invoice. Unknown invoices, mismatched amounts, duplicate extra payments and
provider delivery failures require operator reconciliation; no money is silently
credited to a different invoice. An STK request with an uncertain network outcome
may still have reached the phone, so users should check before retrying.

A paid invoice waits for approved KYC and staff job approval. Publication starts
its paid clock only when all requirements pass. Calendar-month arithmetic clamps
month-end dates correctly. Public listing queries and direct application/detail
URLs enforce `live_from <= now < live_until`; no scheduler is needed to hide
expired adverts. The employer's job list displays expired posting status and
allows a new posting request. Application deadlines can stop applications earlier.

Existing jobs receive a private `draft` posting state on schema upgrade; earlier
moderation approval alone does not grant a paid listing. Existing applications and
interview records are retained. This change does not execute live payment requests
or automatically charge any account.


### Adjustable advert durations and extension pricing

The launch category durations are minimum included days. Administrators can edit
the base price, minimum days, maximum days (default 120), daily extension rate,
and discount percentages at `/admin/pricing`. The approved daily Standard rates
are seeded once; later administrator edits are preserved. Paid categories require
at least KES 5 per extra day. Free Standard categories keep free extra days.

The authoritative server quote is base price + extra days × daily rate, less the
extension-only discount. Discount brackets are 7–13, 14–29 and 30+ extra days,
defaulting to 10%, 20%, and 30%. Only the final total is rounded half-up to whole
KES; intermediate savings remain exact. A Casual advert for 14 total days is
50 + 7 × 5 − 3.50 = KES 82. The selected terms and complete calculation are saved
on the invoice; catalog edits do not reprice that invoice.

Active category-priced jobs can request an extension: no base fee, the original
pricing category, and discounts based on the added days. Verified payment adds
time to the current expiry rather than resetting the original start. Employers
can close listings early, keeping applications. Closing cancels unpaid posting
invoices; late payments to cancelled invoices need operator reconciliation.

Expiry reminders three days before expiry and Maisha Wallet payments are not
implemented. Neither recurring subscriptions nor Featured promotion fulfillment
are enabled. Standard applications remain free. The earlier monthly posting
method is retained only for existing records/tests; the employer form uses days.
