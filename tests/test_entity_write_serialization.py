# -*- coding: utf-8 -*-
# Part of odoo_ha_addon. See LICENSE file for full copyright and licensing details.
"""
How the WebSocket service writes entities, and how long its thread lives.

Every Home Assistant message is handled in its own asyncio task and written in
its own database transaction by a thread pool. Two events for one entity must
not be written at once: under REPEATABLE READ PostgreSQL rejects the second one
("could not serialize access due to concurrent update") and that state change
is lost.

Home Assistant is never contacted. In TestEntityWrites and TestServiceThread a
small in-memory table plays the transactions with the same first-committer-wins
rule; TestEntityWritesDatabase uses the real database.
"""
import asyncio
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
from odoo.addons.odoo_ha_addon.models.common import websocket_thread_manager as manager

HassWebSocketService = service_module.HassWebSocketService
SERVICE_LOGGER = service_module.__name__
MANAGER_LOGGER = manager.__name__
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


@tagged('post_install', '-at_install', 'ha_entity_write')
class TestServiceThread(BaseCase):

    def setUp(self):
        super().setUp()
        self.addCleanup(manager._websocket_connections.pop, DB_NAME, None)
        for name, value in (('WS_RETRY_SLEEP', 0.01), ('WS_GIVE_UP_COOLDOWN', 0.05)):
            patcher = patch.object(manager, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def _start_thread(self, connect_and_listen):
        patcher = patch.object(HassWebSocketService, 'connect_and_listen', connect_and_listen)
        patcher.start()
        self.addCleanup(patcher.stop)
        stop_event = threading.Event()
        thread = threading.Thread(
            target=manager._run_websocket_in_thread,
            args=(DB_NAME, 1, 'http://127.0.0.1:9', 'token', stop_event), daemon=True)
        manager._websocket_connections[DB_NAME] = {1: {'thread': thread, 'stop_event': stop_event, 'config': {}}}
        thread.start()
        self.addCleanup(thread.join, 5)
        self.addCleanup(stop_event.set)
        return thread, stop_event

    def test_thread_ends_after_the_service_gave_up(self):
        """A thread that stays alive counts as running: the cron monitor would
        never reconnect the instance again."""
        async def gave_up(service):
            return

        with self.assertLogs(MANAGER_LOGGER, level='WARNING'):
            thread, _stop_event = self._start_thread(gave_up)
            thread.join(5)

        self.assertFalse(thread.is_alive())
        self.assertNotIn(DB_NAME, manager._websocket_connections)

    def test_stop_ends_the_cool_down(self):
        async def gave_up(service):
            return

        with patch.object(manager, 'WS_GIVE_UP_COOLDOWN', 600):
            thread, stop_event = self._start_thread(gave_up)
            time.sleep(0.1)
            self.assertTrue(thread.is_alive(), 'the instance is not retried during the cool-down')
            stop_event.set()
            thread.join(5)

        self.assertFalse(thread.is_alive())

    def test_old_thread_leaves_the_record_of_its_successor(self):
        stopped = []

        async def run(service):
            while not stopped:
                await asyncio.sleep(0.01)

        with patch.object(HassWebSocketService, 'stop', lambda service: stopped.append(True)):
            thread, stop_event = self._start_thread(run)
            successor = {'thread': threading.current_thread(), 'stop_event': threading.Event(), 'config': {}}
            manager._websocket_connections[DB_NAME][1] = successor
            stop_event.set()
            thread.join(5)

        self.assertFalse(thread.is_alive())
        self.assertIs(manager._websocket_connections[DB_NAME][1], successor)
