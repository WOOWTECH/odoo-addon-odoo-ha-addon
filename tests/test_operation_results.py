# -*- coding: utf-8 -*-
# Part of odoo_ha_addon. See LICENSE file for full copyright and licensing details.
"""A failed operation is never reported as a success (Home Assistant is mocked)."""
from unittest.mock import MagicMock, patch

from odoo import fields
from odoo.tests import TransactionCase, tagged

from odoo.addons.odoo_ha_addon.models.common import websocket_client, websocket_thread_manager
from odoo.addons.odoo_ha_addon.models.common.utils import notify_ha_not_updated

MODELS = 'odoo.addons.odoo_ha_addon.models'
SECRET = 'http://secret.invalid:8123/api?token=abc123'
LABELS = 'config/label_registry/list'
AREAS = 'config/area_registry/list'
DEVICES = 'config/device_registry/list'


class OperationResultCase(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env['res.lang']._activate_lang('zh_TW')
        cls.env['ha.instance'].search([]).active = False
        cls.instance = cls.env['ha.instance'].create({
            'name': 'Result', 'api_url': 'http://result.invalid:8123', 'api_token': 'token',
        })

    def _home_assistant(self, answers):
        """answers: {message type: the answer, or an exception that is raised instead}"""
        def call(message_type, _payload=None, **_kwargs):
            answer = answers[message_type]
            if isinstance(answer, Exception):
                raise answer
            return answer

        client = MagicMock()
        client.call_websocket_api_sync.side_effect = call
        patcher = patch.object(websocket_client, 'get_websocket_client', return_value=client)
        patcher.start()
        self.addCleanup(patcher.stop)
        return client


@tagged('post_install', '-at_install', 'ha_sync_result')
class TestRegistrySyncResult(OperationResultCase):

    def _sync(self, answers, lang='en_US'):
        self._home_assistant(answers)
        return self.instance.with_context(lang=lang).action_sync_registry()['params']

    def test_success(self):
        params = self._sync({
            LABELS: [],  # nothing there is a normal answer
            AREAS: [{'area_id': 'kitchen', 'name': 'Kitchen'}],
            DEVICES: [{'id': 'd1', 'name': 'One', 'area_id': 'kitchen'}, {'id': 'd2', 'name': 'Two'}],
        })
        self.assertEqual((params['type'], params['title'], params['sticky']), ('success', 'Registry Synced', False))
        self.assertEqual(params['message'], 'Successfully synced from Result:\n• Labels: 0\n• Areas: 1\n• Devices: 2')

    def test_numbers_are_those_of_this_sync(self):
        """Records of earlier synchronizations do not count"""
        self.env['ha.area'].with_context(from_ha_sync=True).create([
            {'area_id': area, 'name': area, 'ha_instance_id': self.instance.id} for area in ('old', 'older')])
        params = self._sync({LABELS: [], AREAS: [{'area_id': 'old', 'name': 'Old'}], DEVICES: []})
        self.assertIn('• Areas: 1', params['message'])

    def test_every_part_fails(self):
        error = ConnectionError(SECRET)
        for lang, title, text in (
            ('en_US', 'Registry Sync Failed', 'No labels, areas or devices were synced from Result.'),
            ('zh_TW', '註冊表同步失敗', '沒有從 Result 同步任何標籤、區域或裝置'),
        ):
            with self.subTest(lang=lang), self.assertLogs(MODELS, 'ERROR'):
                params = self._sync({LABELS: error, AREAS: error, DEVICES: error}, lang)
                self.assertEqual((params['type'], params['title'], params['sticky']), ('danger', title, True))
                self.assertIn(text, params['message'])
                self.assertNotIn('secret', params['message'])
                self.assertNotIn('abc123', params['message'])

    def test_one_part_fails(self):
        for lang, title, lines in (
            ('en_US', 'Registry Partly Synced', ['• Labels: 1 synced', '• Areas: not synced', '• Devices: 1 synced']),
            ('zh_TW', '註冊表僅部分同步', ['• 標籤：已同步 1 筆', '• 區域：未同步', '• 裝置：已同步 1 筆']),
        ):
            with self.subTest(lang=lang), self.assertLogs(MODELS, 'ERROR'):
                params = self._sync({
                    LABELS: [{'label_id': 'l1', 'name': 'One'}],
                    AREAS: ConnectionError(SECRET),
                    DEVICES: [{'id': 'd1', 'name': 'One'}],
                }, lang)
                self.assertEqual((params['type'], params['title'], params['sticky']), ('warning', title, True))
                self.assertEqual(params['message'].split('\n')[1:4], lines)
                self.assertNotIn('secret', params['message'])

    def test_an_invalid_answer_is_a_failure(self):
        params = self._sync({LABELS: None, AREAS: {'code': 'x'}, DEVICES: None})
        self.assertEqual(params['type'], 'danger')

    def test_one_entry_fails(self):
        """A database error in one entry affects neither the others nor the transaction"""
        Label = type(self.env['ha.label'])
        sync_label = Label._sync_label_from_ha_data

        def sync_or_break(records, data, instance_id):
            if data['label_id'] == 'broken':
                records.env.cr.execute('SELECT 1/0')
            return sync_label(records, data, instance_id)

        labels = [{'label_id': label, 'name': label} for label in ('first', 'broken', 'last')]
        with patch.object(Label, '_sync_label_from_ha_data', sync_or_break), \
                self.assertLogs(MODELS, 'ERROR'), self.assertLogs('odoo.sql_db', 'ERROR'):
            params = self._sync({LABELS: labels, AREAS: [], DEVICES: []})
        self.assertEqual(params['type'], 'warning')
        self.assertIn('• Labels: 2 synced, 1 failed', params['message'])
        self.assertEqual(
            self.env['ha.label'].search([('ha_instance_id', '=', self.instance.id)]).mapped('label_id'), ['first', 'last'])

    def test_nothing_received(self):
        params = self._sync({LABELS: [], AREAS: [], DEVICES: []})
        self.assertEqual((params['type'], params['title']), ('warning', 'Nothing to Sync'))

    def test_unexpected_error(self):
        with patch.object(type(self.env['ha.label']), 'sync_labels_from_ha', side_effect=ValueError(SECRET)), \
                self.assertLogs(MODELS, 'ERROR'):
            params = self._sync({})
        self.assertEqual(params['type'], 'danger')
        self.assertNotIn('secret', params['message'])

    def test_unknown_area_of_a_device_is_not_created_in_home_assistant(self):
        """The area list failed: the area of a device is stored, but not sent back to Home Assistant"""
        with self.assertLogs(MODELS, 'ERROR'):
            client = self._home_assistant({
                LABELS: [], AREAS: ConnectionError('no areas'), DEVICES: [{'id': 'd1', 'name': 'One', 'area_id': 'attic'}],
            })
            params = self.instance.action_sync_registry()['params']
        self.assertEqual(params['type'], 'warning')
        self.assertEqual({call.args[0] for call in client.call_websocket_api_sync.mock_calls}, {LABELS, AREAS, DEVICES})
        self.assertEqual(self.env['ha.device'].search([('device_id', '=', 'd1')]).area_id.area_id, 'attic')


@tagged('post_install', '-at_install', 'ha_sync_result')
class TestHistorySyncResult(OperationResultCase):

    def _sync(self, failing, lang='en_US', saved=(0, 0), bad_records=0):
        """
        Three entities are recorded. The history of ``failing`` of them could not
        be fetched or, with ``bad_records``, was fetched but that many records
        could not be saved; ``saved`` records were created / already there
        """
        Entity = self.env['ha.entity']
        Entity.search([('ha_instance_id', '=', self.instance.id)]).unlink()
        entities = Entity.create([{
            'name': str(number), 'entity_id': 'sensor.history_%s' % number, 'domain': 'sensor',
            'ha_instance_id': self.instance.id, 'enable_record': True,
        } for number in range(3)])
        broken = set(entities[:failing].mapped('entity_id'))

        def fetch(_records, entity_id, *_args):
            # The real method opens its own cursor in a thread
            if entity_id not in broken:
                return (entity_id, 1, 0, 0, None)
            return (entity_id, *saved, bad_records, None if bad_records else SECRET)

        with patch.object(type(self.env['ha.entity.history']), '_fetch_entity_history_threaded', fetch):
            return self.instance.with_context(lang=lang).action_sync_history()['params']

    def test_results(self):
        self.assertEqual(self._sync(0)['type'], 'success')
        for failing, lang, msg_type, title, text in (
            (1, 'en_US', 'warning', 'History Partly Synced', 'The history of 1 of 3 entities from Result'),
            (1, 'zh_TW', 'warning', '歷史記錄僅部分同步', 'Result 的 3 個實體中'),
            (3, 'en_US', 'danger', 'History Sync Failed', 'The history of 3 of 3 entities from Result'),
        ):
            with self.subTest(failing=failing, lang=lang), self.assertLogs(MODELS, 'ERROR'):
                params = self._sync(failing, lang)
                self.assertEqual((params['type'], params['title'], params['sticky']), (msg_type, title, True))
                self.assertIn(text, params['message'])
                self.assertIn('Home Assistant', params['message'])
                self.assertNotIn('secret', params['message'])

    def test_one_bad_record_in_every_entity_is_a_partial_success(self):
        for lang, title, text in (
            ('en_US', 'History Partly Synced', 'from Result, but 3 of 3 entities have records that could not be saved.'),
            ('zh_TW', '歷史記錄僅部分同步', '已從 Result 取得歷史記錄，但 3 個實體中，有 3 個的記錄無法全部儲存。'),
        ):
            for saved in ((9, 0), (0, 9)):
                with self.subTest(lang=lang, saved=saved), self.assertLogs(MODELS, 'ERROR'):
                    params = self._sync(3, lang, saved, bad_records=1)
                    self.assertEqual((params['type'], params['title'], params['sticky']), ('warning', title, True))
                    self.assertIn(text, params['message'])
                    # The connection works, so there is no advice about it
                    self.assertNotIn('Home Assistant', params['message'])
        with self.assertLogs(MODELS, 'ERROR'):
            params = self._sync(3, bad_records=2)
        self.assertEqual((params['type'], params['title']), ('danger', 'History Sync Failed'))
        self.assertNotIn('Home Assistant', params['message'])

    def test_a_record_that_cannot_be_saved_counts_as_failed(self):
        entity = self.env['ha.entity'].create({
            'name': 'Records', 'entity_id': 'sensor.records', 'domain': 'sensor', 'ha_instance_id': self.instance.id,
        })
        History = self.env['ha.entity.history']
        create = type(History).create

        def create_or_break(records, vals):
            if vals['entity_state'] == 'broken':
                records.env.cr.execute('SELECT 1/0')
            return create(records, vals)

        moments = ('2026-01-15T04:30:00+00:00', '2026-01-15T04:31:00+00:00', '2026-01-15T04:32:00+00:00', None)
        history = [[{'entity_id': entity.entity_id, 'state': state, 'last_changed': moment, 'last_updated': moment}
                    for state, moment in zip(('1', 'broken', '3', '4'), moments)]]
        with patch.object(type(History), 'create', create_or_break), \
                self.assertLogs(MODELS, 'ERROR'), self.assertLogs('odoo.sql_db', 'ERROR'):
            result = History._process_and_store_history(history, {entity.entity_id: entity.id})
        self.assertEqual(result, (2, 0, 2))
        self.assertEqual(set(entity.history_ids.mapped('entity_state')), {'1', '3'})


@tagged('post_install', '-at_install', 'ha_sync_result')
class TestOtherResults(OperationResultCase):

    def test_restart_without_a_token(self):
        """No thread is started for an incomplete configuration, so nothing was restarted"""
        self.env.cr.execute("UPDATE ha_instance SET api_token = '' WHERE id = %s", [self.instance.id])
        self.instance.invalidate_recordset(['api_token'])
        with patch.object(websocket_thread_manager, 'WS_RETRY_SLEEP', 0), \
                patch.object(websocket_thread_manager.threading, 'Thread') as thread:
            params = self.instance.with_context(lang='en_US').action_restart_websocket()['params']
            service = self.env['ha.entity'].start_websocket_service_manual()['params']
        thread.assert_not_called()
        self.assertEqual((params['type'], params['title']), ('danger', 'WebSocket restart failed'))
        self.assertIn('access token is missing', params['message'])
        self.assertEqual(service['type'], 'warning')

    def test_change_that_does_not_reach_home_assistant(self):
        """The change stays in Odoo, and the user is told that Home Assistant does not have it"""
        self.env.user.lang = 'en_US'
        values = {'ha_instance_id': self.instance.id}
        area, label, device = [
            self.env[model].with_context(from_ha_sync=True).create({**values, **vals}).with_context(from_ha_sync=False)
            for model, vals in (
                ('ha.area', {'area_id': 'a', 'name': 'Attic'}),
                ('ha.label', {'label_id': 'l', 'name': 'Warm'}),
                ('ha.device', {'device_id': 'd', 'name': 'Lamp'}),
            )
        ]
        entity = self.env['ha.entity'].create({**values, 'entity_id': 'light.lamp', 'domain': 'light', 'name': 'Lamp'})
        client = MagicMock()
        client.call_websocket_api_sync.side_effect = ConnectionError(SECRET)
        changes = {
            'area': (lambda: area.write({'name': 'Cellar'}), 'Cellar'),
            'label': (lambda: label.write({'name': 'Cold'}), 'Cold'),
            'device': (lambda: device.write({'name_by_user': 'Big lamp'}), 'Lamp'),
            'entity': (lambda: entity.write({'name': 'Small lamp'}), 'light.lamp'),
            'new area': (lambda: self.env['ha.area'].create({**values, 'area_id': 'n', 'name': 'New'}), 'New'),
            'deleted label': (label.unlink, 'Cold'),
        }
        with patch.object(websocket_client, 'get_websocket_client', return_value=client):
            for what, (change, name) in changes.items():
                with self.subTest(what=what), self.assertLogs(MODELS, 'ERROR'), \
                        patch.object(type(self.env['res.partner']), '_bus_send') as bus_send:
                    change()
                    bus_send.assert_called_once()
                    kind, message = bus_send.call_args.args
                    self.assertEqual((kind, message['type'], message['sticky']), ('simple_notification', 'warning', True))
                    self.assertIn(f'could not be updated: {name}.', message['message'])
                    self.assertNotIn('secret', message['message'])
            client.call_websocket_api_sync.side_effect = None
            with patch.object(type(self.env['res.partner']), '_bus_send') as bus_send:
                area.write({'name': 'Attic'})
                bus_send.assert_not_called()
        self.assertEqual((area.name, device.name_by_user, entity.name), ('Attic', 'Big lamp', 'Small lamp'))

    def test_the_warning_is_in_the_language_of_the_user(self):
        """Also when the change comes from code or an API without a language in the context"""
        self.env.user.lang = 'zh_TW'
        for lang, title in ((None, 'Home Assistant 未更新'), ('en_US', 'Home Assistant Not Updated')):
            context = {'lang': lang} if lang else {}
            with self.subTest(lang=lang), patch.object(type(self.env['res.partner']), '_bus_send') as bus_send:
                notify_ha_not_updated(self.env(context=context), ['Attic'])
                message = bus_send.call_args.args[1]
                self.assertEqual(message['title'], title)
                self.assertIn('Attic', message['message'])

    def test_reminder_that_could_not_be_created_is_not_marked_as_sent(self):
        entity = self.env['ha.entity'].create({
            'name': 'Shared', 'entity_id': 'light.shared', 'domain': 'light', 'ha_instance_id': self.instance.id,
        })
        share = self.env['ha.entity.share'].create({
            'entity_id': entity.id, 'user_id': self.env.user.id, 'permission': 'view',
            'expiry_date': fields.Datetime.add(fields.Datetime.now(), days=2),
        })
        with patch.object(type(self.env['mail.activity']), 'create', side_effect=ValueError('broken')), \
                self.assertLogs(MODELS, 'ERROR'):
            share._cron_check_expiring_shares()
        self.assertFalse(share.notification_sent)
        share._cron_check_expiring_shares()
        self.assertTrue(share.notification_sent)
