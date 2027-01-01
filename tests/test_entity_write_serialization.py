# -*- coding: utf-8 -*-
# Part of odoo_ha_addon. See LICENSE file for full copyright and licensing details.
"""
How the WebSocket service writes entities.

Every Home Assistant message is handled in its own asyncio task and written in
its own database transaction by a thread pool. Two events for one entity must
not be written at once: under REPEATABLE READ PostgreSQL rejects the second one
("could not serialize access due to concurrent update") and that state change
is lost.

Home Assistant is never contacted. In TestEntityWrites a small in-memory table
plays the transactions with the same first-committer-wins rule;
TestEntityWritesDatabase uses the real database.
"""
import asyncio
import json
import logging
import threading
import time
from contextlib import contextmanager
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import psycopg2.errors

from odoo import SUPERUSER_ID, api
from odoo.modules.registry import Registry
from odoo.sql_db import db_connect
from odoo.tests import BaseCase, get_db_name, tagged

from odoo.addons.odoo_ha_addon.models.common import hass_websocket_service as service_module
from odoo.addons.odoo_ha_addon.models.common.service_policy import ENTITY_CATEGORY_UNKNOWN

HassWebSocketService = service_module.HassWebSocketService
SERVICE_LOGGER = service_module.__name__
DB_NAME = 'ha_entity_write_test'


class _SerializationFailure(psycopg2.errors.SerializationFailure):
    pgcode = '40001'


class _UniqueViolation(psycopg2.errors.UniqueViolation):
    pgcode = '23505'


class _Database:
    """ha.entity rows carry a version; a transaction that changed a row which
    somebody else committed since it was read is rejected, as in PostgreSQL."""

    def __init__(self, states=None, write_seconds=0.02):
        self.write_seconds = write_seconds
        self.lock = threading.Lock()
        self.rows = {entity_id: (1, {'entity_state': state}) for entity_id, state in (states or {}).items()}
        self.history = []  # (entity_id, state), in commit order
        self.rejected = 0
        self.transactions = 0
        self.writers = {}  # entity_id -> transactions working on it now
        self.most_writers_per_entity = 0
        self.most_writers = 0
        self.other_writer = None  # called before a commit check, to interfere

    def db_connect(self, db_name):
        return SimpleNamespace(cursor=lambda: _Cursor(self))

    def state(self, entity_id):
        return self.rows[entity_id][1]['entity_state']

    def commit_elsewhere(self, entity_id, state):
        """Another transaction changes the row and commits"""
        with self.lock:
            version = self.rows.get(entity_id, (0, {}))[0]
            self.rows[entity_id] = (version + 1, {'entity_state': state})

    def begin_work(self, entity_id):
        with self.lock:
            self.writers[entity_id] = self.writers.get(entity_id, 0) + 1
            self.most_writers_per_entity = max(self.most_writers_per_entity, self.writers[entity_id])
            self.most_writers = max(self.most_writers, sum(self.writers.values()))

    def end_work(self, entity_id):
        with self.lock:
            self.writers[entity_id] -= 1


class _Cursor:
    def __init__(self, database):
        self.database = database
        self.changes = {}  # entity_id -> (version read, new values)
        self.history = []
        self.working_on = []

    def __enter__(self):
        with self.database.lock:
            self.database.transactions += 1
        return self

    def __exit__(self, *exc_info):
        for entity_id in self.working_on:
            self.database.end_work(entity_id)
        return False

    def execute(self, query, params=None, log_exceptions=True):
        """The row lock; this table has none and rejects at the commit"""

    def check(self):
        if self.database.other_writer:
            self.database.other_writer()
        for entity_id, (version, values) in self.changes.items():
            if self.database.rows.get(entity_id, (0, None))[0] != version:
                self.database.rejected += 1
                if not version:
                    raise _UniqueViolation('duplicate key value violates unique constraint')
                raise _SerializationFailure('could not serialize access due to concurrent update')

    def commit(self):
        self.check()
        with self.database.lock:
            for entity_id, (version, values) in self.changes.items():
                if self.database.rows.get(entity_id, (0, None))[0] != version:
                    self.database.rejected += 1
                    raise _SerializationFailure('could not serialize access due to concurrent update')
            for entity_id, (version, values) in self.changes.items():
                self.database.rows[entity_id] = (version + 1, values)
            self.database.history.extend(self.history)
            self.changes = {}
            self.history = []


class _Record:
    enable_record = True

    def __init__(self, cr, entity_id, version, values):
        self.cr, self.id, self.version, self.values = cr, entity_id, version, values

    def __bool__(self):
        return self.values is not None

    @property
    def entity_state(self):
        return self.values['entity_state']

    def write(self, values):
        self.cr.changes[self.id] = (self.version, dict(self.values, **values))


class _Env:
    def __init__(self, cr, uid, context):
        self.cr = cr

    def __getitem__(self, model):
        return {
            'ha.entity': SimpleNamespace(search=self._search, create=self._create),
            'ha.entity.history': SimpleNamespace(create=self._create_history),
            'ha.realtime.update': SimpleNamespace(_notify_entity_state_change=lambda *a, **kw: None),
        }[model]

    def _search(self, domain, limit=None):
        entity_id = domain[0][2]
        database = self.cr.database
        with database.lock:
            version, values = database.rows.get(entity_id, (0, None))
        database.begin_work(entity_id)
        self.cr.working_on.append(entity_id)
        time.sleep(database.write_seconds)
        return _Record(self.cr, entity_id, version, values)

    def _create(self, values):
        entity_id = values['entity_id']
        self.cr.changes[entity_id] = (0, dict(values))
        return _Record(self.cr, entity_id, 0, dict(values))

    def _create_history(self, values):
        self.cr.history.append((values['entity_id'], values['entity_state']))


def _state_event(entity_id, state):
    return {'id': 1, 'type': 'event', 'event': {'event_type': 'state_changed', 'data': {
        'entity_id': entity_id,
        'old_state': None,
        'new_state': {'entity_id': entity_id, 'state': state, 'attributes': {}},
    }}}


@tagged('post_install', '-at_install', 'ha_entity_write')
class TestEntityWrites(BaseCase):

    def _service(self, database):
        for target, value in (
            ('db', database),
            ('api', SimpleNamespace(Environment=_Env)),
        ):
            patcher = patch.object(service_module, target, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        return HassWebSocketService(
            db_name=DB_NAME, ha_url='http://127.0.0.1:9', ha_token='token', instance_id=1)

    def _receive(self, service, *messages):
        """Dispatch messages the way _listen_messages does: one task each"""
        async def receive():
            await asyncio.gather(*[asyncio.create_task(service._handle_message(m)) for m in messages])
        asyncio.run(receive())

    def test_events_for_one_entity_are_written_one_by_one_in_order(self):
        database = _Database({'sensor.power': 'start'})
        service = self._service(database)
        states = [str(number) for number in range(8)]

        self._receive(service, *[_state_event('sensor.power', state) for state in states])

        self.assertEqual(database.rejected, 0)
        self.assertEqual(database.most_writers_per_entity, 1)
        self.assertEqual(database.state('sensor.power'), states[-1])
        self.assertEqual(database.history, [('sensor.power', state) for state in states])

    def test_a_subscription_is_written_one_by_one_in_order(self):
        """The result and the events of a subscription arrive together and change one row"""
        service = self._service(_Database())
        written, busy = [], []

        def write(request_id, *args):
            busy.append(request_id)
            time.sleep(0.02)
            written.append((busy.count(request_id), args[-1]))
            busy.remove(request_id)

        async def send(text):
            # The answer is here before send() returns
            number = json.loads(text)['id']
            await asyncio.gather(*[asyncio.create_task(service._handle_message(message)) for message in (
                {'id': number, 'type': 'result', 'success': True},
                {'id': number, 'type': 'event', 'event': 'first'},
                {'id': number, 'type': 'event', 'event': 'second'},
            )])

        service._websocket = SimpleNamespace(send=send)
        service._update_subscription_status = service._add_event_to_subscription = write
        asyncio.run(service._process_subscription_request(
            {'message_type': 'history/stream', 'request_id': 'history'}, {}))
        self.assertEqual(written, [(1, 'subscribed'), (1, 'first'), (1, 'second')])

    def test_different_entities_are_still_written_in_parallel(self):
        entity_ids = ['sensor.a', 'sensor.b', 'sensor.c', 'sensor.d']
        database = _Database(dict.fromkeys(entity_ids, 'start'), write_seconds=0.1)
        service = self._service(database)

        self._receive(service, *[_state_event(entity_id, 'on') for entity_id in entity_ids])

        self.assertGreater(database.most_writers, 1)
        self.assertEqual([database.state(entity_id) for entity_id in entity_ids], ['on'] * 4)

    def test_first_events_of_a_new_entity_create_it_once(self):
        database = _Database()
        service = self._service(database)
        service._fetch_and_sync_entity_registry_full = AsyncMock()

        self._receive(service, _state_event('light.new', 'on'), _state_event('light.new', 'off'))

        self.assertEqual(database.rejected, 0)
        self.assertEqual(database.state('light.new'), 'off')
        service._fetch_and_sync_entity_registry_full.assert_awaited_once_with('light.new')

    def test_registry_sync_does_not_overlap_the_state_write(self):
        database = _Database({'switch.pump': 'off'}, write_seconds=0.1)
        service = self._service(database)
        service.send_request = AsyncMock(return_value={'name': 'Pump', 'labels': []})

        def registry_write(entity_id, *args):
            database.begin_work(entity_id)
            time.sleep(database.write_seconds)
            database.end_work(entity_id)
        service._sync_entity_registry_full_from_ha = registry_write
        registry_event = {'id': 4, 'type': 'event', 'event': {
            'event_type': 'entity_registry_updated',
            'data': {'action': 'create', 'entity_id': 'switch.pump'},
        }}

        self._receive(service, _state_event('switch.pump', 'on'), registry_event)

        self.assertEqual(database.most_writers_per_entity, 1)
        self.assertEqual(database.state('switch.pump'), 'on')

    def test_write_rejected_by_another_writer_is_run_again(self):
        database = _Database({'sensor.door': 'closed'})
        service = self._service(database)

        def once():
            database.other_writer = None
            database.commit_elsewhere('sensor.door', 'ajar')
        database.other_writer = once

        self._receive(service, _state_event('sensor.door', 'open'))

        self.assertEqual(database.rejected, 1)
        self.assertEqual(database.transactions, 2)
        self.assertEqual(database.state('sensor.door'), 'open')
        self.assertEqual(database.history, [('sensor.door', 'open')])

    def test_entity_created_by_another_writer_is_updated(self):
        database = _Database()
        service = self._service(database)
        service._fetch_and_sync_entity_registry_full = AsyncMock()

        def once():
            database.other_writer = None
            database.commit_elsewhere('light.new', 'off')
        database.other_writer = once

        self._receive(service, _state_event('light.new', 'on'))

        self.assertEqual(database.transactions, 2)
        self.assertEqual(database.state('light.new'), 'on')
        service._fetch_and_sync_entity_registry_full.assert_not_awaited()

    def test_retries_are_bounded(self):
        database = _Database({'sensor.door': 'closed'}, write_seconds=0)
        service = self._service(database)
        database.other_writer = lambda: database.commit_elsewhere('sensor.door', 'ajar')

        with patch.object(service_module, '_DB_RETRY_DELAY', 0), \
                self.assertLogs(SERVICE_LOGGER, level='ERROR') as logs:
            self.assertFalse(service._sync_update_entity('sensor.door', {'state': 'open'}))

        self.assertEqual(database.transactions, service_module._DB_MAX_TRIES)
        self.assertIn('Error in sync entity update for instance 1', logs.output[-1])
        self.assertEqual(database.history, [])

    def test_other_database_errors_are_not_retried(self):
        database = _Database({'sensor.door': 'closed'}, write_seconds=0)
        service = self._service(database)

        def broken():
            raise psycopg2.errors.UndefinedColumn('no such column')
        database.other_writer = broken

        with self.assertLogs(SERVICE_LOGGER, level='ERROR'):
            self.assertFalse(service._sync_update_entity('sensor.door', {'state': 'open'}))

        self.assertEqual(database.transactions, 1)


@tagged('post_install', '-at_install', 'ha_entity_write')
class TestEntityWritesDatabase(BaseCase):
    """Real transactions: the records are committed and removed again"""

    def setUp(self):
        super().setUp()
        # The main thread holds this lock while the tests run; the threads of
        # the service would wait for it forever
        patcher = patch.object(Registry, '_lock', threading.RLock())
        patcher.start()
        self.addCleanup(patcher.stop)
        with self._transaction() as env:
            instance = env['ha.instance'].create({
                'name': 'Entity writes', 'api_url': 'http://entity-writes.invalid:8123', 'api_token': 'token',
            })
            env['ha.entity'].create({
                'entity_id': 'sensor.power', 'domain': 'sensor', 'name': 'Power', 'entity_state': 'start',
                'enable_record': True, 'ha_instance_id': instance.id,
            })
            self.instance_id = instance.id
        self.addCleanup(self._remove)
        self.service = HassWebSocketService(
            db_name=get_db_name(), ha_url='http://127.0.0.1:9', ha_token='token', instance_id=self.instance_id)

    @contextmanager
    def _transaction(self):
        with db_connect(get_db_name()).cursor() as cr:
            yield api.Environment(cr, SUPERUSER_ID, {})

    def _entity(self, env):
        return env['ha.entity'].search([('ha_instance_id', '=', self.instance_id)])

    def _remove(self):
        with self._transaction() as env:
            entity = self._entity(env)
            env['ha.entity.history'].search([('entity_id', 'in', entity.ids)]).unlink()
            entity.with_context(from_ha_sync=True).unlink()
            env['ha.instance'].browse(self.instance_id).unlink()

    def _receive(self, states):
        async def receive():
            await asyncio.gather(*[
                asyncio.create_task(self.service._handle_message(_state_event('sensor.power', state)))
                for state in states
            ])
        asyncio.run(receive())

    def _check(self, states):
        with self._transaction() as env:
            entity = self._entity(env)
            self.assertEqual(entity.entity_state, states[-1])
            history = env['ha.entity.history'].search([('entity_id', '=', entity.id)], order='id')
            self.assertEqual(history.mapped('entity_state'), states)

    def test_many_events_of_one_entity(self):
        states = [str(number) for number in range(20)]
        with self.assertNoLogs('odoo.sql_db', level='ERROR'), self.assertNoLogs(SERVICE_LOGGER, level='ERROR'):
            self._receive(states)
        self._check(states)

    def test_another_transaction_changes_the_entity(self):
        with self.assertNoLogs('odoo.sql_db', level='ERROR'), \
                self.assertLogs(SERVICE_LOGGER, level=logging.INFO) as logs:  # Odoo gives 'INFO' the level 25
            with self._transaction() as env:
                self._entity(env).with_context(from_ha_sync=True).name = 'Changed meanwhile'
                env.flush_all()
                receiver = threading.Thread(target=self._receive, args=(['1', '2'],))
                receiver.start()
                time.sleep(0.5)  # the first event waits for the lock of this transaction
            receiver.join(10)
        self.assertFalse(receiver.is_alive())
        self.assertIn('retrying (1/4)', ''.join(logs.output))
        self._check(['1', '2'])
        with self._transaction() as env:
            self.assertEqual(self._entity(env).name, 'Changed meanwhile')

    def _while_another_transaction_changes(self, table, write, *args):
        """Run a write of the service that finds the rows locked and then changed"""
        with self.assertNoLogs('odoo.sql_db', level='ERROR'), self.assertNoLogs(SERVICE_LOGGER, level='ERROR'), \
                self.assertLogs(SERVICE_LOGGER, level=logging.INFO) as logs:
            with self._transaction() as env:
                env.cr.execute(f"UPDATE {table} SET write_date = now() WHERE ha_instance_id = %s", [self.instance_id])
                writer = threading.Thread(target=write, args=args)
                writer.start()
                time.sleep(0.2)
            writer.join(10)
        self.assertFalse(writer.is_alive())
        self.assertIn('retrying (1/4)', ''.join(logs.output))

    def test_registry_changes_while_another_transaction_changes_the_same_rows(self):
        service = self.service
        service._batch_sync_labels_from_ha([{'label_id': 'indoor', 'name': 'Indoor'}])
        service._batch_sync_areas_from_ha([{'area_id': 'attic', 'name': 'Attic'}])
        service._batch_sync_devices_from_ha([{'id': 'meter', 'name': 'Meter'}])

        for write, args in (
            (service._sync_entity_name_from_ha, ('sensor.power', 'Renamed')),
            (service._sync_entity_area_from_ha, ('sensor.power', 'attic')),
            (service._sync_entity_labels_from_ha, ('sensor.power', ['indoor'])),
            (service._update_entities_device_relationship, ('meter', [{'entity_id': 'sensor.power'}])),
        ):
            self._while_another_transaction_changes('ha_entity', write, *args)
        with self._transaction() as env:
            entity = self._entity(env)
            self.assertEqual(
                (entity.name, entity.area_id.name, entity.label_ids.name, entity.device_id.name),
                ('Renamed', 'Attic', 'Indoor', 'Meter'))

        self._while_another_transaction_changes(
            'ha_entity', service._sync_entity_registry_full_from_ha, 'sensor.power', None, None, 'Full', [])
        with self._transaction() as env:
            entity = self._entity(env)
            self.assertEqual((entity.name, entity.area_id, entity.label_ids, entity.device_id), (
                'Full', env['ha.area'], env['ha.label'], env['ha.device']))

        for table, write, item in (
            ('ha_label', service._batch_sync_labels_from_ha, {'label_id': 'indoor', 'name': 'Inside'}),
            ('ha_area', service._batch_sync_areas_from_ha, {'area_id': 'attic', 'name': 'Loft'}),
            ('ha_device', service._batch_sync_devices_from_ha, {'id': 'meter', 'name': 'Plug'}),
        ):
            self._while_another_transaction_changes(table, write, [item])
        with self._transaction() as env:
            self.assertEqual(
                [env[model].search([('ha_instance_id', '=', self.instance_id)]).name
                 for model in ('ha.label', 'ha.area', 'ha.device')],
                ['Inside', 'Loft', 'Plug'])

        for table, write, item in (
            ('ha_label', service._sync_label_remove_from_ha, 'indoor'),
            ('ha_area', service._sync_area_remove_from_ha, 'attic'),
            ('ha_device', service._sync_device_remove_from_ha, 'meter'),
            ('ha_entity', service._sync_entity_remove_from_ha, 'sensor.power'),
        ):
            self._while_another_transaction_changes(table, write, item)
        with self._transaction() as env:
            for model in ('ha.label', 'ha.area', 'ha.device', 'ha.entity'):
                self.assertFalse(env[model].search([('ha_instance_id', '=', self.instance_id)]), model)

    def test_states_are_fetched_after_a_connect(self):
        """What changed without a connection is written once; a newer event wins over the answer"""
        service = self.service
        websocket = service._websocket = object()
        old, new, newest = ('2026-01-01T00:00:0%d+00:00' % second for second in range(3))
        with self._transaction() as env:
            env['ha.entity'].create([{
                'entity_id': entity_id, 'domain': 'sensor', 'entity_state': state, 'attributes': {'a': 1},
                'enable_record': True, 'ha_instance_id': self.instance_id,
            } for entity_id, state in (('sensor.same', 'same'), ('sensor.missed', 'before'))])

        def state(entity_id, value, updated=new):
            return {'entity_id': entity_id, 'state': value, 'attributes': {'a': 1},
                    'last_changed': old, 'last_updated': updated}

        def event(entity_id, value, updated):
            service._tasks.add(asyncio.create_task(service._handle_state_changed(
                {'entity_id': entity_id, 'new_state': state(entity_id, value, updated)})))

        async def send_request(message_type, **kwargs):
            if message_type != 'get_states':
                return []
            # These were on their way before the answer, or arrive just after it
            event('sensor.power', 'older', old)
            asyncio.get_running_loop().call_soon(event, 'sensor.missed', 'newest', newest)
            return [state('sensor.same', 'same'), state('sensor.power', 'answer'), state('sensor.missed', 'answer'),
                    state('sensor.created', 'answer'), state('Not valid', 'x')]
        service.send_request = send_request
        writes = []
        write = service._sync_update_entity
        service._sync_update_entity = lambda entity_id, *args: writes.append(entity_id) or write(entity_id, *args)

        async def connect():
            await service._initial_sync(websocket)
            await service.drain(10)
        asyncio.run(connect())

        with self._transaction() as env:
            entities = {entity.entity_id: entity for entity in self._entity(env)}
            self.assertEqual({entity_id: entity.entity_state for entity_id, entity in entities.items()}, {
                'sensor.same': 'same', 'sensor.power': 'answer', 'sensor.missed': 'newest', 'sensor.created': 'answer'})
            self.assertEqual(entities['sensor.power'].history_ids.sorted('id').mapped('entity_state'), ['older', 'answer'])
            # With the times of Home Assistant, as in the history that is fetched from it
            self.assertEqual(str(entities['sensor.created'].last_changed), '2026-01-01 00:00:00')
        self.assertNotIn('sensor.same', writes)

    def test_registry_change_cut_off_by_a_restart(self):
        """The answer of Home Assistant is lost with the connection: the next one gets the change"""
        service = self.service
        first, second = object(), object()

        async def lost(*args, **kwargs):
            raise ConnectionError('lost')

        async def answers(message_type, **kwargs):
            return [{'entity_id': 'sensor.power', 'name': 'Renamed'}, {'entity_id': 'sensor.other', 'name': 'Other'}] \
                if message_type == 'config/entity_registry/list' else []

        async def run():
            service._websocket, service.send_request = first, lost
            with self.assertLogs(SERVICE_LOGGER, level='ERROR'):
                await service._handle_entity_registry_updated(
                    {'action': 'update', 'entity_id': 'sensor.power', 'changes': {'name': 'Power'}})
            service._websocket, service.send_request = second, answers
            await service._initial_sync(second)
        asyncio.run(run())

        self.assertFalse(service._unfinished_entities)
        with self._transaction() as env:
            self.assertEqual(self._entity(env).name, 'Renamed')

    def _categories(self):
        with self._transaction() as env:
            return {entity.entity_id: entity.entity_category or None for entity in self._entity(env)}

    def _add_entity(self, entity_id):
        with self._transaction() as env:
            env['ha.entity'].create({
                'entity_id': entity_id, 'domain': 'number', 'name': entity_id, 'ha_instance_id': self.instance_id})

    def test_categories_while_another_transaction_changes_the_same_rows(self):
        self._add_entity('number.second')
        self._while_another_transaction_changes('ha_entity', self.service._sync_entity_categories_from_ha, [
            {'entity_id': 'sensor.power', 'entity_category': 'diagnostic'},
            {'entity_id': 'number.second', 'entity_category': 'config'}])
        self.assertEqual(self._categories(), {'sensor.power': 'diagnostic', 'number.second': 'config'})

    def test_categories_that_are_not_known_yet(self):
        """After an upgrade: the first list settles every entity, also those without a registry entry"""
        self._add_entity('number.second')
        self._add_entity('number.not_registered')
        with self._transaction() as env:
            self._entity(env).with_context(from_ha_sync=True).entity_category = ENTITY_CATEGORY_UNKNOWN
        # Home Assistant that still starts may know no entity at all: asked again, nothing is settled
        service, websocket = self.service, object()

        async def answers(message_type, **kwargs):
            return []

        async def run():
            service._websocket, service.send_request = websocket, answers
            await service._sync_unfinished_registry_changes(websocket, {'sensor.power'})
        asyncio.run(run())
        self.assertTrue(service._categories_retry_at)
        self.assertEqual(service._unfinished_entities, {'sensor.power'})
        self.assertEqual(set(self._categories().values()), {ENTITY_CATEGORY_UNKNOWN})
        self.assertTrue(self.service._sync_entity_categories_from_ha([
            {'entity_id': 'sensor.power', 'entity_category': None},
            {'entity_id': 'number.second', 'entity_category': 'config'}]))
        self.assertEqual(self._categories(), {
            'sensor.power': None, 'number.second': 'config', 'number.not_registered': None})

    def test_category_comes_with_the_device(self):
        """A device event connects its entities: never without their category, which decides about the controls"""
        service = self.service
        service._batch_sync_devices_from_ha([{'id': 'meter', 'name': 'Meter'}])
        for entity_id in ('number.setting', 'number.plain', 'number.without_answer', 'number.changed'):
            self._add_entity(entity_id)

        async def answers(message_type, **kwargs):
            # The category of one entity changes after the list was made; its event cannot be written yet
            if message_type == 'config/entity_registry/list':
                await service._handle_entity_registry_updated({
                    'action': 'update', 'entity_id': 'number.changed', 'changes': {'entity_category': None}})
                return [
                    {'entity_id': 'number.setting', 'device_id': 'meter', 'entity_category': 'config'},
                    {'entity_id': 'number.plain', 'device_id': 'meter', 'entity_category': None},
                    {'entity_id': 'number.without_answer', 'device_id': 'meter'},
                    {'entity_id': 'number.changed', 'device_id': 'meter', 'entity_category': None},
                    {'entity_id': 'sensor.power', 'device_id': None, 'entity_category': 'config'}]
            return None
        service.send_request = answers
        asyncio.run(service._sync_device_entities_relationship('meter'))

        self.assertEqual(self._categories(), {
            'sensor.power': None, 'number.setting': 'config', 'number.plain': None,
            'number.without_answer': ENTITY_CATEGORY_UNKNOWN, 'number.changed': None})
        with self._transaction() as env:
            connected = self._entity(env).filtered('device_id').mapped('entity_id')
        self.assertEqual(set(connected), {'number.setting', 'number.plain', 'number.without_answer'})
        self.assertIn('number.changed', service._unfinished_entities)
        self.assertFalse(service._category_watchers)

    def test_categories_are_tried_again(self):
        """Neither a refused request nor a refused write waits for the next connection"""
        service = self.service
        websocket = object()
        entry = {'entity_id': 'sensor.power', 'entity_category': 'config'}
        refuse_request = refuse_write = True

        async def answers(message_type, **kwargs):
            if message_type == 'config/entity_registry/list':
                if refuse_request:
                    raise ConnectionError('refused')
                return [entry]
            return []

        run_in_transaction = service._run_in_transaction

        def transaction(work, description):
            if refuse_write and 'categories' in description:
                raise RuntimeError('refused')
            return run_in_transaction(work, description)

        async def run():
            nonlocal refuse_request, refuse_write
            service._websocket, service.send_request, service._run_in_transaction = websocket, answers, transaction
            with self.assertLogs(SERVICE_LOGGER, level='ERROR'):
                await service._initial_sync(websocket)
            self.assertIsNone(service._retry_entity_categories(websocket), "not at once")

            refuse_request = False
            service._categories_retry_at = 1
            with self.assertLogs(SERVICE_LOGGER, level='ERROR'):
                await service._retry_entity_categories(websocket)
            self.assertEqual(self._categories(), {'sensor.power': None})

            refuse_write = False
            service._categories_retry_at = 1
            self.assertIsNone(service._retry_entity_categories(None), "no connection")
            await service._retry_entity_categories(websocket)
            self.assertEqual(self._categories(), {'sensor.power': 'config'})
            self.assertIsNone(service._categories_retry_at)
            self.assertIsNone(service._retry_entity_categories(websocket), "nothing left to do")
        asyncio.run(run())

    def test_category_that_changes_while_all_are_fetched(self):
        """The list of Home Assistant is older than the event: it must not bring back the old category"""
        service = self.service
        websocket = object()
        self._add_entity('number.second')

        async def answers(message_type, **kwargs):
            if message_type == 'config/entity_registry/get':
                return {'entity_id': 'sensor.power', 'name': 'New', 'entity_category': 'diagnostic'}
            if message_type != 'config/entity_registry/list':
                return []
            await service._handle_entity_registry_updated({
                'action': 'update', 'entity_id': 'sensor.power', 'changes': {'entity_category': None, 'name': 'Old'}})
            return [{'entity_id': entity_id, 'name': 'Old', 'entity_category': 'config'}
                    for entity_id in ('sensor.power', 'number.second')]

        async def run():
            service._websocket, service.send_request = websocket, answers
            service._unfinished_entities.add('sensor.power')
            await service._initial_sync(websocket)
        asyncio.run(run())
        self.assertEqual(self._categories(), {'sensor.power': 'diagnostic', 'number.second': 'config'})
        with self._transaction() as env:
            self.assertIn('New', self._entity(env).mapped('name'))
