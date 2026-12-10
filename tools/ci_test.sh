#!/usr/bin/env bash
# Install pan_field_service in fresh databases and run its tests, together
# with the tests of the OCA modules it builds on. Two databases:
#   alone: pan_field_service and what it depends on, nothing else
#   with:  the same plus hr_timesheet and OCA helpdesk_mgmt, so the
#          timesheet line and the helpdesk seam are tested both ways.
#
# Default: the official Odoo image, Docker only (CI and laptops).
# ODOO_SRC=/path/to/odoo ODOO_PYTHON=/path/to/python: a local Odoo instead,
#   against the Postgres in DB_HOST/DB_USER/DB_PASSWORD (default localhost,
#   odoo, odoo). For a cloud session without Docker.
# OCA_FIELD_SERVICE / OCA_HELPDESK: checkouts to use instead of cloning.
# OCA_REF: the branch to clone (default the series).
# ODOO_IMAGE / PG_IMAGE override the images (e.g. a registry mirror).
# MODES: which databases to run (default "alone with").
set -euo pipefail
here="$(cd "$(dirname "$0")/.." && pwd)"
series="$(python3 -c "import ast;print('.'.join(ast.literal_eval(open('$here/pan_field_service/__manifest__.py').read())['version'].split('.')[:2]))")"
work="$(mktemp -d)"
net="pan-fsm-ci-$$"
cleanup() {
  docker rm -f "$net-db" >/dev/null 2>&1 || true
  docker network rm "$net" >/dev/null 2>&1 || true
  rm -rf "$work"
}
trap cleanup EXIT

clone() {  # clone <repo> <dir>
  git init -q "$2"
  git -C "$2" fetch -q --depth 1 "https://github.com/OCA/$1" "${OCA_REF:-$series}"
  git -C "$2" checkout -q FETCH_HEAD
}
fsm="${OCA_FIELD_SERVICE:-}"
[[ -n "$fsm" ]] || { fsm="$work/oca-field-service"; clone field-service "$fsm"; }
hd="${OCA_HELPDESK:-}"
[[ -n "$hd" ]] || { hd="$work/oca-helpdesk"; clone helpdesk "$hd"; }
echo "OCA/field-service at $(git -C "$fsm" rev-parse HEAD 2>/dev/null || echo unknown)"
echo "OCA/helpdesk at $(git -C "$hd" rev-parse HEAD 2>/dev/null || echo unknown)"

if [[ -z "${ODOO_SRC:-}" ]]; then
  docker network create "$net" >/dev/null
  docker run -d --name "$net-db" --network "$net" \
    -e POSTGRES_USER=odoo -e POSTGRES_PASSWORD=odoo -e POSTGRES_DB=postgres "${PG_IMAGE:-postgres:16}" >/dev/null
  for _ in $(seq 1 30); do docker exec "$net-db" pg_isready -U odoo >/dev/null 2>&1 && break; sleep 1; done
fi

run() {  # run <mode> <modules> <tags> <branch>: the branch the tests must report
  local mode="$1" modules="$2" tags="$3" branch="$4" log="$work/$1.log"
  local args=(-i "$modules" --test-enable --test-tags="$tags" --stop-after-init --log-level=test)
  echo "=== $mode: $modules"
  if [[ -n "${ODOO_SRC:-}" ]]; then
    local db="fsm_ci_${mode}_$$"
    "${ODOO_PYTHON:-python3}" "$ODOO_SRC/odoo-bin" -d "$db" \
      --db_host="${DB_HOST:-localhost}" --db_user="${DB_USER:-odoo}" --db_password="${DB_PASSWORD:-odoo}" \
      --addons-path="$ODOO_SRC/addons,$fsm,$hd,$here" --http-port="${HTTP_PORT:-18570}" \
      "${args[@]}" 2>&1 | tee "$log" || true
    PGPASSWORD="${DB_PASSWORD:-odoo}" dropdb -h "${DB_HOST:-localhost}" -U "${DB_USER:-odoo}" --if-exists "$db" || true
  else
    docker run --rm --network "$net" -v "$here:/mnt/extra-addons:ro" -v "$fsm:/mnt/fsm:ro" -v "$hd:/mnt/hd:ro" \
      -e HOST="$net-db" -e USER=odoo -e PASSWORD=odoo "${ODOO_IMAGE:-odoo:$series}" \
      odoo -d "ci_$mode" \
      --addons-path=/usr/lib/python3/dist-packages/odoo/addons,/mnt/fsm,/mnt/hd,/mnt/extra-addons \
      "${args[@]}" 2>&1 | tee "$log" || true
  fi
  local summary
  summary="$(grep -E "[0-9]+ failed, [0-9]+ error\(s\) of [0-9]+ tests" "$log" | tail -1 || true)"
  echo "summary ($mode): ${summary:-none}"
  [[ -n "$summary" ]] || { echo "No test summary: the tests did not run."; exit 1; }
  [[ "$summary" =~ \ 0\ failed,\ 0\ error ]] || exit 1
  [[ ! "$summary" =~ of\ 0\ tests ]] || { echo "Zero tests ran."; exit 1; }
  grep -q "pan_field_service.tests" "$log" || { echo "pan_field_service's own tests did not run."; exit 1; }
  for b in timesheets helpdesk; do
    grep -q "pan_field_service branch: $b $branch" "$log" || { echo "The $b tests did not run with $b $branch."; exit 1; }
  done
  echo "$mode: $summary" >> "$work/summaries"
}

for mode in ${MODES:-alone with}; do
  case "$mode" in
    alone) run alone pan_field_service "/pan_field_service,/fieldservice" off ;;
    with) run with pan_field_service,hr_timesheet,helpdesk_mgmt "/pan_field_service" on ;;
    *) echo "Unknown mode $mode"; exit 1 ;;
  esac
done
echo "=== all green"
cat "$work/summaries"
