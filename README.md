# oCEO Management System

**This repo is archived.**

Further maintained in a new private repo: https://github.com/shadowemperor1510/oceo-dbms-dw

This repository contains a simple yet elegant implementation of the on-Campus Employment Opportunities (oCEO) at IITGN. It facilitates easy creation and deletion of jobs by the faculty offering them, and an easy view of payment processing status for a student availing the opportunity.

## Front End:
Our frontend, developed using Flask, Flex and Bootstrap, facilitates easy user experience and takes into account the needs of each user separately. 


## Back End:
Our backend is based on flask in python. It uses flask inbuilt methods to redirect and route our pages on the webapp.

*How to use?*

1. Import the database schema `oCEO_v6.sql` into MySQL (Server > Data Import > Import from Self-Contained File).
2. Create a dedicated MySQL user with access to the `oceo_management` database only.
3. Copy `main_project/.env.example` to `main_project/.env` and fill in the values. Never commit `.env`.
4. Install dependencies: `pip install -r main_project/requirements.txt`
5. Run `python main_project/main_app.py`

**Accounts.** There is no public sign-up. The admin creates student, professor and staff
(Dean, SA JS, oCEO Coordinator) accounts from the Admin Portal using **Create User**, and hands the
one-time temporary password to the user privately. Admin accounts are added directly in the database.

**Managing accounts.** Admin Portal > **Manage Users**: search by email, name or ID, then
**Reset password** (new one-time temporary password; the user's open sessions are signed out),
**Disable** (blocks login and signs them out immediately; data is kept) or **Enable** (restores their previous password).

**Login protection.** After 5 failed attempts an email is locked for 15 minutes (20 failures locks the IP address).
An admin password reset clears the lock early. Lockout counters reset when the app restarts.

**Staff passwords.** The sample data ships with placeholder staff passwords. Before going live, set a
new password for every account in the `other` table: run `python main_project/admin_password.py` and
use the hash it prints in `UPDATE other SET password='<hash>' WHERE email='<email>';`.

## Deploying with Docker (recommended)

Runs three containers: **MySQL 8.4** (not reachable from outside), the **app** (waitress, unprivileged user)
and **Caddy** (automatic HTTPS). No Python or virtual environment is needed on the server, only Docker.

```
git clone <repo> && cd oCEO_management_DataWeavers
cp .env.docker.example .env        # fill in every required value (see comments in the file)
docker compose --profile https up -d --build
```
- On the first start the database is created from `db/schema.sql` (empty tables, no sample data) and the
  app's database user is restricted to SELECT/INSERT/UPDATE/DELETE.
- Already have nginx/IIS on the server? Run `docker compose up -d --build` (without the profile) and proxy
  your domain to `127.0.0.1:8000`.
- Create the first admin account, then log in and add everyone else with **Create User**:
  ```
  docker compose run --rm app python admin_password.py          # prints a bcrypt hash
  docker compose exec db mysql -uroot -p oceo_management       -e "INSERT INTO other (email, user_type, password) VALUES ('you@iitgn.ac.in','admin','<hash>');"
  ```
- Update: `git pull && docker compose --profile https up -d --build`
- Backup: `docker compose exec db sh -c 'mysqldump -uroot -p"$MYSQL_ROOT_PASSWORD" oceo_management' > backup.sql`
  (store it outside the repo, because it contains bank details)

### Demo / staging copy with synthetic data
`main_project/seed_demo_data.py` fills an **empty** database with fictional people (`@oceo-demo.test`):
a super-admin, Dean, SA JS, oCEO coordinator, 6 professors, 20 students, 8 jobs, and applications and timecards at
every stage. It refuses to run if the database already has users. Each account gets a random password,
written only to the git-ignored `main_project/demo_credentials.local.txt`.
```
docker compose run --rm -T app python seed_demo_data.py --credentials-to-stdout > main_project/demo_credentials.local.txt
```
Use a separate demo server or database for this, never the live one.

## Deploying without Docker

The app runs with **waitress** (`main_project/wsgi.py`) behind a reverse proxy that provides HTTPS.
Never expose `python main_app.py` (the Flask development server) to the internet.

### 1. Database
Create a dedicated MySQL user that can only read and write the app's data. It needs no schema-change rights:
```sql
CREATE USER 'oceo_app'@'localhost' IDENTIFIED BY '<long random password>';
GRANT SELECT, INSERT, UPDATE, DELETE, LOCK TABLES ON oceo_management.* TO 'oceo_app'@'localhost';
```
Keep MySQL listening on localhost only, and take regular backups (`mysqldump oceo_management`). Store backups
outside the repository, because they contain bank details.

### 2. App server
```
cd main_project
python -m venv venv
venv\Scripts\pip install -r requirements.txt      # Linux: venv/bin/pip
copy .env.example .env                             # then fill in every value
venv\Scripts\python wsgi.py                        # listens on 127.0.0.1:8000
```
Run it as a service so it restarts automatically (Windows: NSSM or Task Scheduler; Linux: a systemd unit).

### 3. HTTPS reverse proxy
Example with [Caddy](https://caddyserver.com/), which gets and renews a certificate automatically:
```
oceo.example.ac.in {
    reverse_proxy 127.0.0.1:8000
}
```
In `.env` set `BEHIND_PROXY=1`, `SESSION_COOKIE_SECURE=1`, `FLASK_DEBUG=0`, and `SERVER_NAME` to the public hostname.
Allow only ports 80/443 through the firewall. Do not expose 8000 or 3306.

### Pre-launch checklist
- [ ] `.env` filled in with a fresh `FLASK_SECRET_KEY` and a dedicated database user
- [ ] Every staff account in `other` has a new strong password (see **Staff passwords** above)
- [ ] Sample/test rows removed from the database (especially `bank_details`)
- [ ] HTTPS works and `http://` redirects to `https://`
- [ ] Logged in once as each role (student, professor, admin, dean, SA JS, oCEO coordinator) and clicked through
- [ ] Database backups scheduled and a restore tested
- [ ] Google sign-in left disabled until a new OAuth client secret has been issued
