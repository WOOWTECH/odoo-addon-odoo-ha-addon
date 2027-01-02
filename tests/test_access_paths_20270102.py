# -*- coding: utf-8 -*-
# Part of odoo_ha_addon. See LICENSE file for full copyright and licensing details.
"""
Who reaches an entity, and what the answers contain.

- List, detail, history, realtime updates and control follow the same rule:
  without an explicit, active grant there is no access on any of them.
- Connection settings and portal tokens are for Home Assistant Managers only;
  every view still opens for everybody else who may open it.
- Exceptions and the answers of Home Assistant go to the log. The browser gets
  a plain sentence and a code.

Home Assistant is never contacted: the WebSocket client is mocked.
"""
import json
from datetime import timedelta
from unittest.mock import patch

from odoo import fields
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.modules.migration import load_script
from odoo.tests import TransactionCase, tagged
from odoo.tools import file_path

from odoo.addons.odoo_ha_addon.models.common import websocket_client, websocket_thread_manager
from odoo.addons.odoo_ha_addon.models.common.instance_helper import HAInstanceHelper
from odoo.addons.odoo_ha_addon.models.common.service_policy import ENTITY_CATEGORY_UNKNOWN

from .test_security_sweep_20261107 import PASSWORD, _ControllerCase, _HAFixtureMixin

PATHS = ('group', 'list', 'detail', 'history', 'bus', 'control')
URL_FIELDS = ('api_url', 'ws_url', 'last_api_url', 'ha_instance_uuid')
# What an exception or Home Assistant may say and a browser must not get
SECRET = 'boom /srv/odoo/secret.py http://internal.invalid:8123'


@tagged('post_install', '-at_install', 'ha_access')
class TestFivePaths(_ControllerCase):

    def setUp(self):
        super().setUp()
        self.env['ha.entity.history'].sudo().create({
            'entity_id': self.light_a.id, 'domain': 'light', 'entity_state': 'on',
            'last_changed': fields.Datetime.now(), 'last_updated': fields.Datetime.now(),
        })

    def _paths(self, user, entity=None, group=None):
        """{path: reachable} for an internal user, asked the way a client can ask (archived records too)"""
        entity = entity or self.light_a
        group = group or self.group_g
        env = self.env(user=user, context={'active_test': False})

        def found(model, domain):
            try:
                return bool(env[model].search_count(domain))
            except AccessError:
                return False

        def readable():
            self.env.invalidate_all()
            try:
                return bool(env['ha.entity'].browse(entity.id).read(['entity_state']))
            except AccessError:
                return False

        self.authenticate(user.login, PASSWORD)
        self.ws_calls.clear()
        control = self._rpc(
            '/odoo_ha_addon/call_service', domain=entity.domain, service='turn_on',
            service_data={'entity_id': entity.entity_id}, ha_instance_id=entity.ha_instance_id.id)
        self.assertEqual(bool(self._service_calls()), control['success'])
        return {
            'group': found('ha.entity.group', [('id', '=', group.id)]),
            'list': found('ha.entity', [('id', '=', entity.id)]),
            'detail': readable(),
            'history': found('ha.entity.history', [('entity_id', '=', entity.id)]),
            'bus': user in self.env['ha.realtime.update']._get_entity_recipients(
                entity.entity_id, entity.ha_instance_id.id),
            'control': control['success'],
        }

    def _assert_paths(self, user, expected, **kwargs):
        if isinstance(expected, bool):
            expected = dict.fromkeys(PATHS, expected)
        self.assertEqual(self._paths(user, **kwargs), expected)

    def test_member_reaches_all(self):
        self._assert_paths(self.ha_user, True)
        self._assert_paths(self.ha_user2, False)
        self._assert_paths(self.internal, False)
        self._assert_paths(self.manager, True)

    def test_group_archived(self):
        self.group_g.active = False
        self._assert_paths(self.ha_user, False)
        self.group_g.active = True
        self._assert_paths(self.ha_user, True)

    def test_member_removed(self):
        self.group_g.user_ids = [(4, self.ha_user2.id)]
        self._assert_paths(self.ha_user2, True)
        self.group_g.user_ids = [(3, self.ha_user.id)]
        self._assert_paths(self.ha_user, False)
        self._assert_paths(self.ha_user2, True)

    def test_last_member_removed(self):
        """An empty list of users grants nothing to anybody, managers excepted"""
        self.group_g.user_ids = [(5,)]
        for user in (self.ha_user, self.ha_user2, self.internal):
            self._assert_paths(user, False)
        self._assert_paths(self.manager, True)

    def test_entities_cleared(self):
        self.group_g.entity_ids = [(5,)]
        self._assert_paths(self.ha_user, dict(dict.fromkeys(PATHS, False), group=True))

    def test_entity_side_grant_applies_at_once(self):
        self._assert_paths(self.ha_user, dict(dict.fromkeys(PATHS, False), group=True), entity=self.switch_b)
        lamp = self.env['ha.entity'].sudo().create({
            'name': 'New Lamp', 'entity_id': 'light.sweep_new', 'domain': 'light', 'entity_state': 'off',
            'ha_instance_id': self.inst_a.id, 'group_ids': [(4, self.group_g.id)],
        })
        self._assert_paths(self.ha_user, dict(dict.fromkeys(PATHS, True), history=False), entity=lamp)

    def test_no_group(self):
        nobody = self._make_user('sweep_no_group', ['base.group_user', 'odoo_ha_addon.group_ha_user'])
        self._assert_paths(nobody, False)

    def test_entity_keeps_its_instance_while_grouped(self):
        """An entity cannot leave with the grants of its old instance"""
        with self.assertRaises(ValidationError):
            self.light_a.sudo().ha_instance_id = self.inst_b
        self._assert_paths(self.ha_user, True)

    def test_instance_archived(self):
        self.inst_a.sudo().active = False
        self._assert_paths(self.ha_user, False)
        self.assertNotIn(self.portal_share, self.env['ha.realtime.update']._get_entity_recipients(
            'light.sweep_a', self.inst_a.id))
        self.inst_a.sudo().active = True
        self._assert_paths(self.ha_user, True)

    # ---- shares -------------------------------------------------------

    def _portal_paths(self, user, entity=None):
        entity = entity or self.light_a
        base = '/my/ha/%s/entity/%s' % (entity.ha_instance_id.id, entity.id)
        self.authenticate(user.login, PASSWORD)
        self.ws_calls.clear()
        control = self._rpc(base + '/service', domain=entity.domain, service='turn_on', service_data={})
        self.assertEqual(bool(self._service_calls()), control['success'])
        return {
            'state': bool(self._rpc(base + '/state').get('success')),
            'bus': user in self.env['ha.realtime.update']._get_entity_recipients(
                entity.entity_id, entity.ha_instance_id.id),
            'control': control['success'],
        }

    def test_share_expired_or_revoked(self):
        everything, nothing = (dict.fromkeys(('state', 'bus', 'control'), value) for value in (True, False))
        self.assertEqual(self._portal_paths(self.portal_share), everything)
        self.share_portal.expiry_date = fields.Datetime.now() - timedelta(minutes=1)
        self.assertEqual(self._portal_paths(self.portal_share), nothing)
        self.share_portal.expiry_date = False
        self.assertEqual(self._portal_paths(self.portal_share), everything)
        self.share_portal.unlink()
        self.assertEqual(self._portal_paths(self.portal_share), nothing)
        self.assertEqual(self._portal_paths(self.portal_none), nothing)

    def test_device_share_covers_its_entities(self):
        """The page of a shared device shows its entities; their state and controls follow the same share"""
        self.assertEqual(self._portal_paths(self.portal_device), {'state': True, 'bus': True, 'control': False})
        self.share_device.permission = 'control'
        self.assertEqual(self._portal_paths(self.portal_device), {'state': True, 'bus': True, 'control': True})
        self.assertEqual(self._portal_paths(self.portal_device, self.script_c),
                         {'state': False, 'bus': False, 'control': False})

    def test_device_share_after_an_upgrade(self):
        """Until Home Assistant has told the categories, a share of the device allows no control"""
        self.share_device.permission = 'control'
        self.assertTrue(self._portal_paths(self.portal_device)['control'])
        migration = load_script(
            file_path('odoo_ha_addon/migrations/18.0.7.21/pre-migrate.py'), 'odoo_ha_addon_migration_18_0_7_21')
        self.assertEqual(migration.UNKNOWN, ENTITY_CATEGORY_UNKNOWN)
        self.env.flush_all()
        self.env.cr.execute("ALTER TABLE ha_entity DROP COLUMN entity_category")
        migration.migrate(self.env.cr, '18.0.7.12')
        self.env.invalidate_all()
        for entity in (self.light_a, self.switch_b):
            self.assertEqual(entity.sudo().entity_category, ENTITY_CATEGORY_UNKNOWN)
            self.assertEqual(self._portal_paths(self.portal_device, entity), {'state': True, 'bus': True, 'control': False})
        # Once more: what is known stays, and the mark is no default for new entities
        self.light_a.with_context(from_ha_sync=True).entity_category = False
        self.env.flush_all()
        migration.migrate(self.env.cr, '18.0.7.20')
        self.env.invalidate_all()
        self.assertTrue(self._portal_paths(self.portal_device)['control'])
        self.env.cr.execute("INSERT INTO ha_entity (entity_id, domain, ha_instance_id) VALUES ('light.raw', 'light', %s)"
                            " RETURNING entity_category", [self.inst_a.id])
        self.assertEqual(self.env.cr.fetchone(), (None,))
        # Other shares name what may be controlled
        self.assertEqual(self._portal_paths(self.portal_share), {'state': True, 'bus': True, 'control': True})

    def test_device_share_does_not_allow_sensitive_commands(self):
        """Locks, valves, buttons, updates and the settings of a device: to see, and to control when shared on their own"""
        Entity, Share = self.env['ha.entity'].sudo(), self.env['ha.entity.share'].sudo()
        entities = {domain: Entity.create({
            'name': f'Device {domain}', 'entity_id': f'{domain}.sweep_d', 'domain': domain, 'entity_state': 'unknown',
            'ha_instance_id': self.inst_a.id, 'device_id': self.device_d.id, 'entity_category': category,
        }) for domain, category in (
            ('lock', False), ('button', False), ('update', False), ('alarm_control_panel', False),
            ('valve', False), ('number', 'config'), ('sensor', 'diagnostic'), ('fan', False))}
        services = {'lock': ('unlock', {}), 'button': ('press', {}), 'update': ('install', {}),
                    'alarm_control_panel': ('alarm_disarm', {}), 'valve': ('open_valve', {}),
                    'number': ('set_value', {'value': 1}), 'fan': ('turn_on', {})}

        def call(domain):
            self.ws_calls.clear()
            service, data = services[domain]
            answer = self._rpc(f'/my/ha/{self.inst_a.id}/entity/{entities[domain].id}/service',
                               domain=domain, service=service, service_data=data)
            self.assertEqual(len(self._service_calls()), int(answer['success']), answer)
            return answer.get('error_code') or 'sent'

        def page(path):
            return self.url_open(f'/my/ha/{self.inst_a.id}/{path}').text

        self.share_device.permission = 'control'
        self.authenticate(self.portal_device.login, PASSWORD)
        denied = dict.fromkeys(
            ('lock', 'button', 'update', 'alarm_control_panel', 'valve', 'number'), 'access_denied')
        self.assertEqual({domain: call(domain) for domain in services}, {**denied, 'fan': 'sent'})
        text = page(f'device/{self.device_d.id}')
        for domain, entity in entities.items():
            with self.subTest(domain=domain):
                self.assertTrue(self._rpc(f'/my/ha/{self.inst_a.id}/entity/{entity.id}/state')['success'])
                self.assertIn(entity.name, text)
                has_controls = domain in ('fan', 'sensor')
                for html in (text, page(f'entity/{entity.id}')):
                    self.assertEqual(f'/entity/{entity.id}/service' in html, has_controls)
        self.assertIn('can only be viewed', text)

        # On its own, or in a group somebody has put together
        for domain in ('lock', 'valve'):
            Share.create({'entity_id': entities[domain].id, 'user_id': self.portal_device.id, 'permission': 'control'})
        group = self.env['ha.entity.group'].sudo().create({
            'name': 'Settings', 'ha_instance_id': self.inst_a.id, 'entity_ids': [(6, 0, entities['number'].ids)]})
        share = Share.create({'group_id': group.id, 'user_id': self.portal_device.id, 'permission': 'control'})
        self.assertEqual({domain: call(domain) for domain in services},
                         {**denied, 'lock': 'sent', 'valve': 'sent', 'number': 'sent', 'fan': 'sent'})
        self.assertIn(f"/entity/{entities['lock'].id}/service", page(f'device/{self.device_d.id}'))
        share.permission = 'view'
        self.assertEqual(call('number'), 'access_denied')
        group.entity_ids = [(6, 0, entities['valve'].ids)]
        share.permission = 'control'
        Share.search([('entity_id', '=', entities['valve'].id)]).unlink()
        self.assertEqual(call('valve'), 'sent')
        share.unlink()
        self.assertEqual(call('valve'), 'access_denied')

    def test_device_share_opens_curtains_but_no_doors(self):
        self.share_device.permission = 'control'
        self.authenticate(self.portal_device.login, PASSWORD)
        cover = self.env['ha.entity'].sudo().create({
            'name': 'Cover', 'entity_id': 'cover.sweep_d', 'domain': 'cover', 'entity_state': 'closed',
            'ha_instance_id': self.inst_a.id, 'device_id': self.device_d.id})
        allowed = {}
        for attributes in (
            {'device_class': 'garage'}, {'device_class': 'gate'}, {'device_class': 'door'}, {'device_class': 'curtain'},
            {'device_class': 'blind'}, {'device_class': None}, {'current_position': 0}, {}, None,
        ):
            cover.with_context(from_ha_sync=True).attributes = attributes
            answer = self._rpc(f'/my/ha/{self.inst_a.id}/entity/{cover.id}/service',
                               domain='cover', service='open_cover', service_data={})
            self.assertTrue(self._rpc(f'/my/ha/{self.inst_a.id}/entity/{cover.id}/state')['success'])
            allowed[str(attributes)] = answer['success']
        self.assertEqual([name for name, success in allowed.items() if not success],
                         [str({'device_class': name}) for name in ('garage', 'gate', 'door')])
        # The same word on another kind of entity means something else
        self.light_a.with_context(from_ha_sync=True).attributes = {'device_class': 'door'}
        self.assertFalse(self.light_a._is_view_only_in_device_share())

    def test_highest_permission_counts(self):
        groups = self.env['ha.entity.group'].sudo().create([{
            'name': name, 'ha_instance_id': self.inst_a.id, 'entity_ids': [(6, 0, self.light_a.ids)],
        } for name in ('View only', 'With control')])
        for group, permission in zip(groups, ('view', 'control')):
            self.env['ha.entity.share'].sudo().create({
                'group_id': group.id, 'user_id': self.portal_none.id, 'permission': permission})
        self.assertEqual(self._portal_paths(self.portal_none), {'state': True, 'bus': True, 'control': True})
        groups[1].active = False
        self.assertEqual(self._portal_paths(self.portal_none), {'state': True, 'bus': True, 'control': False})


@tagged('post_install', '-at_install', 'ha_access')
class TestPortalTokens(_HAFixtureMixin, TransactionCase):
    """The token in a portal page ends with the access that brought it"""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._setup_ha_fixture()
        cls.share_group = cls.env['ha.entity.share'].sudo().create({
            'group_id': cls.group_g.id, 'user_id': cls.portal_none.id, 'permission': 'view'})

    def _token_ends(self, record, change):
        token = record.sudo()._portal_ensure_token()
        self.assertTrue(token)
        change()
        self.env.flush_all()
        self.assertNotEqual(record.sudo().access_token, token)

    def test_entity_in_shared_group(self):
        self._token_ends(self.light_a, self.share_group.unlink)

    def test_entity_in_shared_device(self):
        self._token_ends(self.switch_b, self.share_device.unlink)

    def test_entity_leaves_group(self):
        self._token_ends(self.light_a, lambda: self.group_g.write({'entity_ids': [(3, self.light_a.id)]}))
        self._token_ends(self.script_c, lambda: self.script_c.write({'group_ids': [(5,)]}))

    def test_entity_moves_to_another_device(self):
        other = self.env['ha.device'].sudo().create({
            'device_id': 'sweep_dev_other', 'name': 'Other', 'ha_instance_id': self.inst_a.id})
        entities = (self.light_a + self.switch_b).sudo().with_context(from_ha_sync=True)
        tokens = [entity._portal_ensure_token() for entity in entities]
        self.env.flush_all()
        # The sync writes the same device again
        entities.write({'device_id': self.device_d.id})
        self.assertEqual(entities.mapped('access_token'), tokens)
        # Only the one that moves
        self.switch_b.sudo().device_id = other
        token = self.switch_b.sudo()._portal_ensure_token()
        self.assertNotEqual(token, tokens[1])
        entities.write({'device_id': other.id})
        self.assertNotEqual(self.light_a.sudo().access_token, tokens[0])
        self.assertEqual(self.switch_b.sudo().access_token, token)
        self._token_ends(self.light_a, lambda: entities[0].write({'device_id': False}))

    def test_old_token_after_the_move(self):
        """Who got the token with a share of the old device cannot use it on the new one"""
        other = self.env['ha.device'].sudo().create({
            'device_id': 'sweep_dev_other', 'name': 'Other', 'ha_instance_id': self.inst_a.id})
        token = self.switch_b.sudo()._portal_ensure_token()
        Entity = self.env['ha.entity'].with_user(self.portal_device)
        self.assertTrue(Entity._get_thread_with_access(self.switch_b.id, token=token))
        self.switch_b.sudo().with_context(from_ha_sync=True).device_id = other
        self.env.flush_all()
        # The next page view brings a new token, the old one stays refused
        self.assertNotEqual(self.switch_b.sudo()._portal_ensure_token(), token)
        self.assertFalse(Entity._get_thread_with_access(self.switch_b.id, token=token))

    def test_group_archived(self):
        self._token_ends(self.light_a, lambda: self.group_g.write({'active': False}))

    def test_instance_archived(self):
        self._token_ends(self.light_a, lambda: self.inst_a.write({'active': False}))

    def test_share_changed(self):
        self._token_ends(self.light_a, lambda: self.share_portal.write({'user_id': self.portal_none.id}))
        self._token_ends(self.light_a, lambda: self.share_portal.write({
            'expiry_date': fields.Datetime.now() - timedelta(minutes=1)}))

    def test_longer_share_keeps_the_token(self):
        token = self.light_a.sudo()._portal_ensure_token()
        self.share_portal.write({'expiry_date': fields.Datetime.now() + timedelta(days=30)})
        self.share_portal.write({'permission': 'view'})
        self.assertEqual(self.light_a.sudo().access_token, token)


@tagged('post_install', '-at_install', 'ha_access')
class TestManagerOnlyFields(_HAFixtureMixin, TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._setup_ha_fixture()

    def _manager_fields(self):
        return (
            (self.inst_a, URL_FIELDS + ('api_token',)),
            (self.light_a, ('access_token',)),
            (self.group_g, ('access_token',)),
            (self.device_d, ('access_token', 'configuration_url')),
        )

    def test_manager_only(self):
        for record, names in self._manager_fields():
            for name in names:
                with self.subTest(model=record._name, field=name):
                    self.assertIn(name, record.with_user(self.manager).fields_get())
                    record.with_user(self.manager).read([name])
                    self.assertNotIn(name, record.with_user(self.ha_user).fields_get())
                    with self.assertRaises(AccessError):
                        record.with_user(self.ha_user).read([name])

    def test_values_cannot_be_deduced(self):
        """Conditions, sorting, groups, exports and forms refuse the fields as well"""
        self.inst_a.last_api_url = self.inst_a.api_url
        self.device_d.sudo().configuration_url = 'http://sweep-a.invalid/device'
        self.ha_user.groups_id = [(4, self.env.ref('base.group_allow_export').id)]
        for record, names in self._manager_fields():
            record.sudo().flush_recordset()
            user_record = record.with_user(self.ha_user)
            model = user_record.browse()
            for name in names:
                def refused(func, *args, error=AccessError, **kwargs):
                    self.env.invalidate_all()  # every request starts with an empty cache
                    with self.assertRaises(error) as raised:
                        func(*args, **kwargs)
                    self.assertNotIn('sweep-a.invalid', str(raised.exception))

                with self.subTest(model=record._name, field=name):
                    refused(user_record.export_data, [name])
                    refused(user_record.onchange, {}, [], {name: {}})
                    if record._fields[name].store:
                        refused(model.search, [(name, '!=', False)])
                        refused(model.search, [], order=name)
                        refused(model.read_group, [], [], [name])
                    else:
                        # Not stored: Odoo cannot sort or group by it, the search method refuses
                        refused(model.search, [], order=name, error=ValueError)
                        refused(model.read_group, [], [], [name], error=ValueError)
                        with self.assertNoLogs('odoo.osv.expression', 'ERROR'):
                            for condition in ((name, 'like', 'sweep-a.invalid'), (name, 'like', 'no such value'),
                                              (name, '=', False)):
                                refused(model.search, [condition], error=UserError)

        # Through a record that belongs to the instance
        entity = self.light_a.with_user(self.ha_user)
        for name in URL_FIELDS + ('api_token',):
            with self.subTest(path=name):
                self.env.invalidate_all()
                with self.assertRaises(AccessError):
                    entity.export_data(['ha_instance_id/' + name])
                if name in self.inst_a._fields:
                    error = AccessError if self.inst_a._fields[name].store else UserError
                    for user, model in ((self.ha_user, 'ha.entity'), (self.portal_share, 'ha.entity.share')):
                        with self.assertRaises(error):
                            self.env[model].with_user(user).search([('ha_instance_id.' + name, '!=', False)])
        self.assertFalse(self.env['ha.instance'].with_user(self.ha_user).name_search('sweep-a.invalid'))

    def test_settings_do_not_show_the_connection(self):
        """The related fields of the settings follow the fields of the instance"""
        admin = self._make_user('sweep_admin_related', ['base.group_system'])
        Settings = self.env['res.config.settings'].with_user(admin)
        for name in ('ha_api_url', 'ha_ws_url', 'ha_api_token'):
            with self.subTest(field=name):
                self.assertNotIn(name, Settings.fields_get())
                with self.assertRaises(AccessError):
                    Settings.read([name])
                with self.assertRaises(AccessError):
                    Settings.onchange({'ha_instance_id': self.inst_a.id}, ['ha_instance_id'], {name: {}})

    def test_link_with_token_is_for_managers(self):
        for record in (self.light_a, self.group_g, self.device_d):
            token = record.sudo()._portal_ensure_token()
            record.sudo().flush_recordset()
            with self.subTest(model=record._name):
                self.env.invalidate_all()
                with self.assertRaises(AccessError):
                    record.with_user(self.ha_user).get_portal_url()
                self.assertIn(token, record.with_user(self.manager).get_portal_url())

    def test_views_still_open(self):
        """Every field that a view shows to an HA User can be read by this user"""
        for record in (self.inst_a, self.light_a, self.group_g, self.device_d):
            record = record.with_user(self.ha_user)
            self.env.invalidate_all()
            self.assertTrue(record.read())  # all fields this user has
            views = record.get_views([(False, 'form'), (False, 'list'), (False, 'search')])
            names = list(views['models'][record._name]['fields'])
            for name in URL_FIELDS + ('access_token',):
                for view in views['views'].values():
                    self.assertNotIn('name="%s"' % name, view['arch'])
            with self.subTest(model=record._name):
                self.assertTrue(record.read(names))

    def test_portal_token_still_made(self):
        for record in (self.light_a, self.group_g, self.device_d):
            self.assertTrue(record.sudo()._portal_ensure_token())
        # An HA User reads the messages without the field; posting needs write access, as before
        self.manager.email = 'sweep_manager@example.invalid'
        message = self.light_a.with_user(self.manager).message_post(body='hello')
        self.env.invalidate_all()
        self.assertIn(message, self.light_a.with_user(self.ha_user).message_ids)

    def test_connection_test_is_for_managers(self):
        for method in ('test_connection', 'action_test_connection'):
            with self.subTest(method=method), self.assertRaises(AccessError):
                getattr(self.inst_a.with_user(self.ha_user), method)()

    def test_settings_open_without_ha_rights(self):
        """An administrator who is no Home Assistant Manager still opens and saves the settings"""
        for groups in (['base.group_system'], ['base.group_system', 'odoo_ha_addon.group_ha_user']):
            admin = self._make_user('sweep_admin_%s' % len(groups), groups)
            self.assertFalse(admin.has_group('odoo_ha_addon.group_ha_manager'))
            Settings = self.env['res.config.settings'].with_user(admin)
            with self.subTest(groups=groups):
                self.assertNotIn('ha_api_url', Settings.get_view(view_type='form')['arch'])
                self.assertFalse(Settings.default_get(['ha_instance_id']).get('ha_instance_id'))
                self.assertFalse(Settings.create({}).ha_instance_id)
        arch = self.env['res.config.settings'].with_user(self.env.ref('base.user_admin')).get_view(view_type='form')['arch']
        self.assertIn('ha_api_url', arch)

    def test_lost_instance_is_not_kept(self):
        """A preference for an instance the user lost falls back to one that is left"""
        self.ha_user.sudo().current_ha_instance_id = self.inst_b
        self.assertEqual(HAInstanceHelper.get_current_instance(self.env(user=self.ha_user)), self.inst_a.id)
        self.ha_user.sudo().current_ha_instance_id = self.inst_a
        self.assertEqual(HAInstanceHelper.get_current_instance(self.env(user=self.ha_user)), self.inst_a.id)
        self.assertFalse(HAInstanceHelper.get_current_instance(self.env(user=self.internal)))


@tagged('post_install', '-at_install', 'ha_access')
class TestAnswersArePlain(_ControllerCase):

    def _assert_plain(self, result):
        self.assertFalse(result['success'])
        self.assertTrue(result['error'])
        self.assertTrue(result.get('error_type') or result.get('error_code'))
        for part in ('boom', '/srv/', 'internal.invalid', 'Traceback'):
            self.assertNotIn(part, json.dumps(result))

    def test_exceptions(self):
        self.authenticate('sweep_manager', PASSWORD)
        instance = {'ha_instance_id': self.inst_a.id}
        client = websocket_client.get_websocket_client
        for route, params, target, name in (
            ('areas', {}, type(self.env['ha.area']), 'sync_areas_from_ha'),
            ('websocket_status', {}, websocket_thread_manager, 'is_websocket_service_running'),
            ('websocket_restart', {}, websocket_thread_manager, 'restart_websocket_service'),
            ('hardware_info', {}, client.return_value, 'call_websocket_api'),
            ('ha_urls', {}, client.return_value, 'call_websocket_api'),
            ('call_service', {'domain': 'light', 'service': 'turn_on',
                              'service_data': {'entity_id': 'light.sweep_a'}},
             client.return_value, 'call_websocket_api'),
        ):
            with self.subTest(route=route), patch.object(target, name, side_effect=RuntimeError(SECRET)):
                self._assert_plain(self._rpc('/odoo_ha_addon/' + route, **instance, **params))

    def test_validation_text_is_kept(self):
        self.authenticate('sweep_manager', PASSWORD)
        with patch.object(type(self.env['ha.area']), 'sync_areas_from_ha',
                          side_effect=UserError('Please choose an area')):
            result = self._rpc('/odoo_ha_addon/areas', ha_instance_id=self.inst_a.id)
        self.assertEqual((result['error'], result['error_type']), ('Please choose an area', 'user_error'))

    def test_portal(self):
        self.authenticate('sweep_portal_share', PASSWORD)
        route = '/my/ha/%s/entity/%s/service' % (self.inst_a.id, self.light_a.id)
        client = websocket_client.get_websocket_client.return_value
        for reply in ({'return_value': {'success': False, 'error': SECRET}, 'side_effect': None},
                      {'side_effect': RuntimeError(SECRET)}):
            with patch.object(client, 'call_websocket_api', **reply):
                self._assert_plain(self._rpc(route, domain='light', service='turn_on', service_data={}))

    def test_instances_without_addresses(self):
        for login, visible in (('sweep_manager', True), ('sweep_ha_user', False)):
            self.authenticate(login, PASSWORD)
            result = self._rpc('/odoo_ha_addon/get_instances')
            self.assertTrue(result['success'])
            self.assertIn(self.inst_a.id, [instance['id'] for instance in result['data']['instances']])
            self.assertEqual('sweep-a.invalid' in json.dumps(result), visible)

    def test_not_logged_in(self):
        self.authenticate(None, None)
        for route in ('/odoo_ha_addon/get_instances', '/odoo_ha_addon/areas', '/odoo_ha_addon/call_service',
                      '/my/ha/%s/entity/%s/state' % (self.inst_a.id, self.light_a.id)):
            response = self.url_open(
                route, data=json.dumps({'jsonrpc': '2.0', 'method': 'call', 'params': {}}),
                headers={'Content-Type': 'application/json'})
            with self.subTest(route=route):
                self.assertNotIn('result', response.json())
                self.assertNotIn('sweep-a.invalid', response.text)
        self.assertEqual(self.ws_calls, [])
