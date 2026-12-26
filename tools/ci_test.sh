#!/usr/bin/env bash
# Install every module of this repository in a fresh database and run their
# tests, the JavaScript unit tests included.
#
# The modules are the folders with a __manifest__.py here. A test that is
# skipped fails the run: Odoo skips the JavaScript tests in silence when there
# is no Chrome. After the tests every module is uninstalled and installed again
# in the same database, see uninstall.py.
#
# Default: the official Odoo image, Docker only (CI and laptops), plus Chrome
#   and python3-websocket, which that image does not have. They go in an image
#   of our own on top of it, built the first time and used again after.
# ODOO_SRC=/path/to/odoo ODOO_PYTHON=/path/to/python: a local Odoo instead,
#   against the Postgres in DB_HOST/DB_USER/DB_PASSWORD (default localhost,
#   odoo, odoo). Needs google-chrome and the Python package websocket-client.
# MODULES="a b": only these. DEMO=1: with demo data.
# ODOO_IMAGE / PG_IMAGE override the images (e.g. a registry mirror).
# CI_NAME: the name its containers and network start with.
set -euo pipefail
here="$(cd "$(dirname "$0")/.." && pwd)"
# Chrome for Testing keeps every version, so what CI tests with does not move.
chrome="159.0.8154.112"
chrome_sha256="6b10f4a9d82f26bff4c2ad4884f3ff955245de7cd8c9ec0745eee485fdd2f4eb"
# Chrome for Testing has no build for Linux on arm.
export DOCKER_DEFAULT_PLATFORM="${DOCKER_DEFAULT_PLATFORM:-linux/amd64}"

manifest() { python3 -c "import ast,sys;print(ast.literal_eval(open(sys.argv[1]).read()).get(sys.argv[2], sys.argv[3]))" "$here/$1/__manifest__.py" "$2" "$3"; }

modules=()
if [[ -n "${MODULES:-}" ]]; then
  read -ra modules <<<"$MODULES"
else
  for file in "$here"/*/__manifest__.py; do
    [[ -f "$file" ]] && modules+=("$(basename "$(dirname "$file")")")
  done
fi
(( ${#modules[@]} )) || { echo "No module found in $here."; exit 1; }
series=""
for module in "${modules[@]}"; do
  [[ -f "$here/$module/__manifest__.py" ]] || { echo "$module has no __manifest__.py."; exit 1; }
  version="$(manifest "$module" version none)"
  [[ "$version" =~ ^([0-9]+\.0)(\.[0-9]+){3}$ ]] || { echo "$module: version $version is not like 19.0.1.0.0."; exit 1; }
  [[ -z "$series" || "$series" == "${BASH_REMATCH[1]}" ]] || { echo "$module is for ${BASH_REMATCH[1]}, the others are for $series."; exit 1; }
  series="${BASH_REMATCH[1]}"
  [[ "$(manifest "$module" installable True)" == True ]] || { echo "$module is not installable."; exit 1; }
  echo "$module $version"
done

work="$(mktemp -d)"
log="$work/odoo.log"
net="${CI_NAME:-open-planning-ci}-$$"
db="planning_ci_$$"
cleanup() {
  if [[ -n "${ODOO_SRC:-}" ]]; then
    PGPASSWORD="${DB_PASSWORD:-odoo}" dropdb -h "${DB_HOST:-localhost}" -U "${DB_USER:-odoo}" --if-exists "$db" || true
  else
    docker rm -f -v "$net-odoo" "$net-db" >/dev/null 2>&1 || true
    docker network rm "$net" >/dev/null 2>&1 || true
  fi
  rm -rf "$work"
}
trap cleanup EXIT

list="$(IFS=,; echo "${modules[*]}")"
tags="/${list//,/,/}"
odoo_args=(-i "$list" --test-enable --test-tags="$tags" --stop-after-init --log-level=test)
[[ -n "${DEMO:-}" ]] && odoo_args+=(--with-demo)

# The Odoo image with Chrome, by name: another base, Chrome or recipe is another name.
image_with_chrome() {
  local base="$1" context="$work/image" tag
  mkdir "$context"
  cat >"$context/Dockerfile" <<DOCKERFILE
FROM $base
USER root
RUN apt-get update -qq && apt-get install -y -qq --no-install-recommends python3-websocket \
    fonts-liberation libasound2t64 libatk-bridge2.0-0t64 libatk1.0-0t64 libatspi2.0-0t64 \
    libcairo2 libcups2t64 libdbus-1-3 libexpat1 libgbm1 libglib2.0-0t64 libnspr4 libnss3 \
    libpango-1.0-0 libudev1 libx11-6 libxcb1 libxcomposite1 libxdamage1 libxext6 libxfixes3 \
    libxkbcommon0 libxrandr2 >/dev/null && rm -rf /var/lib/apt/lists/*
COPY chrome-linux64 /opt/chrome
RUN ln -s /opt/chrome/chrome /usr/local/bin/google-chrome
USER odoo
DOCKERFILE
  docker image inspect "$base" >/dev/null 2>&1 || docker pull -q "$base" >&2
  tag="$( (docker image inspect -f '{{.Id}}' "$base"; echo "$chrome"; cat "$context/Dockerfile") | cksum | cut -d' ' -f1)"
  tag="open-planning-ci:$series-$tag"
  if ! docker image inspect "$tag" >/dev/null 2>&1; then
    echo "Building $tag: $base with Chrome $chrome" >&2
    curl -fsSL --retry 3 -o "$work/chrome.zip" \
      "https://storage.googleapis.com/chrome-for-testing-public/$chrome/linux64/chrome-linux64.zip"
    python3 - "$work/chrome.zip" "$chrome_sha256" <<'PYTHON'
import hashlib, sys
got = hashlib.sha256(open(sys.argv[1], "rb").read()).hexdigest()
sys.exit(None if got == sys.argv[2] else f"Chrome's zip has sha256 {got}, not {sys.argv[2]}.")
PYTHON
    unzip -q "$work/chrome.zip" -d "$context"
    docker build -q -t "$tag" "$context" >&2
  fi
  echo "$tag"
}

code=0
if [[ -n "${ODOO_SRC:-}" ]]; then
  "${ODOO_PYTHON:-python3}" "$ODOO_SRC/odoo-bin" -d "$db" \
    --db_host="${DB_HOST:-localhost}" --db_user="${DB_USER:-odoo}" --db_password="${DB_PASSWORD:-odoo}" \
    --addons-path="$ODOO_SRC/addons,$here" --http-port="${HTTP_PORT:-18529}" \
    "${odoo_args[@]}" 2>&1 | tee "$log" || code=$?
else
  image="$(image_with_chrome "${ODOO_IMAGE:-odoo:$series}")"
  docker network create "$net" >/dev/null
  docker run -d --name "$net-db" --network "$net" \
    -e POSTGRES_USER=odoo -e POSTGRES_PASSWORD=odoo -e POSTGRES_DB=postgres "${PG_IMAGE:-postgres:16}" \
    -c fsync=off -c full_page_writes=off >/dev/null
  for _ in $(seq 1 30); do docker exec "$net-db" pg_isready -U odoo >/dev/null 2>&1 && break; sleep 1; done
  # The image's entrypoint takes the database from HOST / USER / PASSWORD and waits for it.
  docker run --rm --name "$net-odoo" --network "$net" -v "$here:/mnt/extra-addons:ro" \
    -e HOST="$net-db" -e USER=odoo -e PASSWORD=odoo "$image" \
    odoo -d ci --addons-path=/usr/lib/python3/dist-packages/odoo/addons,/mnt/extra-addons \
    "${odoo_args[@]}" 2>&1 | tee "$log" || code=$?
fi

fail() { echo "FAILED: $1"; exit 1; }
summary="$(grep -E "[0-9]+ failed, [0-9]+ error\(s\) of [0-9]+ tests" "$log" | tail -1 || true)"
echo "summary: ${summary:-none}"
[[ -n "$summary" ]] || fail "no test summary, the tests did not run (exit code $code)."
[[ "$summary" =~ \ 0\ failed,\ 0\ error ]] || fail "tests failed."
(( code == 0 )) || fail "Odoo stopped with exit code $code."
skipped="$(grep -E "odoo\.addons\.[a-z0-9_.]+: skipped " "$log" || true)"
[[ -z "$skipped" ]] || { echo "$skipped"; fail "tests were skipped."; }
for module in "${modules[@]}"; do
  grep -qE "odoo\.addons\.$module\.tests\..*Starting " "$log" || fail "no test of $module ran."
  # A module with JavaScript tests has to show that Chrome ran them, and how many.
  if compgen -G "$here/$module/static/tests/*" >/dev/null; then
    ran="$(grep -E "odoo\.addons\.$module\.tests\..*\[HOOT\] Passed [1-9][0-9]* tests?" "$log" | tail -1 | grep -oE "Passed [0-9]+ tests?" || true)"
    [[ -n "$ran" ]] || fail "no JavaScript test of $module ran."
    echo "$module JavaScript: $ran"
  fi
done

code=0
shell_args=(--no-http --max-cron-threads=0 --log-level=error)
if [[ -n "${ODOO_SRC:-}" ]]; then
  MODULES="${modules[*]}" "${ODOO_PYTHON:-python3}" "$ODOO_SRC/odoo-bin" shell -d "$db" \
    --db_host="${DB_HOST:-localhost}" --db_user="${DB_USER:-odoo}" --db_password="${DB_PASSWORD:-odoo}" \
    --addons-path="$ODOO_SRC/addons,$here" "${shell_args[@]}" <"$here/tools/uninstall.py" >"$log" 2>&1 || code=$?
else
  docker run --rm -i --name "$net-odoo" --network "$net" -v "$here:/mnt/extra-addons:ro" \
    -e HOST="$net-db" -e USER=odoo -e PASSWORD=odoo -e MODULES="${modules[*]}" "$image" \
    odoo shell -d ci --addons-path=/usr/lib/python3/dist-packages/odoo/addons,/mnt/extra-addons \
    "${shell_args[@]}" <"$here/tools/uninstall.py" >"$log" 2>&1 || code=$?
fi
grep "^uninstall: " "$log" || true
(( code == 0 )) && grep -q "^uninstall: .* checked$" "$log" || { tail -40 "$log"; fail "a module does not uninstall."; }
