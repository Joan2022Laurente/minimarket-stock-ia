#!/usr/bin/env bash
set -Eeuo pipefail

. /etc/os-release
[[ $EUID == 0 && $ID == ubuntu && $VERSION_ID == 24.04 && $(dpkg --print-architecture) == amd64 ]]

install -d -m 0700 /etc/buenvecino /opt/buenvecino /var/lib/buenvecino /var/lib/buenvecino/cloud-stage /var/lib/buenvecino/backup
install -d -m 0755 /var/lib/buenvecino/textfile
df -Pm / | awk 'NR==2 {if ($4 < 3072) exit 1; printf "BUENVECINO_FREE_DISK_MIB=%d\n",$4}'
awk '/^MemTotal:/ {printf "BUENVECINO_RAM_KIB=%d\n",$2}' /proc/meminfo

work=$(mktemp -d)
chmod 0755 "$work"
trap 'rm -rf -- "$work"' EXIT
cat >"$work/buenvecino.sources" <<'SOURCES'
Types: deb
URIs: https://archive.ubuntu.com/ubuntu/
Suites: noble noble-updates
Components: main universe
Signed-By: /usr/share/keyrings/ubuntu-archive-keyring.gpg

Types: deb
URIs: https://security.ubuntu.com/ubuntu/
Suites: noble-security
Components: main universe
Signed-By: /usr/share/keyrings/ubuntu-archive-keyring.gpg
SOURCES

apt_bv() {
    DEBIAN_FRONTEND=noninteractive apt-get -o DPkg::Lock::Timeout=90 -o Acquire::Retries=2 \
        -o Acquire::https::Timeout=20 -o Dir::Etc::sourcelist="$work/buenvecino.sources" \
        -o Dir::Etc::sourceparts=- "$@"
}

missing=false
for tool in curl gpg openssl unzip psql pg_dump pg_restore; do
    command -v "$tool" >/dev/null || missing=true
done
if [[ $missing == true ]]; then
    apt_bv update >/dev/null
    apt_bv install -y --no-install-recommends ca-certificates curl gnupg openssl unzip postgresql-client >/dev/null
fi

download() {
    curl --proto '=https' --tlsv1.2 -fsSL --max-time 120 "$1" -o "$2"
}

if ! command -v aws >/dev/null; then
    download https://awscli.amazonaws.com/awscli-exe-linux-x86_64.zip "$work/awscliv2.zip"
    download https://awscli.amazonaws.com/awscli-exe-linux-x86_64.zip.sig "$work/awscliv2.sig"
    download https://docs.aws.amazon.com/cli/latest/userguide/getting-started-install.html "$work/aws-doc.html"
    python3 - "$work/aws-doc.html" "$work/awscli.pub" <<'PY'
import html
import pathlib
import re
import sys

source = html.unescape(pathlib.Path(sys.argv[1]).read_text(encoding="utf-8"))
match = re.search(r"-----BEGIN PGP PUBLIC KEY BLOCK-----.*?-----END PGP PUBLIC KEY BLOCK-----", source, re.S)
if not match:
    raise SystemExit("AWS published signing key not found")
key = re.sub(r"<[^>]*>", "", match[0])
pathlib.Path(sys.argv[2]).write_text("\n".join(line.strip() for line in key.splitlines())+"\n", encoding="ascii")
PY
    install -d -m 0700 "$work/gnupg"
    local_key=$(gpg --batch --homedir "$work/gnupg" --with-colons --show-keys "$work/awscli.pub" | awk -F: '$1=="fpr" && !found {print $10;found=1}')
    [[ $local_key == FB5DB77FD5C118B80511ADA8A6310ACC4672475C ]]
    gpg --batch --homedir "$work/gnupg" --import "$work/awscli.pub"
    gpg --batch --homedir "$work/gnupg" --verify "$work/awscliv2.sig" "$work/awscliv2.zip"
    unzip -q "$work/awscliv2.zip" -d "$work"
    "$work/aws/install" --bin-dir /usr/local/bin --install-dir /usr/local/aws-cli
fi
[[ $(aws --version) == aws-cli/2.* ]]

if ! docker compose version >/dev/null 2>&1; then
    download https://download.docker.com/linux/ubuntu/gpg "$work/docker.asc"
    fingerprint=$(gpg --batch --with-colons --show-keys "$work/docker.asc" | awk -F: '$1=="fpr" && !found {print $10;found=1}')
    [[ $fingerprint == 9DC858229FC7DD38854AE2D88D81803C0EBFCD88 ]]
    install -D -m 0644 "$work/docker.asc" /etc/apt/keyrings/docker.asc
    cat >>"$work/buenvecino.sources" <<'DOCKER'

Types: deb
URIs: https://download.docker.com/linux/ubuntu
Suites: noble
Components: stable
Architectures: amd64
Signed-By: /etc/apt/keyrings/docker.asc
DOCKER
    apt_bv update >/dev/null
    apt_bv install -y --no-install-recommends docker-ce docker-ce-cli containerd.io docker-compose-plugin >/dev/null
fi

systemctl enable --now docker >/dev/null
docker info --format '{{.ServerVersion}}' >/dev/null
docker --version
docker compose version
aws --version
printf 'BUENVECINO_PG_CLIENT=%s\n' "$(psql --version | awk '{print $NF}')"
echo BUENVECINO_HOST_READY
