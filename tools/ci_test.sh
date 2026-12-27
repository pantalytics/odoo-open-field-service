#!/usr/bin/env bash
# Install pan_field_service in fresh databases and run its tests, together
# with the tests of the OCA modules it builds on. The databases:
#   alone: pan_field_service and what it depends on, nothing else
#   with:  the same plus hr_timesheet, sale_timesheet, sale_stock and OCA's
#          helpdesk_mgmt, helpdesk_mgmt_fieldservice, fieldservice_project and
#          fieldservice_sale, so the timesheet line, stock, hours on a sales order
#          and the helpdesk seams are tested both ways. pan_field_service_helpdesk
#          installs itself here, and only here.
#   update: comes into a database with Field Service in use, a manager deletes all the
#          setup made, and an update neither stops nor brings any of it back.
#   worksheets: pan_field_service_worksheet alone with its tests, then two people at the
#          same moment in transactions of their own, then uninstalled with worksheets in use.
#          Its tests run in with as well, next to timesheets and stock.
#   timeline: with the Gantt view of odoo-open-planning, where pan_field_service_timeline
#          installs itself. Its tests with and without hr, those of pan_field_service next to it, then it
#          is uninstalled in use, comes back, and goes along with pan_web_gantt.
#   appointment: next to Open Appointments, where pan_field_service_appointment installs itself. Its
#          tests, those of pan_field_service and of pan_appointments next to it, then it is uninstalled in use.
#
# Default: the official Odoo image, Docker only (CI and laptops).
# ODOO_SRC=/path/to/odoo ODOO_PYTHON=/path/to/python: a local Odoo instead,
#   against the Postgres in DB_HOST/DB_USER/DB_PASSWORD (default localhost,
#   odoo, odoo). For a cloud session without Docker.
# OCA_FIELD_SERVICE / OCA_HELPDESK: checkouts to use instead of cloning.
# OCA_REF: the branch to clone (default the series).
# OPEN_PLANNING: a checkout of pantalytics/odoo-open-planning. Without it the branch of the series is
#   cloned; while there is none the mode timeline is NOT RUN, which fails when MODES asks for it.
# OPEN_APPOINTMENTS: the same for pantalytics/odoo-open-appointments and the mode appointment.
# ODOO_IMAGE / PG_IMAGE override the images (e.g. a registry mirror).
# MODES: which databases to run (default "alone with update worksheets timeline appointment").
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

planning=""  # The Gantt view, or Open Appointments: only on the addons path of the mode that needs it.
notrun=()

if [[ -z "${ODOO_SRC:-}" ]]; then
  docker network create "$net" >/dev/null
  docker run -d --name "$net-db" --network "$net" \
    -e POSTGRES_USER=odoo -e POSTGRES_PASSWORD=odoo -e POSTGRES_DB=postgres "${PG_IMAGE:-postgres:16}" >/dev/null
  for _ in $(seq 1 30); do docker exec "$net-db" pg_isready -U odoo >/dev/null 2>&1 && break; sleep 1; done
fi

run() {  # run <mode> <modules> <tags> <branch>: the branch the tests must report, or none
  local mode="$1" modules="$2" tags="$3" branch="$4" log="$work/$1.log"
  local args=(-i "$modules" --test-enable --test-tags="$tags" --stop-after-init --log-level=test)
  echo "=== $mode: $modules"
  if [[ -n "${ODOO_SRC:-}" ]]; then
    local db="fsm_ci_${mode}_$$"
    "${ODOO_PYTHON:-python3}" "$ODOO_SRC/odoo-bin" -d "$db" \
      --db_host="${DB_HOST:-localhost}" --db_user="${DB_USER:-odoo}" --db_password="${DB_PASSWORD:-odoo}" \
      --addons-path="$ODOO_SRC/addons,$fsm,$hd,$here${planning:+,$planning}" --http-port="${HTTP_PORT:-18570}" \
      "${args[@]}" 2>&1 | tee "$log" || true
    PGPASSWORD="${DB_PASSWORD:-odoo}" dropdb -h "${DB_HOST:-localhost}" -U "${DB_USER:-odoo}" --if-exists "$db" || true
  else
    docker run --rm --network "$net" -v "$here:/mnt/extra-addons:ro" -v "$fsm:/mnt/fsm:ro" -v "$hd:/mnt/hd:ro" ${planning:+-v "$planning:/mnt/planning:ro"} \
      -e HOST="$net-db" -e USER=odoo -e PASSWORD=odoo "${ODOO_IMAGE:-odoo:$series}" \
      odoo -d "ci_$mode" \
      --addons-path=/usr/lib/python3/dist-packages/odoo/addons,/mnt/fsm,/mnt/hd,/mnt/extra-addons${planning:+,/mnt/planning} \
      "${args[@]}" 2>&1 | tee "$log" || true
  fi
  local summary
  summary="$(grep -E "[0-9]+ failed, [0-9]+ error\(s\) of [0-9]+ tests" "$log" | tail -1 || true)"
  echo "summary ($mode): ${summary:-none}"
  [[ -n "$summary" ]] || { echo "No test summary: the tests did not run."; exit 1; }
  [[ "$summary" =~ \ 0\ failed,\ 0\ error ]] || exit 1
  [[ ! "$summary" =~ of\ 0\ tests ]] || { echo "Zero tests ran."; exit 1; }
  echo "$mode: $summary" >> "$work/summaries"
  [[ "$tags" != *worksheet* ]] || grep -q "pan_field_service_worksheet.tests" "$log" || { echo "The tests of the worksheets did not run."; exit 1; }
  [[ "$branch" != none ]] || return 0
  grep -q "pan_field_service.tests" "$log" || { echo "pan_field_service's own tests did not run."; exit 1; }
  # The module between Field Service and Helpdesk comes by itself, or stays away.
  local bridge=off; ! grep -q "Loading module pan_field_service_helpdesk" "$log" || bridge=on
  [[ "$bridge" == "$branch" ]] || { echo "pan_field_service_helpdesk is $bridge in $mode."; exit 1; }
  # "with" has the worksheets next to the page for work without a network.
  local sheets="$branch"
  grep -q "pan_field_service branch: offline_worksheet $sheets" "$log" || { echo "The offline tests did not run with the worksheets $sheets."; exit 1; }
  for b in timesheets helpdesk sales stock tickets sold prices lots quotation report; do
    grep -q "pan_field_service branch: $b $branch" "$log" || { echo "The $b tests did not run with $b $branch."; exit 1; }
  done
}

step() {  # step <db> <odoo arguments...>: one Odoo run that has to end well, stdin for a shell
  local db="$1"; shift
  if [[ -n "${ODOO_SRC:-}" ]]; then
    "${ODOO_PYTHON:-python3}" "$ODOO_SRC/odoo-bin" "$@" -d "$db" --no-http --log-level=warn \
      --db_host="${DB_HOST:-localhost}" --db_user="${DB_USER:-odoo}" --db_password="${DB_PASSWORD:-odoo}" \
      --addons-path="$ODOO_SRC/addons,$fsm,$hd,$here${planning:+,$planning}"
  else
    docker run --rm -i --network "$net" -v "$here:/mnt/extra-addons:ro" -v "$fsm:/mnt/fsm:ro" -v "$hd:/mnt/hd:ro" ${planning:+-v "$planning:/mnt/planning:ro"} \
      -e HOST="$net-db" -e USER=odoo -e PASSWORD=odoo "${ODOO_IMAGE:-odoo:$series}" \
      odoo "$@" -d "$db" --no-http --log-level=warn \
      --addons-path=/usr/lib/python3/dist-packages/odoo/addons,/mnt/fsm,/mnt/hd,/mnt/extra-addons${planning:+,/mnt/planning}
  fi 2>&1 | tee -a "$work/${steps:-update}.log"
}

update() {  # Field Service in use, then this module, then everything of it deleted, then an update
  local db="fsm_ci_update_$$"
  echo "=== update"
  step "$db" -i fieldservice,fieldservice_account --stop-after-init </dev/null
  step "$db" shell < "$here/tools/update_before.py"
  step "$db" -i pan_field_service --stop-after-init </dev/null
  step "$db" shell < "$here/tools/update_delete.py"
  step "$db" -u pan_field_service --stop-after-init </dev/null
  step "$db" shell < "$here/tools/update_after.py"
  [[ -z "${ODOO_SRC:-}" ]] || PGPASSWORD="${DB_PASSWORD:-odoo}" dropdb -h "${DB_HOST:-localhost}" -U "${DB_USER:-odoo}" --if-exists "$db" || true
  for s in before delete after; do
    grep -q "^CI $s: ok" "$work/update.log" || { echo "update: step $s failed"; exit 1; }
  done
  ! grep -E " (ERROR|CRITICAL) " "$work/update.log" || { echo "update: errors in the log"; exit 1; }
  echo "update: ok" >> "$work/summaries"
}

worksheets() {  # its tests, two people at once, and uninstalled in use
  local db="fsm_ci_worksheets_$$" steps=worksheet_steps
  run worksheets pan_field_service_worksheet /pan_field_service_worksheet none
  echo "=== worksheets: two people, uninstall"
  step "$db" -i pan_field_service_worksheet --stop-after-init </dev/null
  # In one shell: every container has its own files, and the second one needs those photos.
  cat "$here/tools/repeat_two_jobs.py" "$here/tools/worksheet_two_people.py" "$here/tools/worksheet_uninstall.py" | step "$db" shell
  [[ -z "${ODOO_SRC:-}" ]] || PGPASSWORD="${DB_PASSWORD:-odoo}" dropdb -h "${DB_HOST:-localhost}" -U "${DB_USER:-odoo}" --if-exists "$db" || true
  for s in "two jobs" "two people" uninstall; do
    grep -q "^CI $s: ok" "$work/worksheet_steps.log" || { echo "worksheets: step $s failed"; exit 1; }
  done
  echo "worksheets: two people and uninstall ok" >> "$work/summaries"
}

other() {  # other <mode> <repository> <variable>: a checkout of ours next to this one, or say loudly there is none
  local repo="https://github.com/pantalytics/$2"
  planning="${!3:-}"
  if [[ -z "$planning" ]]; then
    if ! GIT_TERMINAL_PROMPT=0 git ls-remote --exit-code --heads "$repo" "$series" >/dev/null 2>&1; then
      notrun+=("$1 NOT RUN: $repo has no branch $series that can be read. Give a checkout with $3=/path.")
      echo "!!! ${notrun[-1]}"
      [[ -z "${GITHUB_ACTIONS:-}" ]] || echo "::warning title=Not tested::${notrun[-1]}"
      [[ -z "${MODES:-}" ]] || exit 1
      return 1
    fi
    planning="$work/$2"
    GIT_TERMINAL_PROMPT=0 git clone -q --depth 1 --branch "$series" "$repo" "$planning"
  fi
  planning="$(cd "$planning" && pwd)"
  echo "$2 at $(git -C "$planning" rev-parse HEAD 2>/dev/null || echo unknown)"
}

timeline() {  # its tests with and without hr, and uninstalled in use
  local db="fsm_ci_timeline_$$" steps=timeline_steps mode
  other timeline odoo-open-planning OPEN_PLANNING || return 0
  [[ -f "$planning/pan_web_gantt/__manifest__.py" ]] || { echo "No pan_web_gantt in $planning."; exit 1; }
  # Nobody names pan_field_service_timeline: it has to come by itself.
  run timeline pan_field_service,pan_web_gantt_resource "/pan_field_service_timeline,/pan_field_service" none
  run timeline_hr pan_field_service,pan_web_gantt_resource,hr_timesheet /pan_field_service_timeline none
  for mode in timeline timeline_hr; do
    grep -q "pan_field_service_timeline.tests" "$work/$mode.log" || { echo "The tests of the timeline did not run in $mode."; exit 1; }
  done
  echo "=== timeline: uninstall"
  step "$db" -i pan_field_service,pan_web_gantt_resource --stop-after-init </dev/null
  step "$db" shell < "$here/tools/timeline_uninstall.py"
  [[ -z "${ODOO_SRC:-}" ]] || PGPASSWORD="${DB_PASSWORD:-odoo}" dropdb -h "${DB_HOST:-localhost}" -U "${DB_USER:-odoo}" --if-exists "$db" || true
  grep -q "^CI timeline uninstall: ok" "$work/timeline_steps.log" || { echo "timeline: uninstall failed"; exit 1; }
  ! grep -E " (ERROR|CRITICAL) " "$work/timeline_steps.log" || { echo "timeline: errors in the log"; exit 1; }
  echo "timeline: uninstall ok" >> "$work/summaries"
  planning=""
}

appointment() {  # next to Open Appointments, and uninstalled in use
  local db="fsm_ci_appointment_$$" steps=appointment_steps
  other appointment odoo-open-appointments OPEN_APPOINTMENTS || return 0
  [[ -f "$planning/pan_appointments/__manifest__.py" ]] || { echo "No pan_appointments in $planning."; exit 1; }
  # Nobody names pan_field_service_appointment: it has to come by itself.
  run appointment pan_field_service,pan_appointments "/pan_field_service_appointment,/pan_field_service,/pan_appointments" none
  grep -q "pan_field_service_appointment.tests" "$work/appointment.log" || { echo "The tests of the appointments did not run."; exit 1; }
  echo "=== appointment: uninstall"
  step "$db" -i pan_field_service,pan_appointments --stop-after-init </dev/null
  step "$db" shell < "$here/tools/appointment_uninstall.py"
  [[ -z "${ODOO_SRC:-}" ]] || PGPASSWORD="${DB_PASSWORD:-odoo}" dropdb -h "${DB_HOST:-localhost}" -U "${DB_USER:-odoo}" --if-exists "$db" || true
  grep -q "^CI appointment uninstall: ok" "$work/appointment_steps.log" || { echo "appointment: uninstall failed"; exit 1; }
  ! grep -E " (ERROR|CRITICAL) " "$work/appointment_steps.log" || { echo "appointment: errors in the log"; exit 1; }
  echo "appointment: uninstall ok" >> "$work/summaries"
  planning=""
}

for mode in ${MODES:-alone with update worksheets timeline appointment}; do
  case "$mode" in
    alone) run alone pan_field_service "/pan_field_service,/pan_field_service_offline,/fieldservice" off ;;
    with) run with pan_field_service,hr_timesheet,helpdesk_mgmt,fieldservice_project,sale_timesheet,sale_stock,helpdesk_mgmt_fieldservice,fieldservice_sale,pan_field_service_worksheet "/pan_field_service,/pan_field_service_helpdesk,/pan_field_service_offline,/pan_field_service_worksheet" on ;;
    update) update ;;
    worksheets) worksheets ;;
    timeline) timeline ;;
    appointment) appointment ;;
    *) echo "Unknown mode $mode"; exit 1 ;;
  esac
done
if [[ ${#notrun[@]} -gt 0 ]]; then echo "=== what ran is green, not everything ran"; else echo "=== all green"; fi
[[ ! -f "$work/summaries" ]] || cat "$work/summaries"
for missing in "${notrun[@]}"; do echo "!!! $missing"; done
