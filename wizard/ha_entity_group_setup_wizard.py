# -*- coding: utf-8 -*-
# Part of odoo_ha_addon. See LICENSE file for full copyright and licensing details.
"""
Guided creation of an entity group: who may see what, in one place.

Nothing is preselected and nothing is granted before the manager has confirmed the
complete list of users and entities in the second step.
"""
from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError

from odoo.addons.odoo_ha_addon.models.common.utils import ensure_ha_manager


class HAEntityGroupSetupWizard(models.TransientModel):
    _name = 'ha.entity.group.setup.wizard'
    _description = 'Entity Group Setup'

    state = fields.Selection([('select', 'Select'), ('confirm', 'Confirm')], default='select', required=True)
    name = fields.Char(string='Group Name', required=True)
    ha_instance_id = fields.Many2one(
        'ha.instance', string='HA Instance', required=True, default=lambda self: self._default_ha_instance())
    user_ids = fields.Many2many(
        'res.users', 'ha_entity_group_setup_user_rel', 'wizard_id', 'user_id',
        string='Authorized Users', domain="[('share', '=', False)]")
    device_ids = fields.Many2many(
        'ha.device', 'ha_entity_group_setup_device_rel', 'wizard_id', 'device_id',
        string='Devices', domain="[('ha_instance_id', '=', ha_instance_id)]",
        help='All entities these devices have now. Entities added later are not included.')
    entity_ids = fields.Many2many(
        'ha.entity', 'ha_entity_group_setup_entity_rel', 'wizard_id', 'entity_id',
        string='Single Entities', domain="[('ha_instance_id', '=', ha_instance_id)]")

    # What the manager confirms. Stored: what was shown is what is granted
    granted_entity_ids = fields.Many2many(
        'ha.entity', 'ha_entity_group_setup_granted_rel', 'wizard_id', 'entity_id',
        string='Entities to Authorize', readonly=True)
    new_role_user_ids = fields.Many2many(
        'res.users', string='Users Without Home Assistant Role', compute='_compute_new_role_user_ids')

    @api.model
    def _default_ha_instance(self):
        instances = self.env['ha.instance'].search([], limit=2)
        return instances if len(instances) == 1 else False

    @api.depends('user_ids')
    def _compute_new_role_user_ids(self):
        for wizard in self:
            wizard.new_role_user_ids = wizard.user_ids.filtered(
                lambda user: not user.has_group('odoo_ha_addon.group_ha_user'))

    @api.onchange('ha_instance_id')
    def _onchange_ha_instance_id(self):
        self.device_ids = self.device_ids.filtered(lambda device: device.ha_instance_id == self.ha_instance_id)
        self.entity_ids = self.entity_ids.filtered(lambda entity: entity.ha_instance_id == self.ha_instance_id)

    @api.constrains('user_ids')
    def _check_users(self):
        for wizard in self:
            if any(user.share for user in wizard.user_ids):
                raise ValidationError(_("Entity groups are for internal users. Share with portal users instead."))

    def _reopen(self):
        return {
            'type': 'ir.actions.act_window',
            'name': _('Entity Group Setup'),
            'res_model': self._name,
            'res_id': self.id,
            'views': [[False, 'form']],
            'target': 'new',
        }

    def action_review(self):
        self.ensure_one()
        entities = self.entity_ids | self.device_ids.entity_ids
        if not self.user_ids or not entities:
            raise UserError(_("Select at least one user and one device or entity."))
        self.write({'granted_entity_ids': [fields.Command.set(entities.ids)], 'state': 'confirm'})
        return self._reopen()

    def action_back(self):
        self.ensure_one()
        self.state = 'select'
        return self._reopen()

    def action_create_group(self):
        """Create the group with exactly the users and entities of the confirmation"""
        self.ensure_one()
        ensure_ha_manager(self.env)
        if self.state != 'confirm':
            raise UserError(_("Please check the list of users and entities first."))
        if self.new_role_user_ids:
            # Roles are given by whoever manages the access rights, not by every HA Manager
            if not self.env.user.has_group('base.group_erp_manager'):
                raise UserError(_(
                    "An administrator must give these users the Home Assistant User role first: %s",
                    ', '.join(self.new_role_user_ids.mapped('name'))))
            role = self.env.ref('odoo_ha_addon.group_ha_user')
            self.new_role_user_ids.write({'groups_id': [fields.Command.link(role.id)]})
        group = self.env['ha.entity.group'].create({
            'name': self.name,
            'ha_instance_id': self.ha_instance_id.id,
            'user_ids': [fields.Command.set(self.user_ids.ids)],
            'entity_ids': [fields.Command.set(self.granted_entity_ids.ids)],
        })
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'type': 'success',
                'message': _(
                    'Entity group "%(name)s" created: %(users)s users, %(entities)s entities.',
                    name=group.name, users=len(group.user_ids), entities=len(group.entity_ids)),
                'next': {'type': 'ir.actions.act_window_close'},
            },
        }
