# -*- coding: utf-8 -*-
"""
18.0.7.21: nobody knows the category of the entities from before the field was
added until Home Assistant has been asked.  They are marked, and the next
connection replaces the mark (see _sync_entity_categories_from_ha).

The mark is the default of the new column: an UPDATE of all entities would
abort the upgrade as soon as the running service writes a state meanwhile.

Where the column exists (18.0.7.18 to 18.0.7.20) nothing is marked: its values
come from Home Assistant already or are written with the next connection.
"""
from odoo.addons.odoo_ha_addon.models.common.service_policy import ENTITY_CATEGORY_UNKNOWN


def migrate(cr, version):
    if not version:
        return
    cr.execute("ALTER TABLE ha_entity ADD COLUMN IF NOT EXISTS entity_category varchar DEFAULT %s",
               [ENTITY_CATEGORY_UNKNOWN])
    cr.execute("ALTER TABLE ha_entity ALTER COLUMN entity_category DROP DEFAULT")
