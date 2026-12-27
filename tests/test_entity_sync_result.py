# -*- coding: utf-8 -*-
# Part of odoo_ha_addon. See LICENSE file for full copyright and licensing details.
"""The button "Sync Entities" reports what really happened (Home Assistant is mocked)."""
from unittest.mock import MagicMock, patch

from odoo import fields
from odoo.tests import TransactionCase, tagged

from odoo.addons.odoo_ha_addon.models.common import websocket_client
from odoo.addons.odoo_ha_addon.models.common.hass_rest_api import HassRestApi

LOGGER = 'odoo.addons.odoo_ha_addon.models.ha_entity'
LAST_SYNC = fields.Datetime.to_datetime('2026-01-15 04:30:00')
STATES = [{
    'entity_id': 'switch.sync_result', 'state': 'on', 'attributes': {'friendly_name': 'Sync result'},
    'last_changed': '2026-01-15T04:30:00.000000+00:00',
}]


@tagged('post_install', '-at_install', 'ha_sync_result')
class TestEntitySyncResult(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env['res.lang']._activate_lang('zh_TW')
        cls.env['ha.instance'].search([]).active = False
        cls.instance = cls.env['ha.instance'].create({
            'name': 'Sync', 'api_url': 'http://sync.invalid:8123', 'api_token': 'token',
        })
        cls.instance.last_sync_date = LAST_SYNC

    def _home_assistant(self, websocket, rest):
        """Each of the two answers with a list of states or fails with an exception"""
        def answer(result):
            return {'side_effect': result} if isinstance(result, Exception) else {'return_value': result}

        client = MagicMock()
        client.call_websocket_api_sync.configure_mock(**answer(websocket))
        for patcher in (
            patch.object(websocket_client, 'get_websocket_client', return_value=client),
            patch.object(HassRestApi, 'get_ha_state', **answer(rest)),
            patch.object(type(self.env['ha.entity']), '_sync_entity_registry_relations'),
            patch.object(type(self.env['ha.device']), 'sync_devices_from_ha'),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)

    def _sync(self, lang='en_US'):
        return self.instance.with_context(lang=lang).action_sync_entities()['params']

    def _entity(self):
        return self.env['ha.entity'].search([('ha_instance_id', '=', self.instance.id)])

    def test_both_ways_fail(self):
        self._home_assistant(ConnectionError('no WebSocket'), ConnectionError('no REST'))
        for lang, title, text in (
            ('en_US', 'Entity Sync Failed', 'No entities were received from Sync.'),
            ('zh_TW', '實體同步失敗', '沒有從 Sync 收到任何實體'),
        ):
            with self.subTest(lang=lang), self.assertLogs(LOGGER, 'ERROR'):
                params = self._sync(lang)
                self.assertEqual((params['type'], params['title'], params['sticky']), ('danger', title, True))
                self.assertIn(text, params['message'])
                self.assertEqual(self.instance.last_sync_date, LAST_SYNC)

    def test_nothing_received(self):
        """An answer without entities updates nothing, so it is no success either"""
        for websocket, rest in (([], ConnectionError('not asked')), (ConnectionError('no WebSocket'), [])):
            with self.subTest(websocket=websocket), self.assertLogs(LOGGER, 'WARNING'):
                self._home_assistant(websocket, rest)
                self.assertEqual(self._sync()['type'], 'danger')
                self.assertEqual(self.instance.last_sync_date, LAST_SYNC)

    def test_success_over_websocket(self):
        self._home_assistant(STATES, ConnectionError('not asked'))
        self.assertEqual(self._sync()['type'], 'success')
        self.assertEqual(self._entity().entity_state, 'on')
        self.assertGreater(self.instance.last_sync_date, LAST_SYNC)

    def test_success_over_rest(self):
        self._home_assistant(ConnectionError('no WebSocket'), STATES)
        with self.assertLogs(LOGGER, 'ERROR'):
            self.assertEqual(self._sync()['type'], 'success')
        self.assertEqual(self._entity().entity_state, 'on')
        self.assertGreater(self.instance.last_sync_date, LAST_SYNC)

    def test_scheduled_sync_survives_a_failure(self):
        """The scheduled action must not raise: Odoo switches off a job that keeps failing"""
        action = self.env.ref('odoo_ha_addon.ir_cron_fetch_states_action').ir_actions_server_id
        self._home_assistant(ConnectionError('no WebSocket'), ConnectionError('no REST'))
        with patch('odoo.addons.odoo_ha_addon.models.common.instance_helper.HAInstanceHelper.get_current_instance',
                   return_value=self.instance.id), self.assertLogs(LOGGER, 'ERROR') as logs:
            action.run()
        self.assertIn('Both WebSocket and REST API failed', '\n'.join(logs.output))
        self.assertEqual(self.instance.last_sync_date, LAST_SYNC)
