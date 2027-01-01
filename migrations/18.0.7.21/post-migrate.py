# -*- coding: utf-8 -*-
"""
18.0.7.21: nobody knows the category of the entities from before the field was
added until Home Assistant has been asked.  They are marked, and the next
connection replaces the mark (see _sync_entity_categories_from_ha).
"""
from odoo.addons.odoo_ha_addon.models.common.service_policy import ENTITY_CATEGORY_UNKNOWN


def migrate(cr, version):
    if not version:
        return
    cr.execute("UPDATE ha_entity SET entity_category = %s WHERE entity_category IS NULL", [ENTITY_CATEGORY_UNKNOWN])
