#!/usr/bin/env bash
set -Eeuo pipefail

root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd -P)
final_env=/etc/buenvecino/app.env
env_file=$final_env
case "${1:-}" in
    start|stop|status)
        if [[ ! -e $final_env && -e /etc/buenvecino/app.env.pending ]]; then
            env_file=/etc/buenvecino/app.env.pending
        fi
        ;;
esac
compose=(docker compose --project-name buenvecino --env-file "$env_file"
    -f "$root/deploy/docker-compose.yml" -f "$root/deploy/docker-compose.private.yml")

require_env() {
    if [[ ! -f $env_file || -L $env_file || $(stat -c '%u:%a' -- "$env_file") != 0:600 ]]; then
        echo 'BLOCKED private application environment' >&2
        exit 3
    fi
}

status() {
    printf 'host_utc=%s\n' "$(date -u +%FT%TZ)"
    df -h /
    free -m
    if [[ -f $env_file ]]; then
        require_env
        "${compose[@]}" ps --format 'table {{.Service}}\t{{.Status}}'
        for port_path in '8080/health' '8080/ready' '3000/api/health' '9090/-/ready'; do
            printf '%s HTTP %s\n' "$port_path" "$(curl -s --max-time 5 -o /dev/null -w '%{http_code}' "http://localhost:$port_path" || true)"
        done
        if [[ $env_file != "$final_env" ]]; then
            echo 'BLOCKED application environment pending'
        fi
    else
        echo 'BLOCKED application environment pending'
    fi
}

wait_ready() {
    for (( attempt=0; attempt<24; attempt++ )); do
        if curl -fsS --max-time 3 -o /dev/null http://localhost:8080/ready &&
           curl -fsS --max-time 3 -o /dev/null http://localhost:8080/; then
            echo 'Application and readiness reachable on private loopback'
            status
            return
        fi
        sleep 5
    done
    echo 'BLOCKED readiness did not pass' >&2
    return 3
}

backup() {
    local prior current metric=/var/lib/buenvecino/textfile/backup.prom
    if systemctl is-active --quiet buenvecino-backup.service; then
        echo 'BLOCKED another backup is in progress' >&2
        return 3
    fi
    prior=$(stat -c '%i:%Y' -- "$metric" 2>/dev/null || true)
    systemctl start buenvecino-backup.service
    [[ $(systemctl show -p Result --value buenvecino-backup.service) == success ]]
    current=$(stat -c '%i:%Y' -- "$metric")
    [[ $current != "$prior" ]]
    grep -Eq '^backup_last_success_timestamp [0-9]+' "$metric"
    echo 'Backup unit succeeded and replaced the success metric'
}

case "${1:-}" in
    status) status ;;
    backup) backup ;;
    deploy)
        require_env
        if ! openssl x509 -in /etc/buenvecino/supabase-ca.pem -noout >/dev/null 2>&1; then
            echo 'BLOCKED Supabase CA is missing or invalid' >&2
            exit 3
        fi
        validator=$(cat <<'PY'
import json
import pathlib
import re
import stat
import subprocess
import sys
from urllib.parse import parse_qs, urlsplit

services = json.load(sys.stdin)["services"]
assert set(services) == {"backend", "frontend", "caddy", "grafana", "prometheus", "node-exporter", "cadvisor"}
ports = {(name, p.get("host_ip"), str(p["published"]), p["target"])
         for name, service in services.items() for p in service.get("ports", [])}
assert ports == {("caddy", "127.0.0.1", "8080", 80), ("grafana", "127.0.0.1", "3000", 3000),
                 ("prometheus", "127.0.0.1", "9090", 9090)}
application = ("backend", "frontend")
images = {name: services[name]["image"] for name in application}
assert all("build" not in services[name] for name in application)
offline = not all(re.fullmatch(r"[^\s@]+@sha256:[0-9a-f]{64}", image) for image in images.values())
if offline:
    lock = pathlib.Path("/etc/buenvecino/images.lock.json")
    info = lock.lstat()
    assert stat.S_ISREG(info.st_mode) and info.st_uid == 0 and stat.S_IMODE(info.st_mode) == 0o600
    approved = json.loads(lock.read_text(encoding="utf-8"))
    assert set(approved) == {"revision", "images"} and set(approved["images"]) == set(application)
    revision = approved["revision"]
    assert re.fullmatch(r"[0-9a-f]{40}", revision)
    for name, image in images.items():
        assert image == f"buenvecino-cloud-demo/{name}:{revision[:12]}"
        identifiers = approved["images"][name]
        assert isinstance(identifiers, list) and len(identifiers) == 2 and len(set(identifiers)) == 2
        assert all(re.fullmatch(r"sha256:[0-9a-f]{64}", value) for value in identifiers)
        actual = json.loads(subprocess.check_output(["docker", "image", "inspect", image], text=True))[0]
        assert actual["Id"] in identifiers and (actual["Os"], actual["Architecture"]) == ("linux", "amd64")
        assert actual["Config"]["Labels"]["org.opencontainers.image.revision"] == revision
environment = services["backend"]["environment"]
assert environment["APP_DB_MODE"] == "postgres" and environment["ENVIRONMENT"] == "production"
assert environment["FILE_STORAGE_MODE"] == "s3" and environment["AWS_S3_OBJECTS_BUCKET"]
dsn = urlsplit(environment["DATABASE_URL"])
tls = parse_qs(dsn.query)
assert dsn.scheme in {"postgres", "postgresql"} and dsn.hostname and dsn.password
assert re.fullmatch(r"app_runtime(?:\.[a-z0-9]+)?", dsn.username or "")
assert tls.get("sslmode") == ["verify-full"]
assert tls.get("sslrootcert", [environment["PGSSLROOTCERT"]]) == ["/etc/buenvecino/supabase-ca.pem"]
assert "ADMIN_DATABASE_URL" not in environment and "AWS_S3_BACKUP_BUCKET" not in environment
print("offline" if offline else "registry")
PY
)
        if ! mode=$("${compose[@]}" config --format json 2>/dev/null | python3 -c "$validator" 2>/dev/null); then
            echo 'BLOCKED Compose, digest or production configuration' >&2
            exit 3
        fi
        if [[ $mode == offline ]]; then
            "${compose[@]}" pull --policy missing caddy grafana prometheus node-exporter cadvisor
            "${compose[@]}" up -d --no-build --pull never
        else
            "${compose[@]}" up -d --no-build --pull missing
        fi
        wait_ready
        ;;
    start)
        if [[ -f $env_file ]]; then
            require_env
            if [[ $env_file == "$final_env" ]]; then
                "${compose[@]}" start
                wait_ready
            else
                "${compose[@]}" start prometheus grafana node-exporter cadvisor
                status
            fi
        else
            status
        fi
        ;;
    stop)
        if [[ -f $env_file ]]; then
            require_env
            if [[ $env_file != "$final_env" ]]; then
                "${compose[@]}" stop --timeout 30 prometheus grafana node-exporter cadvisor
                exit
            fi
            # Caddy stops admitting requests before the final backup.
            "${compose[@]}" stop --timeout 30 caddy
            "${compose[@]}" stop --timeout 30 backend
            backup
            "${compose[@]}" stop --timeout 30
        fi
        ;;
    restart)
        require_env
        "${compose[@]}" restart --timeout 30
        wait_ready
        ;;
    *) echo 'Uso: cloud-host.sh status|deploy|start|stop|restart|backup' >&2; exit 2 ;;
esac
