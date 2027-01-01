# -*- coding: utf-8 -*-
# Part of odoo_ha_addon. See LICENSE file for full copyright and licensing details.
"""
The whole way from Home Assistant to the Odoo database and back.

The real WebSocket service talks to a fake Home Assistant on 127.0.0.1 (see
fake_home_assistant.py); a real Home Assistant is never contacted. Everything is
really committed, as the service works in transactions of its own, and removed again.
"""
import asyncio
import threading
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from unittest.mock import MagicMock, patch

from odoo import SUPERUSER_ID, api
from odoo.modules.registry import Registry
from odoo.sql_db import db_connect
from odoo.tests import BaseCase, get_db_name, tagged

from odoo.addons.odoo_ha_addon.models.common import hass_websocket_service as service_module
from odoo.addons.odoo_ha_addon.models.common import websocket_client, websocket_state

from .fake_home_assistant import TOKEN, FakeHomeAssistant

INTERVAL = 'odoo_ha_addon.ha_ws_heartbeat_interval'


class _CommittedCase(BaseCase):

    def setUp(self):
        super().setUp()
        # See TestEntityWritesDatabase
        patcher = patch.object(Registry, '_lock', threading.RLock())
        patcher.start()
        self.addCleanup(patcher.stop)

    @contextmanager
    def _transaction(self):
        with db_connect(get_db_name()).cursor() as cr:
            yield api.Environment(cr, SUPERUSER_ID, {})

    def _create_instance(self, url):
        with self._transaction() as env:
            instance_id = env['ha.instance'].create({
                'name': 'Live', 'api_url': url, 'api_token': TOKEN}).id
        self.addCleanup(self._remove, instance_id)
        return instance_id

    def _remove(self, instance_id):
        with self._transaction() as env:
            domain = [('ha_instance_id', '=', instance_id)]
            entities = env['ha.entity'].search(domain)
            env['ha.entity.history'].search([('entity_id', 'in', entities.ids)]).unlink()
            for model in ('ha.entity', 'ha.device', 'ha.area', 'ha.label', 'ha.ws.request.queue'):
                env[model].with_context(from_ha_sync=True).search(domain).unlink()
            env['ha.instance'].browse(instance_id).unlink()
            env.cr.execute("DELETE FROM ir_config_parameter WHERE key IN %s",
                           [tuple(websocket_state.parameter_keys(get_db_name(), instance_id))])

    def _entities(self, env, instance_id):
        return {entity.entity_id: entity for entity in env['ha.entity'].search([('ha_instance_id', '=', instance_id)])}


@tagged('post_install', '-at_install', 'ha_live')
class TestLiveConnection(_CommittedCase):

    def _connect(self, **home):
        home_assistant = FakeHomeAssistant(**home)
        home_assistant.__enter__()
        self.addCleanup(home_assistant.__exit__)
        self.instance_id = self._create_instance(home_assistant.url)
        with self._transaction() as env:
            env.cr.execute("DELETE FROM ir_config_parameter WHERE key = %s RETURNING value", [INTERVAL])
            self.assertFalse(env.cr.fetchall(), "the test needs the default")
            env['ir.config_parameter'].set_param(INTERVAL, '1')
        self.addCleanup(self._remove_interval)

        claim = websocket_state.InstanceClaim.acquire(get_db_name(), self.instance_id)
        self.addCleanup(claim.release)
        service = service_module.HassWebSocketService(
            db_name=get_db_name(), ha_url=home_assistant.url, ha_token=TOKEN, instance_id=self.instance_id,
            claim=claim)
        started = threading.Event()

        async def run():
            self.loop = asyncio.get_running_loop()
            started.set()
            await service.connect_and_listen()
            await service.drain(10)

        thread = threading.Thread(target=asyncio.run, args=(run(),), daemon=True)
        thread.start()
        started.wait(10)

        def stop():
            self.loop.call_soon_threadsafe(service.stop)
            thread.join(20)
        self.addCleanup(stop)
        self._wait(lambda: service._states_synced, "the states were not fetched")
        # The registries follow the states
        self._wait(lambda: home_assistant.received('config/device_registry/list'), "the registries were not fetched")
        self.service = service
        return home_assistant

    def _remove_interval(self):
        with self._transaction() as env:
            env['ir.config_parameter'].set_param(INTERVAL, False)

    def _wait(self, condition, message, seconds=15):
        end = time.monotonic() + seconds
        while not condition():
            if time.monotonic() > end:
                self.fail(message)
            time.sleep(0.05)

    def _wait_for_pings(self, home_assistant, count):
        count += len(home_assistant.received('ping'))
        self._wait(lambda: len(home_assistant.received('ping')) >= count, "no further ping")

    def _wait_for_states(self, states):
        found = {}

        def same():
            with self._transaction() as env:
                found.update({entity_id: entity.entity_state
                              for entity_id, entity in self._entities(env, self.instance_id).items()})
            return {entity_id: found.get(entity_id) for entity_id in states} == states
        self._wait(same, f"expected {states}, found {found}")

    def _data_time(self):
        with self._transaction() as env:
            return websocket_state.get_data_times(env.cr, [self.instance_id]).get(self.instance_id)

    def _call(self, *args, **kwargs):
        with self._transaction() as env:
            return websocket_client.get_websocket_client(env, instance_id=self.instance_id).call_websocket_api(
                *args, **kwargs)

    def test_many_entities_change_at_the_same_time(self):
        ids = [f'sensor.live_{number}' for number in range(25)]
        home_assistant = self._connect(states=dict.fromkeys(ids, 'start'))
        for value in ('1', '2', '3'):
            home_assistant.change_at_once([(entity_id, value) for entity_id in ids])
        self._wait_for_states(dict.fromkeys(ids, '3'))

    def test_repeated_commands(self):
        home_assistant = self._connect(states={'light.live': 'off'})
        command = {'domain': 'light', 'service': 'turn_on', 'service_data': {'entity_id': 'light.live'}}
        for _repeat in range(3):
            self.assertTrue(self._call('call_service', command)['success'])
        self._wait_for_states({'light.live': 'on'})
        self.assertEqual(len(home_assistant.received('call_service')), 3, "every command is sent exactly once")

        result = self._call('call_service', dict(command, service='boom'))
        self.assertEqual((result['success'], result['error_code']), (False, 'not_found'))
        self.assertNotIn('internal.invalid', str(result))
        self.assertEqual(self._call('no/such/command')['error_code'], 'unknown_command')
        # The connection goes on
        self.assertTrue(self._call('call_service', dict(command, service='turn_off'))['success'])
        self._wait_for_states({'light.live': 'off'})

    def test_unusual_states(self):
        home_assistant = self._connect(states={'sensor.live': '1'})
        for state in ('unavailable', '2', 'unknown', '', '-273.15', '1.7976931348623157e+308',
                      '21.400000000000002', '9' * 255, '"><b>\u958b\u555f \U0001f4a1'):
            home_assistant.change('sensor.live', state, {'note': state, 'nothing': None, 'list': [1, {'a': state}]})
            self._wait_for_states({'sensor.live': state})
        with self._transaction() as env:
            entity = self._entities(env, self.instance_id)['sensor.live']
            self.assertEqual(entity.attributes['list'][1]['a'], state)

    def test_history_follows_enable_record(self):
        home_assistant = self._connect(states={'sensor.live': '0'})

        def record(enable):
            with self._transaction() as env:
                self._entities(env, self.instance_id)['sensor.live'].enable_record = enable

        def change(state):
            home_assistant.change('sensor.live', state)
            self._wait_for_states({'sensor.live': state})
            with self._transaction() as env:
                return self._entities(env, self.instance_id)['sensor.live'].history_ids.sorted('id').mapped('entity_state')

        self.assertEqual(change('1'), [])
        record(True)
        self.assertEqual(change('2'), ['2'])
        self.assertEqual(change('3'), ['2', '3'])
        record(False)
        self.assertEqual(change('4'), ['2', '3'])

    def test_renamed_and_new_entities(self):
        home_assistant = self._connect(states={'sensor.live': '0'})
        home_assistant.registries['entity'] = [{'entity_id': 'sensor.live', 'name': 'New name', 'labels': []}]
        home_assistant.event('entity_registry_updated', {
            'action': 'update', 'entity_id': 'sensor.live', 'changes': {'name': 'Old name'}})

        def renamed():
            with self._transaction() as env:
                return self._entities(env, self.instance_id)['sensor.live'].name == 'New name'
        self._wait(renamed, "the new name did not arrive")

        home_assistant.change('sensor.added', '5', {'friendly_name': 'Added'})
        self._wait_for_states({'sensor.added': '5'})
        with self._transaction() as env:
            self.assertEqual(self._entities(env, self.instance_id)['sensor.added'].name, 'Added')

    def test_category_of_the_entities(self):
        """Entities from before the field was added get it with the next connection"""
        def entry(category):
            return [{'entity_id': 'number.live', 'name': 'Live', 'labels': [], 'entity_category': category}]

        home_assistant = self._connect(
            states={'number.live': '0', 'light.live': 'on'}, registries={'entity': entry('config')})

        def category():
            with self._transaction() as env:
                entities = self._entities(env, self.instance_id)
                self.assertFalse(entities['light.live'].entity_category)
                return entities['number.live'].entity_category
        self._wait(lambda: category() == 'config', "the category did not arrive")
        home_assistant.registries['entity'] = entry(None)
        home_assistant.event('entity_registry_updated', {
            'action': 'update', 'entity_id': 'number.live', 'changes': {'entity_category': 'config'}})
        self._wait(lambda: not category(), "the change did not arrive")

        with self._transaction() as env:
            env.cr.execute(
                "UPDATE ha_entity SET entity_category = 'config' WHERE ha_instance_id = %s AND entity_id = 'number.live'",
                [self.instance_id])
        self.service._sync_entity_categories_from_ha(entry('diagnostic'))
        self.assertEqual(category(), 'diagnostic')

    def test_data_time_follows_the_answers(self):
        """An open connection is no proof: the time stands still as soon as Home Assistant is silent"""
        home_assistant = self._connect(states={'sensor.live': '0'})
        self._wait(self._data_time, "no data time")
        first = self._data_time()
        self._wait(lambda: self._data_time() > first, "a quiet home is asked for a sign of life")
        self.assertTrue(home_assistant.received('ping'))

        # The time of the last answer is stored before the next ping is sent
        home_assistant.answers = False
        self._wait_for_pings(home_assistant, 2)
        last = self._data_time()
        self._wait_for_pings(home_assistant, 2)
        self.assertEqual(self._data_time(), last)
        with self._transaction() as env:
            self.assertEqual(env['ha.instance'].browse(self.instance_id).websocket_status, 'connected')

        home_assistant.answers = True
        self._wait(lambda: self._data_time() > last, "the time goes on with the answers")

    def test_answers_without_events_are_no_recent_data(self):
        """Home Assistant does not send the changes: the states stay as old as they were fetched"""
        with self.assertLogs(service_module.__name__, 'ERROR') as logs:
            home_assistant = self._connect(states={'sensor.live': '0'}, refused=['state_changed'])
            self._wait(self._data_time, "no data time")
            first = self._data_time()
            self._wait_for_pings(home_assistant, 3)
        self.assertEqual(self._data_time(), first)
        self.assertIn('does not send state_changed events', '\n'.join(logs.output))

    def test_history_is_asked_with_a_time_zone(self):
        home_assistant = self._connect(states={'sensor.live': '0'})
        moment = time.time() - 3600
        home_assistant.history['sensor.live'] = [{'s': '7', 'a': {}, 'lu': moment}]
        with self._transaction() as env:
            history = env['ha.entity.history']._fetch_history_via_websocket('sensor.live', self.instance_id)
        self.assertIn('7', str(history))
        [request] = home_assistant.received('history/stream')
        start, end = (datetime.fromisoformat(request[key]) for key in ('start_time', 'end_time'))
        self.assertTrue(start.tzinfo and end.tzinfo, "Home Assistant reads a time without zone in its own zone")
        self.assertLess(abs((datetime.now(timezone.utc) - end).total_seconds()), 60)


@tagged('post_install', '-at_install', 'ha_live')
class TestFirstSync(_CommittedCase):

    def test_entities_get_the_area_of_their_device(self):
        """
        The first "Sync Entities": entities and devices are new, and most
        entities have no area of their own but follow their device
        """
        instance_id = self._create_instance('http://live.invalid:8123')
        answers = {
            'get_states': [{'entity_id': entity_id, 'state': '1', 'attributes': {'friendly_name': entity_id},
                            'last_changed': '2026-01-15T04:30:00+00:00'}
                           for entity_id in ('sensor.follows', 'sensor.own', 'sensor.none')],
            'config/area_registry/list': [{'area_id': 'kitchen', 'name': 'Kitchen'}, {'area_id': 'attic', 'name': 'Attic'}],
            'config/device_registry/list': [{'id': 'meter', 'name': 'Meter', 'area_id': 'kitchen'}],
            'config/entity_registry/list': [
                {'entity_id': 'sensor.follows', 'device_id': 'meter', 'area_id': None},
                {'entity_id': 'sensor.own', 'device_id': 'meter', 'area_id': 'attic'},
                {'entity_id': 'sensor.none', 'device_id': None, 'area_id': None},
            ],
        }
        client = MagicMock()
        client.call_websocket_api_sync.side_effect = lambda kind, *args, **kwargs: answers[kind]
        thread = threading.current_thread()
        with patch.object(websocket_client, 'get_websocket_client', return_value=client), \
                patch.object(thread, 'testing', False, create=True):
            with self._transaction() as env:
                env['ha.area'].sync_areas_from_ha(instance_id=instance_id)
            with self._transaction() as env:
                notification = env['ha.instance'].browse(instance_id).action_sync_entities()
        self.assertEqual(notification['params']['type'], 'success')
        with self._transaction() as env:
            entities = self._entities(env, instance_id)
            self.assertEqual(
                {entity_id: entity.display_area_id.name for entity_id, entity in entities.items()},
                {'sensor.follows': 'Kitchen', 'sensor.own': 'Attic', 'sensor.none': False})
            counts = {area.name: area.entity_count for area in env['ha.area'].search([('ha_instance_id', '=', instance_id)])}
            self.assertEqual(counts, {'Kitchen': 1, 'Attic': 1})

        # A device that appears later: its entities must not stay without an area
        answers['get_states'].append({'entity_id': 'sensor.later', 'state': '1', 'attributes': {},
                                      'last_changed': '2026-01-15T04:30:00+00:00'})
        answers['config/device_registry/list'].append({'id': 'plug', 'name': 'Plug', 'area_id': 'attic'})
        answers['config/entity_registry/list'].append({'entity_id': 'sensor.later', 'device_id': 'plug', 'area_id': None})
        with patch.object(websocket_client, 'get_websocket_client', return_value=client), \
                patch.object(thread, 'testing', False, create=True), self._transaction() as env:
            env['ha.instance'].browse(instance_id).action_sync_entities()
        with self._transaction() as env:
            self.assertEqual(self._entities(env, instance_id)['sensor.later'].display_area_id.name, 'Attic')
