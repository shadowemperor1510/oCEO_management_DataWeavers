"""Load SYNTHETIC demo data into an EMPTY oCEO database (for a demo/staging copy, never the live site).

Creates: 1 super-admin, Dean, SA JS, oCEO coordinator, 6 professors, 20 students, 8 jobs,
applications at every approval stage, timecards at every payment stage, phones, bank details, mentees.
All people, emails (@oceo-demo.test) and bank numbers are fictional.

Usage (inside main_project, with .env filled in):
    python seed_demo_data.py            # refuses if the database already has users
Docker (credentials go to stdout, redirected straight into the git-ignored file):
    docker compose run --rm -T app python seed_demo_data.py --credentials-to-stdout > main_project/demo_credentials.local.txt

Every account gets its own random password. They are written ONLY to the git-ignored file
demo_credentials.local.txt next to this script - never printed, never committed.
"""
import os
import random
import secrets
import sys

import MySQLdb
from dotenv import load_dotenv
from flask_bcrypt import Bcrypt

HERE = os.path.dirname(os.path.abspath(__file__))
load_dotenv(os.path.join(HERE, ".env"))
CRED_FILE = os.path.join(HERE, "demo_credentials.local.txt")
DOMAIN = "oceo-demo.test"   # reserved test domain: can never be a real mailbox

rng = random.Random(2024)    # fixed seed -> same demo data every run
bcrypt = Bcrypt()
credentials = []


def new_password(email, role):
    pw = secrets.token_urlsafe(10)
    credentials.append((role, email, pw))
    # lower bcrypt cost keeps seeding fast; these are throwaway demo accounts
    return bcrypt.generate_password_hash(pw, rounds=10).decode("utf-8")


FIRST = ["Aarav", "Diya", "Kabir", "Meera", "Rohan", "Ananya", "Vihaan", "Isha", "Arjun", "Saanvi",
         "Dev", "Tara", "Neel", "Kavya", "Yash", "Riya", "Om", "Pari", "Aditi", "Krish"]
LAST = ["Sharma", "Iyer", "Patel", "Nair", "Gupta", "Reddy", "Das", "Mehta", "Joshi", "Rao"]

STAFF = [("admin", "superadmin"), ("dean", "dean"), ("sa_js", "sajs"), ("oceo_coordinator", "coordinator")]
FACULTY = [  # id, first, last, dept
    (5001, "Anil", "Verma", "Computer Science"), (5002, "Lakshmi", "Menon", "Electrical"),
    (5003, "Suresh", "Kulkarni", "Mechanical"), (5004, "Farah", "Khan", "Civil"),
    (5005, "Gopal", "Bhat", "Humanities"), (5006, "Neha", "Sinha", "Mathematics"),
]
# job_id, type, faculty, description, pay, positions, open?, extra (course / subject / role)
JOBS = [
    (70001, "ADH", 5001, "Teaching assistant for Data Structures labs", 300, 4, "yes", ("CS201", "Data Structures")),
    (70002, "ADH", 5002, "Grading and tutorials for Circuits", 300, 2, "yes", ("EE102", "Circuit Theory")),
    (70003, "PAL", 5006, "Peer-assisted learning sessions for first-years", 250, 6, "yes", "Calculus"),
    (70004, "PAL", 5003, "Peer mentoring in engineering drawing", 250, 3, "no", "Engineering Graphics"),
    (70005, "Other", 5004, "Survey data entry for campus water project", 200, 2, "yes", "Field Assistant"),
    (70006, "Other", 5005, "Editing the campus literary magazine", 200, 1, "yes", "Copy Editor"),
    (70007, "Other", 5001, "Web developer for department website", 350, 1, "no", "Web Developer"),
    (70008, "ADH", 5006, "Tutorial assistant for Linear Algebra", 300, 2, "yes", ("MA203", "Linear Algebra")),
]
# (student index, job_id, stage). Stages walk the approval chain.
STAGES = {
    "pending":     (0, 0, 0, 0, "pending"),
    "faculty":     (1, 0, 0, 0, "pending"),
    "coordinator": (1, 1, 0, 0, "pending"),
    "sa":          (1, 1, 1, 0, "pending"),
    "approved":    (1, 1, 1, 1, "approved"),
    "rejected":    (0, 0, 0, 0, "rejected"),
}
APPLICATIONS = [
    (0, 70001, "approved"), (1, 70001, "approved"), (2, 70001, "sa"), (3, 70001, "pending"),
    (4, 70002, "approved"), (5, 70002, "coordinator"), (6, 70002, "rejected"),
    (7, 70003, "approved"), (8, 70003, "approved"), (9, 70003, "faculty"), (10, 70003, "pending"),
    (11, 70005, "approved"), (12, 70005, "pending"), (13, 70006, "sa"),
    (14, 70007, "approved"), (15, 70008, "faculty"), (16, 70008, "pending"), (3, 70005, "rejected"),
]
# timecards for approved students: (student index, job, month, hours, faculty, coordinator, payment)
TIMECARDS = [
    (0, 70001, "September", 20, "approved", "approved", "done"),
    (0, 70001, "October", 18, "approved", "approved", "pending"),
    (1, 70001, "October", 22, "approved", "pending", "pending"),
    (4, 70002, "October", 15, "pending", "pending", "pending"),
    (7, 70003, "September", 12, "approved", "approved", "done"),
    (7, 70003, "October", 14, "approved", "approved", "pending"),
    (8, 70003, "October", 10, "rejected", "pending", "pending"),
    (11, 70005, "October", 25, "approved", "pending", "pending"),
    (14, 70007, "August", 30, "approved", "approved", "done"),
]


def main():
    conn = MySQLdb.connect(
        host=os.environ.get("MYSQL_HOST", "localhost"), port=int(os.environ.get("MYSQL_PORT", "3306")),
        user=os.environ["MYSQL_USER"], passwd=os.environ["MYSQL_PASSWORD"],
        db=os.environ.get("MYSQL_DB", "oceo_management"), charset="utf8mb4")
    cur = conn.cursor()

    counts = {}
    for t in ("applied_student", "faculty", "other", "job"):
        cur.execute(f"SELECT COUNT(*) FROM {t}")
        counts[t] = cur.fetchone()[0]
    if any(counts.values()):
        sys.exit(f"Refusing to seed: database already has data {counts}. Demo data goes into an EMPTY database only.")

    for role, local in STAFF:
        email = f"{local}@{DOMAIN}"
        cur.execute("INSERT INTO other (email, user_type, password) VALUES (%s, %s, %s)",
                    (email, role, new_password(email, "super-admin" if role == "admin" else role)))

    for i, (fid, first, last, dept) in enumerate(FACULTY):
        email = f"{first.lower()}.{last.lower()}@{DOMAIN}"
        cur.execute("INSERT INTO faculty (faculty_id, first_name, last_name, dept_name, email_id, voip_id, password) "
                    "VALUES (%s, %s, %s, %s, %s, %s, %s)",
                    (fid, first, last, dept, email, 4100 + i, new_password(email, "professor")))

    students = []
    for i in range(20):
        roll = 23110001 + i
        first, last = FIRST[i], LAST[i % len(LAST)]
        email = f"{first.lower()}.{last.lower()}{i + 1:02d}@{DOMAIN}"
        cpi = round(rng.uniform(6.0, 9.8), 2)
        cur.execute("INSERT INTO applied_student (roll_number, first_name, last_name, email_id, cpi, last_sem_spi, "
                    "on_probation, password) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)",
                    (roll, first, last, email, cpi, round(min(10, max(5, cpi + rng.uniform(-0.8, 0.8))), 2),
                     0, new_password(email, "student")))
        cur.execute("INSERT INTO applied_student_phone (roll_number, phone_number) VALUES (%s, %s)",
                    (roll, 9000000000 + i))                     # obviously fake numbers
        cur.execute("INSERT INTO bank_details (account_number, IFSC_code, bank_name, roll_number) VALUES (%s, %s, %s, %s)",
                    (100000000000 + i, "DEMO0000001", "Demo Bank (synthetic)", roll))
        students.append((roll, first, last))

    for job_id, jtype, fid, desc, pay, pos, open_, extra in JOBS:
        cur.execute("INSERT INTO job (job_id, job_type, job_description, min_qualifications, job_criteria, prerequisites, "
                    "additional_info, pay_per_hour, no_of_positions, start_date, end_date, tenure, faculty_id, "
                    "is_available, application_deadline) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                    (job_id, jtype, desc, "CPI 7.0 or above", "Not on probation", "Relevant course completed",
                     "Synthetic demo job", pay, pos, "2026-08-01", "2026-12-15", 5, fid, open_, "2026-07-25"))
        if jtype == "ADH":
            cur.execute("INSERT INTO adh (job_id, course_id, course_name) VALUES (%s, %s, %s)", (job_id, *extra))
        elif jtype == "PAL":
            cur.execute("INSERT INTO subjects_under_pal (job_id, subjects_to_teach) VALUES (%s, %s)", (job_id, extra))
        else:
            cur.execute("INSERT INTO others (job_id, role_name) VALUES (%s, %s)", (job_id, extra))

    for n, (si, job_id, stage) in enumerate(APPLICATIONS):
        f, c, s, d, approval = STAGES[stage]
        cur.execute("INSERT INTO application_status (application_id, faculty_approved, oceo_coordinator_approved, "
                    "SA_approved, dean_approved, statement_of_motivation, roll_number, job_id, approval) "
                    "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                    (30000001 + n, f, c, s, d, "I enjoy helping others learn and have done well in this course.",
                     students[si][0], job_id, approval))

    for si, job_id, month, hours, fac, coord, pay in TIMECARDS:
        cur.execute("INSERT INTO time_card (job_id, roll_number, month, year, hours_worked, work_description, "
                    "faculty_approval, payment_status, oceo_coordinator_approval) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                    (job_id, students[si][0], month, 2026, hours, "Conducted sessions and graded assignments.",
                     fac, pay, coord))

    # Mentees assigned to the two approved PAL students (job 70003)
    for k in range(4):
        mentee_roll, mentor = 24110001 + k, students[7 if k < 2 else 8][0]
        cur.execute("INSERT INTO mentees (mentee_roll_number, first_name, last_name) VALUES (%s, %s, %s)",
                    (mentee_roll, FIRST[19 - k], LAST[k]))
        cur.execute("INSERT INTO mentor_mentee (mentee_roll_number, roll_number, job_id) VALUES (%s, %s, %s)",
                    (mentee_roll, mentor, 70003))

    conn.commit()
    cur.close()
    conn.close()

    lines = ["# oCEO DEMO accounts - synthetic data only. Git-ignored; do not share or reuse these passwords.",
             f"{'ROLE':<18}{'EMAIL':<42}PASSWORD"] + [f"{r:<18}{e:<42}{p}" for r, e, p in credentials]
    to_stdout = "--credentials-to-stdout" in sys.argv
    if to_stdout:
        print("\n".join(lines))
    else:
        with open(CRED_FILE, "w", encoding="utf-8") as fh:
            fh.write("\n".join(lines) + "\n")
    print(f"Demo data loaded: 4 staff, {len(FACULTY)} professors, 20 students, {len(JOBS)} jobs, "
          f"{len(APPLICATIONS)} applications, {len(TIMECARDS)} timecards.", file=sys.stderr)
    print(f"Login details for all {len(credentials)} demo accounts: {'stdout' if to_stdout else CRED_FILE}",
          file=sys.stderr)


if __name__ == "__main__":
    main()
