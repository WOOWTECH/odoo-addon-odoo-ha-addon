# -*- coding: utf-8 -*-
"""
Portal Controller for Entity and Entity Group user-based access.

This controller provides user-authenticated endpoints for viewing shared entities
and entity groups via ha.entity.share records. It inherits from CustomerPortal
to use native Odoo 18 portal patterns (sort, filter, pagination, breadcrumbs).

Security:
- Routes use auth='user' requiring Odoo login
- Access checked via ha.entity.share records
- Field whitelists prevent exposure of sensitive data
- sudo() is used only for reading, never for writing
- Expired shares are treated as no access (403)
"""
from collections import OrderedDict

from odoo import http, _
from odoo.http import request
from odoo.addons.portal.controllers.portal import CustomerPortal, pager as portal_pager
from odoo.osv.expression import AND, OR
from odoo.addons.odoo_ha_addon.models.common.attribute_policy import (
    SENSITIVE_ATTRIBUTE_KEYS,
    sanitize_attributes,
)
from odoo.addons.odoo_ha_addon.models.common.service_policy import (
    CONTROL_SERVICES,
    ENTITY_REFERENCE_KEYS,
    ServicePolicyError,
    check_portal_domain_service,
    sanitize_service_params,
)
from odoo.addons.odoo_ha_addon.models.common.utils import utc_isoformat
import logging

_logger = logging.getLogger(__name__)

# Field whitelist for portal entity access
# Only these fields will be exposed to public viewers
PORTAL_ENTITY_FIELDS = [
    'id',
    'name',
    'entity_id',
    'entity_state',
    'last_changed',
    'area_id',
    'display_area_id',
    'device_id',
    'domain',
    'attributes',
]

# Attribute keys that should be stripped from portal responses.
# The policy lives in models/common/attribute_policy.py so the realtime bus
# applies the same rules to share-only recipients.
PORTAL_SENSITIVE_ATTRIBUTE_KEYS = SENSITIVE_ATTRIBUTE_KEYS


def _sanitize_portal_attributes(attributes):
    """Strip sensitive keys from HA entity attributes for portal display."""
    return sanitize_attributes(attributes)


# Field whitelist for portal entity group access
PORTAL_GROUP_FIELDS = [
    'id',
    'name',
    'description',
    'entity_ids',
    'entity_count',
]

# Services whitelist using HA call_service naming convention (shared policy)
PORTAL_CONTROL_SERVICES = CONTROL_SERVICES


class HAPortalController(CustomerPortal):
    """
    Controller for portal access to entities and entity groups.

    Inherits CustomerPortal to use native Odoo 18 portal patterns
    (sort, filter, pagination, breadcrumbs).
    All routes use auth='user' requiring Odoo login.
    Access is controlled via ha.entity.share records.
    """

    # ========================================
    # CustomerPortal Integration
    # ========================================

    def _prepare_home_portal_values(self, counters):
        values = super()._prepare_home_portal_values(counters)
        if 'ha_share_count' in counters:
            values['ha_share_count'] = request.env['ha.entity.share'].sudo().search_count([
                ('user_id', '=', request.env.user.id),
                *request.env['ha.entity.share']._active_share_domain(),
            ])
        return values

    # ========================================
    # Access Control Helpers
    # ========================================

    def _check_entity_share_access(self, entity_id, user_id, required_permission='view'):
        """
        Check if user has access to entity via a share of the entity itself, of
        a group that contains it or of its device. The pages of a shared group
        and of a shared device show their entities, with controls when the
        share allows it, so those shares count here as well. A share of the
        device does not allow to control all of them.

        Args:
            entity_id: ha.entity record ID
            user_id: res.users record ID
            required_permission: 'view' or 'control'

        Returns:
            ha.entity.share record if access granted, False otherwise
        """
        groups = request.env['ha.entity.group'].sudo().search([
            ('entity_ids', 'in', [entity_id])
        ])
        entity = request.env['ha.entity'].sudo().browse(entity_id).exists()
        device = entity.device_id
        if required_permission == 'control' and entity and entity._is_view_only_in_device_share():
            device = device.browse()
        return self._find_share(OR([
            [('entity_id', '=', entity_id)],
            [('group_id', 'in', groups.ids)],
            [('device_id', 'in', device.ids)],
        ]), user_id, required_permission)

    def _find_share(self, target_domain, user_id, required_permission):
        """The valid share of this user on the target with the highest permission, or False"""
        shares = request.env['ha.entity.share'].sudo().search(AND([
            target_domain,
            [('user_id', '=', user_id)],
            request.env['ha.entity.share']._active_share_domain(),
        ]))
        control = shares.filtered(lambda share: share.permission == 'control')
        return (control if required_permission == 'control' else control or shares)[:1] or False

    def _check_group_share_access(self, group_id, user_id, required_permission='view'):
        """
        Check if user has access to entity group via ha.entity.share.

        Args:
            group_id: ha.entity.group record ID
            user_id: res.users record ID
            required_permission: 'view' or 'control'

        Returns:
            ha.entity.share record if access granted, False otherwise
        """
        return self._find_share([('group_id', '=', group_id)], user_id, required_permission)

    def _check_device_share_access(self, device_id, user_id, required_permission='view'):
        """
        Check if user has access to device via ha.entity.share.

        Args:
            device_id: ha.device record ID
            user_id: res.users record ID
            required_permission: 'view' or 'control'

        Returns:
            ha.entity.share record if access granted, False otherwise
        """
        return self._find_share([('device_id', '=', device_id)], user_id, required_permission)

    # ========================================
    # Data Extraction Helpers
    # ========================================

    def _get_safe_entity_data(self, entity):
        """Extract whitelisted fields from an entity record."""
        data = entity.read(PORTAL_ENTITY_FIELDS)[0]
        if data.get('area_id') and isinstance(data['area_id'], tuple):
            data['area_id'] = {
                'id': data['area_id'][0],
                'name': data['area_id'][1],
            }
        if data.get('display_area_id') and isinstance(data['display_area_id'], tuple):
            data['display_area_id'] = {
                'id': data['display_area_id'][0],
                'name': data['display_area_id'][1],
            }
        if data.get('device_id') and isinstance(data['device_id'], tuple):
            data['device_id'] = {
                'id': data['device_id'][0],
                'name': data['device_id'][1],
            }
        data['last_changed'] = utc_isoformat(data.get('last_changed'))
        data['attributes'] = _sanitize_portal_attributes(data.get('attributes'))
        return data

    def _get_safe_group_data(self, group):
        """Extract whitelisted fields from an entity group record."""
        data = group.read(PORTAL_GROUP_FIELDS)[0]
        if data.get('entity_ids'):
            entities = request.env['ha.entity'].sudo().browse(data['entity_ids'])
            data['entities'] = [{
                'id': e.id,
                'name': e.name,
                'entity_id': e.entity_id,
                'entity_state': e.entity_state,
                'domain': e.domain,
            } for e in entities]
            del data['entity_ids']
        return data

    # ========================================
    # Share Query Helpers
    # ========================================

    def _get_user_shares(self, user_id):
        """Get all valid (non-expired) shares for a user."""
        return request.env['ha.entity.share'].sudo().search([
            ('user_id', '=', user_id),
            *request.env['ha.entity.share']._active_share_domain(),
        ])

    def _get_user_share_count(self, user_id):
        """Get the count of valid shares for a user."""
        return request.env['ha.entity.share'].sudo().search_count([
            ('user_id', '=', user_id),
            *request.env['ha.entity.share']._active_share_domain(),
        ])

    def _get_user_instances_with_shares(self, user_id):
        """Get all HA instances that have shares for the user."""
        shares = self._get_user_shares(user_id)
        instance_data = {}

        for share in shares:
            instance = share.ha_instance_id
            if not instance:
                continue

            if instance.id not in instance_data:
                instance_data[instance.id] = {
                    'instance': instance,
                    'entity_shares': [],
                    'group_shares': [],
                    'device_shares': [],
                    'total_count': 0,
                }

            if share.entity_id:
                instance_data[instance.id]['entity_shares'].append(share)
            elif share.group_id:
                instance_data[instance.id]['group_shares'].append(share)
            elif share.device_id:
                instance_data[instance.id]['device_shares'].append(share)
            instance_data[instance.id]['total_count'] += 1

        return instance_data

    # ========================================
    # Hub Page: /my/ha
    # ========================================

    @http.route(
        '/my/ha',
        type='http',
        auth='user',
        website=True,
        sitemap=False
    )
    def portal_my_ha(self, **kw):
        """Portal page showing all HA instances with shares for the current user."""
        user = request.env.user
        instance_data = self._get_user_instances_with_shares(user.id)

        instances_with_counts = []
        for data in instance_data.values():
            instances_with_counts.append({
                'instance': data['instance'],
                'entity_count': len(data['entity_shares']),
                'group_count': len(data['group_shares']),
                'device_count': len(data['device_shares']),
                'total_count': data['total_count'],
            })

        instances_with_counts.sort(key=lambda x: x['instance'].name)

        return request.render('odoo_ha_addon.portal_my_ha', {
            'instances': instances_with_counts,
            'page_name': 'portal_my_ha',
        })

    # ========================================
    # Instance Detail Page: /my/ha/<instance_id>
    # ========================================

    def _get_entity_searchbar_sortings(self):
        return OrderedDict([
            ('name_asc', {'label': _('Name (A-Z)'), 'order': 'name asc'}),
            ('name_desc', {'label': _('Name (Z-A)'), 'order': 'name desc'}),
            ('last_changed', {'label': _('Recently Changed'), 'order': 'last_changed desc'}),
            ('domain', {'label': _('Domain'), 'order': 'domain asc, name asc'}),
        ])

    def _get_entity_searchbar_filters(self, entity_shares):
        """Build dynamic filter options based on user's actual entity domains."""
        entities = entity_shares.mapped('entity_id')
        domains = sorted(set(d for d in entities.mapped('domain') if d))
        searchbar_filters = OrderedDict([
            ('all', {'label': _('All'), 'domain': []}),
        ])
        for d in domains:
            searchbar_filters[d] = {
                'label': d.capitalize(),
                'domain': [('domain', '=', d)],
            }
        return searchbar_filters

    def _get_group_searchbar_sortings(self):
        return OrderedDict([
            ('name_asc', {'label': _('Name (A-Z)'), 'order': 'name asc'}),
            ('name_desc', {'label': _('Name (Z-A)'), 'order': 'name desc'}),
            ('entity_count', {'label': _('Entity Count'), 'order': 'entity_count desc'}),
        ])

    def _get_device_searchbar_sortings(self):
        return OrderedDict([
            ('name_asc', {'label': _('Name (A-Z)'), 'order': 'name asc'}),
            ('name_desc', {'label': _('Name (Z-A)'), 'order': 'name desc'}),
            ('manufacturer', {'label': _('Manufacturer'), 'order': 'manufacturer asc, name asc'}),
        ])

    def _get_device_searchbar_filters(self, device_shares):
        """Build dynamic filter options based on user's actual device manufacturers."""
        devices = device_shares.mapped('device_id')
        manufacturers = sorted(set(m for m in devices.mapped('manufacturer') if m))
        searchbar_filters = OrderedDict([
            ('all', {'label': _('All'), 'domain': []}),
        ])
        for m in manufacturers:
            searchbar_filters[m] = {
                'label': m,
                'domain': [('manufacturer', '=', m)],
            }
        return searchbar_filters

    @http.route([
        '/my/ha/<int:instance_id>',
        '/my/ha/<int:instance_id>/page/<int:page>',
    ],
        type='http',
        auth='user',
        website=True,
        sitemap=False
    )
    def portal_my_ha_instance(self, instance_id, tab='entities', page=1,
                              sortby=None, filterby=None, **kw):
        """
        Portal page showing entities, groups and devices shared from a specific
        HA instance with sort/filter/pagination per tab.
        """
        user = request.env.user
        page = int(page)
        step = 20

        # Check if instance exists
        instance = request.env['ha.instance'].sudo().browse(instance_id)
        if not instance.exists():
            _logger.warning(f"Portal /my/ha access for non-existent instance: {instance_id}")
            return request.render('odoo_ha_addon.portal_error_404', status=404)

        # Get shares for this instance
        entity_shares = request.env['ha.entity.share'].sudo().search([
            ('user_id', '=', user.id),
            ('entity_id', '!=', False),
            ('entity_id.ha_instance_id', '=', instance_id),
            *request.env['ha.entity.share']._active_share_domain(),
        ])
        group_shares = request.env['ha.entity.share'].sudo().search([
            ('user_id', '=', user.id),
            ('group_id', '!=', False),
            ('group_id.ha_instance_id', '=', instance_id),
            *request.env['ha.entity.share']._active_share_domain(),
        ])
        device_shares = request.env['ha.entity.share'].sudo().search([
            ('user_id', '=', user.id),
            ('device_id', '!=', False),
            ('device_id.ha_instance_id', '=', instance_id),
            *request.env['ha.entity.share']._active_share_domain(),
        ])

        if not entity_shares and not group_shares and not device_shares:
            _logger.warning(f"Portal /my/ha/{instance_id} access denied: user {user.id} has no shares")
            return request.render('odoo_ha_addon.portal_error_403', status=403)

        # Build searchbar config based on active tab
        url = f'/my/ha/{instance_id}'
        url_args = {'tab': tab}

        if tab == 'entities':
            searchbar_sortings = self._get_entity_searchbar_sortings()
            searchbar_filters = self._get_entity_searchbar_filters(entity_shares)

            if not sortby or sortby not in searchbar_sortings:
                sortby = 'name_asc'
            if not filterby or filterby not in searchbar_filters:
                filterby = 'all'

            order = searchbar_sortings[sortby]['order']
            entity_ids = entity_shares.mapped('entity_id').ids
            base_domain = [('id', 'in', entity_ids)]
            domain = AND([base_domain, searchbar_filters[filterby]['domain']])

            Entity = request.env['ha.entity'].sudo()
            entity_count = Entity.search_count(domain)
            pager = portal_pager(
                url=url,
                url_args={**url_args, 'sortby': sortby, 'filterby': filterby},
                total=entity_count,
                page=page,
                step=step,
            )
            entities = Entity.search(domain, order=order, limit=step, offset=pager['offset'])

            values = {
                'instance': instance,
                'entities': entities,
                'entity_count': entity_count,
                'group_count': len(group_shares),
                'device_count': len(device_shares),
                'pager': pager,
                'searchbar_sortings': searchbar_sortings,
                'sortby': sortby,
                'searchbar_filters': searchbar_filters,
                'filterby': filterby,
                'default_url': url,
                'active_tab': tab,
                'page_name': 'portal_my_ha_instance',
                'sanitize_attrs': _sanitize_portal_attributes,
            }

        elif tab == 'groups':
            searchbar_sortings = self._get_group_searchbar_sortings()
            searchbar_filters = OrderedDict([
                ('all', {'label': _('All'), 'domain': []}),
            ])

            if not sortby or sortby not in searchbar_sortings:
                sortby = 'name_asc'
            filterby = 'all'

            order = searchbar_sortings[sortby]['order']
            group_ids = group_shares.mapped('group_id').ids
            domain = [('id', 'in', group_ids)]

            Group = request.env['ha.entity.group'].sudo()
            group_count = Group.search_count(domain)
            pager = portal_pager(
                url=url,
                url_args={**url_args, 'sortby': sortby},
                total=group_count,
                page=page,
                step=step,
            )
            groups = Group.search(domain, order=order, limit=step, offset=pager['offset'])

            values = {
                'instance': instance,
                'groups': groups,
                'entity_count': len(entity_shares),
                'group_count': group_count,
                'device_count': len(device_shares),
                'pager': pager,
                'searchbar_sortings': searchbar_sortings,
                'sortby': sortby,
                'searchbar_filters': searchbar_filters,
                'filterby': filterby,
                'default_url': url,
                'active_tab': tab,
                'page_name': 'portal_my_ha_instance',
                'sanitize_attrs': _sanitize_portal_attributes,
            }

        elif tab == 'devices':
            searchbar_sortings = self._get_device_searchbar_sortings()
            searchbar_filters = self._get_device_searchbar_filters(device_shares)

            if not sortby or sortby not in searchbar_sortings:
                sortby = 'name_asc'
            if not filterby or filterby not in searchbar_filters:
                filterby = 'all'

            order = searchbar_sortings[sortby]['order']
            device_ids = device_shares.mapped('device_id').ids
            base_domain = [('id', 'in', device_ids)]
            domain = AND([base_domain, searchbar_filters[filterby]['domain']])

            Device = request.env['ha.device'].sudo()
            device_count = Device.search_count(domain)
            pager = portal_pager(
                url=url,
                url_args={**url_args, 'sortby': sortby, 'filterby': filterby},
                total=device_count,
                page=page,
                step=step,
            )
            devices = Device.search(domain, order=order, limit=step, offset=pager['offset'])

            values = {
                'instance': instance,
                'devices': devices,
                'entity_count': len(entity_shares),
                'group_count': len(group_shares),
                'device_count': device_count,
                'pager': pager,
                'searchbar_sortings': searchbar_sortings,
                'sortby': sortby,
                'searchbar_filters': searchbar_filters,
                'filterby': filterby,
                'default_url': url,
                'active_tab': tab,
                'page_name': 'portal_my_ha_instance',
                'sanitize_attrs': _sanitize_portal_attributes,
            }

        else:
            # Invalid tab, default to entities
            return request.redirect(f'/my/ha/{instance_id}?tab=entities')

        _logger.info(
            f"Portal /my/ha/{instance_id} access granted for user {user.login}: "
            f"tab={tab}"
        )

        return request.render('odoo_ha_addon.portal_my_ha_instance', values)

    # ========================================
    # Entity Detail: /my/ha/<instance_id>/entity/<entity_id>
    # ========================================

    @http.route(
        '/my/ha/<int:instance_id>/entity/<int:entity_id>',
        type='http',
        auth='user',
        website=True,
        sitemap=False
    )
    def portal_entity(self, instance_id, entity_id, **kw):
        """Render the portal view for a shared entity."""
        user = request.env.user
        entity = request.env['ha.entity'].sudo().browse(entity_id)

        if not entity.exists():
            _logger.warning(f"Portal access attempt for non-existent entity: {entity_id}")
            return request.render('odoo_ha_addon.portal_error_404', status=404)

        share = self._check_entity_share_access(entity_id, user.id)
        if not share:
            _logger.warning(f"Portal access denied for entity {entity_id}: user {user.id} has no share")
            return request.render('odoo_ha_addon.portal_error_403', status=403)

        _logger.info(f"Portal access granted for entity: {entity.entity_id} (user: {user.login})")

        # The share that allows to view it may be one of the device that does not allow to control it
        can_control = bool(self._check_entity_share_access(entity_id, user.id, required_permission='control'))
        controllable_domains = list(PORTAL_CONTROL_SERVICES.keys()) if can_control else []

        entity._portal_ensure_token()

        # Prev/Next navigation within this instance's shared entities
        entity_shares = request.env['ha.entity.share'].sudo().search([
            ('user_id', '=', user.id),
            ('entity_id', '!=', False),
            ('entity_id.ha_instance_id', '=', instance_id),
            *request.env['ha.entity.share']._active_share_domain(),
        ])
        all_entity_ids = entity_shares.mapped('entity_id').sorted(
            key=lambda e: e.name or ''
        ).ids
        idx = all_entity_ids.index(entity.id) if entity.id in all_entity_ids else -1
        prev_record = (
            f'/my/ha/{instance_id}/entity/{all_entity_ids[idx - 1]}'
            if idx > 0 else None
        )
        next_record = (
            f'/my/ha/{instance_id}/entity/{all_entity_ids[idx + 1]}'
            if 0 <= idx < len(all_entity_ids) - 1 else None
        )

        return request.render('odoo_ha_addon.portal_entity_detail', {
            'entity': entity,
            'instance': entity.ha_instance_id,
            'permission': 'control' if can_control else 'view',
            'page_name': 'portal_entity',
            'controllable_domains': controllable_domains,
            'token': entity.access_token,
            'sanitize_attrs': _sanitize_portal_attributes,
            'prev_record': prev_record,
            'next_record': next_record,
        })

    @http.route(
        '/my/ha/<int:instance_id>/entity/<int:entity_id>/state',
        type='json',
        auth='user',
    )
    def portal_entity_state(self, instance_id, entity_id, **kw):
        """JSON polling endpoint for entity state updates."""
        user = request.env.user
        share = self._check_entity_share_access(entity_id, user.id)

        if not share:
            _logger.warning(f"Portal state access denied for entity {entity_id}: user {user.id}")
            return {
                'success': False,
                'error': _('Access denied'),
                'error_code': 'access_denied'
            }

        entity = request.env['ha.entity'].sudo().browse(entity_id)
        if not entity.exists():
            return {
                'success': False,
                'error': _('Entity not found'),
                'error_code': 'not_found'
            }

        return {
            'success': True,
            'data': self._get_safe_entity_data(entity),
            'freshness': entity.ha_instance_id.get_data_freshness(),
        }

    # ========================================
    # Unified Portal Control API (call-service style)
    # ========================================

    @http.route(
        '/my/ha/<int:instance_id>/entity/<int:entity_id>/service',
        type='json',
        auth='user',
    )
    def portal_call_service(self, instance_id, entity_id,
                            domain=None, service=None, service_data=None, **kw):
        """
        Unified Portal control endpoint using HA call_service style API.

        This endpoint provides a single entry point for all entity controls,
        similar to Home Assistant's call_service API. Requires 'control'
        permission in the share record.
        """
        user = request.env.user

        if not domain or not service or service_data is None:
            return {
                'success': False,
                'error': _('Missing required parameters (domain, service, service_data)'),
                'error_code': 'missing_params'
            }

        # Use entity_id from URL, ignore service_data.entity_id
        entity = request.env['ha.entity'].sudo().browse(entity_id)
        if not entity.exists():
            _logger.warning(f"Portal call-service for non-existent entity: {entity_id}")
            return {
                'success': False,
                'error': _('Entity not found'),
                'error_code': 'not_found'
            }

        share = self._check_entity_share_access(entity_id, user.id, required_permission='control')
        if not share:
            _logger.warning(f"Portal call-service denied for entity {entity_id}: user {user.id} lacks control permission")
            return {
                'success': False,
                'error': _('Control permission required'),
                'error_code': 'access_denied'
            }

        if entity.ha_instance_id.id != instance_id:
            # URL instance must match the entity's instance
            _logger.warning(
                "Portal call-service denied: entity %s does not belong to instance %s",
                entity_id, instance_id)
            return {
                'success': False,
                'error': _('Entity not found'),
                'error_code': 'not_found'
            }

        # The service domain must be the entity's own domain: a share on a
        # light must not allow lock.unlock / cover.open_cover etc.
        if domain != entity.domain:
            _logger.warning(
                "Portal call-service denied: domain '%s' does not match entity domain '%s'",
                domain, entity.domain)
            return {
                'success': False,
                'error': _('Domain not allowed: %s') % domain,
                'error_code': 'domain_denied'
            }

        try:
            check_portal_domain_service(domain, service)
            # Target selectors (area_id, device_id, floor_id, label_id,
            # target) and unknown keys are dropped; numbers must be finite.
            ha_params = sanitize_service_params(domain, service_data)
        except ServicePolicyError as e:
            _logger.warning("Portal call-service denied for entity %s: %s", entity_id, e)
            messages = {
                'domain_denied': _('Domain not allowed: %s') % domain,
                'service_denied': _('Service not allowed for this domain: %s.%s') % (domain, service),
            }
            return {
                'success': False,
                'error': messages.get(e.code, _('Invalid service parameters')),
                'error_code': e.code,
            }

        # Parameters referencing another entity (e.g. tts.speak
        # media_player_entity_id) need their own control share.
        for ref_key in ENTITY_REFERENCE_KEYS.intersection(ha_params):
            ref_value = ha_params[ref_key]
            ref_ids = ref_value if isinstance(ref_value, list) else [ref_value]
            ref_entities = request.env['ha.entity'].sudo().search([
                ('entity_id', 'in', [str(v) for v in ref_ids]),
                ('ha_instance_id', '=', entity.ha_instance_id.id),
            ])
            if len(ref_entities) != len(set(ref_ids)) or not all(
                    self._check_entity_share_access(ref.id, user.id, required_permission='control')
                    for ref in ref_entities):
                return {
                    'success': False,
                    'error': _('Control permission required'),
                    'error_code': 'access_denied'
                }

        try:
            from odoo.addons.odoo_ha_addon.models.common.websocket_client import get_websocket_client

            ha_instance_id = entity.ha_instance_id.id if entity.ha_instance_id else None
            if not ha_instance_id:
                return {
                    'success': False,
                    'error': _('Entity has no associated HA instance'),
                    'error_code': 'no_instance'
                }

            ha_service_data = dict(ha_params, entity_id=entity.entity_id)

            client = get_websocket_client(request.env, instance_id=ha_instance_id)
            result = client.call_websocket_api(
                message_type='call_service',
                payload={
                    'domain': domain,
                    'service': service,
                    'service_data': ha_service_data
                },
                timeout=10
            )

            if result.get('success'):
                _logger.info(f"Portal call-service success: {domain}.{service} on {entity.entity_id} (user: {user.login})")
                return {
                    'success': True,
                    'state': entity.entity_state,
                    'last_changed': utc_isoformat(entity.last_changed),
                    'data': self._get_safe_entity_data(entity)
                }
            else:
                # The reason is in the server log (websocket_client), never on the portal page
                _logger.error(f"Portal call-service failed: {domain}.{service} on {entity.entity_id}: {result.get('error_code')}")
                return {
                    'success': False,
                    'error': _('The device could not be controlled. Please try again later.'),
                    'error_code': 'call_failed'
                }

        except Exception as e:
            _logger.exception(f"Portal call-service error for entity {entity_id}: {e}")
            return {
                'success': False,
                'error': _('An unexpected error occurred. Please try again.'),
                'error_code': 'system_error'
            }

    # ========================================
    # Entity Group Detail: /my/ha/<instance_id>/group/<group_id>
    # ========================================

    @http.route(
        '/my/ha/<int:instance_id>/group/<int:group_id>',
        type='http',
        auth='user',
        website=True,
        sitemap=False
    )
    def portal_entity_group(self, instance_id, group_id, **kw):
        """Render the portal view for a shared entity group."""
        user = request.env.user
        group = request.env['ha.entity.group'].sudo().browse(group_id)

        if not group.exists():
            _logger.warning(f"Portal access attempt for non-existent group: {group_id}")
            return request.render('odoo_ha_addon.portal_error_404', status=404)

        share = self._check_group_share_access(group_id, user.id)
        if not share:
            _logger.warning(f"Portal access denied for group {group_id}: user {user.id} has no share")
            return request.render('odoo_ha_addon.portal_error_403', status=403)

        _logger.info(f"Portal access granted for entity group: {group.name} (user: {user.login})")

        controllable_domains = []
        if share.permission == 'control':
            controllable_domains = list(PORTAL_CONTROL_SERVICES.keys())

        group._portal_ensure_token()

        # Prev/Next navigation within this instance's shared groups
        group_shares = request.env['ha.entity.share'].sudo().search([
            ('user_id', '=', user.id),
            ('group_id', '!=', False),
            ('group_id.ha_instance_id', '=', instance_id),
            *request.env['ha.entity.share']._active_share_domain(),
        ])
        all_group_ids = group_shares.mapped('group_id').sorted(
            key=lambda g: g.name or ''
        ).ids
        idx = all_group_ids.index(group.id) if group.id in all_group_ids else -1
        prev_record = (
            f'/my/ha/{instance_id}/group/{all_group_ids[idx - 1]}'
            if idx > 0 else None
        )
        next_record = (
            f'/my/ha/{instance_id}/group/{all_group_ids[idx + 1]}'
            if 0 <= idx < len(all_group_ids) - 1 else None
        )

        return request.render('odoo_ha_addon.portal_group_detail', {
            'group': group,
            'instance': group.ha_instance_id,
            'permission': share.permission,
            'page_name': 'portal_entity_group',
            'controllable_domains': controllable_domains,
            'token': group.access_token,
            'sanitize_attrs': _sanitize_portal_attributes,
            'prev_record': prev_record,
            'next_record': next_record,
        })

    @http.route(
        '/my/ha/<int:instance_id>/group/<int:group_id>/state',
        type='json',
        auth='user',
    )
    def portal_entity_group_state(self, instance_id, group_id, **kw):
        """JSON polling endpoint for entity group state updates."""
        user = request.env.user
        share = self._check_group_share_access(group_id, user.id)

        if not share:
            _logger.warning(f"Portal group state access denied for group {group_id}: user {user.id}")
            return {
                'success': False,
                'error': _('Access denied'),
                'error_code': 'access_denied'
            }

        group = request.env['ha.entity.group'].sudo().browse(group_id)
        if not group.exists():
            return {
                'success': False,
                'error': _('Group not found'),
                'error_code': 'not_found'
            }

        group_data = self._get_safe_group_data(group)

        entities_with_state = []
        if group.entity_ids:
            entities_data = group.entity_ids.read(PORTAL_ENTITY_FIELDS)
            for data in entities_data:
                if data.get('area_id') and isinstance(data['area_id'], tuple):
                    data['area_id'] = {
                        'id': data['area_id'][0],
                        'name': data['area_id'][1]
                    }
                data['last_changed'] = utc_isoformat(data.get('last_changed'))
                data['attributes'] = _sanitize_portal_attributes(data.get('attributes'))
                entities_with_state.append(data)
        group_data['entities'] = entities_with_state

        return {
            'success': True,
            'data': group_data,
            'freshness': group.ha_instance_id.get_data_freshness(),
        }

    # ========================================
    # Device Detail: /my/ha/<instance_id>/device/<device_id>
    # ========================================

    @http.route(
        '/my/ha/<int:instance_id>/device/<int:device_id>',
        type='http',
        auth='user',
        website=True,
        sitemap=False
    )
    def portal_device(self, instance_id, device_id, **kw):
        """Render the portal view for a shared device."""
        user = request.env.user
        device = request.env['ha.device'].sudo().browse(device_id)

        if not device.exists():
            _logger.warning(f"Portal access attempt for non-existent device: {device_id}")
            return request.render('odoo_ha_addon.portal_error_404', status=404)

        share = self._check_device_share_access(device_id, user.id)
        if not share:
            _logger.warning(f"Portal access denied for device {device_id}: user {user.id} has no share")
            return request.render('odoo_ha_addon.portal_error_403', status=403)

        _logger.info(f"Portal access granted for device: {device.name} (user: {user.login})")

        entities = device.entity_ids
        controllable_entities = entities.filtered(
            lambda entity: entity.domain in PORTAL_CONTROL_SERVICES
            and self._check_entity_share_access(entity.id, user.id, required_permission='control'))
        device._portal_ensure_token()

        # Prev/Next navigation within this instance's shared devices
        device_shares = request.env['ha.entity.share'].sudo().search([
            ('user_id', '=', user.id),
            ('device_id', '!=', False),
            ('device_id.ha_instance_id', '=', instance_id),
            *request.env['ha.entity.share']._active_share_domain(),
        ])
        all_device_ids = device_shares.mapped('device_id').sorted(
            key=lambda d: d.name or ''
        ).ids
        idx = all_device_ids.index(device.id) if device.id in all_device_ids else -1
        prev_record = (
            f'/my/ha/{instance_id}/device/{all_device_ids[idx - 1]}'
            if idx > 0 else None
        )
        next_record = (
            f'/my/ha/{instance_id}/device/{all_device_ids[idx + 1]}'
            if 0 <= idx < len(all_device_ids) - 1 else None
        )

        return request.render('odoo_ha_addon.portal_device_detail', {
            'device': device,
            'instance': device.ha_instance_id,
            'entities': entities,
            'controllable_entities': controllable_entities,
            'has_view_only_entities': share.permission == 'control' and any(
                entity._is_view_only_in_device_share() for entity in entities - controllable_entities),
            'permission': share.permission,
            'page_name': 'portal_device',
            'token': device.access_token,
            'sanitize_attrs': _sanitize_portal_attributes,
            'prev_record': prev_record,
            'next_record': next_record,
        })

    @http.route(
        '/my/ha/<int:instance_id>/device/<int:device_id>/state',
        type='json',
        auth='user',
    )
    def portal_device_state(self, instance_id, device_id, **kw):
        """JSON polling endpoint for device state updates."""
        user = request.env.user
        share = self._check_device_share_access(device_id, user.id)

        if not share:
            _logger.warning(f"Portal device state access denied for device {device_id}: user {user.id}")
            return {
                'success': False,
                'error': _('Access denied'),
                'error_code': 'access_denied'
            }

        device = request.env['ha.device'].sudo().browse(device_id)
        if not device.exists():
            return {
                'success': False,
                'error': _('Device not found'),
                'error_code': 'not_found'
            }

        device_data = {
            'id': device.id,
            'name': device.name_by_user or device.name,
            'manufacturer': device.manufacturer,
            'model': device.model,
            'area_id': {
                'id': device.area_id.id,
                'name': device.area_id.name,
            } if device.area_id else None,
        }

        entities_with_state = []
        for entity in device.entity_ids:
            entities_with_state.append(self._get_safe_entity_data(entity))
        device_data['entities'] = entities_with_state

        return {
            'success': True,
            'data': device_data,
        }

    # ========================================
    # Backward Compatibility Redirects (Stage 4)
    # Old routes redirect to new URL structure
    # ========================================

    @http.route(
        '/portal/entity/<int:entity_id>',
        type='http',
        auth='user',
        website=True,
        sitemap=False
    )
    def portal_entity_redirect(self, entity_id, **kw):
        """Redirect old /portal/entity/<id> to new /my/ha/<instance_id>/entity/<id>.

        Users without a valid (direct or group) share, and ids that do not
        exist, are both sent to their own /my/ha hub: the legacy URL never
        renders entity data and does not reveal whether the id exists.
        """
        user = request.env.user
        # Same rule as the canonical entity page (direct share or a share on
        # a group that contains the entity).
        share = self._check_entity_share_access(entity_id, user.id)
        entity = request.env['ha.entity'].sudo().browse(entity_id).exists()
        if share and entity and entity.ha_instance_id:
            return request.redirect(
                f'/my/ha/{entity.ha_instance_id.id}/entity/{entity_id}'
            )
        return request.redirect('/my/ha')

    @http.route(
        '/portal/entity/<int:entity_id>/state',
        type='json',
        auth='user',
    )
    def portal_entity_state_redirect(self, entity_id, **kw):
        """Backward-compatible JSON state endpoint for old URL."""
        user = request.env.user
        share = self._check_entity_share_access(entity_id, user.id)

        if not share:
            return {
                'success': False,
                'error': _('Access denied'),
                'error_code': 'access_denied'
            }

        entity = request.env['ha.entity'].sudo().browse(entity_id)
        if not entity.exists():
            return {
                'success': False,
                'error': _('Entity not found'),
                'error_code': 'not_found'
            }

        return {
            'success': True,
            'data': self._get_safe_entity_data(entity),
            'freshness': entity.ha_instance_id.get_data_freshness(),
        }

    @http.route(
        '/portal/call-service',
        type='json',
        auth='user',
    )
    def portal_call_service_legacy(self, domain=None, service=None, service_data=None, **kw):
        """Backward-compatible call-service endpoint for old URL."""
        user = request.env.user

        if not domain or not service or service_data is None:
            return {
                'success': False,
                'error': _('Missing required parameters (domain, service, service_data)'),
                'error_code': 'missing_params'
            }

        record_id = service_data.get('entity_id') if isinstance(service_data, dict) else None
        if not record_id:
            return {
                'success': False,
                'error': _('entity_id is required in service_data'),
                'error_code': 'missing_entity_id'
            }
        # The legacy API passes the ha.entity record id; anything else
        # (HA entity_id strings, lists, booleans) is rejected.
        if isinstance(record_id, bool) or not isinstance(record_id, int) or record_id <= 0:
            return {
                'success': False,
                'error': _('Entity not found'),
                'error_code': 'not_found'
            }

        entity = request.env['ha.entity'].sudo().browse(record_id)
        if not entity.exists():
            return {
                'success': False,
                'error': _('Entity not found'),
                'error_code': 'not_found'
            }

        instance_id = entity.ha_instance_id.id if entity.ha_instance_id else 0
        return self.portal_call_service(
            instance_id=instance_id,
            entity_id=record_id,
            domain=domain,
            service=service,
            service_data=service_data,
            **kw
        )

    @http.route(
        '/portal/entity_group/<int:group_id>',
        type='http',
        auth='user',
        website=True,
        sitemap=False
    )
    def portal_entity_group_redirect(self, group_id, **kw):
        """Redirect old /portal/entity_group/<id> to new /my/ha/<instance_id>/group/<id>."""
        user = request.env.user
        share = request.env['ha.entity.share'].sudo().search([
            ('user_id', '=', user.id),
            ('group_id', '=', group_id),
            *request.env['ha.entity.share']._active_share_domain(),
        ], limit=1)
        if share and share.group_id.ha_instance_id:
            return request.redirect(
                f'/my/ha/{share.group_id.ha_instance_id.id}/group/{group_id}'
            )
        return request.redirect('/my/ha')

    @http.route(
        '/portal/entity_group/<int:group_id>/state',
        type='json',
        auth='user',
    )
    def portal_entity_group_state_redirect(self, group_id, **kw):
        """Backward-compatible JSON state endpoint for old group URL."""
        user = request.env.user
        share = self._check_group_share_access(group_id, user.id)

        if not share:
            return {
                'success': False,
                'error': _('Access denied'),
                'error_code': 'access_denied'
            }

        group = request.env['ha.entity.group'].sudo().browse(group_id)
        if not group.exists():
            return {
                'success': False,
                'error': _('Group not found'),
                'error_code': 'not_found'
            }

        group_data = self._get_safe_group_data(group)
        entities_with_state = []
        if group.entity_ids:
            entities_data = group.entity_ids.read(PORTAL_ENTITY_FIELDS)
            for data in entities_data:
                if data.get('area_id') and isinstance(data['area_id'], tuple):
                    data['area_id'] = {
                        'id': data['area_id'][0],
                        'name': data['area_id'][1]
                    }
                data['last_changed'] = utc_isoformat(data.get('last_changed'))
                data['attributes'] = _sanitize_portal_attributes(data.get('attributes'))
                entities_with_state.append(data)
        group_data['entities'] = entities_with_state

        return {
            'success': True,
            'data': group_data,
            'freshness': group.ha_instance_id.get_data_freshness(),
        }

    @http.route(
        '/portal/device/<int:device_id>',
        type='http',
        auth='user',
        website=True,
        sitemap=False
    )
    def portal_device_redirect(self, device_id, **kw):
        """Redirect old /portal/device/<id> to new /my/ha/<instance_id>/device/<id>."""
        user = request.env.user
        share = request.env['ha.entity.share'].sudo().search([
            ('user_id', '=', user.id),
            ('device_id', '=', device_id),
            *request.env['ha.entity.share']._active_share_domain(),
        ], limit=1)
        if share and share.device_id.ha_instance_id:
            return request.redirect(
                f'/my/ha/{share.device_id.ha_instance_id.id}/device/{device_id}'
            )
        return request.redirect('/my/ha')

    @http.route(
        '/portal/device/<int:device_id>/state',
        type='json',
        auth='user',
    )
    def portal_device_state_redirect(self, device_id, **kw):
        """Backward-compatible JSON state endpoint for old device URL."""
        user = request.env.user
        share = self._check_device_share_access(device_id, user.id)

        if not share:
            return {
                'success': False,
                'error': _('Access denied'),
                'error_code': 'access_denied'
            }

        device = request.env['ha.device'].sudo().browse(device_id)
        if not device.exists():
            return {
                'success': False,
                'error': _('Device not found'),
                'error_code': 'not_found'
            }

        device_data = {
            'id': device.id,
            'name': device.name_by_user or device.name,
            'manufacturer': device.manufacturer,
            'model': device.model,
            'area_id': {
                'id': device.area_id.id,
                'name': device.area_id.name,
            } if device.area_id else None,
        }

        entities_with_state = []
        for entity in device.entity_ids:
            entities_with_state.append(self._get_safe_entity_data(entity))
        device_data['entities'] = entities_with_state

        return {
            'success': True,
            'data': device_data,
        }
