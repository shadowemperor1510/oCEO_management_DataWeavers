from flask import Flask, render_template, request, redirect, url_for, session
from flask_mysqldb import MySQL
from flask_bcrypt import Bcrypt
import random
import datetime
import hashlib
import os
import re
import secrets
import threading
import time
from dotenv import load_dotenv
from flask_wtf.csrf import CSRFProtect, CSRFError
from werkzeug.middleware.proxy_fix import ProxyFix

# Load settings from a .env file next to this script (never commit .env).
load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env"))


def _require_env(name):
    value = os.environ.get(name)
    if not value:
        raise RuntimeError(f"Missing required environment variable: {name} (see .env.example)")
    return value


app = Flask(__name__)
bcrypt = Bcrypt(app)
app.secret_key = _require_env("FLASK_SECRET_KEY")

app.config["MYSQL_HOST"] = os.environ.get("MYSQL_HOST", "localhost")
app.config["MYSQL_PORT"] = int(os.environ.get("MYSQL_PORT", "3306"))
app.config["MYSQL_USER"] = _require_env("MYSQL_USER")
app.config["MYSQL_PASSWORD"] = _require_env("MYSQL_PASSWORD")
app.config["MYSQL_DB"] = os.environ.get("MYSQL_DB", "oceo_management")

DEBUG = os.environ.get("FLASK_DEBUG", "0") == "1"

# Session cookie hardening. Set SESSION_COOKIE_SECURE=0 only for local http testing.
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
app.config["SESSION_COOKIE_SECURE"] = os.environ.get("SESSION_COOKIE_SECURE", "1") == "1"
app.config["PERMANENT_SESSION_LIFETIME"] = datetime.timedelta(hours=2)

# Reject request bodies over 2 MB (profile images are the largest upload).
app.config["MAX_CONTENT_LENGTH"] = 2 * 1024 * 1024

# When running behind a reverse proxy (nginx / Caddy / a hosting platform) that terminates HTTPS,
# trust its X-Forwarded-* headers so Flask knows the original request was https.
if os.environ.get("BEHIND_PROXY", "0") == "1":
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)

# Every POST form must carry the session's CSRF token ({{ csrf_token() }} in templates).
csrf = CSRFProtect(app)

db = MySQL(app)


@app.errorhandler(CSRFError)
def handle_csrf_error(e):
    return render_template("errorpage.html",
                           error_message="Your form expired or was not sent from this site. Go back, refresh the page and try again."), 400


@app.errorhandler(413)
def handle_too_large(e):
    return render_template("errorpage.html", error_message="The uploaded file is too large (limit 2 MB)."), 413


@app.after_request
def set_security_headers(response):
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("Referrer-Policy", "same-origin")
    response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
    if app.config["SESSION_COOKIE_SECURE"]:
        response.headers.setdefault("Strict-Transport-Security", "max-age=31536000")
    # Pages are personal data: don't let browsers or proxies cache them (static files excluded).
    if request.endpoint != "static":
        response.headers.setdefault("Cache-Control", "no-store")
    return response


MIN_PASSWORD_LENGTH = 10


def password_problem(password):
    """Return an error message if the new password is too weak, else None."""
    if not password or len(password) < MIN_PASSWORD_LENGTH:
        return f"New password must be at least {MIN_PASSWORD_LENGTH} characters."
    if len(password) > 72:  # bcrypt ignores anything past 72 bytes
        return "New password must be 72 characters or fewer."
    return None

# ------------------------------------------------------------------------------------------------------
# ACCESS CONTROL
# Every request is checked here before any page code runs. Anything not listed as public
# requires a logged-in user whose role matches the URL (deny by default).

STAFF_ROLES = {"admin", "dean", "sa_js", "oceo_coordinator"}

# Label shown on the staff login form -> role stored in the `other` table
STAFF_LOGIN_CHOICES = {
    "Admin": "admin",
    "Dean": "dean",
    "SA JS": "sa_js",
    "oCEO Coordinator": "oceo_coordinator",
}

# Staff pages that only some staff roles may open (all other /<type>/ pages: any staff role, own type only)
STAFF_PAGE_ROLES = {
    "create_user": {"admin"},
    "manage_users": {"admin"},
    "timecard_for_payment": {"sa_js"},
    "pending_payments": {"sa_js"},
    "timecard_for_oceo_coordinator": {"oceo_coordinator"},
}

# Which applications each staff stage may act on (fixed strings, never user input)
APPROVAL_STAGE_CONDITIONS = {
    "faculty_approved": "approval = 'pending' AND faculty_approved = 0",
    "oceo_coordinator_approved": "approval = 'pending' AND oceo_coordinator_approved = 0 AND faculty_approved = 1",
    "SA_approved": "approval = 'pending' AND SA_approved = 0 AND faculty_approved = 1 AND oceo_coordinator_approved = 1",
    "dean_approved": "approval = 'pending' AND dean_approved = 0 AND faculty_approved = 1 AND oceo_coordinator_approved = 1 AND SA_approved = 1",
}

PUBLIC_ENDPOINTS = {
    "static", "index", "login_student", "login_professor", "others_login",
    "errorpage", "google", "google_auth", "logout", "professor_logout", "admin_logout",
}

# Professor pages that act on a job: the job must belong to the logged-in professor
PROFESSOR_JOB_ENDPOINTS = {
    "professor_job_page", "professor_assign_mentees", "professor_jobs_change_details",
    "professor_delete_job", "professor_view_applications", "professor_approved_applications",
    "professor_stop_accepting_applications",
}

# Student pages that act on a job the student must be approved for
STUDENT_APPROVED_JOB_ENDPOINTS = {"student_timecard", "submit_timecard"}


def _deny():
    return redirect(url_for("errorpage"))


def _query_one(sql, params):
    cursor = db.connection.cursor()
    cursor.execute(sql, params)
    row = cursor.fetchone()
    cursor.close()
    return row


def _is_approved_for_job(roll_number, job_id):
    return _query_one(
        "SELECT 1 FROM application_status WHERE roll_number = %s AND job_id = %s AND approval = 'approved';",
        (roll_number, job_id),
    ) is not None


def _session_still_valid(role):
    id_key = {"student": "roll_number", "professor": "faculty_id"}.get(role, "email")
    if id_key not in session or "pwfp" not in session:
        return False
    stored = _stored_hash(_account_kind(role), "id", session[id_key])
    return bool(stored) and not stored.startswith(DISABLED_PREFIX) and \
        secrets.compare_digest(_password_fingerprint(stored), session["pwfp"])


@app.before_request
def enforce_access():
    endpoint = request.endpoint
    if endpoint is None:          # unknown URL -> normal 404
        return None
    if endpoint in PUBLIC_ENDPOINTS:
        return None

    role = session.get("role")
    rule = request.url_rule.rule if request.url_rule else ""
    args = request.view_args or {}

    # A disabled account, or a password changed/reset since login, ends the session immediately.
    if role is not None and not _session_still_valid(role):
        session.clear()
        return _deny()

    if rule.startswith("/student"):
        if role != "student" or "roll_number" not in session:
            return _deny()
        roll_number = session["roll_number"]
        if endpoint in STUDENT_APPROVED_JOB_ENDPOINTS and not _is_approved_for_job(roll_number, args.get("job_id")):
            return _deny()
        if endpoint == "student_apply_job":
            open_job = _query_one("SELECT 1 FROM job WHERE job_id = %s AND is_available = 'yes';", (args.get("job_id"),))
            already = _query_one("SELECT 1 FROM application_status WHERE job_id = %s AND roll_number = %s;",
                                 (args.get("job_id"), roll_number))
            if open_job is None or already is not None:
                return _deny()
        return None

    if rule.startswith("/professor"):
        if role != "professor" or "faculty_id" not in session:
            return _deny()
        if endpoint in PROFESSOR_JOB_ENDPOINTS:
            job_id = args.get("job_id")
            if _query_one("SELECT 1 FROM job WHERE job_id = %s AND faculty_id = %s;",
                          (job_id, session["faculty_id"])) is None:
                return _deny()
            if endpoint == "professor_assign_mentees" and not _is_approved_for_job(args.get("roll_number"), job_id):
                return _deny()
        return None

    if rule.startswith("/<type>/"):
        url_type = args.get("type")
        if role not in STAFF_ROLES or url_type != role or "email" not in session:
            return _deny()
        allowed = STAFF_PAGE_ROLES.get(endpoint)
        if allowed is not None and role not in allowed:
            return _deny()
        return None

    # Any other non-public route is closed until it is added above.
    return _deny()

# ------------------------------------------------------------------------------------------------------

# google auth

from authlib.integrations.flask_client import OAuth
oauth = OAuth(app)
if os.environ.get("SERVER_NAME"):
    app.config['SERVER_NAME'] = os.environ["SERVER_NAME"]

GOOGLE_CLIENT_ID = os.environ.get("GOOGLE_CLIENT_ID", "")
GOOGLE_CLIENT_SECRET = os.environ.get("GOOGLE_CLIENT_SECRET", "")
if GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET:
    oauth.register(
        name='google',
        client_id=GOOGLE_CLIENT_ID,
        client_secret=GOOGLE_CLIENT_SECRET,
        server_metadata_url='https://accounts.google.com/.well-known/openid-configuration',
        client_kwargs={'scope': 'openid email profile'},
    )


@app.route('/google/<user_type>')
def google(user_type):
   if not (GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET):
       # Google sign-in disabled: go straight to the normal password login page.
       return google_auth(user_type)
   redirect_uri = url_for('google_auth',user_type=user_type, _external=True)
   return oauth.google.authorize_redirect(redirect_uri)


@app.route('/google/auth/<user_type>', methods =['GET', 'POST'])
def google_auth(user_type):
   if user_type=="student":
       redirect_uri = url_for('login_student')
   elif user_type=="professor":
       redirect_uri = url_for('login_professor')
   elif user_type=="others":
       redirect_uri = url_for('others_login')
   else:
       redirect_uri = url_for('index')
   return redirect(redirect_uri)

# ------------------------------------------------------------------------------------------------------
#syntax for locking and unclockign
# cursor.execute('LOCK TABLES mytable WRITE')
# make some updates
# cursor.execute('UNLOCK TABLES')
# Home Page - Select User Type
@app.route("/")
def index():
    return render_template("index.html")

# Public self-registration is disabled: accounts are created only by the admin
# from the admin portal (see create_user below).

# ------------------------------------------------------------------------------------------------------
# check the credentials of the user 
# Where each kind of account lives: role -> (table, id column, email column)
ACCOUNT_TABLES = {
    "student": ("applied_student", "roll_number", "email_id"),
    "professor": ("faculty", "faculty_id", "email_id"),
    "staff": ("other", "email", "email"),
}
DISABLED_PREFIX = "!disabled!"   # put in front of the stored hash to disable an account (reversible)
_DUMMY_HASH = bcrypt.generate_password_hash(secrets.token_hex(16)).decode("utf-8")


def _account_kind(role):
    return "staff" if role in STAFF_ROLES else role


def _password_fingerprint(stored_hash):
    """Short digest of the stored hash, kept in the session so a password change/disable ends old sessions."""
    return hashlib.sha256(stored_hash.encode("utf-8")).hexdigest()[:16]


def _stored_hash(kind, column, value):
    table, id_col, email_col = ACCOUNT_TABLES[kind]
    col = id_col if column == "id" else email_col
    row = _query_one(f"SELECT password FROM {table} WHERE {col} = %s;", (value,))
    return row[0] if row else None


def authenticate(email, password, userType):
    """True only for a correct password on an enabled account. Same work whether or not the email exists."""
    kind = "staff" if userType == "others" else userType
    stored = _stored_hash(kind, "email", email)
    if not stored or stored.startswith(DISABLED_PREFIX):
        bcrypt.check_password_hash(_DUMMY_HASH, password or "")   # equal timing: don't reveal which emails exist
        return False
    try:
        return bcrypt.check_password_hash(stored, password or "")
    except ValueError:   # malformed hash in the database
        return False


def _start_session(role, id_key, id_value, kind, id_column_value):
    session.clear()
    session.permanent = True
    session["role"] = role
    session[id_key] = id_value
    session["pwfp"] = _password_fingerprint(_stored_hash(kind, "id", id_column_value) or "")


# ---------------- login rate limiting (in memory, per app process) ----------------
LOGIN_WINDOW_SECONDS = 15 * 60
MAX_FAILURES_PER_ACCOUNT = 5     # then that email is locked for the rest of the window
MAX_FAILURES_PER_IP = 20         # then that address is locked for the rest of the window
_login_failures = {}
_login_lock = threading.Lock()


def _client_ip():
    return request.remote_addr or "unknown"


def _recent(key, now):
    stamps = [t for t in _login_failures.get(key, []) if now - t < LOGIN_WINDOW_SECONDS]
    if stamps:
        _login_failures[key] = stamps
    else:
        _login_failures.pop(key, None)
    return stamps


def login_blocked(email):
    now = time.time()
    with _login_lock:
        return (len(_recent("acct:" + (email or "").strip().lower(), now)) >= MAX_FAILURES_PER_ACCOUNT
                or len(_recent("ip:" + _client_ip(), now)) >= MAX_FAILURES_PER_IP)


def record_login_failure(email):
    now = time.time()
    with _login_lock:
        if len(_login_failures) > 50000:          # keep memory bounded
            for key in list(_login_failures):
                _recent(key, now)
        for key in ("acct:" + (email or "").strip().lower(), "ip:" + _client_ip()):
            _login_failures.setdefault(key, []).append(now)
    app.logger.warning("Failed login for %s from %s", email, _client_ip())


def clear_login_failures(email):
    with _login_lock:
        _login_failures.pop("acct:" + (email or "").strip().lower(), None)


LOCKED_MESSAGE = "Too many failed login attempts. Please wait 15 minutes and try again."
BAD_LOGIN_MESSAGE = "Invalid email or password."

@app.route('/login/student', methods=['GET', 'POST'])
def login_student():
    if request.method == 'POST':
        email = request.form["username"].strip()
        password = request.form["password"]
        if login_blocked(email):
            return render_template("errorpage.html", error_message=LOCKED_MESSAGE), 429

        if authenticate(email, password, "student"):
            clear_login_failures(email)
            cursor = db.connection.cursor()
            sql = "SELECT roll_number FROM applied_student WHERE email_id=%s"
            cursor.execute(sql, (email,))
            roll_number = cursor.fetchone()[0]
            cursor.close()
            # ACTIVATES THE SESSION (logged in). Clear first so no stale role survives.
            _start_session("student", "roll_number", roll_number, "student", roll_number)
            return redirect(url_for('after_login_student'))
        else:
            record_login_failure(email)
            return render_template("errorpage.html", error_message=BAD_LOGIN_MESSAGE)

    return render_template('student.html')

@app.route('/login/professor', methods=['GET', 'POST'])
def login_professor():
    if request.method == 'POST':
        email = request.form["username"].strip()
        password = request.form["password"]
        if login_blocked(email):
            return render_template("errorpage.html", error_message=LOCKED_MESSAGE), 429

        if authenticate(email, password, "professor"):
            clear_login_failures(email)
            # ACTIVATES THE SESSION (logged in)
            # fetch faculty id from database
            cursor = db.connection.cursor()
            sql = "SELECT faculty_id FROM faculty WHERE email_id=%s"
            cursor.execute(sql, (email,))
            faculty_id = cursor.fetchone()[0]
            cursor.close()
            _start_session("professor", "faculty_id", faculty_id, "professor", faculty_id)
            return redirect(url_for('after_login_professor'))
        else:
            record_login_failure(email)
            return render_template("errorpage.html", error_message=BAD_LOGIN_MESSAGE)
    return render_template('professor.html')



@app.route("/errorpage")
def errorpage(error_message="Bad Credentials! Go back and try again."):
    # error_message = "Bad Credentials!"
    return render_template("errorpage.html", error_message=error_message if error_message else "You are not authorised to view this page. Please login first.")


# -----------AUTHORISED ACCESS ONLY----------------------------------------------------------------

@app.route('/student', methods=['GET', 'POST']) # student homepage
def after_login_student():
    if "roll_number" in session:
        cursor = db.connection.cursor()
        # roll_number = session['roll_number']
        # studen_name = 
        if request.method == 'POST':
            testvar = request.form['submit_button']
            match testvar:
                case 'personal_info':
                    return redirect(url_for('student_personal_info'))
                case 'jobs_available':
                    return redirect(url_for('student_jobs_available'))
                case 'applied_jobs':
                    return redirect(url_for('student_applied_jobs')) 
                case 'my_jobs':
                    return redirect(url_for('student_my_jobs'))
                case 'logout':
                    return redirect(url_for('logout'))
                case _:
                    return render_template('student/after_login.html')  
            
        cursor = db.connection.cursor()
        roll_number = session['roll_number']
        cursor.execute("SELECT first_name FROM applied_student WHERE roll_number = %s;", (roll_number,))
        student_name = cursor.fetchone()[0]
        cursor.close()
        return render_template('student/after_login.html', student_name=student_name) # student homepage
    
    else:
        return redirect(url_for('errorpage', error_message="You are not authorised to view this page. Please login first."))

def phone_num_exist(roll_number):
    cursor = db.connection.cursor()
    check_phone_query = "SELECT count(*) FROM applied_student_phone WHERE roll_number = %s;"
    cursor.execute(check_phone_query, (roll_number,))
    phone_count = cursor.fetchone()[0]
    cursor.close()
    return phone_count != 0

@app.route('/student/personal_info', methods=['GET', 'POST'])
def student_personal_info():
    if "roll_number" in session:
        if request.method == 'POST': 
            # profile update
            if request.form['submit_button'] == 'Update Profile': 
                return redirect(url_for('student_personal_info_change'))
            elif request.form['submit_button'] == 'Change Password':
                return redirect(url_for('change_password'))
            elif request.form['submit_button'] == 'Bank Details':
                return redirect(url_for('student_bank_details'))

        cursor = db.connection.cursor()
        roll_number = session['roll_number']
        cursor.execute("SELECT * FROM applied_student WHERE roll_number = %s;", (roll_number,))
        fetched_data = cursor.fetchall()

        # check if phone number exists
        if phone_num_exist(roll_number):
            # fetch existing phone numbers
            phone_query = "SELECT phone_number FROM applied_student_phone WHERE roll_number = %s;"
            cursor.execute(phone_query, (roll_number,))
            fetched_phone = cursor.fetchall()
        else:
            fetched_phone = ("Not Added", "Not Added")


        cursor.close()
        
        return render_template('student/personal_info.html', student_data=fetched_data, student_phone = fetched_phone)
    
    else:
        return redirect(url_for('errorpage'))

@app.route('/student/personal_info/bank_details', methods=['GET', 'POST'])
def student_bank_details():
    if "roll_number" in session:
        
        if request.method == 'POST':
            if request.form['submit_button'] == 'Edit':
                return redirect(url_for('student_edit_bank_details'))

        cursor = db.connection.cursor()
        roll_number = session['roll_number']
        cursor.execute("SELECT bank_name, account_number, IFSC_code FROM bank_details WHERE roll_number = %s;", (roll_number,))
        fetched_data = cursor.fetchall()
        cursor.close()
        return render_template('student/bank_details.html', bank_data=fetched_data)
    else:
        return redirect(url_for('errorpage'))

@app.route('/student/edit_bank_details', methods=['GET', 'POST'])
def student_edit_bank_details():
    if "roll_number" in session:
        cursor = db.connection.cursor()
        cursor.execute("SELECT * FROM bank_details WHERE roll_number = %s;", (session['roll_number'],))
        bank_data = cursor.fetchall()
        if request.method == 'POST':
            roll_number = session['roll_number']

            bank_name = request.form.get('bank_name')
            account_number = request.form.get('account_number')
            ifsc_code = request.form.get('ifsc_code')

            # --------------------
            cursor = db.connection.cursor()
            cursor.execute("SELECT count(*) FROM bank_details WHERE roll_number = %s;", (roll_number,))
            is_existing_roll_number = cursor.fetchone()[0]

            if is_existing_roll_number:
                update_query = "UPDATE bank_details SET bank_name = %s, account_number = %s, IFSC_code = %s WHERE roll_number = %s;"
                cursor.execute(update_query, (bank_name, account_number, ifsc_code, roll_number))
            else:
                update_query = "INSERT INTO bank_details (roll_number, bank_name, account_number, IFSC_code) VALUES (%s, %s, %s, %s);"
                cursor.execute("INSERT INTO bank_details (roll_number, bank_name, account_number, IFSC_code) VALUES (%s, %s, %s, %s);", (roll_number, bank_name, account_number, ifsc_code))
            # --------------------

            db.connection.commit()
            cursor.close()
            # return redirect(url_for('student_bank_details'))
            return redirect(url_for('student_bank_details'))
        return render_template('student/edit_bank_details.html', bank_data=bank_data)
    else:
        return redirect(url_for('errorpage'), error_message="You are not authorised to view this page. Please login first.")

@app.route('/student/update_profile', methods=['GET', 'POST'])
def student_personal_info_change():
    if "roll_number" in session:
        if request.method == 'POST':
            roll_number = session['roll_number']
            first_name = request.form.get('first_name')
            middle_name = request.form.get('middle_name')
            last_name = request.form.get('last_name')
            cpi = request.form.get('cpi')
            last_sem_spi = request.form.get('last_sem_spi')
            on_probation = 1 if request.form.get('on_probation') == 'Yes' else 0
            phone_1 = request.form.get('contact_number')
            phone_2 = request.form.get('alternate_contact_number')
            # fetch uploaded image
            cursor = db.connection.cursor()
            
            cursor.execute("UPDATE applied_student SET first_name = %s, middle_name = %s, last_name=%s,cpi = %s, last_sem_spi = %s, on_probation = %s WHERE roll_number = %s;", (first_name, middle_name, last_name, cpi, last_sem_spi, on_probation, roll_number))
            db.connection.commit()

            if 'image' in request.files:
                image = request.files['image']
                image_data = image.read()
                cursor.execute("UPDATE applied_student SET image = %s WHERE roll_number = %s;", (image_data, roll_number))
                db.connection.commit()
        
            # check if phone number exists
            if phone_num_exist(roll_number):
                # update existing phone numbers
                delete_query = "DELETE FROM applied_student_phone WHERE roll_number=%s;"
                cursor.execute(delete_query, (roll_number,))
                db.connection.commit()

            # add new phone numbers
            cursor.execute("INSERT INTO applied_student_phone (roll_number, phone_number) VALUES (%s, %s);", (roll_number, phone_1))
            db.connection.commit()
            if phone_2: 
                cursor.execute("INSERT INTO applied_student_phone (roll_number, phone_number) VALUES (%s, %s);", (roll_number, phone_2))
                db.connection.commit()


            db.connection.commit()
            cursor.close()

            return redirect(url_for('student_personal_info'))

        # fetch all data
        cursor = db.connection.cursor()
        roll_number = session['roll_number']
        cursor.execute("SELECT * FROM applied_student WHERE roll_number = %s;", (roll_number,))
        fetched_data = cursor.fetchall()

        # check if phone number exists
        if phone_num_exist(roll_number):
            # fetch existing phone numbers
            phone_query = "SELECT phone_number FROM applied_student_phone WHERE roll_number = %s;"
            cursor.execute(phone_query, (roll_number,))
            fetched_phone = cursor.fetchall()
        else:
            fetched_phone = ("Not Added", "Not Added")

        cursor.close()
        return render_template('student/personal_info_change.html', student_data = fetched_data, student_phone = fetched_phone)

    else:
        return redirect(url_for('errorpage'))

@app.route('/student/jobs_available', methods=['GET', 'POST'])
def student_jobs_available():
    if "roll_number" in session:
        # if "Apply" button is pressed
        if request.method == 'POST': 
            if request.form['submit_button'] == 'Apply':
                return redirect(url_for('student_apply_job',job_id=request.form['job_id']) )  
        
        # GET request handling:
        # fetch unapplied jobs
        cursor = db.connection.cursor()
        roll_number = session['roll_number']
        cursor.execute("SELECT job.* FROM job LEFT JOIN application_status ON job.job_id = application_status.job_id AND application_status.roll_number = %s WHERE job.is_available = 'yes' AND (application_status.application_id IS NULL);", (roll_number,))
        job_data = cursor.fetchall()
        
        # fetch column names
        cursor.execute("SHOW COLUMNS FROM job")
        job_head = cursor.fetchall()
        column_names = tuple(row[0] for row in job_head)
        cursor.close()
         
        return render_template('student/jobs_available.html', job_data=job_data, job_head = column_names)
    else:
        return redirect(url_for('errorpage'))

@app.route('/student/apply_job/<job_id>', methods=['GET', 'POST'])
def student_apply_job(job_id):
    if "roll_number" in session:
        roll_number = session['roll_number']
        if request.method == 'POST': # submits the application
            cursor = db.connection.cursor()
            # logic to generate new application_id # if no id exists, then generate random id, otherwise increment the max id by 1
            cursor.execute("SELECT count(*) FROM application_status")
            total_count = cursor.fetchone()[0]
            if total_count == 0:
                application_id = random.randint(12345678, 29999999)
            else:
                cursor.execute("SELECT MAX(application_id) FROM application_status")
                max_id = cursor.fetchone()[0]
                application_id = max_id + 1

            # fetch filled details
            cpi = request.form['cpi']
            last_sem_spi = request.form['last_sem_spi']
            so_motivation = request.form['statement_of_motivation']

            sql_update_cpi_spi = "UPDATE applied_student SET cpi = %s, last_sem_spi = %s WHERE roll_number = %s;"

            # add new application into 3 tables
            sql_app_id = "INSERT INTO application_status (application_id, faculty_approved, oceo_coordinator_approved, SA_approved, dean_approved, statement_of_motivation, roll_number, job_id, approval) VALUES (%s, 0, 0, 0, 0, %s, %s, %s, 'pending');"

            # sql_job_id = f"INSERT INTO job_application (job_id, application_id) VALUES ({job_id}, {application_id});"
            # sql_student_id = f"INSERT INTO student_application (roll_number, application_id) VALUES ({roll_number}, {application_id});"
            # fill each table with new application info
            cursor.execute(sql_update_cpi_spi, (cpi, last_sem_spi, roll_number))
            db.connection.commit()
            cursor.execute(sql_app_id, (application_id, so_motivation, roll_number, job_id))
            db.connection.commit()
            # cursor.execute(sql_job_id)
            # db.connection.commit()
            # cursor.execute(sql_student_id)
            # db.connection.commit()
            cursor.close()

            return redirect(url_for('student_jobs_available'))
        
        # FOR RENDERING DROPDOWN MENU
        # fetch unapplied jobs id
        
        cursor = db.connection.cursor()
        cursor.execute("SELECT job.* FROM job where job_id=%s;", (job_id,))
        job = cursor.fetchone()


        # fetch job role names
        if job[1]=="ADH": 
            cursor.execute("SELECT course_id, course_name FROM adh WHERE job_id = %s;", (job[0],))
            course_id, course_name = cursor.fetchone()
            job_role=(f"ADH: {course_id} - {course_name}")
        elif job[1]=="PAL": 
            cursor.execute("SELECT subjects_to_teach FROM subjects_under_pal WHERE job_id = %s;", (job[0],))
            subjects_to_teach = cursor.fetchone()[0]
            job_role=(f"PAL: {subjects_to_teach}")
        else:
            cursor.execute("SELECT role_name FROM others WHERE job_id = %s;", (job[0],))
            role_name = cursor.fetchone()[0]
            job_role=(f"{role_name}")                

        cursor.close()
        return render_template('student/apply_job.html', job_id=job_id, job_role=job_role)
    
    else:
        return redirect(url_for('errorpage'))

@app.route('/student/applied_jobs', methods=['GET', 'POST'])
def student_applied_jobs():
    if "roll_number" in session:
        roll_number = session['roll_number']
        cursor = db.connection.cursor()

        # fetch applied jobs
        sql = "SELECT application_status.application_id, job.job_id, job.job_type, job.job_description, application_status.approval FROM job JOIN application_status ON job.job_id = application_status.job_id WHERE application_status.roll_number = %s;"
        cursor.execute(sql, (roll_number,))
        applied_jobs = cursor.fetchall()

        # fetch column names
        # cursor.execute("SHOW COLUMNS FROM job")
        # job_head = cursor.fetchall()
        # column_names = tuple(row[0] for row in job_head)
        # cursor.close()

        #Mannualy fix the Column Heading
        column_names=('Application Id', 'Job Id', 'Job Type', 'Job Description', 'Approval Status')
        
        # logic for application deletion
        if request.method == 'POST':
            if request.form['submit_button'] == 'cancel_application':
                application_id = request.form['application_id']

                # Perform cascading deletes using SQL queries
                cursor = db.connection.cursor()
                sql_delete_application = "DELETE FROM application_status WHERE application_id = %s AND roll_number = %s;"
                # sql_delete_job_application = f"DELETE FROM job_application WHERE application_id = {application_id};"
                # sql_delete_student_application = f"DELETE FROM student_application WHERE application_id = {application_id};"

                # cursor.execute(sql_delete_student_application)
                # db.connection.commit()

                # cursor.execute(sql_delete_job_application)
                # db.connection.commit()

                cursor.execute(sql_delete_application, (application_id, roll_number))
                db.connection.commit()
                cursor.close()
                return redirect(url_for('student_applied_jobs'))
        
        return render_template('student/applied_jobs.html', job_data = applied_jobs, job_head = column_names)

    else:
        return redirect(url_for('errorpage'))

@app.route('/student/my_jobs', methods=['GET', 'POST'])
def student_my_jobs():
    if "roll_number" in session:
        roll_number = session['roll_number']
        cursor = db.connection.cursor()

        if request.method == 'POST':
            if request.form['submit_button'] == 'view':
                job_id = request.form['job_id']
                return redirect(url_for('student_timecard', job_id=job_id))
            elif request.form['submit_button'] == 'mentees':
                return redirect(url_for('student_mentees'))
                
        # fetch my jobs
        sql = "SELECT application_status.application_id, job.job_id, job.job_type, job.job_description, application_status.approval FROM job JOIN application_status ON job.job_id = application_status.job_id WHERE application_status.roll_number = %s AND application_status.approval = 'approved';"
        cursor.execute(sql, (roll_number,))
        my_jobs = cursor.fetchall()

        # fetch column names
        # cursor.execute("SHOW COLUMNS FROM job")
        # job_head = cursor.fetchall()
        # column_names = tuple(row[0] for row in job_head)
        # cursor.close()

        #Mannualy fix the Column Heading
        column_names=('Application Id', 'Job Id', 'Job Type', 'Job Description', 'Approval Status')
        
        return render_template('student/my_jobs.html', job_data = my_jobs, job_head = column_names)

    else:
        return redirect(url_for('errorpage'))

@app.route('/student/mentees', methods=['GET', 'POST'])
def student_mentees():
    if "roll_number" in session:
        roll_number = session['roll_number']
        cursor = db.connection.cursor()

        # fetch mentees
        sql = "select mentee_roll_number, first_name, middle_name, last_name from mentees natural join mentor_mentee where mentor_mentee.roll_number = %s;"
        cursor.execute(sql, (roll_number,))
        mentees = cursor.fetchall()

        # fetch column names
        column_names = cursor.description
        # cursor.execute("SHOW COLUMNS FROM mentor_mentee")
        # mentee_head = cursor.fetchall()
        column_names = tuple(row[0] for row in column_names)
        cursor.close()

        return render_template('student/mentees.html', mentee_data = mentees, mentee_head = column_names)

    else:
        return redirect(url_for('errorpage'))

@app.route('/student/timecard/<job_id>', methods=['GET', 'POST'])
def student_timecard(job_id):
    if "roll_number" in session:
        roll_number = session['roll_number']
        cursor = db.connection.cursor()
        if request.method == 'POST':
            if request.form['submit_button'] == 'submit_timecard':
                return redirect(url_for('submit_timecard',job_id=job_id))

        # fetch timecard data
        sql = "SELECT * FROM time_card WHERE roll_number = %s AND job_id = %s;"
        cursor.execute(sql, (roll_number, job_id))
        timecard_data = cursor.fetchall()
        timecard_head = cursor.description
        column_names = tuple(row[0] for row in timecard_head)
        cursor.close()
        return render_template('student/timecard.html', timecard_data = timecard_data, timecard_head = column_names,job_id=job_id)

@app.route('/student/submit_timecard/<job_id>', methods=['GET', 'POST'])
def submit_timecard(job_id):
    if "roll_number" in session:
        current_year = datetime.datetime.now().year
        roll_number = session['roll_number']
        cursor = db.connection.cursor()
        if request.method == 'POST':
            if request.form['submit_button'] == "submit_timecard":
                month = request.form.get('month')
                year = request.form.get('year')
                hours_worked = request.form.get('hours_worked')
                work_description = request.form.get('work_description')
                sql = "INSERT INTO time_card (roll_number, job_id, month, year, hours_worked, work_description, faculty_approval, payment_status) VALUES (%s, %s, %s, %s, %s, %s,'pending', 'pending');"
                cursor.execute(sql, (roll_number, job_id, month, year, hours_worked, work_description))
                db.connection.commit()
                cursor.close()  
                return redirect(url_for('student_timecard', job_id=job_id, current_year=current_year))
        return render_template('student/new_timecard.html', job_id=job_id, current_year=current_year)
    else:
        return redirect(url_for('errorpage'))    

@app.route('/student/change_password', methods=['GET', 'POST'])
def change_password():
    if "roll_number" in session:
        if request.method == 'POST':
            roll_number = session['roll_number']
            cursor = db.connection.cursor()
            old_password = request.form.get('old_password')
            new_password = request.form.get('new_password')
            confirm_password = request.form.get('confirm_password')
            cursor.execute("SELECT password FROM applied_student WHERE roll_number = %s;", (roll_number,))
            hashed_password = cursor.fetchone()[0]
            cursor.close()
            if bcrypt.check_password_hash(hashed_password, old_password):
                problem = password_problem(new_password)
                if problem:
                    return render_template("errorpage.html", error_message=problem)
                if new_password == confirm_password:
                    new_hashed_password = bcrypt.generate_password_hash(new_password).decode("utf-8")
                    cursor = db.connection.cursor()
                    cursor.execute("UPDATE applied_student SET password = %s WHERE roll_number = %s;", (new_hashed_password, roll_number))
                    session["pwfp"] = _password_fingerprint(new_hashed_password)
                    db.connection.commit()
                    cursor.close()
                    return redirect(url_for('student_personal_info'))
                else:
                    return redirect(url_for('errorpage'))
            else:
                return redirect(url_for('errorpage'))
        return render_template('student/change_password.html')
    else:
        return redirect(url_for('errorpage'))
                
@app.route('/student/logout')
def logout():
    session.clear()
    return redirect(url_for('index'))

# ------------- END OF STUDENT -------------------------------------------------------------------------

# ------------- START OF PROF --------------------------------------------------------------------------

@app.route('/professor', methods=['GET', 'POST']) # professor homepage
def after_login_professor():
    if "faculty_id" in session:
        if request.method == 'POST':
            testvar = request.form['submit_button']
            match testvar:
                case 'personal_info':
                    return redirect(url_for('professor_personal_info'))
                case 'jobs_created':
                    return redirect(url_for('professor_jobs_created'))
                case 'timecard_for_review':
                    return redirect(url_for('professor_timecard_for_review'))
                case 'logout':
                    return redirect(url_for('professor_logout'))
                case _:
                    return render_template('professor/after_login.html')
        cursor = db.connection.cursor()
        faculty_id = session['faculty_id']
        cursor.execute("SELECT first_name FROM faculty WHERE faculty_id = %s;", (faculty_id,))
        faculty_name = cursor.fetchall()[0][0]
        cursor.close()
        return render_template('professor/after_login.html', faculty_name=faculty_name)
    else:
        return render_template('errorpage.html')

@app.route('/professor/personal_info', methods=['GET', 'POST'])
def professor_personal_info():
    if "faculty_id" in session:
        if request.method == 'POST':
            if request.form['submit_button'] == 'Update Profile':
                return redirect(url_for('professor_personal_info_change'))
            elif request.form['submit_button'] == 'Change Password':
                return redirect(url_for('professor_change_password'))
            
        cursor = db.connection.cursor()
        faculty_id = session['faculty_id']
        cursor.execute("SELECT * FROM faculty WHERE faculty_id = %s;", (faculty_id,))
        fetched_data = cursor.fetchall()
        cursor.close()
        return render_template('professor/personal_info.html', professor_data=fetched_data)
    else:
        return redirect(url_for('errorpage'))
    
@app.route('/professor/update_profile', methods=['GET', 'POST'])
def professor_personal_info_change():
    if "faculty_id" in session:
        if request.method == 'POST':
            faculty_id = session['faculty_id']
            first_name = request.form.get('first_name')
            middle_name = request.form.get('middle_name')
            last_name = request.form.get('last_name')
            dept_name = request.form.get('department_name')
            voip_id = request.form.get('voip_id')
            cursor = db.connection.cursor()
            cursor.execute("UPDATE faculty SET first_name = %s, middle_name = %s, last_name = %s, dept_name = %s, voip_id = %s WHERE faculty_id = %s", (first_name, middle_name, last_name, dept_name, voip_id, faculty_id))
            db.connection.commit()

            if 'image' in request.files:
                image = request.files['image']
                image_data = image.read()
                cursor.execute("UPDATE faculty SET image = %s WHERE faculty_id = %s;", (image_data, faculty_id))
                db.connection.commit()
            
            cursor.close()
            return redirect(url_for('professor_personal_info'))
        cursor = db.connection.cursor()
        faculty_id = session['faculty_id']
        cursor.execute("SELECT * FROM faculty WHERE faculty_id = %s;", (faculty_id,))
        fetched_data = cursor.fetchall()
        cursor.close()
        return render_template('professor/personal_info_change.html', professor_data=fetched_data)
    else:
        return redirect(url_for('errorpage'))

@app.route('/professor/change_password', methods=['GET', 'POST'])
def professor_change_password():
    if "faculty_id" in session:
        if request.method == 'POST':
            faculty_id = session['faculty_id']
            cursor = db.connection.cursor()
            old_password = request.form.get('old_password')
            new_password = request.form.get('new_password')
            confirm_password = request.form.get('confirm_password')
            cursor.execute("SELECT password FROM faculty WHERE faculty_id = %s;", (faculty_id,))
            hashed_password = cursor.fetchone()[0]
            cursor.close()
            if bcrypt.check_password_hash(hashed_password, old_password):
                problem = password_problem(new_password)
                if problem:
                    return render_template("errorpage.html", error_message=problem)
                if new_password == confirm_password:
                    new_hashed_password = bcrypt.generate_password_hash(new_password).decode("utf-8")
                    cursor = db.connection.cursor()
                    cursor.execute("UPDATE faculty SET password = %s WHERE faculty_id = %s;", (new_hashed_password, faculty_id))
                    session["pwfp"] = _password_fingerprint(new_hashed_password)
                    db.connection.commit()
                    cursor.close()
                    return redirect(url_for('professor_personal_info'))
                else:
                    return redirect(url_for('errorpage'))
            else:
                return redirect(url_for('errorpage'))
        return render_template('professor/change_password.html')
    else:
        return redirect(url_for('errorpage'))

@app.route('/professor/jobs_created', methods=['GET', 'POST'])
def professor_jobs_created():
    if "faculty_id" in session:
        if request.method == 'POST':
            if request.form['submit_button'] == 'job_page':
                job_id = request.form['job_id']
                return redirect(url_for('professor_job_page', job_id=job_id))
            
        
        cursor = db.connection.cursor()
        faculty_id = session['faculty_id']
        cursor.execute("SELECT job_id,job_type,job_description,pay_per_hour,start_date,end_date,is_available FROM job WHERE job.faculty_id = %s;", (faculty_id,))
        job_data = cursor.fetchall()
        job_head =  cursor.description
        column_names = tuple(row[0] for row in job_head)
        cursor.close()
        return render_template('professor/jobs_created.html', job_data=job_data, job_head=column_names)
    else:
        return redirect(url_for('errorpage'))

@app.route('/professor/add_job', methods=['GET', 'POST'])
def professor_add_job():
    if "faculty_id" in session:
        if request.method == 'POST':
            faculty_id = session['faculty_id']
            job_type = request.form.get('job_type')
            job_description = request.form.get('job_description')
            min_qualifications = request.form.get('minimum_qualification')
            job_criteria = request.form.get('job_criteria')
            prerequisites = request.form.get('prerequisites')
            additional_info = request.form.get('additional_information')
            pay_per_hour = request.form.get('pay_per_hour')
            no_of_positions = request.form.get('number_of_positions')
            start_date = request.form.get('start_date')
            end_date = request.form.get('end_date')
            tenure = request.form.get('tenure')
            application_deadline = request.form.get('application_deadline')
            is_position_open = 1
            cursor = db.connection.cursor()
            cursor.execute("SELECT count(*) FROM job")
            total_count = cursor.fetchone()[0]
            if total_count == 0:
                job_id = random.randint(12345678, 29999999)
            else:
                cursor.execute("SELECT MAX(job_id) FROM job")
                max_id = cursor.fetchone()[0]
                job_id = max_id + 1

            cursor.execute("INSERT INTO job (job_id, job_type, job_description, min_qualifications, job_criteria, prerequisites, additional_info, pay_per_hour, no_of_positions, start_date, end_date, tenure, faculty_id, is_available, application_deadline) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s);", (job_id, job_type, job_description, min_qualifications, job_criteria, prerequisites, additional_info, pay_per_hour, no_of_positions, start_date, end_date, tenure, faculty_id, is_position_open, application_deadline))
            db.connection.commit()
            if job_type == 'ADH':
                course_id = request.form.get('course_id')
                course_name = request.form.get('course_name')
                cursor.execute("INSERT INTO adh (job_id, course_id, course_name) VALUES (%s, %s, %s);", (job_id, course_id, course_name))
                db.connection.commit()
            elif job_type == 'PAL':
                subjects_to_teach = request.form.get('subjects_to_teach')
                cursor.execute("INSERT INTO subjects_under_pal (job_id, subjects_to_teach) VALUES (%s, %s);", (job_id, subjects_to_teach))
                db.connection.commit()
            else:
                role_name = request.form.get('role_name')
                cursor.execute("INSERT INTO others (job_id, role_name) VALUES (%s, %s);", (job_id, role_name))
                db.connection.commit()
            
            cursor.close()
            return redirect(url_for('professor_jobs_created'))
        return render_template('professor/add_job.html')
    else:
        return redirect(url_for('errorpage'))

@app.route('/professor/job_page/<job_id>', methods=['GET', 'POST'])
def professor_job_page(job_id):
    if "faculty_id" in session:
        if request.method == 'POST':
            if request.form.get('submit_button') == 'change_job_details':
                return redirect(url_for('professor_jobs_change_details', job_id=job_id))
            elif request.form.get('submit_button') == 'delete_job':
                return redirect(url_for('professor_delete_job', job_id=job_id), code=307)
            elif request.form.get('submit_button') == 'view_applications':
                return redirect(url_for('professor_view_applications', job_id=job_id))
            elif request.form.get('submit_button') == 'approved_applications':
                return redirect(url_for('professor_approved_applications', job_id=job_id))
            # elif idhar sochha tha kuch yaad nahi aa ra baadme dekh lena
            elif request.form.get('submit_button') == "assign_mentees":
                roll_number = request.form.get('roll_number')
                return redirect(url_for('professor_assign_mentees', job_id=job_id, roll_number=roll_number))
            elif request.form.get('submit_button') == "stop_accepting_applications":
                return redirect(url_for('professor_stop_accepting_applications', job_id=job_id), code=307)
                        
        cursor = db.connection.cursor()
        query_get_students_under_job = "SELECT roll_number,first_name,middle_name,last_name,email_id FROM applied_student WHERE roll_number IN (SELECT roll_number FROM application_status WHERE job_id = %s and approval='approved');"
        cursor.execute(query_get_students_under_job, (job_id,))
        student_under_job_data = cursor.fetchall()
        # cursor.execute("SHOW COLUMNS FROM job")
        # job_head = cursor.fetchall()
        student_under_job_head = cursor.description
        student_under_job_head = tuple(row[0] for row in student_under_job_head)
        query_job_type = "SELECT * FROM job WHERE job_id = %s;"
        cursor.execute(query_job_type, (job_id,))
        job = cursor.fetchall()
        cursor.close()

        return render_template('professor/job_page.html', student_under_job_head=student_under_job_head, student_under_job_data=student_under_job_data,job_id=job_id,job=job)
    else:
        return redirect(url_for('errorpage'))

@app.route('/professor/assign_mentees/<job_id>&<roll_number>', methods=['GET', 'POST'])
def professor_assign_mentees(job_id, roll_number):
    if "faculty_id" in session:
        if request.method == 'POST':
            if request.form['submit_button'] == 'assign_mentees':
                
                # roll_number = request.form['roll_number']
                mentee_roll_number = request.form['mentee_roll_number']
                first_name = request.form['first_name']
                middle_name = request.form['middle_name']
                last_name = request.form['last_name']
                
                cursor = db.connection.cursor()
                cursor.execute("INSERT INTO mentees (mentee_roll_number, first_name, middle_name, last_name) values (%s, %s, %s, %s);", (mentee_roll_number, first_name, middle_name, last_name))
                db.connection.commit()
                cursor.execute("INSERT INTO mentor_mentee (mentee_roll_number, roll_number, job_id) VALUES (%s, %s, %s);", (mentee_roll_number, roll_number, job_id))
                db.connection.commit()
                cursor.close()
                return redirect(url_for('professor_job_page', job_id=job_id, roll_number=roll_number))
                
            # elif request.form['submit_button'] == 'import':
            #     file = request.files['file']
            #     if file:
            #         # Read the file data using pandas
            #         if file.filename.endswith('.csv'):
            #             df = pd.read_csv(file)
            #         elif file.filename.endswith('.xlsx'):
            #             df = pd.read_excel(file)
            #         else:
            #             return "Invalid file format"

            #         # Iterate over each row and add it to the database
            #         for index, row in df.iterrows():
            #             # Access the data from each column using row['column_name']
            #             # Add the data to the database using appropriate SQL queries
            #             mentee_roll_number = row['roll_number']
            #             first_name = row['first_name']
            #             middle_name = row['middle_name']
            #             last_name = row['last_name']

            #             cursor = db.connection.cursor()
            #             cursor.execute(f"insert into mentees (mentee_roll_number, first_name, middle_name, last_name) values ({mentee_roll_number}, '{first_name}', '{middle_name}', '{last_name}');")
            #             db.connection.commit()
            #             cursor.execute(f"INSERT INTO mentor_mentee (mentee_roll_number, roll_number, job_id) VALUES ({mentee_roll_number}, {roll_number}, {job_id});")
            #             db.connection.commit()
            #             cursor.close()

            #         return redirect(url_for('professor_job_page', job_id=job_id))
            
        cursor = db.connection.cursor()
        cursor.execute("SELECT roll_number, first_name, middle_name, last_name FROM applied_student WHERE roll_number IN (SELECT roll_number FROM application_status WHERE job_id = %s AND approval = 'approved');", (job_id,))
        mentee_data = cursor.fetchall()
        cursor.close()
        return render_template('professor/assign_mentees.html', mentee_data=mentee_data, job_id=job_id, roll_number=roll_number)
    else:
        return redirect(url_for('errorpage'))

@app.route('/professor/change_job_details/<job_id>', methods=['GET', 'POST'])
def professor_jobs_change_details(job_id):
    if "faculty_id" in session:
        if request.method == 'POST':
            faculty_id = session['faculty_id']
            job_type = request.form.get('job_type')
            job_description = request.form.get('job_description')
            min_qualifications = request.form.get('minimum_qualification')
            job_criteria = request.form.get('job_criteria')
            prerequisites = request.form.get('prerequisites')
            additional_info = request.form.get('additional_information')
            pay_per_hour = request.form.get('pay_per_hour')
            no_of_positions = request.form.get('number_of_positions')
            start_date = request.form.get('start_date')
            end_date = request.form.get('end_date')
            tenure = request.form.get('tenure')
            application_deadline = request.form.get('application_deadline')
            cursor = db.connection.cursor()
            if job_type == 'ADH':
                course_id = request.form.get('course_id')
                course_name = request.form.get('course_name')
                cursor.execute("UPDATE adh SET course_id = %s, course_name = %s WHERE job_id = %s;", (course_id, course_name, job_id))
            elif job_type == 'PAL':
                subjects_to_teach = request.form.get('subjects_to_teach')
                cursor.execute("UPDATE subjects_under_pal SET subjects_to_teach = %s WHERE job_id = %s;", (subjects_to_teach, job_id))
            else:
                role_name = request.form.get('role_name')
                cursor.execute("UPDATE others SET role_name = %s WHERE job_id = %s;", (role_name, job_id))
            cursor.execute("UPDATE job SET job_type = %s, job_description = %s, min_qualifications = %s, job_criteria = %s, prerequisites = %s, additional_info = %s, pay_per_hour = %s, no_of_positions = %s, start_date = %s, end_date = %s, tenure = %s, faculty_id = %s, application_deadline = %s WHERE job_id = %s;", (job_type, job_description, min_qualifications, job_criteria, prerequisites, additional_info, pay_per_hour, no_of_positions, start_date, end_date, tenure, faculty_id, application_deadline, job_id))
            db.connection.commit()
            cursor.close()
            return redirect(url_for('professor_jobs_created'))
        
        cursor = db.connection.cursor()
        cursor.execute("SELECT job.* FROM job WHERE job.job_id = %s;", (job_id,))
        job_data = cursor.fetchall()
        cursor.execute("SHOW COLUMNS FROM job")
        job_head = cursor.fetchall()
        column_names = tuple(row[0] for row in job_head)
        cursor.close()
        return render_template('professor/change_job_details.html', job_data=job_data, job_head=column_names)
    else:
        return redirect(url_for('errorpage'))

@app.route('/professor/delete_job/<job_id>', methods=['POST'])
def professor_delete_job(job_id):
    if "faculty_id" in session:
        cursor = db.connection.cursor()
        
        cursor.execute("select job_type from job where job_id = %s;", (job_id,))
        job_type = cursor.fetchone()[0]
        if job_type == "ADH":
            cursor.execute("DELETE FROM adh WHERE job_id = %s;", (job_id,))
        elif job_type == "PAL":
            cursor.execute("DELETE FROM subjects_under_pal WHERE job_id = %s;", (job_id,))
        else:
            cursor.execute("DELETE FROM others WHERE job_id = %s;", (job_id,))

        # remove every row that references this job before the job itself (foreign keys)
        cursor.execute("DELETE FROM mentor_mentee WHERE job_id = %s;", (job_id,))
        cursor.execute("DELETE FROM employed_students WHERE job_id = %s;", (job_id,))
        cursor.execute("DELETE FROM transaction_status WHERE job_id = %s;", (job_id,))
        cursor.execute("DELETE FROM application_status WHERE job_id = %s;", (job_id,))
        cursor.execute("DELETE FROM time_card WHERE job_id = %s;", (job_id,))
        cursor.execute("DELETE FROM job WHERE job_id = %s;", (job_id,))
        db.connection.commit()
        cursor.close()
        return redirect(url_for('professor_jobs_created'))
    else:
        return redirect(url_for('errorpage'))

@app.route('/professor/view_applications/<job_id>', methods=['GET', 'POST'])
def professor_view_applications(job_id):
    if "faculty_id" in session:
        if request.method == 'POST':
            if request.form['submit_button'] == 'approve':
                application_id = request.form['application_id']
                cursor = db.connection.cursor()
                cursor.execute("SELECT application_id FROM application_status WHERE job_id = %s;", (job_id,))

                # cursor.execute(f"SELECT application_id FROM application_status WHERE job_id = {job_id};")
                cursor.execute("UPDATE application_status SET faculty_approved = 1 WHERE application_id = %s AND job_id = %s;", (application_id, job_id))
                db.connection.commit()
                cursor.close()
                return redirect(url_for('professor_view_applications', job_id=job_id))
            elif request.form['submit_button'] == 'reject':
                application_id = request.form['application_id']
                cursor = db.connection.cursor()
                cursor.execute("SELECT application_id FROM application_status WHERE job_id = %s;", (job_id,))
                cursor.execute("UPDATE application_status SET faculty_approved = 0 WHERE application_id = %s AND job_id = %s;", (application_id, job_id))
                db.connection.commit()
                cursor.close()
                return redirect(url_for('professor_view_applications', job_id=job_id))
        cursor = db.connection.cursor()
        cursor.execute("SELECT application_status.application_id, application_status.roll_number, applied_student.first_name, applied_student.middle_name, applied_student.last_name, applied_student.cpi, applied_student.last_sem_spi, applied_student.on_probation, application_status.approval, application_status.statement_of_motivation FROM application_status JOIN applied_student ON application_status.roll_number = applied_student.roll_number WHERE application_status.job_id = %s and application_status.faculty_approved = 0;", (job_id,))
        if request.method == 'POST':
            if request.form['submit_button'] == 'approve':
                application_id = request.form['application_id']
                cursor = db.connection.cursor()
                cursor.execute("SELECT application_id FROM application_status WHERE job_id = %s;", (job_id,))

                # cursor.execute(f"SELECT application_id FROM application_status WHERE job_id = {job_id};")
                cursor.execute("UPDATE application_status SET faculty_approved = 1 WHERE application_id = %s AND job_id = %s;", (application_id, job_id))
                db.connection.commit()
                cursor.close()
                return redirect(url_for('professor_view_applications', job_id=job_id))
            elif request.form['submit_button'] == 'reject':
                application_id = request.form['application_id']
                cursor = db.connection.cursor()
                cursor.execute("SELECT application_id FROM application_status WHERE job_id = %s;", (job_id,))
                cursor.execute("UPDATE application_status SET faculty_approved = 0 WHERE application_id = %s AND job_id = %s;", (application_id, job_id))
                db.connection.commit()
                cursor.close()
                return redirect(url_for('professor_view_applications', job_id=job_id))
        cursor = db.connection.cursor()
        cursor.execute("SELECT application_status.application_id, application_status.roll_number, applied_student.first_name, applied_student.middle_name, applied_student.last_name, applied_student.cpi, applied_student.last_sem_spi, applied_student.on_probation, application_status.approval, application_status.statement_of_motivation FROM application_status JOIN applied_student ON application_status.roll_number = applied_student.roll_number WHERE application_status.job_id = %s and application_status.faculty_approved = 0;", (job_id,))
        application_data = cursor.fetchall()
        # cursor.execute("SHOW COLUMNS FROM application_status")
        application_head = cursor.description
        column_names = tuple(row[0] for row in application_head)
        cursor.close()
        return render_template('professor/view_applications.html', application_data=application_data, application_head=column_names, job_id=job_id)
    else:
        return redirect(url_for('errorpage'))

# change below function
@app.route('/professor/approved_applications/<job_id>', methods=['GET', 'POST'])
def professor_approved_applications(job_id):  # cHanged this.
    if "faculty_id" in session:
        # if request.method == 'POST':
            # if request.form['submit_button'] == 'approve':
            #     application_id = request.form['application_id']
            #     cursor = db.connection.cursor()
            #     cursor.execute(f"SELECT application_id FROM application_status WHERE job_id = {job_id};")

            #     # cursor.execute(f"SELECT application_id FROM application_status WHERE job_id = {job_id};")
            #     cursor.execute(f"UPDATE application_status SET faculty_approved = 1 WHERE application_id = {application_id};")
            #     db.connection.commit()
            #     cursor.close()
            #     return redirect(url_for('professor_view_applications', job_id=job_id))
            
        #     if request.form['submit_button'] == 'reject':
        #         application_id = request.form['application_id']
        #         cursor = db.connection.cursor()
        #         cursor.execute(f"SELECT application_id FROM application_status WHERE job_id = {job_id};")
        #         cursor.execute(f"UPDATE application_status SET faculty_approved = 0 WHERE application_id = {application_id};")
        #         db.connection.commit()
        #         cursor.close()
        #         return redirect(url_for('professor_view_applications', job_id=job_id))
        # cursor = db.connection.cursor()
        # cursor.execute(f"SELECT application_status.application_id, application_status.roll_number, applied_student.first_name, applied_student.middle_name, applied_student.last_name, applied_student.cpi, applied_student.last_sem_spi, applied_student.on_probation, application_status.approval, application_status.statement_of_motivation FROM application_status JOIN applied_student ON application_status.roll_number = applied_student.roll_number WHERE application_status.job_id = {job_id} and application_status.faculty_approved = 0;")
        
        if request.method == 'POST':
            if request.form['submit_button'] == 'remove':
                application_id = request.form['application_id']
                cursor = db.connection.cursor()
                cursor.execute("SELECT application_id FROM application_status WHERE job_id = %s;", (job_id,))
                cursor.execute("UPDATE application_status SET approval = 'rejected' WHERE application_id = %s AND job_id = %s;", (application_id, job_id))
                db.connection.commit()
                cursor.close()
                return redirect(url_for('professor_approved_applications', job_id=job_id))
        cursor = db.connection.cursor()
        cursor.execute("SELECT application_status.application_id, application_status.roll_number, applied_student.first_name, applied_student.middle_name, applied_student.last_name, applied_student.cpi, applied_student.last_sem_spi, applied_student.on_probation, application_status.approval, application_status.statement_of_motivation FROM application_status JOIN applied_student ON application_status.roll_number = applied_student.roll_number WHERE application_status.job_id = %s and application_status.faculty_approved = 1;", (job_id,))
        application_data = cursor.fetchall()
        # cursor.execute("SHOW COLUMNS FROM application_status")
        application_head = cursor.description
        column_names = tuple(row[0] for row in application_head)
        cursor.close()
        return render_template('professor/approved_applications.html', application_data=application_data, application_head=column_names, job_id=job_id)
    else:
        return redirect(url_for('errorpage'))

@app.route('/professor/timecard_for_review', methods=['GET', 'POST'])
def professor_timecard_for_review():
    if "faculty_id" in session:

        if request.method == 'POST':
            if request.form['submit_button'] == 'approve':
                # timecard_id = request.form['timecard_id']
                job_id = request.form['job_id']
                roll_number = request.form['roll_number']
                month = request.form['month']
                cursor = db.connection.cursor()
                cursor.execute("UPDATE time_card SET faculty_approval = 'approved' WHERE job_id = %s AND roll_number = %s AND month = %s AND job_id IN (SELECT job_id FROM job WHERE faculty_id = %s);", (job_id, roll_number, month, session['faculty_id']))
                db.connection.commit()
                cursor.close()
                return redirect(url_for('professor_timecard_for_review'))
            elif request.form['submit_button'] == 'reject':
                job_id = request.form['job_id']
                roll_number = request.form['roll_number']
                month = request.form['month']
                cursor = db.connection.cursor()
                cursor.execute("UPDATE time_card SET faculty_approval = 'rejected' WHERE job_id = %s AND roll_number = %s AND month = %s AND job_id IN (SELECT job_id FROM job WHERE faculty_id = %s);", (job_id, roll_number, month, session['faculty_id']))
                db.connection.commit()
                cursor.close()
                return redirect(url_for('professor_timecard_for_review'))
        cursor = db.connection.cursor()
        faculty_id = session['faculty_id']
        cursor.execute("SELECT time_card.*, applied_student.first_name, applied_student.middle_name, applied_student.last_name FROM time_card JOIN applied_student ON time_card.roll_number = applied_student.roll_number WHERE time_card.faculty_approval = 'pending' AND time_card.job_id IN (SELECT job_id FROM job WHERE faculty_id = %s);", (faculty_id,))
        timecard_data = cursor.fetchall()
        cursor.execute("SHOW COLUMNS FROM time_card")
        timecard_head = cursor.fetchall()
        column_names = tuple(row[0] for row in timecard_head)
        cursor.close()
        return render_template('professor/timecard_for_review.html', timecard_data=timecard_data, timecard_head=column_names)
    else:
        return redirect(url_for('errorpage'))

@app.route('/professor/stop_accepting_applications/<job_id>', methods=['POST'])
def professor_stop_accepting_applications(job_id):
    if "faculty_id" in session:
        cursor = db.connection.cursor()
        cursor.execute("UPDATE job SET is_available = 'no' WHERE job_id = %s;", (job_id,))
        db.connection.commit()
        cursor.close()
        return redirect(url_for('professor_jobs_created'))
    else:
        return redirect(url_for('errorpage'))

@app.route('/professor/logout')
def professor_logout():
    session.clear()
    return redirect(url_for('index'))
# ------------------------------------------------------------------------------------------------------
#----------------------Others-----------------------------------------------------------------

@app.route('/login/others',  methods=['GET', 'POST'])
def others_login(): 
    if request.method == 'POST':
        email = request.form["username"].strip()
        password = request.form["password"]
        userType = request.form.get("userType")
        if login_blocked(email):
            return render_template("errorpage.html", error_message=LOCKED_MESSAGE), 429
        # #fetch roll number from database
        # cursor = db.connection.cursor()
        # sql = f"SELECT user_type FROM other WHERE email='{email}'"
        # cursor.execute(sql)
        # user= cursor.fetchone()[0]
        # cursor.close()

        if authenticate(email, password, "others"):
            clear_login_failures(email)
            role = STAFF_LOGIN_CHOICES.get(userType)
            cursor = db.connection.cursor()
            cursor.execute("SELECT user_type FROM other WHERE email = %s;", (email,))
            row = cursor.fetchone()
            cursor.close()
            # The role picked on the login form must match the role stored for this account.
            if role is None or row is None or row[0] != role:
                return redirect(url_for("errorpage"))
            _start_session(role, "email", email, "staff", email)
            return redirect(url_for("after_login_other", type=role))
        else:
            record_login_failure(email)
            return render_template("errorpage.html", error_message=BAD_LOGIN_MESSAGE)
    return render_template('others.html')

@app.route('/<type>/after_login_other', methods=['GET', 'POST'])
def after_login_other(type):
    if "email" in session:
        if request.method == 'POST':
            testvar = request.form['submit_button']
            match testvar:
                case 'applications_to_review':
                    return redirect(url_for('review_application', type = type))
                case 'approved_jobs':
                    return redirect(url_for('jobs_approved', type =type))
                case 'logout':
                    return redirect(url_for('professor_logout'))
                case 'time_card':
                    return redirect(url_for('timecard_for_payment', type = type))
                case 'pending_payments':
                    return redirect(url_for('pending_payments', type = type))
                case "time_card_approve":
                    return redirect(url_for("timecard_for_oceo_coordinator", type=type))
                case "create_user":
                    return redirect(url_for("create_user", type=type))
                case "manage_users":
                    return redirect(url_for("manage_users", type=type))
                case _:
                    return render_template('others/admin/admin.html', type = type)
        return render_template( 'others/admin/admin.html', type = type ) 


# @app.route('/admin/admin.html', methods=['GET', 'POST'])
# def after_login_admin():
#     if "email" in session:
#         if request.method == 'POST':
#             testvar = request.form['submit_button']
#             match testvar:
#                 case 'applications_to_review':
#                     return redirect(url_for('review_application', type = 'admin'))
#                 case 'approved_jobs':
#                     return redirect(url_for('jobs_approved', type ='admin'))
#                 case 'logout':
#                     return redirect(url_for('professor_logout'))
#                 case _:
#                     return render_template('others/admin/admin.html')
#     return render_template( 'others/admin/admin.html' ) 

# @app.route('/dean/admin.html', methods=['GET', 'POST'])
# def after_login_dean():
#     if "email" in session:
#         if request.method == 'POST':
#             testvar = request.form['submit_button']
#             match testvar:
#                 case 'applications_to_review':
#                     return redirect(url_for('review_application', type = 'dean'))
#                 case 'approved_jobs':
#                     return redirect(url_for('jobs_approved', type ='dean'))
#                 case 'logout':
#                     return redirect(url_for('professor_logout'))
#                 case _:
#                     return render_template('others/admin/admin.html')
#     return render_template( 'others/admin/admin.html' ) 

# @app.route('/oceo_coordinator', methods=['GET', 'POST'])
# def after_login_oceo_coordinator():
#     if "email" in session:
#         if request.method == 'POST':
#             testvar = request.form['submit_button']
#             match testvar:
#                 case 'applications_to_review':
#                     return redirect(url_for('review_application', type = 'oceo_coordinator'))
#                 case 'approved_jobs':
#                     return redirect(url_for('jobs_approved'), type = 'oceo_coordinator')
#                 case 'logout':
#                     return redirect(url_for('professor_logout'))
#                 case _:
#                     return render_template('others/oceo_coordinator/admin.html')
#     return render_template( 'others/oceo_coordinator/admin.html' )

# @app.route('/oceo_coordinator', methods=['GET', 'POST'])
# def after_login_sa_js():
    # if "email" in session:
    #     if request.method == 'POST':
    #         testvar = request.form['submit_button']
    #         match testvar:
    #             case 'applications_to_review':
    #                 return redirect(url_for('review_application', type = 'sa_js'))
    #             case 'approved_jobs':
    #                 return redirect(url_for('jobs_approved', type = 'sa_js'))
    #             case 'logout':
    #                 return redirect(url_for('professor_logout'))
    #             case _:
    #                 return render_template('others/admin/admin.html')
    # return render_template( 'others/admin/admin.html' )


@app.route('/<type>/pending_payments', methods=['GET', 'POST'])
def pending_payments(type):
    if "email" in session:
        if request.method == 'POST':
            if request.form['submit_button'] == 'payment_done':
                job_id = request.form['job_id']
                roll_number = request.form['roll_number']
                month = request.form['month']
                cursor = db.connection.cursor() 
                cursor.execute("LOCK TABLES time_card WRITE")
                cursor.execute("UPDATE time_card SET payment_status ='done' WHERE job_id = %s AND roll_number = %s AND month = %s AND faculty_approval = 'approved' AND oceo_coordinator_approval = 'approved';", (job_id, roll_number, month))
                db.connection.commit()
                cursor.execute('UNLOCK TABLES')
                cursor.close()
            return redirect(url_for('pending_payments',type=type))
        
        cursor = db.connection.cursor()
        cursor.execute("select job_id, roll_number, pay_per_hour*hours_worked, account_number, IFSC_code, bank_name from job natural join time_card natural join bank_details where faculty_approval='approved' and payment_status ='pending'  order by job_id;")
        timecard_data = cursor.fetchall()
        timecard_head = cursor.description
        column_names = tuple(row[0] for row in timecard_head)
        cursor.close()
        return render_template('others/admin/pending_payments.html', timecard_data=timecard_data, timecard_head=column_names,type1 = type)
    else:
        return redirect(url_for('errorpage'))


@app.route('/<type>/timecard_for_payment', methods=['GET', 'POST'])
def timecard_for_payment(type):
    if "email" in session:
        if request.method == 'POST':
            if request.form['submit_button'] == 'payment_done':
                job_id = request.form['job_id']
                roll_number = request.form['roll_number']
                month = request.form['month']

                cursor = db.connection.cursor()
                cursor.execute("LOCK TABLES time_card  WRITE")
                cursor.execute("UPDATE time_card SET payment_status ='done' WHERE job_id = %s AND roll_number = %s AND month = %s AND faculty_approval = 'approved' AND oceo_coordinator_approval = 'approved';", (job_id, roll_number, month))
                db.connection.commit()
                cursor.execute("UNLOCK TABLES")
                cursor.close()

            # elif request.form['submit_button'] == 'reject':
            #     job_id = request.form['job_id']
            #     roll_number = request.form['roll_number']
            #     month = request.form['month']
            #     cursor = db.connection.cursor()
            #     cursor.execute(f"UPDATE time_card SET SA_approval ='rejected' WHERE job_id = {job_id} AND roll_number = {roll_number} AND month = '{month}';")
            #     db.connection.commit()
            #     cursor.close()
            return redirect(url_for('timecard_for_payment',type=type))
        
        
        cursor = db.connection.cursor()
        cursor.execute("select job_id, roll_number, month, job_description, pay_per_hour, hours_worked, pay_per_hour*hours_worked, account_number, IFSC_code, bank_name from job natural join time_card natural join bank_details where faculty_approval='approved' and oceo_coordinator_approval = 'approved' and payment_status ='pending' order by job_id;")
        # cursor.execute("SELECT job_id, roll_number, month, year, work_description, pay_per_hour*hours_worked, hours_worked FROM job NATURAL JOIN time_card WHERE SA_approval='pending' ORDER BY job_id;")
        timecard_data = cursor.fetchall()
        timecard_head = cursor.description
        column_names = tuple(row[0] for row in timecard_head)
        cursor.close()
        return render_template('others/admin/timecard_for_SA.html', timecard_data=timecard_data, timecard_head=column_names,type1 = type)
    else:
        return redirect(url_for('errorpage'))
    
@app.route('/<type>/jobs_approved', methods=['GET','POST'] )
def jobs_approved(type):
    if "email" in session: 
        # if request.method == 'POST':
        cursor = db.connection.cursor()
        if type =='admin':
            query = 'SELECT * FROM application_status WHERE faculty_approved = 1;'
        elif type =='dean':
            query = 'SELECT * FROM application_status WHERE dean_approved = 1;'
        elif type =='sa_js':
            query = 'SELECT * FROM application_status WHERE SA_approved = 1;'
        elif type =='oceo_coordinator':
            query = 'SELECT * FROM application_status WHERE oceo_coordinator_approved = 1;'

        # query  = f'SELECT * FROM application_status WHERE {type}_approved = 1;' 
        cursor.execute(query)
        application_data = cursor.fetchall()
        # cursor.execute("SHOW COLUMNS FROM application_status")
        application_head = cursor.description
        column_names = tuple(row[0] for row in application_head)
        cursor.close()
        return render_template('others/admin/jobs_approved.html', application_data=application_data, application_head=column_names,type = type)
    else:
        return redirect(url_for('errorpage'))
    
@app.route('/<type>/review_application', methods=['GET', 'POST'])
def review_application(type):
    if "email" in session:
        if type =='admin':
            perm = 'faculty_approved'
        elif type =='dean':
            perm = 'dean_approved'
        elif type =='sa_js':
            perm  = 'SA_approved'
        elif type =='oceo_coordinator':
            perm = 'oceo_coordinator_approved'
        else:
            return redirect(url_for('errorpage'))
        stage_cond = APPROVAL_STAGE_CONDITIONS[perm]
        if request.method == 'POST':
            if request.form['submit_button'] == 'Approve':
                application_id = request.form['application_id']
                cursor = db.connection.cursor()
                cursor.execute("LOCK TABLES application_status WRITE")
                # cursor.execute(f"SELECT application_id FROM application_status WHERE job_id = {job_id};")
                if perm == 'dean_approved':
                    cursor.execute(f"UPDATE application_status SET approval = 'approved' WHERE application_id = %s AND {stage_cond};", (application_id,))
                cursor.execute(f"UPDATE application_status SET {perm} = 1 WHERE application_id = %s AND {stage_cond};", (application_id,))
                db.connection.commit()
                cursor.execute("UNLOCK TABLES")
                cursor.close()
                return redirect(url_for('review_application',type=type))
            elif request.form['submit_button'] == 'Reject':
                application_id = request.form['application_id']
                cursor = db.connection.cursor()
                cursor.execute("LOCK TABLES application_status WRITE")
                # cursor.execute(f"SELECT application_id FROM application_status WHERE job_id = {job_id};")
                cursor.execute(f"UPDATE application_status SET approval = 'rejected' WHERE application_id = %s AND {stage_cond};", (application_id,))
                db.connection.commit()
                cursor.execute("UNLOCK TABLES")
                cursor.close()
                return redirect(url_for('review_application',type=type))
            
        cursor = db.connection.cursor()
        query = f'SELECT * FROM application_status WHERE {stage_cond};'
        # query = f'SELECT * FROM application_status WHERE {perm} = 0;'
        cursor.execute(query)
        application_data = cursor.fetchall()
        # cursor.execute("SHOW COLUMNS FROM application_status")
        application_head = cursor.description
        column_names = tuple(row[0] for row in application_head)
        cursor.close()
        return render_template('others/admin/review_application.html', application_data=application_data, application_head=column_names, type = type)
    else:
        return redirect(url_for('errorpage'))
    
@app.route("/<type>/timecard_for_oceo_coordinator", methods=["GET", "POST"])
def timecard_for_oceo_coordinator(type):
    if "email" in session:
        if request.method == "POST":
            if request.form["submit_button"] == "approve":
                job_id = request.form["job_id"]
                roll_number = request.form["roll_number"]
                month = request.form["month"]
                cursor = db.connection.cursor()
                cursor.execute(
                    "UPDATE time_card SET oceo_coordinator_approval='approved' WHERE job_id = %s AND roll_number = %s AND month = %s AND oceo_coordinator_approval = 'pending';", (job_id, roll_number, month)
                )
                db.connection.commit()
                cursor.close()
            return redirect(url_for("timecard_for_oceo_coordinator", type=type))

        cursor = db.connection.cursor()
        cursor.execute(
            "select job_id, roll_number, month, job_description, pay_per_hour, hours_worked from job natural join time_card where oceo_coordinator_approval='pending' order by job_id;"
        )
        timecard_data = cursor.fetchall()
        timecard_head = cursor.description
        column_names = tuple(row[0] for row in timecard_head)
        cursor.close()
        return render_template(
            "others/admin/timecard_for_oceo.html",
            timecard_data=timecard_data,
            timecard_head=column_names,
            type=type,
        )
    else:
        return redirect(url_for("errorpage"))

# ---------------------------------------------ACCOUNT CREATION (admin only)------------------------------------

# Roles the admin may create from the portal. New admin accounts can only be added directly in the database.
CREATABLE_ROLES = {"student", "professor", "dean", "sa_js", "oceo_coordinator"}
EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")
ALLOWED_EMAIL_DOMAIN = os.environ.get("ALLOWED_EMAIL_DOMAIN", "").strip().lower()


def _email_in_use(cursor, email):
    for sql in ("SELECT 1 FROM applied_student WHERE email_id = %s;",
                "SELECT 1 FROM faculty WHERE email_id = %s;",
                "SELECT 1 FROM other WHERE email = %s;"):
        cursor.execute(sql, (email,))
        if cursor.fetchone() is not None:
            return True
    return False


@app.route('/<type>/create_user', methods=['GET', 'POST'])
def create_user(type):
    # Access is limited to the admin by enforce_access (STAFF_PAGE_ROLES).
    if request.method == 'GET':
        return render_template('others/admin/create_user.html', type=type)

    form = {k: (request.form.get(k) or "").strip() for k in
            ("user_type", "user_id", "first_name", "middle_name", "last_name", "email")}
    user_type, email = form["user_type"], form["email"].lower()
    errors = []

    if user_type not in CREATABLE_ROLES:
        errors.append("Choose a valid user type.")
    if not EMAIL_RE.match(email) or len(email) > 50:
        errors.append("Enter a valid email address (max 50 characters).")
    elif ALLOWED_EMAIL_DOMAIN and not email.endswith("@" + ALLOWED_EMAIL_DOMAIN):
        errors.append(f"Email must be an @{ALLOWED_EMAIL_DOMAIN} address.")
    if user_type == "student" and not (form["user_id"].isdigit() and len(form["user_id"]) == 8 and form["user_id"][0] != "0"):
        errors.append("Student roll number must be 8 digits (e.g. 23110123).")
    if user_type == "professor" and not (form["user_id"].isdigit() and len(form["user_id"]) <= 9):
        errors.append("Employee ID must be a number (max 9 digits).")
    if user_type in ("student", "professor"):
        if not form["first_name"]:
            errors.append("First name is required.")
        if any(len(form[k]) > 45 for k in ("first_name", "middle_name", "last_name")):
            errors.append("Names must be 45 characters or fewer.")

    cursor = db.connection.cursor()
    if not errors and _email_in_use(cursor, email):
        errors.append("An account with this email already exists.")
    if not errors and user_type == "student":
        cursor.execute("SELECT 1 FROM applied_student WHERE roll_number = %s;", (form["user_id"],))
        if cursor.fetchone() is not None:
            errors.append("A student with this roll number already exists.")
    if not errors and user_type == "professor":
        cursor.execute("SELECT 1 FROM faculty WHERE faculty_id = %s;", (form["user_id"],))
        if cursor.fetchone() is not None:
            errors.append("A professor with this employee ID already exists.")
    if errors:
        cursor.close()
        return render_template('others/admin/create_user.html', type=type, errors=errors, form=form)

    # One-time temporary password, shown once to the admin to hand over securely.
    temp_password = secrets.token_urlsafe(12)
    hashed = bcrypt.generate_password_hash(temp_password).decode("utf-8")
    names = (form["first_name"], form["middle_name"] or None, form["last_name"] or None)
    if user_type == "student":
        cursor.execute("INSERT INTO applied_student (roll_number, first_name, middle_name, last_name, email_id, password) "
                       "VALUES (%s, %s, %s, %s, %s, %s);", (form["user_id"], *names, email, hashed))
    elif user_type == "professor":
        cursor.execute("INSERT INTO faculty (faculty_id, first_name, middle_name, last_name, email_id, password, dept_name) "
                       "VALUES (%s, %s, %s, %s, %s, %s, 'Not Added');", (form["user_id"], *names, email, hashed))
    else:
        cursor.execute("INSERT INTO other (email, user_type, password) VALUES (%s, %s, %s);", (email, user_type, hashed))
    db.connection.commit()
    cursor.close()
    app.logger.info("Account created: role=%s email=%s by=%s", user_type, email, session.get("email"))
    return render_template('others/admin/create_user.html', type=type,
                           created={"email": email, "user_type": user_type, "temp_password": temp_password})

# ---------------------------------------------MANAGE USERS (admin only)-----------------------------------------
# Search accounts, reset a password (new one-time temporary password), disable or re-enable.
# Admin accounts are never shown or changed here; they are managed directly in the database.

def _like_pattern(text):
    # escape LIKE wildcards so a search for "a_b" or "50%" is literal
    return "%" + text.replace("\\", "\\\\").replace("%", r"\%").replace("_", r"\_") + "%"


def _search_accounts(q):
    results = []
    like = _like_pattern(q)
    exact_id = q if q.isdigit() else None
    cursor = db.connection.cursor()
    cursor.execute("SELECT roll_number, first_name, last_name, email_id, password FROM applied_student "
                   "WHERE email_id LIKE %s OR first_name LIKE %s OR last_name LIKE %s OR roll_number = %s "
                   "ORDER BY roll_number LIMIT 25;", (like, like, like, exact_id))
    results += [dict(kind="student", id=r[0], name=" ".join(x for x in r[1:3] if x), email=r[3], role="student",
                     disabled=(r[4] or "").startswith(DISABLED_PREFIX)) for r in cursor.fetchall()]
    cursor.execute("SELECT faculty_id, first_name, last_name, email_id, password FROM faculty "
                   "WHERE email_id LIKE %s OR first_name LIKE %s OR last_name LIKE %s OR faculty_id = %s "
                   "ORDER BY faculty_id LIMIT 25;", (like, like, like, exact_id))
    results += [dict(kind="professor", id=r[0], name=" ".join(x for x in r[1:3] if x), email=r[3], role="professor",
                     disabled=(r[4] or "").startswith(DISABLED_PREFIX)) for r in cursor.fetchall()]
    cursor.execute("SELECT email, user_type, password FROM other WHERE email LIKE %s AND user_type <> 'admin' "
                   "ORDER BY email LIMIT 25;", (like,))
    results += [dict(kind="staff", id=r[0], name="", email=r[0], role=r[1],
                     disabled=(r[2] or "").startswith(DISABLED_PREFIX)) for r in cursor.fetchall()]
    cursor.close()
    return results


@app.route('/<type>/manage_users', methods=['GET', 'POST'])
def manage_users(type):
    # Access is limited to the admin by enforce_access (STAFF_PAGE_ROLES).
    q = (request.values.get("q") or "").strip()[:100]
    message = error = temp_password = None

    if request.method == 'POST':
        kind = request.form.get("kind")
        account_id = (request.form.get("account_id") or "").strip()
        action = request.form.get("action")
        if kind not in ACCOUNT_TABLES or action not in ("reset", "disable", "enable") or not account_id:
            error = "Invalid request."
        else:
            table, id_col, email_col = ACCOUNT_TABLES[kind]
            extra = " AND user_type <> 'admin'" if kind == "staff" else ""
            row = _query_one(f"SELECT {email_col}, password FROM {table} WHERE {id_col} = %s{extra};", (account_id,))
            if row is None:
                error = "Account not found (admin accounts cannot be changed here)."
            else:
                email, stored = row[0], row[1] or ""
                is_disabled = stored.startswith(DISABLED_PREFIX)
                new_hash = None
                if action == "reset":
                    if is_disabled:
                        error = "Enable the account before resetting its password."
                    else:
                        temp_password = secrets.token_urlsafe(12)
                        new_hash = bcrypt.generate_password_hash(temp_password).decode("utf-8")
                        message = f"Password reset for {email}. Any open sessions were signed out."
                elif action == "disable":
                    if is_disabled:
                        error = f"{email} is already disabled."
                    else:
                        new_hash = DISABLED_PREFIX + stored
                        message = f"{email} disabled and signed out. Their data is kept; you can re-enable them."
                else:  # enable
                    if not is_disabled:
                        error = f"{email} is already active."
                    else:
                        new_hash = stored[len(DISABLED_PREFIX):]
                        message = f"{email} re-enabled with their previous password."
                if new_hash is not None:
                    cursor = db.connection.cursor()
                    cursor.execute(f"UPDATE {table} SET password = %s WHERE {id_col} = %s{extra};", (new_hash, account_id))
                    db.connection.commit()
                    cursor.close()
                    clear_login_failures(email)
                    app.logger.info("Admin %s: %s account %s (%s)", session.get("email"), action, email, kind)
                    if not q:
                        q = email

    results = _search_accounts(q) if q else []
    return render_template('others/admin/manage_users.html', type=type, q=q, results=results,
                           message=message, error=error, temp_password=temp_password)

 #---------------------------------------------Accounts---------------------------------------------------------  

@app.route('/<type>/logout')
def admin_logout(type):
    session.clear()
    return redirect(url_for('index'))

if __name__ == "__main__":
    app.run(debug=DEBUG)
