#!/bin/sh
# Runs once, when the database volume is first created.
# The MySQL image gives MYSQL_USER full rights on the database; cut that down to what
# the app needs (no DROP / ALTER / CREATE / GRANT). Fails closed: if this does not
# succeed, the database container stops instead of running with an over-privileged user.
set -e
mysql -uroot -p"$MYSQL_ROOT_PASSWORD" <<SQL
REVOKE ALL PRIVILEGES, GRANT OPTION FROM '$MYSQL_USER'@'%';
GRANT SELECT, INSERT, UPDATE, DELETE, LOCK TABLES ON \`$MYSQL_DATABASE\`.* TO '$MYSQL_USER'@'%';
FLUSH PRIVILEGES;
SQL
grants=$(mysql -uroot -p"$MYSQL_ROOT_PASSWORD" -N -e "SHOW GRANTS FOR '$MYSQL_USER'@'%'")
if echo "$grants" | grep -qE "ALL PRIVILEGES|DROP|ALTER|CREATE|GRANT OPTION"; then
  echo "FATAL: app database user still has excessive privileges:" >&2
  echo "$grants" >&2
  exit 1
fi
echo "App database user restricted to: SELECT, INSERT, UPDATE, DELETE, LOCK TABLES"
