# -*- coding: utf-8 -*-
# Part of odoo_ha_addon. See LICENSE file for full copyright and licensing details.

"""
Entity Share Wizard

This wizard allows administrators and HA managers to share entities or entity groups
with specific users. It supports:
- Selecting multiple users to share with
- Setting permission levels (view/control)
- Setting optional expiration dates
- Preventing duplicate shares
"""

from odoo import models, fields, api, _
from odoo.exceptions import UserError, ValidationError

from odoo.addons.odoo_ha_addon.models.common.service_policy import CONTROL_SERVICES, PORTAL_DENIED_DOMAINS

import logging

_logger = logging.getLogger(__name__)


class HAEntityShareWizard(models.TransientModel):
    _name = 'ha.entity.share.wizard'
    _description = 'Share Entity/Group Wizard'

    # Context-based fields (populated from active record)
    entity_id = fields.Many2one(
        'ha.entity',
        string='Entity',
        help='The entity to share (set automatically from context)'
    )
    group_id = fields.Many2one(
        'ha.entity.group',
        string='Entity Group',
        help='The entity group to share (set automatically from context)'
    )
    device_id = fields.Many2one(
        'ha.device',
        string='Device',
        help='The device to share (set automatically from context)'
    )

    # Computed field for display
    target_name = fields.Char(
        string='Target',
        compute='_compute_target_name',
        help='Name of the entity/group being shared'
    )

    # Share settings
    user_ids = fields.Many2many(
        'res.users',
        'ha_entity_share_wizard_user_rel',
        'wizard_id',
        'user_id',
        string='Share With Users',
        required=True,
        # Allow all active users - both internal (share=False) and portal (share=True)
        # Note: share=True indicates portal/public users in Odoo
        domain="[('active', '=', True)]",
        help='Select users to share with. Supports both internal users and portal users.'
    )

    permission = fields.Selection([
        ('view', 'View Only'),
        ('control', 'Can Control')
    ], string='Permission', required=True, default='view',
        help='Permission level for shared users:\n'
             '- View Only: Users can only view the entity/group state\n'
             '- Can Control: Users can control the entity/group'
    )

    expiry_date = fields.Datetime(
        string='Expiry Date',
        help='Optional expiration date. Leave empty for no expiration.'
    )

    # What the users get, shown before it is shared
    controllable_entity_ids = fields.Many2many(
        'ha.entity', string='Can Be Controlled', compute='_compute_entities')
    view_only_entity_ids = fields.Many2many(
        'ha.entity', string='Can Only Be Viewed', compute='_compute_entities')

    # Info fields
    existing_share_count = fields.Integer(
        string='Existing Shares',
        compute='_compute_existing_shares',
        help='Number of existing share records for this entity/group'
    )

    existing_share_users = fields.Char(
        string='Already Shared With',
        compute='_compute_existing_shares',
        help='Users who already have access to this entity/group'
    )

    # User type display (shows count of internal vs portal users)
    user_types_display = fields.Char(
        string='Selected User Types',
        compute='_compute_user_types_display',
        help='Shows how many internal and portal users are selected'
    )

    @api.depends('entity_id', 'group_id', 'device_id')
    def _compute_target_name(self):
        """Compute display name for the share target."""
        for wizard in self:
            if wizard.entity_id:
                wizard.target_name = wizard.entity_id.name or wizard.entity_id.entity_id
            elif wizard.group_id:
                wizard.target_name = wizard.group_id.name
            elif wizard.device_id:
                wizard.target_name = wizard.device_id.name_by_user or wizard.device_id.name
            else:
                wizard.target_name = _('Unknown')

    @api.depends('entity_id', 'group_id', 'device_id', 'permission')
    def _compute_entities(self):
        """The entities the users will see, and those they can control (the rules of the portal)"""
        for wizard in self:
            entities = wizard.entity_id or wizard.group_id.entity_ids or wizard.device_id.entity_ids
            controllable = entities.filtered(lambda entity: (
                wizard.permission == 'control'
                and CONTROL_SERVICES.get(entity.domain)
                and entity.domain not in PORTAL_DENIED_DOMAINS
                and not (wizard.device_id and entity._is_view_only_in_device_share())))
            wizard.controllable_entity_ids = controllable
            wizard.view_only_entity_ids = entities - controllable

    @api.depends('entity_id', 'group_id', 'device_id')
    def _compute_existing_shares(self):
        """Compute existing share records for the entity/group/device."""
        for wizard in self:
            ShareModel = self.env['ha.entity.share']
            if wizard.entity_id:
                shares = ShareModel.search([('entity_id', '=', wizard.entity_id.id)])
            elif wizard.group_id:
                shares = ShareModel.search([('group_id', '=', wizard.group_id.id)])
            elif wizard.device_id:
                shares = ShareModel.search([('device_id', '=', wizard.device_id.id)])
            else:
                shares = ShareModel.browse()

            wizard.existing_share_count = len(shares)
            if shares:
                user_names = shares.mapped('user_id.name')
                wizard.existing_share_users = ', '.join(user_names[:5])
                if len(user_names) > 5:
                    wizard.existing_share_users += _(' (and %d more)') % (len(user_names) - 5)
            else:
                wizard.existing_share_users = ''

    @api.depends('user_ids')
    def _compute_user_types_display(self):
        """Compute display string showing count of internal vs portal users."""
        for wizard in self:
            if not wizard.user_ids:
                wizard.user_types_display = ''
                continue

            # In Odoo, share=True indicates portal/public users, share=False indicates internal users
            internal_users = wizard.user_ids.filtered(lambda u: not u.share)
            portal_users = wizard.user_ids.filtered(lambda u: u.share)

            parts = []
            if internal_users:
                parts.append(_('%d internal') % len(internal_users))
            if portal_users:
                parts.append(_('%d portal') % len(portal_users))

            wizard.user_types_display = ', '.join(parts) if parts else ''

    @api.model
    def default_get(self, fields_list):
        """
        Populate entity_id, group_id, or device_id from context.

        Context keys:
        - default_entity_id: Entity ID to share
        - default_group_id: Entity Group ID to share
        - default_device_id: Device ID to share
        - active_model: Model name of the active record
        - active_id: ID of the active record

        Example: using following context:
        {
            'type': 'ir.actions.act_window',
            'name': _('Share Entity'),
            'res_model': 'ha.entity.share.wizard',
            'view_mode': 'form',
            'target': 'new',
            'context': {
                'default_entity_id': self.id,
            },
        }
        """
        res = super().default_get(fields_list)
        context = self.env.context

        # Check context for explicit defaults
        if context.get('default_entity_id'):
            res['entity_id'] = context['default_entity_id']
        elif context.get('default_group_id'):
            res['group_id'] = context['default_group_id']
        elif context.get('default_device_id'):
            res['device_id'] = context['default_device_id']
        # Fallback to active_model/active_id
        elif context.get('active_model') and context.get('active_id'):
            active_model = context['active_model']
            active_id = context['active_id']
            if active_model == 'ha.entity':
                res['entity_id'] = active_id
            elif active_model == 'ha.entity.group':
                res['group_id'] = active_id
            elif active_model == 'ha.device':
                res['device_id'] = active_id

        return res

    # 'permission' always has a value at create time (default 'view'), so the
    # check also runs when no target field is in the create values at all.
    # Without it a wizard with no target was accepted and action_share()
    # searched [('device_id', '=', False)], i.e. it rewrote the permission
    # and expiry of an arbitrary existing share of each selected user.
    @api.constrains('entity_id', 'group_id', 'device_id', 'permission')
    def _check_entity_group_or_device(self):
        """Ensure exactly one of entity_id, group_id, or device_id is set."""
        for wizard in self:
            set_count = sum([
                bool(wizard.entity_id),
                bool(wizard.group_id),
                bool(wizard.device_id)
            ])
            if set_count > 1:
                raise ValidationError(
                    _('Cannot share multiple targets at once. '
                      'Please select only one: entity, group, or device.')
                )
            if set_count == 0:
                raise ValidationError(
                    _('Please specify an entity, entity group, or device to share.')
                )

    @api.constrains('user_ids')
    def _check_users_selected(self):
        """Ensure at least one user is selected."""
        for wizard in self:
            if not wizard.user_ids:
                raise ValidationError(_('Please select at least one user to share with.'))

    def action_share(self):
        """
        Create share records for each selected user.

        Returns:
            dict: Action to display notification with results
        """
        self.ensure_one()

        if not self.user_ids:
            raise UserError(_('Please select at least one user to share with.'))
        # Re-check the target here as well (the record may predate the
        # constraint fix): never fall through to a device_id=False search.
        self._check_entity_group_or_device()

        ShareModel = self.env['ha.entity.share']
        created_count = 0
        skipped_count = 0
        skipped_users = []

        for user in self.user_ids:
            # Check for existing share
            domain = [('user_id', '=', user.id)]
            if self.entity_id:
                domain.append(('entity_id', '=', self.entity_id.id))
            elif self.group_id:
                domain.append(('group_id', '=', self.group_id.id))
            else:
                domain.append(('device_id', '=', self.device_id.id))

            existing = ShareModel.search(domain, limit=1)
            if existing:
                # Update existing share instead of creating duplicate
                existing.write({
                    'permission': self.permission,
                    'expiry_date': self.expiry_date,
                    'notification_sent': False,  # Reset notification flag
                })
                skipped_count += 1
                skipped_users.append(user.name)
                _logger.info(
                    f"Updated existing share for user {user.name}: "
                    f"permission={self.permission}, expiry={self.expiry_date}"
                )
            else:
                # Create new share record
                vals = {
                    'user_id': user.id,
                    'permission': self.permission,
                    'expiry_date': self.expiry_date,
                }
                if self.entity_id:
                    vals['entity_id'] = self.entity_id.id
                    target_type = 'entity'
                elif self.group_id:
                    vals['group_id'] = self.group_id.id
                    target_type = 'group'
                else:
                    vals['device_id'] = self.device_id.id
                    target_type = 'device'

                ShareModel.create(vals)
                created_count += 1
                _logger.info(
                    f"Created share for user {user.name}: "
                    f"target={target_type}, "
                    f"permission={self.permission}, expiry={self.expiry_date}"
                )

        # Prepare result message
        target_name = self.target_name
        if created_count > 0 and skipped_count > 0:
            message = _(
                'Shared "%(target)s" with %(created)d user(s).\n'
                'Updated %(skipped)d existing share(s): %(users)s'
            ) % {
                'target': target_name,
                'created': created_count,
                'skipped': skipped_count,
                'users': ', '.join(skipped_users),
            }
            msg_type = 'success'
        elif created_count > 0:
            message = _('Successfully shared "%(target)s" with %(count)d user(s).') % {
                'target': target_name,
                'count': created_count,
            }
            msg_type = 'success'
        else:
            message = _(
                'All selected users already have access to "%(target)s". '
                'Updated %(count)d existing share(s).'
            ) % {
                'target': target_name,
                'count': skipped_count,
            }
            msg_type = 'info'

        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': _('Share Complete'),
                'message': message,
                'type': msg_type,
                'sticky': False,
            }
        }

    def action_cancel(self):
        """Close the wizard without sharing."""
        return {'type': 'ir.actions.act_window_close'}
