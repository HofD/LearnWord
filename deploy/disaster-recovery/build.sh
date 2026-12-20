#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
[[ $(docker context inspect --format '{{.Endpoints.docker.Host}}') = unix://* && -z ${DOCKER_HOST:-} ]]
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
mkdir "$tmp/LearnWord" "$tmp/LearnWordWebApp"
git -C ../.. archive "$1" LearnWord deploy/docker-compose.build.yml | tar -x -C "$tmp/LearnWord"
git -C ../../../LearnWordWebApp archive "$2" lw-app | tar -x -C "$tmp/LearnWordWebApp"
python3 - "$tmp/LearnWordWebApp/lw-app/src/environments/environment.prod.ts" <<'PY'
import sys
from pathlib import Path
Path(sys.argv[1]).write_text("export const environment = { production:true, apiUrl:'http://127.0.0.1:15100', yandexMetricaCounterId:0 };\n")
PY
cd "$tmp/LearnWord"
export LW_IMAGE_TAG=dr3 LW_IMAGE_PREFIX=lw-dr3 LW_PLATFORM=linux/amd64
docker compose -p lw-dr3-build -f deploy/docker-compose.build.yml build gateway learnword.webapi learnword.identity identityservice webapp
