# -*- coding: utf-8 -*-
"""
18.0.7.13: the help text of the authorized users of an entity group changed.

An upgrade keeps the translations of field texts that stand in the database,
so the former explanation would stay.  Drop it; Odoo loads the new one from
i18n/zh_TW.po right after this script.
"""


def migrate(cr, version):
    if not version:
        return
    cr.execute("""
        UPDATE ir_model_fields SET help = jsonb_build_object('en_US', help->'en_US')
         WHERE model = 'ha.entity.group' AND name = 'user_ids' AND help ? 'en_US'
    """)
