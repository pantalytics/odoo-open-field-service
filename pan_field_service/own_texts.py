# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
"""Our Dutch must not go over a name somebody gave."""

import polib

from odoo.tools import file_path

LANG = "nl_NL"
FILES = ("pan_field_service/i18n/nl.po", "pan_field_service/i18n_extra/nl.po")
# What OCA calls what the setup gives another name.
OCA_NAMES = {
    "fieldservice.fsm_stage_completed": "Completed",
    "fieldservice.fsm_team_default": "Default Team",
}


def keep(env):
    """Give a stage, a team or a product its own English name as Dutch when it is not
    the one that was shipped and has no Dutch yet. What has none after this gets ours."""
    if not env["res.lang"]._get_code(LANG):
        return
    env.flush_all()
    for path in FILES:
        for entry in polib.pofile(file_path(path)):
            for place, _line in entry.occurrences:
                if place.startswith("model:") and not place.startswith("model:ir."):
                    _keep(env, entry.msgid, *place.split(":", 2)[1:])
    env.invalidate_all()


def _keep(env, shipped, where, xml_id):
    record = env.ref(xml_id, raise_if_not_found=False)
    name = where.split(",")[1]
    if not record or name not in record._fields:
        return
    text = record.with_context(lang="en_US")[name] or ""
    if text.strip() in (shipped.strip(), OCA_NAMES.get(xml_id)):
        return
    if not record._fields[name].store or record._fields[name].inherited:
        return
    # Written past the ORM: with the same text it sees nothing to write.
    env.cr.execute(
        f'UPDATE "{record._table}" SET "{name}" = '
        f"""jsonb_build_object('{LANG}', "{name}"->'en_US') || "{name}" """
        f'WHERE id = %s AND "{name}" IS NOT NULL',
        [record.id],
    )
