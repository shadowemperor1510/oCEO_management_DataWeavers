# oCEO Management System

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

**Staff passwords.** The sample data ships with placeholder staff passwords. Before going live, set a
new password for every account in the `other` table: run `python main_project/admin_password.py` and
use the hash it prints in `UPDATE other SET password='<hash>' WHERE email='<email>';`.
