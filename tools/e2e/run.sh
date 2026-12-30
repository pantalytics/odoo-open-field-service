#!/usr/bin/env bash
# Load goes last: its 2000 orders crowd the calendar of the others.
# Every browser scenario against a running Odoo 19 with demo data, this module, and
# (for some) pan_field_service_worksheet, helpdesk_mgmt, hr_timesheet, sale_stock, pan_field_service_timeline, pan_field_service_appointment. It makes its own data: use a throwaway database.
#   ODOO_URL=http://127.0.0.1:8069 ODOO_PSQL="psql -U odoo mydb -c" tools/e2e/run.sh [engineer|signature|portal|planner|repeat|worksheets|branching|worksheet_trouble|materials|analysis|timeline|map|appointment|offline|load]...
set -u
cd "$(dirname "$0")"
bad=0
for name in ${@:-engineer signature portal planner repeat worksheets branching worksheet_trouble materials analysis timeline map appointment offline load}; do
  echo "== $name"
  node "$name.cjs" || bad=1
done
exit $bad
