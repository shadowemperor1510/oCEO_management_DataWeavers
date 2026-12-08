"""Generate a bcrypt hash for a staff (`other` table) password.

Usage: python admin_password.py   (you will be prompted; nothing is echoed)
Then run in MySQL:  UPDATE other SET password='<hash>' WHERE email='<email>';
"""
from getpass import getpass
from flask_bcrypt import Bcrypt

bcrypt = Bcrypt()

pw = getpass("New password: ")
if len(pw) < 12:
    raise SystemExit("Use at least 12 characters.")
if pw != getpass("Repeat password: "):
    raise SystemExit("Passwords do not match.")
print(bcrypt.generate_password_hash(pw).decode("utf-8"))
