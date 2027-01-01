# -*- coding: utf-8 -*-
# Part of odoo_ha_addon. See LICENSE file for full copyright and licensing details.
"""
What the pages say about the data: how old it is, in which time zone, why there is
nothing to see, and what belongs to an area.

Home Assistant is never contacted: the WebSocket client is mocked.
"""
import json
import time
from datetime import datetime, timedelta

from odoo import fields
from odoo.tests import TransactionCase, tagged

from odoo.addons.odoo_ha_addon.models.common import websocket_client, websocket_state
from odoo.addons.odoo_ha_addon.models.common.utils import parse_iso_datetime, utc_isoformat

from .test_security_sweep_20261107 import PASSWORD, _ControllerCase, _HAFixtureMixin


class _FreshnessMixin:

    def _receive(self, instance, minutes_ago):
        """What the WebSocket service stores (InstanceClaim.write_data_time)"""
        self.env.flush_all()
        self.env.cr.execute(websocket_state._SAVE_PARAMETER, [
            websocket_state.parameter_key('data', self.env.cr.dbname, instance.id),
            f'{time.time() - 60 * minutes_ago:.0f}'])
        self.env.invalidate_all()


@tagged('post_install', '-at_install', 'ha_freshness')
class TestFreshness(_FreshnessMixin, _HAFixtureMixin, TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._setup_ha_fixture()

    def _synced(self, minutes_ago):
        self.inst_a.last_sync_date = fields.Datetime.now() - timedelta(minutes=minutes_ago)

    def test_never_fresh_and_stale(self):
        self.assertEqual((self.inst_a.data_freshness, self.inst_a.data_updated_at), ('never', False))
        self._synced(1)
        self.assertEqual(self.inst_a.data_freshness, 'fresh')
        self._synced(8 * 60)
        self.assertEqual(self.inst_a.data_freshness, 'stale')
        # No sync for hours, but the connection delivers
        self._receive(self.inst_a, 1)
        self.assertEqual(self.inst_a.data_freshness, 'fresh')
        self._receive(self.inst_a, 6)
        self.assertEqual(self.inst_a.data_freshness, 'stale')
        self.assertAlmostEqual(
            self.inst_a.data_updated_at, fields.Datetime.now() - timedelta(minutes=6), delta=timedelta(seconds=30))
        self.assertEqual(self.inst_b.data_freshness, 'never')

    def test_limit_can_be_configured(self):
        self._synced(8)
        for value, minutes, status in (
            ('15', 15, 'fresh'), ('5', 5, 'stale'), ('nonsense', 5, 'stale'), ('0', 2, 'stale'), (False, 5, 'stale'),
        ):
            with self.subTest(value=value):
                self.env['ir.config_parameter'].set_param('odoo_ha_addon.ha_stale_after_minutes', value)
                self.env.invalidate_all()
                answer = self.inst_a.get_data_freshness()
                self.assertEqual((answer['stale_after_minutes'], answer['status']), (minutes, status))

    def test_limit_is_longer_than_the_heartbeat(self):
        """A quiet home gives a sign of life only once per heartbeat"""
        set_param = self.env['ir.config_parameter'].set_param
        for heartbeat, value, minutes in (
            ('60', '2', 4), ('45', '2', 3), ('10', '2', 2), ('60', False, 5), ('60', '15', 15), ('nonsense', '2', 2),
        ):
            with self.subTest(heartbeat=heartbeat, value=value):
                set_param('odoo_ha_addon.ha_ws_heartbeat_interval', heartbeat)
                set_param('odoo_ha_addon.ha_stale_after_minutes', value)
                self.assertEqual(self.inst_a._get_stale_after_minutes(), minutes)

    def test_members_read_it_from_their_entities(self):
        self._receive(self.inst_a, 60)
        entity = self.light_a.with_user(self.ha_user)
        self.assertEqual(entity.data_freshness, 'stale')
        self.assertEqual(entity.data_updated_at, self.inst_a.data_updated_at)
        answer = self.inst_a.with_user(self.ha_user).get_data_freshness()
        self.assertEqual(set(answer), {'instance_id', 'status', 'updated_at', 'stale_after_minutes'})
        self.assertEqual(datetime.fromisoformat(answer['updated_at']).utcoffset(), timedelta())
        self.assertNotIn('invalid:8123', json.dumps(answer))

    def test_damaged_value_is_ignored(self):
        self.env['ir.config_parameter'].set_param(
            websocket_state.parameter_key('data', self.env.cr.dbname, self.inst_a.id), 'nonsense')
        self.assertEqual(self.inst_a.data_freshness, 'never')


@tagged('post_install', '-at_install', 'ha_freshness')
class TestTimes(TransactionCase):

    def test_times_of_home_assistant_are_stored_in_utc(self):
        moment = datetime(2026, 1, 15, 4, 30)
        for text in ('2026-01-15T04:30:00.123456+00:00', '2026-01-15T12:30:00+08:00', '2026-01-14T23:30:00-05:00',
                     '2026-01-15T04:30:00Z', '2026-01-15T04:30:00'):
            with self.subTest(text=text):
                self.assertEqual(parse_iso_datetime(text), moment)
        self.assertEqual(utc_isoformat(moment), '2026-01-15T04:30:00+00:00')
        self.assertIsNone(utc_isoformat(False))

    def test_float_tails_are_not_shown(self):
        for domain, state, shown in (
            ('sensor', '21.400000000000002', '21.4'), ('sensor', '-0.30000000000000004', '-0.3'),
            ('input_number', '100.00000000000001', '100'), ('sensor', '21.45', '21.45'), ('sensor', '007', '007'),
            ('sensor', '0.00000000012345', '0.00000000012345'), ('sensor', '1.2.3000000000000', '1.2.3000000000000'),
            ('input_text', '21.400000000000002', '21.400000000000002'),
        ):
            with self.subTest(domain=domain, state=state):
                entity = self.env['ha.entity'].new({'domain': domain, 'entity_state': state})
                self.assertEqual(entity._get_state_label(), shown)
                self.assertEqual(entity.entity_state, state)


@tagged('post_install', '-at_install', 'ha_freshness')
class TestDashboardAnswers(_FreshnessMixin, _ControllerCase):

    def _instances(self, user):
        self.authenticate(user.login, PASSWORD)
        return self._rpc('/odoo_ha_addon/get_instances')['data']

    def test_connected_but_out_of_date(self):
        self._receive(self.inst_a, 8 * 60)
        for user in (self.manager, self.ha_user):
            with self.subTest(user=user.login):
                [instance] = [i for i in self._instances(user)['instances'] if i['id'] == self.inst_a.id]
                self.assertEqual(instance['data_freshness']['status'], 'stale')
                self.assertTrue(instance['data_freshness']['updated_at'].endswith('+00:00'))
                status = self._rpc('/odoo_ha_addon/websocket_status', ha_instance_id=self.inst_a.id)['data']
                self.assertEqual(status['data_freshness']['status'], 'stale')
        self.assertNotIn('invalid:8123', json.dumps(self._instances(self.ha_user)))

    def test_why_there_is_nothing_to_see(self):
        self.assertFalse(self._instances(self.ha_user)['empty_reason'])
        self.assertFalse(self._instances(self.manager)['empty_reason'])
        # Without a Home Assistant role
        self.assertEqual(self._instances(self.internal)['empty_reason'], 'no_ha_access')
        self.assertFalse(self._instances(self.internal)['instances'])
        # In no group
        self.group_g.user_ids = [(5,)]
        data = self._instances(self.ha_user)
        self.assertEqual((data['instances'], data['empty_reason']), ([], 'no_entity_group'))
        # Managers see the instances, but must know that nobody else does
        self.env['ha.entity.group'].search([]).active = False
        data = self._instances(self.manager)
        self.assertEqual((bool(data['instances']), data['empty_reason']), (True, 'no_entity_group'))
        self.env['ha.instance'].search([]).active = False
        self.assertEqual(self._instances(self.manager)['empty_reason'], 'no_instance')
        self.assertEqual(self._instances(self.ha_user)['empty_reason'], 'no_instance')

    def test_not_logged_in(self):
        for route in ('/odoo_ha_addon/get_instances', '/odoo_ha_addon/websocket_status', '/odoo_ha_addon/areas'):
            with self.subTest(route=route):
                answer = self.url_open(
                    route, data=json.dumps({'params': {}}), headers={'Content-Type': 'application/json'}).json()
                self.assertNotIn('result', answer)
                self.assertEqual(answer['error']['data']['name'], 'odoo.http.SessionExpiredException')

    def test_entities_of_an_area_include_those_that_follow_their_device(self):
        areas = self.env['ha.area'].with_context(from_ha_sync=True).create([
            {'name': name, 'area_id': name.lower(), 'ha_instance_id': self.inst_a.id} for name in ('Kitchen', 'Attic')])
        self.device_d.with_context(from_ha_sync=True).area_id = areas[0]
        self.light_a.with_context(from_ha_sync=True).follows_device_area = True
        self.switch_b.with_context(from_ha_sync=True).area_id = areas[1]
        self.assertEqual(areas.mapped('entity_count'), [1, 1])
        self.authenticate(self.ha_user.login, PASSWORD)
        [entity] = self._rpc(
            '/odoo_ha_addon/entities_by_area', area_id=areas[0].id, ha_instance_id=self.inst_a.id)['data']['entities']
        self.assertEqual((entity['entity_id'], entity['ha_instance_id']), ('light.sweep_a', self.inst_a.id))
        self.device_d.with_context(from_ha_sync=True).area_id = areas[1]
        self.assertEqual(areas.mapped('entity_count'), [0, 2])

    def test_portal_times_and_freshness(self):
        self.light_a.last_changed = datetime(2026, 1, 15, 4, 30)
        self._receive(self.inst_a, 60)
        self.authenticate(self.portal_share.login, PASSWORD)
        base = f'/my/ha/{self.inst_a.id}/entity/{self.light_a.id}'
        state = self._rpc(f'{base}/state')
        self.assertEqual(state['data']['last_changed'], '2026-01-15T04:30:00+00:00')
        self.assertEqual(state['freshness']['status'], 'stale')
        self.assertNotIn('invalid:8123', json.dumps(state))
        answer = self._rpc(f'{base}/service', domain='light', service='turn_on', service_data={})
        self.assertEqual((answer['success'], answer['last_changed']), (True, '2026-01-15T04:30:00+00:00'))

        self.env['ha.entity.share'].create({
            'group_id': self.group_g.id, 'user_id': self.portal_share.id, 'permission': 'view'})
        state = self._rpc(f'/my/ha/{self.inst_a.id}/group/{self.group_g.id}/state')
        self.assertEqual(state['freshness']['status'], 'stale')
        self.assertIn('2026-01-15T04:30:00+00:00', [entity['last_changed'] for entity in state['data']['entities']])

        self.authenticate(self.portal_device.login, PASSWORD)
        page = self.url_open(f'/my/ha/{self.inst_a.id}/device/{self.device_d.id}').text
        self.assertIn('The data may be out of date', page)
        self._receive(self.inst_a, 0)
        page = self.url_open(f'/my/ha/{self.inst_a.id}/device/{self.device_d.id}').text
        self.assertNotIn('The data may be out of date', page)


@tagged('post_install', '-at_install', 'ha_freshness')
class TestDashboardPages(_FreshnessMixin, _ControllerCase):
    """In a browser (skipped where there is none)"""

    WAIT = """
        (async () => {
            const shows = (selector, text) =>
                (document.querySelector(selector)?.textContent || "").replace(/\\s+/g, " ").includes(text);
            for (let i = 0; i < 150; i++) {
                if (%s) {
                    console.log("test successful");
                    return;
                }
                await new Promise((resolve) => setTimeout(resolve, 100));
            }
            console.error("page: " + document.querySelector(".o_action_manager")?.textContent);
        })();
    """

    def _open(self, condition, login, xmlid='odoo_ha_addon.ha_instance_dashboard_action'):
        action = self.env.ref(xmlid)
        self.browser_js(f'/odoo/action-{action.id}', self.WAIT % condition, login=login)

    def setUp(self):
        super().setUp()
        for user in (self.manager, self.ha_user):
            user.password = user.login
        (self.env['ha.instance'].search([]) - self.inst_a - self.inst_b).active = False

    def test_old_data_has_a_warning(self):
        self._receive(self.inst_a, 8 * 60)
        self._open('shows(".o_ha_instance_cards .alert-warning", "The data may be out of date. Last updated:")',
                   self.ha_user.login)

    def test_empty_states(self):
        self.env['ha.entity.group'].search([]).active = False
        self._open('shows(".o_content", "You are not in any entity group yet")', self.ha_user.login)
        self._open('shows(".o_ha_instance_cards .alert-info button", "Create Entity Group")', self.manager.login)

    def test_cards_without_supervisor_are_hidden(self):
        """A container installation has no Supervisor; a lost connection is another matter"""
        # Navigates like a user: the page gets its instance from the button
        condition = """(() => {
            const button = document.querySelector(".card-footer button .fa-dashboard")?.closest("button");
            if (button && !window.opened) {
                window.opened = true;
                button.click();
            }
            const content = document.querySelector(".o_action_manager")?.textContent || "";
            return document.querySelector(".network-info") && !content.includes("Loading data") && (%s);
        })()"""
        hidden = '!document.querySelector(".hardware-info") && !document.querySelector(".network-info .text-danger")'
        shown = 'document.querySelector(".hardware-info .text-danger") && document.querySelector(".network-info .text-danger")'
        self.inst_b.active = False
        client = websocket_client.get_websocket_client.return_value
        other_answers = client.call_websocket_api.side_effect
        for code, expected in (('unknown_command', hidden), ('timeout', shown)):
            client.call_websocket_api.side_effect = lambda message_type, *args, **kwargs: (
                {'success': False, 'error': 'No answer', 'error_code': code}
                if message_type == 'supervisor/api' else other_answers(message_type, *args, **kwargs))
            with self.subTest(code=code):
                self._open(condition % expected, self.manager.login)
