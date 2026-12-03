#!/bin/sh
set -eu

# Refuse to initialize the database or WordPress until the existing lab guard passes.
php -d sendmail_path=/bin/false /opt/lab/isolation.php
mkdir /tmp/database
mariadb-install-db --no-defaults --datadir=/tmp/database --auth-root-authentication-method=normal > /tmp/db-init.log 2>&1
mariadbd --no-defaults --datadir=/tmp/database --socket=/tmp/bsre.sock --pid-file=/tmp/bsre.pid --skip-networking --log-error=/tmp/db.log &
database_pid=$!
trap 'kill "$database_pid" 2>/dev/null || true' EXIT INT TERM
attempts=0
until mariadb-admin --no-defaults --user=root --socket=/tmp/bsre.sock ping --silent >/dev/null 2>&1; do
    attempts=$((attempts + 1))
    if [ "$attempts" -ge 30 ]; then
        echo 'Synthetic portfolio database startup failed' >&2
        exit 1
    fi
    sleep 1
done
mariadb --no-defaults --user=root --socket=/tmp/bsre.sock -e 'CREATE DATABASE bsre_synthetic;'
mariadb --no-defaults --version
php -d sendmail_path=/bin/false /opt/reviewed/native-portfolio-scale-test.php
