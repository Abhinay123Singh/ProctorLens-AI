#!/usr/bin/env bash
set -euo pipefail

tls="$(mktemp -d "$RUNNER_TEMP/institution-tls.XXXXXX")"
chmod 755 "$tls"
app_pid=''
db_container=''
cleanup() {
    if [[ -n "$app_pid" ]]; then kill "$app_pid" 2>/dev/null || true; fi
    if [[ -n "$db_container" ]]; then docker rm -f "$db_container" >/dev/null 2>&1 || true; fi
}
trap cleanup EXIT
openssl req -newkey rsa:2048 -nodes -x509 -days 2 -subj '/CN=ProctorLens temporary CI CA' \
    -addext 'keyUsage=critical,keyCertSign,cRLSign' -keyout "$tls/ca.key" -out "$tls/ca.pem"
openssl req -newkey rsa:2048 -nodes -subj '/CN=localhost' -keyout "$tls/server.key" -out "$tls/server.csr"
cat > "$tls/cert.ext" <<'EXT'
subjectAltName=DNS:localhost
authorityKeyIdentifier=keyid,issuer
subjectKeyIdentifier=hash
basicConstraints=critical,CA:FALSE
keyUsage=critical,digitalSignature,keyEncipherment
extendedKeyUsage=serverAuth
EXT
openssl x509 -req -days 2 -in "$tls/server.csr" -CA "$tls/ca.pem" -CAkey "$tls/ca.key" \
    -CAcreateserial -extfile "$tls/cert.ext" -out "$tls/server.pem"
chmod 644 "$tls/server.key"  # Only this disposable key is mounted for the container's MySQL user.

export MYSQL_ROOT_PASSWORD="$(openssl rand -hex 24)"
export MYSQL_USER=pl_alpha MYSQL_DATABASE=pl_alpha MYSQL_PASSWORD="$(openssl rand -hex 24)"
export PL_TEST_SECOND_SCHEMA=pl_beta PL_TEST_SECOND_USER=pl_beta PL_TEST_SECOND_PASSWORD="$(openssl rand -hex 24)"
mirror_password="$(openssl rand -hex 24)"
db_container=$(docker run -d -p 127.0.0.1::3306 \
    -e MYSQL_ROOT_PASSWORD -e MYSQL_USER -e MYSQL_DATABASE -e MYSQL_PASSWORD \
    -v "$tls/ca.pem:/tls/ca.pem:ro" -v "$tls/server.pem:/tls/server.pem:ro" \
    -v "$tls/server.key:/tls/server.key:ro" mysql:8.4 \
    --require_secure_transport=ON --ssl-ca=/tls/ca.pem --ssl-cert=/tls/server.pem --ssl-key=/tls/server.key)
db_binding=$(docker port "$db_container" 3306/tcp)
PL_INSTITUTION_DB_PORT=${db_binding##*:}
ready=0
for ((attempt=0; attempt<60; attempt++)); do
    if docker exec -e MYSQL_PWD="$MYSQL_PASSWORD" "$db_container" \
        mysql -h127.0.0.1 --ssl-mode=REQUIRED -u "$MYSQL_USER" "$MYSQL_DATABASE" -e 'SELECT 1' >/dev/null 2>&1; then
        ready=1
        break
    fi
    sleep 2
done
if [[ "$ready" != 1 ]]; then
    echo 'Disposable MySQL did not become ready over TLS.' >&2
    exit 1
fi
docker exec -i -e MYSQL_PWD="$MYSQL_ROOT_PASSWORD" "$db_container" mysql -u root <<SQL
CREATE DATABASE pl_beta CHARACTER SET utf8mb4;
CREATE USER 'pl_beta'@'%' IDENTIFIED BY '$PL_TEST_SECOND_PASSWORD' REQUIRE SSL;
GRANT ALL PRIVILEGES ON pl_beta.* TO 'pl_beta'@'%';
CREATE DATABASE pl_mirror_test CHARACTER SET utf8mb4;
USE pl_mirror_test;
CREATE TABLE exam_sessions(session_id INT PRIMARY KEY AUTO_INCREMENT, candidate_name VARCHAR(160),
    start_time DATETIME(6), end_time DATETIME(6), total_warnings INT, phone_observations INT,
    review_required BOOLEAN) ENGINE=InnoDB;
CREATE TABLE exam_events(id INT PRIMARY KEY AUTO_INCREMENT, session_id INT NOT NULL, event_time TIME,
    event_name VARCHAR(160), category VARCHAR(80), duration DOUBLE, confidence DOUBLE, source VARCHAR(80),
    FOREIGN KEY(session_id) REFERENCES exam_sessions(session_id)) ENGINE=InnoDB;
CREATE USER 'pl_mirror'@'%' IDENTIFIED BY '$mirror_password' REQUIRE SSL;
GRANT SELECT, INSERT, UPDATE ON pl_mirror_test.exam_sessions TO 'pl_mirror'@'%';
GRANT SELECT, INSERT ON pl_mirror_test.exam_events TO 'pl_mirror'@'%';
SQL
python -c 'from database import MIRROR_DDL; print(MIRROR_DDL + ";")' |
    docker exec -i -e MYSQL_PWD="$MYSQL_ROOT_PASSWORD" "$db_container" mysql -u root pl_mirror_test
printf "GRANT SELECT, INSERT, UPDATE ON pl_mirror_test.proctorlens_mirror_sessions TO 'pl_mirror'@'%%';\n" |
    docker exec -i -e MYSQL_PWD="$MYSQL_ROOT_PASSWORD" "$db_container" mysql -u root
PL_DB_HOST=localhost PL_DB_PORT="$PL_INSTITUTION_DB_PORT" PL_DB_SSL_CA="$tls/ca.pem" \
    PL_DB_NAME=pl_mirror_test PL_DB_USER=pl_mirror PL_DB_PASSWORD="$mirror_password" \
    python -B verify_mysql.py --rollback-check pl_mirror_test
PL_DB_HOST=localhost PL_DB_PORT="$PL_INSTITUTION_DB_PORT" PL_DB_SSL_CA="$tls/ca.pem" \
    PL_DB_NAME=pl_mirror_test PL_DB_USER=pl_mirror PL_DB_PASSWORD="$mirror_password" \
    python -B verify_mysql.py --sync-check pl_mirror_test

export PL_INSTITUTION_ENABLED=1 PL_INSTITUTION_VERIFY=disposable-schemas PL_INSTITUTION_DB_HOST=localhost
export PL_INSTITUTION_DB_PORT PL_INSTITUTION_DB_CA_FILE="$tls/ca.pem"
export PL_INSTITUTION_DB_USER="$MYSQL_USER" PL_INSTITUTION_DB_NAME="$MYSQL_DATABASE" PL_INSTITUTION_DB_PASSWORD="$MYSQL_PASSWORD"
export PL_TEST_BROWSER_FIXTURE="$tls/browser.json" PL_TEST_BROWSER_URL=http://127.0.0.1:8502
export PL_WEBRTC_ICE_SERVERS='[]' PL_CHROME_PATH="$(command -v google-chrome)"
python -B -m institution.verify
python -B -m streamlit run institution/app.py --server.address=127.0.0.1 --server.port=8502 > "$tls/app.log" 2>&1 &
app_pid=$!
curl --fail --silent --show-error --retry 20 --retry-all-errors --retry-delay 1 --max-time 5 \
    "$PL_TEST_BROWSER_URL/_stcore/health" | grep -x ok
if ! node test_browser_lifecycle.cjs; then
    tail -60 "$tls/app.log"
    exit 1
fi
python -B -m institution.verify --browser-result
for completion in timer staff; do
    export PL_TEST_BROWSER_END="$completion"
    python -B -m institution.verify --prepare-browser
    if ! node test_browser_lifecycle.cjs; then
        tail -60 "$tls/app.log"
        exit 1
    fi
    python -B -m institution.verify --browser-result
done
