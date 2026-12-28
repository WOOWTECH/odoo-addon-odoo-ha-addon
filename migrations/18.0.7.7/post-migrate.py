# -*- coding: utf-8 -*-
"""
18.0.7.7: let existing databases follow the new Traditional Chinese terms.

An upgrade keeps every translation that stands in the database, so menus,
field labels and views would keep the former terms while the texts read from
the .po file at runtime (Python, JavaScript) change.  Drop the translations
that are still exactly those of 18.0.7.6 (zh_TW_18.0.7.6.po); Odoo loads the
new ones from i18n/zh_TW.po right after this script.  Texts edited by the
administrator are left alone.
"""
import polib

from odoo import api, SUPERUSER_ID
from odoo.tools import file_path

LANG = 'zh_TW'


def migrate(cr, version):
    if not version:
        return
    env = api.Environment(cr, SUPERUSER_ID, {})
    if not env['res.lang']._lang_get(LANG):
        return
    for entry in polib.pofile(file_path('odoo_ha_addon/migrations/18.0.7.7/zh_TW_18.0.7.6.po')):
        for occurrence, _line in entry.occurrences:
            # model:ir.ui.menu,name:odoo_ha_addon.model_top_menu
            kind, target, xmlid = occurrence.split(':', 2)
            field_name = target.split(',')[1]
            record = env.ref(xmlid, raise_if_not_found=False)
            if not record:
                continue
            if kind == 'model':
                if record.with_context(lang=LANG)[field_name] == entry.msgstr:
                    record.update_field_translations(field_name, {LANG: False})
            else:
                terms, _context = record.get_field_translations(field_name, [LANG])
                if any(term['source'] == entry.msgid and term['value'] == entry.msgstr for term in terms):
                    record.update_field_translations(field_name, {LANG: {entry.msgid: False}})
