# -*- coding: utf-8 -*-

from odoo import models, fields


class ResUsers(models.Model):
    """擴展 res.users 模型以支援多 HA 實例和細粒度權限控制"""

    _inherit = 'res.users'

    current_ha_instance_id = fields.Many2one(
        'ha.instance',
        string='Current HA Instance',
        help='Home Assistant instance currently selected by the user (used to filter search views)',
        ondelete='set null',
    )

    ha_entity_group_ids = fields.Many2many(
        'ha.entity.group',
        'ha_entity_group_user_rel',
        'user_id',
        'group_id',
        string='Authorized Entity Groups',
        help='Entity groups accessible by this user. Users can only view entities within their authorized groups.'
    )

    def write(self, vals):
        res = super().write(vals)
        # ir.rule domains of the HA models are computed from
        # ha_entity_group_ids and cached per uid: invalidate on change.
        if 'ha_entity_group_ids' in vals:
            self.env.registry.clear_cache()
        return res
