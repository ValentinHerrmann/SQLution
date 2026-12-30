#!/bin/bash

set -euo pipefail

REPO_ROOT=$(cd "$(dirname "$0")" && pwd)
cd "$REPO_ROOT"

mkdir -p tutorial/user_databases

docker compose -f compose.yaml down
docker compose -f compose.yaml pull
# The app runs as appuser (UID 5678) and needs write access to data created by older (root) containers
SQLUTION_IMAGE="${SQLUTION_IMAGE:-sqlution:local}" docker compose -f compose.yaml run --rm --no-deps --user root --entrypoint chown sqlution -R 5678:5678 /data /app/tutorial/user_databases
SQLUTION_IMAGE="${SQLUTION_IMAGE:-sqlution:local}" docker compose -f compose.yaml up -d --no-build --remove-orphans

# Ensure upload env vars have sensible defaults for local launches
export FILE_UPLOAD_MAX_MEMORY_SIZE="${FILE_UPLOAD_MAX_MEMORY_SIZE:-104857600}"
export DATA_UPLOAD_MAX_MEMORY_SIZE="${DATA_UPLOAD_MAX_MEMORY_SIZE:-104857600}"

rm -f ./last_launched.txt
TZ=Europe/Berlin date '+%Y-%m-%d %H:%M:%S TZ=Eu/Ber' > ./last_launched.txt