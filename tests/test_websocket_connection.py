# -*- coding: utf-8 -*-
# Part of odoo_ha_addon. See LICENSE file for full copyright and licensing details.
"""
When the WebSocket service connects, waits and stops, which process may do it,
and what the user is told. Home Assistant is never contacted.
"""
import asyncio
import contextlib
import json
import logging
import threading
import time
from concurrent.futures import Future, ThreadPoolExecutor
from types import SimpleNamespace
from unittest.mock import Mock, patch

import requests

from odoo.modules.registry import Registry
from odoo.sql_db import db_connect
from odoo.tests import BaseCase, HttpCase, TransactionCase, get_db_name, tagged
from odoo.tools import mute_logger

from odoo.addons.odoo_ha_addon import hooks
from odoo.addons.odoo_ha_addon.models import ha_entity_history
from odoo.addons.odoo_ha_addon.models.common import hass_rest_api
from odoo.addons.odoo_ha_addon.models.common import hass_websocket_service as service_module
from odoo.addons.odoo_ha_addon.models.common import websocket_state
from odoo.addons.odoo_ha_addon.models.common import websocket_thread_manager as manager
from odoo.addons.odoo_ha_addon.models.common.websocket_state import InstanceClaim, get_connection_state

SERVICE_LOGGER = service_module.__name__
MANAGER_LOGGER = manager.__name__
REJECTED = service_module.HassRejectedError('Invalid access token', 'auth')
CONFIG = ('http://ha.invalid:8123', 'token', None)
# Not the ID of an instance
INSTANCE_ID = 2000000001


class _Claim:
    """The database side of a service, in memory"""

    def __init__(self, config=CONFIG, state=None):
        self.instance_id = INSTANCE_ID
        self.config = config
        self.state = state or {}
        self.states = []
        self.released = threading.Event()
        self.executor = ThreadPoolExecutor(1)

    def read_config(self):
        if isinstance(self.config, Exception):
            raise self.config
        return self.config

    def read_state(self):
        return dict(self.state)

    def write_state(self, state):
        self.state = state
        self.states.append((state.get('status'), state.get('reason')))

    def release(self):
        self.executor.shutdown()
        self.released.set()


@tagged('post_install', '-at_install', 'ha_ws_connection')
class TestConnectionAttempts(BaseCase):

    def setUp(self):
        super().setUp()
        self.attempts = []  # (token, seconds since the start)
        self.outcome = lambda: REJECTED  # what an attempt ends with

    def _run(self, claim, during):
        """Run connect_and_listen() while during(service) runs; every attempt ends with self.outcome()"""
        start = time.monotonic()
        url, token, restart = claim.config
        service = service_module.HassWebSocketService(
            db_name='unused', ha_url=url, ha_token=token, instance_id=INSTANCE_ID, claim=claim, restart_request=restart)

        async def connect_once():
            self.attempts.append((service.ha_token, time.monotonic() - start))
            error = self.outcome()
            if error:
                raise error

        async def main():
            task = asyncio.create_task(service.connect_and_listen())
            await during(service)
            service.stop()
            await asyncio.wait_for(task, 2)

        with patch.object(service, '_connect_once', connect_once), \
                patch.object(service, '_notify_status_with_env'), \
                self.assertLogs(SERVICE_LOGGER, level=logging.INFO):
            asyncio.run(main())
        return service

    async def _attempt(self, number):
        for _i in range(200):
            if len(self.attempts) >= number:
                return await asyncio.sleep(0.05)
            await asyncio.sleep(0.01)
        self.fail(f'{len(self.attempts)} attempts instead of {number}')

    def test_a_rejected_token_is_not_tried_again_soon(self):
        claim = _Claim()

        async def during(service):
            await asyncio.sleep(0.3)
        self._run(claim, during)

        self.assertEqual(len(self.attempts), 1)
        self.assertEqual(claim.states, [('connecting', None), ('error', 'auth')])
        self.assertAlmostEqual(claim.state['next_attempt'], time.time() + 300, delta=5)

    def test_the_wait_grows_with_every_rejection(self):
        claim = _Claim()

        async def during(service):
            await self._attempt(4)
            await asyncio.sleep(0.3)
        with patch.object(service_module, 'WS_REJECTED_RETRY_DELAYS', (0.05, 0.1, 0.2, 60)):
            self._run(claim, during)

        times = [seconds for _token, seconds in self.attempts]
        self.assertEqual(len(times), 4)
        for wait, before, after in zip((0.05, 0.1, 0.2), times, times[1:]):
            self.assertGreaterEqual(after - before, wait * 0.9)
        self.assertEqual(claim.state['rejections'], 4)

    def test_a_new_token_or_a_restart_ends_the_wait(self):
        async def during(service):
            await self._attempt(1)
            service.reconnect('http://ha.invalid:8123', 'new token')
            await self._attempt(2)
            service.reconnect('http://ha.invalid:8123', 'new token', '1')
            await self._attempt(3)
        claim = _Claim()
        self._run(claim, during)

        self.assertEqual([token for token, _seconds in self.attempts], ['token', 'new token', 'new token'])
        self.assertLess(self.attempts[-1][1], 1)
        self.assertEqual((claim.state['rejections'], claim.state['restart']), (1, '1'))

    def test_another_process_goes_on_with_the_wait(self):
        async def nothing(service):
            await asyncio.sleep(0.1)
        first = _Claim()
        self._run(first, nothing)
        self.attempts.clear()

        self._run(_Claim(state=first.state), nothing)
        self.assertEqual(self.attempts, [])

        # but not with another configuration, or after a restart by the user
        for config in (('http://ha.invalid:8123', 'other', None), ('http://ha.invalid:8123', 'token', '1')):
            self.attempts.clear()
            self._run(_Claim(config, state=first.state), nothing)
            self.assertEqual(len(self.attempts), 1, config)

        # and when the wait is over it goes on growing
        claim = _Claim(state=dict(first.state, next_attempt=time.time() - 1))
        self._run(claim, nothing)
        self.assertEqual(claim.state['rejections'], 2)

    def test_the_service_starts_over_after_it_gave_up(self):
        self.outcome = lambda: OSError('connection refused')
        claim = _Claim()

        async def during(service):
            service._retry_delays = [0]
            await self._attempt(7)
        with patch.object(service_module, 'WS_GIVE_UP_COOLDOWN', 0.2):
            self._run(claim, during)

        self.assertEqual(claim.states[:11], [('connecting', None), ('connecting', 'retry')] * 4 + [
            ('connecting', None), ('error', 'unreachable'), ('connecting', None)])
        self.assertGreater(self.attempts[5][1] - self.attempts[4][1], 0.15)

    def test_stop_ends_an_attempt_that_hangs(self):
        async def hang(service):
            await asyncio.sleep(0.05)
        claim = _Claim()
        service = service_module.HassWebSocketService(
            db_name='unused', ha_url=CONFIG[0], ha_token='token', instance_id=INSTANCE_ID, claim=claim)

        async def main():
            task = asyncio.create_task(service.connect_and_listen())
            await asyncio.sleep(0.05)
            service.stop()
            await asyncio.wait_for(task, 1)
        with patch.object(service, '_connect_once', lambda: asyncio.sleep(60)):
            asyncio.run(main())

    def test_answers_to_a_ping_are_no_data_without_the_events(self):
        """The states are only known to be recent while Home Assistant sends their changes"""
        for refused, grows in ((None, True), ('state_changed', False), ('label_registry_updated', True)):
            with self.subTest(refused=refused):
                claim = _Claim()
                claim.times = []
                claim.write_data_time = claim.times.append
                service = service_module.HassWebSocketService(
                    db_name='unused', ha_url='', ha_token='', instance_id=INSTANCE_ID, claim=claim)
                service._running = True

                async def send(text):
                    message = json.loads(text)
                    service._last_received = time.time()
                    answer = {'type': 'pong'} if message['type'] == 'ping' else {
                        'type': 'result', 'success': message['event_type'] != refused, 'error': {'message': 'Unauthorized'}}
                    await service._handle_message({'id': message['id'], **answer})

                async def main():
                    service._websocket = SimpleNamespace(send=send)
                    await service._subscribe_to_events(service._websocket)
                    service._states_synced = True
                    await service._report_data_time()
                    with self.assertRaises(asyncio.TimeoutError):
                        await asyncio.wait_for(service._heartbeat_loop(), 0.2)

                with patch.object(service, 'get_heartbeat_interval', return_value=0.02), \
                        patch.object(service, '_update_heartbeat'), \
                        self.assertLogs(SERVICE_LOGGER, level=logging.INFO) as logs:
                    asyncio.run(main())
                claim.release()
                self.assertEqual(len(set(claim.times)) > 1, grows, claim.times)
                self.assertEqual(f'does not send {refused} events' in '\n'.join(logs.output), bool(refused))

    def test_login_answers(self):
        class Socket:
            async def recv(self):
                return json.dumps(answers.pop(0))

            async def send(self, message):
                sent.append(json.loads(message))
        service = service_module.HassWebSocketService(db_name='unused', instance_id=INSTANCE_ID)
        sent = []
        answers = [{'type': 'auth_required'}, {'type': 'auth_ok'}]
        asyncio.run(service._authenticate(Socket(), 'token'))
        self.assertEqual(sent, [{'type': 'auth', 'access_token': 'token'}])

        answers = [{'type': 'auth_required'}, {'type': 'auth_invalid', 'message': 'Invalid access token'}]
        with self.assertRaises(service_module.HassRejectedError) as rejected:
            asyncio.run(service._authenticate(Socket(), 'token'))
        self.assertEqual(rejected.exception.reason, 'auth')


class _Service:
    """Stands in for HassWebSocketService in the thread"""
    created = None

    def __init__(self, **kwargs):
        type(self).created = self
        self.arguments = kwargs
        self.reconnects = []
        self.stopped = asyncio.Event()
        self.drained = False

    async def connect_and_listen(self):
        await self.stopped.wait()

    def reconnect(self, *config):
        self.reconnects.append(config)

    def stop(self):
        self.stopped.set()

    async def drain(self, timeout):
        self.drained = True


@tagged('post_install', '-at_install', 'ha_ws_connection')
class TestServiceThread(BaseCase):

    def setUp(self):
        super().setUp()
        _Service.created = None
        self.addCleanup(manager._websocket_connections.pop, 'unused', None)
        for target, name, value in (
            (service_module, 'HassWebSocketService', _Service),
            (manager, 'WS_RETRY_SLEEP', 0.01), (manager, 'WS_TAKE_OVER_DELAY', 0.3),
        ):
            patcher = patch.object(target, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def _start(self, claim):
        stop_event = threading.Event()
        thread = threading.Thread(
            target=manager._run_websocket_in_thread, args=('unused', INSTANCE_ID, claim, stop_event), daemon=True)
        manager._websocket_connections['unused'] = {
            INSTANCE_ID: {'thread': thread, 'stop_event': stop_event, 'instance_name': 'Test'}}
        thread.start()
        self.addCleanup(thread.join, 5)
        self.addCleanup(stop_event.set)
        return thread

    def _wait(self, condition):
        end = time.monotonic() + 5
        while not condition():
            self.assertLess(time.monotonic(), end)
            time.sleep(0.01)

    def test_stop_does_not_take_the_whole_timeout(self):
        claim = _Claim()
        self._start(claim)
        self._wait(lambda: _Service.created)

        start = time.monotonic()
        manager.stop_websocket_service('unused')

        self.assertLess(time.monotonic() - start, 1)
        self.assertTrue(_Service.created.drained, 'the writes that still wait are finished')
        self.assertTrue(claim.released.is_set())
        self.assertTrue(claim.state['released'])
        self.assertNotIn('unused', manager._websocket_connections)

    def test_changes_and_restarts_reach_the_running_service(self):
        claim = _Claim()
        thread = self._start(claim)
        self._wait(lambda: _Service.created)
        for config in ((CONFIG[0], 'new token', None), (CONFIG[0], 'new token', '1')):
            claim.config = config
            self._wait(lambda: _Service.created.reconnects[-1:] == [config])
        self.assertEqual(len(_Service.created.reconnects), 2)

        claim.config = None  # archived or deleted
        thread.join(5)
        self.assertFalse(thread.is_alive())

    def test_a_new_instance_may_not_be_committed_yet(self):
        claim = _Claim(config=None)
        thread = self._start(claim)
        time.sleep(0.1)
        self.assertTrue(thread.is_alive())
        claim.config = CONFIG
        self._wait(lambda: _Service.created)

    def test_the_service_stops_when_the_claim_is_lost(self):
        claim = _Claim()
        thread = self._start(claim)
        self._wait(lambda: _Service.created)
        with self.assertLogs(MANAGER_LOGGER, level='WARNING'):
            claim.config = websocket_state.ClaimLost('terminated')
            thread.join(5)
        self.assertFalse(thread.is_alive())
        self.assertTrue(_Service.created.stopped.is_set())

    def test_wait_when_the_previous_process_may_still_be_connected(self):
        claim = _Claim(state={'status': 'connected'})
        self._start(claim)
        time.sleep(0.15)
        self.assertIsNone(_Service.created)
        self.assertEqual(claim.state['status'], 'connecting')
        self._wait(lambda: _Service.created)

    def test_old_thread_leaves_the_record_of_its_successor(self):
        thread = self._start(_Claim())
        self._wait(lambda: _Service.created)
        record = manager._websocket_connections['unused'][INSTANCE_ID]
        successor = {'thread': threading.current_thread(), 'stop_event': threading.Event(), 'instance_name': 'Test'}
        manager._websocket_connections['unused'][INSTANCE_ID] = successor
        record['stop_event'].set()
        thread.join(5)
        self.assertFalse(thread.is_alive())
        self.assertIs(manager._websocket_connections['unused'][INSTANCE_ID], successor)


class _ClaimMixin:
    """Real claims; the parameters they commit are removed again"""

    def _acquire(self, instance_id):
        claim = InstanceClaim.acquire(get_db_name(), instance_id)
        if claim:
            self.addCleanup(claim.release)
            self.addCleanup(self._remove_parameters, instance_id)
        return claim

    def _remove_parameters(self, instance_id):
        with db_connect(get_db_name()).cursor() as cr:
            cr.execute("DELETE FROM ir_config_parameter WHERE key IN %s",
                       [tuple(websocket_state.parameter_keys(get_db_name(), instance_id))])
            cr.commit()

    def _set_heartbeat(self, instance_id, seconds_ago):
        with db_connect(get_db_name()).cursor() as cr:
            cr.execute(websocket_state._SAVE_PARAMETER, [
                websocket_state.parameter_key('heartbeat', get_db_name(), instance_id),
                time.strftime('%Y-%m-%d %H:%M:%S', time.gmtime(time.time() - seconds_ago))])
            cr.commit()


@tagged('post_install', '-at_install', 'ha_ws_connection')
class TestClaim(_ClaimMixin, BaseCase):

    def test_only_one_connection_can_have_the_claim(self):
        claim = self._acquire(INSTANCE_ID)
        self.assertTrue(claim)
        self.assertIsNone(self._acquire(INSTANCE_ID))
        self.assertTrue(self._acquire(INSTANCE_ID + 1), 'another instance is free')
        claim.release()
        self.assertTrue(self._acquire(INSTANCE_ID))

    def test_postgresql_releases_the_claim_with_the_connection(self):
        claim = self._acquire(INSTANCE_ID)
        with db_connect(get_db_name()).cursor() as cr:
            cr.execute("SELECT pg_terminate_backend(%s)", [claim._connection.get_backend_pid()])
            cr.commit()
        with self.assertRaises(websocket_state.ClaimLost):
            claim.read_config()
        end = time.monotonic() + 5
        while not self._acquire(INSTANCE_ID):
            self.assertLess(time.monotonic(), end)

    def test_restart_requests_at_the_same_time(self):
        claim = self._acquire(INSTANCE_ID)
        # The first one, from a server whose clock is ahead, commits while the others wait for it
        first = f'{time.time() + 60:.3f}'
        with ThreadPoolExecutor(7) as executor, db_connect(get_db_name()).cursor() as cr:
            cr.execute(websocket_state._REQUEST_RESTART, [
                websocket_state.parameter_key('restart', get_db_name(), INSTANCE_ID), first])
            futures = [executor.submit(websocket_state.request_restart, get_db_name(), INSTANCE_ID) for _i in range(7)]
            time.sleep(0.5)
            self.assertFalse(any(future.done() for future in futures))
            cr.commit()
            requests_made = [first] + sorted((future.result(10) for future in futures), key=float)
        self.assertEqual(len(set(requests_made)), 8)
        self.assertEqual(sorted(requests_made, key=float)[0], first)

        def done():
            state = get_connection_state(get_db_name(), INSTANCE_ID)
            return [websocket_state.is_restart_done(state, request) for request in requests_made]
        self.assertEqual(done(), [False] * 8)
        claim.write_state({'status': 'connecting', 'restart': requests_made[3]})
        self.assertEqual(done(), [True] * 4 + [False] * 4)
        claim.write_state({'status': 'connecting', 'restart': requests_made[-1]})
        self.assertEqual(done(), [True] * 8)
        claim.release()
        self.assertEqual(done(), [False] * 8, 'no service')

    def test_the_service_ends_when_the_module_is_being_uninstalled(self):
        claim = self._acquire(INSTANCE_ID)
        # Never committed
        claim._connection.autocommit = False
        self.addCleanup(lambda: claim._connection.closed or claim._connection.rollback())
        with claim._connection.cursor() as cr:
            cr.execute("INSERT INTO ha_instance (id, name, api_url, api_token, active) VALUES (%s, 'Test', %s, %s, true)",
                       [INSTANCE_ID, *CONFIG[:2]])
            self.assertEqual(claim.read_config(), CONFIG)
            cr.execute("UPDATE ir_module_module SET state = 'to remove' WHERE name = 'odoo_ha_addon'")
        self.assertIsNone(claim.read_config())
        claim._connection.rollback()

    def test_nothing_is_saved_while_the_module_is_being_uninstalled(self):
        key = websocket_state.parameter_key('state', get_db_name(), INSTANCE_ID)
        queries = (websocket_state._SAVE_PARAMETER, websocket_state._REQUEST_RESTART)
        with contextlib.closing(db_connect(get_db_name()).cursor()) as cr:  # never committed
            for state, saved in (('installed', 1), ('to upgrade', 1), ('to remove', 0), ('uninstalled', 0)):
                cr.execute("UPDATE ir_module_module SET state = %s WHERE name = 'odoo_ha_addon'", [state])
                for query in queries:
                    with self.subTest(state=state, query=query):
                        cr.execute(query, [key, '1.000'])
                        self.assertEqual(cr.rowcount, saved)
                        cr.execute("DELETE FROM ir_config_parameter WHERE key = %s", [key])
                        self.assertEqual(cr.rowcount, saved)

    def test_state_as_other_processes_see_it(self):
        def status():
            return get_connection_state(get_db_name(), INSTANCE_ID)['status']
        self.assertEqual(status(), 'disconnected')
        claim = self._acquire(INSTANCE_ID)
        self.assertEqual(status(), 'connecting')
        claim.write_state({'status': 'connected'})
        self._set_heartbeat(INSTANCE_ID, 5)
        self.assertEqual(status(), 'connected')
        self._set_heartbeat(INSTANCE_ID, 600)
        self.assertEqual(status(), 'disconnected', 'the connection does nothing any more')
        claim.write_state({'status': 'error', 'reason': 'auth'})
        self.assertEqual(status(), 'error')
        claim.release()
        self.assertEqual(status(), 'disconnected')


@tagged('post_install', '-at_install', 'ha_ws_connection')
class TestStatus(_ClaimMixin, TransactionCase):

    def setUp(self):
        super().setUp()
        self.env['res.lang']._activate_lang('zh_TW')
        self.instance = self.env['ha.instance'].create({
            'name': 'Status', 'api_url': 'http://status.invalid:8123', 'api_token': 'token'})

    def _status(self, lang='en_US'):
        self.instance.invalidate_recordset()
        instance = self.instance.with_context(lang=lang, tz='Asia/Taipei')
        return instance.websocket_status, instance.websocket_message

    def test_the_status_says_why_and_when(self):
        for lang, texts in (('en_US', (
            'is not running. The scheduled job starts it', 'rejected the access token', 'refused the connection',
            'cannot be reached', 'was interrupted', 'The next automatic attempt is at ',
        )), ('zh_TW', (
            '排程會在約一分鐘內啟動', '不接受這個存取令牌', '拒絕連線', '無法連線到 Home Assistant', '連線中斷', '下次自動嘗試的時間：',
        ))):
            stopped, auth, refused, unreachable, retry, next_attempt = texts
            with self.subTest(lang=lang):
                status, message = self._status(lang)
                self.assertEqual(status, 'disconnected')
                self.assertIn(stopped, message)

                claim = self._acquire(self.instance.id)
                for status, reason, text in (
                    ('error', 'auth', auth), ('error', 'refused', refused), ('error', 'unreachable', unreachable),
                    ('connecting', 'retry', retry),
                ):
                    claim.write_state({'status': status, 'reason': reason, 'next_attempt': 1799000000.0})
                    shown, message = self._status(lang)
                    self.assertEqual(shown, status)
                    self.assertIn(text, message)
                    self.assertIn(next_attempt, message)
                    self.assertIn('2027', message)
                    self.assertFalse(manager.is_websocket_service_running(self.env, self.instance.id))
                self._set_heartbeat(self.instance.id, 0)
                claim.write_state({'status': 'connected'})
                self.assertEqual(self._status(lang), ('connected', False))
                self.assertTrue(manager.is_websocket_service_running(self.env, self.instance.id))
                claim.release()

    def test_scheduled_jobs_do_not_send_a_rejected_token(self):
        self.env['ha.instance'].search([('id', '!=', self.instance.id)]).active = False
        entities = self.env['ha.entity'].create([{
            'entity_id': f'sensor.rejected_{i}', 'domain': 'sensor', 'enable_record': True,
            'ha_instance_id': self.instance.id,
        } for i in range(3)])
        history = self.env['ha.entity.history']
        response = Mock(status_code=401, json=dict)
        response.raise_for_status.side_effect = requests.HTTPError('401')

        def cron():
            """Number of REST requests of one round of both jobs"""
            self.env['ha.entity'].fetch_states()
            history.fetch_and_store_history()
            return get.call_count

        def in_this_transaction(model, entity_id, record_id, entity_map, instance_id, *args):
            # The threads of the real method do not see the records of the test
            try:
                return (entity_id, *model._fetch_entity_history(
                    model.env['ha.entity'].browse(record_id), entity_map, instance_id), None)
            except Exception as e:
                return entity_id, 0, 0, 0, str(e)

        class OneAfterTheOther(ThreadPoolExecutor):
            def submit(self, function, *args):
                future = Future()
                future.set_result(function(*args))
                return future

        claim = self._acquire(self.instance.id)
        config = websocket_state.config_fingerprint(self.instance.api_url, self.instance.api_token)
        rejected = {'status': 'error', 'reason': 'auth', 'rejections': 1, 'config': config,
                    'next_attempt': time.time() + 300}
        per_round = 1 + len(entities)
        with mute_logger('odoo.addons.odoo_ha_addon'), \
                patch.object(hass_rest_api.requests, 'get', return_value=response) as get, \
                patch.object(type(history), '_fetch_entity_history_threaded', in_this_transaction), \
                patch.object(ha_entity_history, 'ThreadPoolExecutor', OneAfterTheOther):
            # Without a connection for another reason the REST API is still used
            claim.write_state({'status': 'connecting', 'reason': 'retry', 'config': config})
            self.assertEqual(cron(), per_round)

            get.reset_mock()
            for state in (rejected, dict(rejected, reason='refused'),
                          # while the service makes its next attempt
                          dict(rejected, status='connecting', reason=None, next_attempt=None)):
                claim.write_state(state)
                self.assertEqual(cron(), 0, state)

            # The buttons of the user still try
            self.instance.action_sync_entities()
            self.instance.action_sync_history()
            self.assertEqual(get.call_count, per_round)

            # Rejected while the job is running
            get.reset_mock()
            claim.write_state({'status': 'connecting'})

            def rejected_now(model, entity_id, instance_id):
                claim.write_state(rejected)
            with patch.object(type(history), '_fetch_history_via_websocket', rejected_now):
                history.fetch_and_store_history()
            self.assertEqual(get.call_count, 0)

            # The next process goes on with the wait, but nobody waits for ever without a service
            claim.release()
            self.assertEqual(cron(), 0)
            claim = self._acquire(self.instance.id)
            claim.write_state(dict(rejected, next_attempt=time.time() - 1))
            self.assertEqual(cron(), 0)
            claim.release()
            self.assertEqual(cron(), per_round)

            # A new token is tried at once
            get.reset_mock()
            claim = self._acquire(self.instance.id)
            claim.write_state(rejected)
            self.instance.api_token = 'new token'
            self.assertEqual(cron(), per_round)

    def test_restart_of_a_service_in_another_process(self):
        claim = self._acquire(self.instance.id)

        def other_process():
            while not done.is_set():
                with db_connect(get_db_name()).cursor() as cr:
                    cr.execute("SELECT value FROM ir_config_parameter WHERE key = %s",
                               [websocket_state.parameter_key('restart', get_db_name(), self.instance.id)])
                    request = cr.fetchone()
                if request:
                    claim.write_state({'status': 'connecting', 'restart': request[0]})
                time.sleep(0.05)
        done = threading.Event()
        other = threading.Thread(target=other_process)
        other.start()
        self.addCleanup(other.join)
        self.addCleanup(done.set)

        with patch.object(manager.threading, 'Thread') as thread:
            first = manager.restart_websocket_service(self.env, self.instance.id)
            second = manager.restart_websocket_service(self.env, self.instance.id)
        thread.assert_not_called()
        self.assertTrue(first['success'])
        self.assertEqual((second['success'], second['skipped']), (False, True))

    def test_restart_replaced_by_the_request_of_another_user(self):
        claim = self._acquire(self.instance.id)

        def request_restart(*args):
            first = websocket_state.request_restart(*args)
            claim.write_state({'status': 'connecting', 'restart': websocket_state.request_restart(*args)})
            return first
        with patch.object(manager, 'request_restart', request_restart), patch.object(manager, 'WS_RESTART_TIMEOUT', 0):
            self.assertTrue(manager.restart_websocket_service(self.env, self.instance.id)['success'])

    def test_restart_while_the_module_is_being_uninstalled(self):
        with patch.object(websocket_state, '_REQUEST_RESTART', websocket_state._REQUEST_RESTART.replace(
                "'uninstalled'", "'uninstalled', 'installed'")), \
                patch.object(manager.threading, 'Thread') as thread:
            result = manager.restart_websocket_service(self.env, self.instance.id)
        self.assertFalse(result['success'])
        self.assertIn('being uninstalled', result['message'])
        thread.assert_not_called()

    def test_restart_without_an_answer(self):
        self._acquire(self.instance.id)
        with patch.object(manager, 'WS_RESTART_TIMEOUT', 0), self.assertLogs(MANAGER_LOGGER, level='ERROR'):
            result = manager.restart_websocket_service(self.env, self.instance.id)
        self.assertFalse(result['success'])
        self.assertIn('did not end in time', result['message'])


@tagged('post_install', '-at_install', 'ha_ws_connection')
class TestUninstall(_ClaimMixin, TransactionCase):

    def test_the_button_ends_the_connections_first(self):
        modules = self.env['ir.module.module']
        module = modules.search([('name', '=', 'odoo_ha_addon')])
        other = modules.search([('state', '=', 'installed')]).filtered(
            lambda m: m != module and module not in m.downstream_dependencies())[:1]
        with patch.object(manager, 'stop_websocket_service') as stop:
            if other:
                other.button_uninstall()
                stop.assert_not_called()
            module.button_uninstall()
        stop.assert_called_once_with(get_db_name())

    def test_the_hook_does_not_wait_for_threads_that_wait_for_the_registry(self):
        service = service_module.HassWebSocketService(db_name=get_db_name(), instance_id=INSTANCE_ID)
        self.env['ha.instance'].create({'name': 'Uninstall', 'api_url': 'http://ha.invalid:8123', 'api_token': 'token'})
        written = []
        shutdown = ThreadPoolExecutor.shutdown
        waits = []

        def never_wait(executor, wait=True, **kwargs):
            # A hook that waits would block this test for ever
            waits.append(wait)
            shutdown(executor, wait=False, **kwargs)

        self.addCleanup(service_module.shutdown_db_executor, wait=False)
        executor = service_module._get_db_executor()
        # As during an uninstallation. The tests themselves run with the real lock held
        self.startPatcher(patch.object(Registry, '_lock', threading.RLock()))
        self.startPatcher(patch.object(self.registry, 'ready', False))
        with Registry._lock:
            calls = [executor.submit(service._call_if_installed, written.append, i) for i in range(3)]
            with patch.object(ThreadPoolExecutor, 'shutdown', never_wait), \
                    patch.object(self.env.cr, 'commit') as commit, self.assertNoLogs(hooks.__name__, 'WARNING'):
                hooks.uninstall_hook(self.env)
            self.assertFalse(any(call.done() for call in calls))
            self.assertEqual(waits, [False])
            commit.assert_called_once_with()
            self.assertFalse(self.env['ha.instance'].search([]))
            models = {name: model for name, model in self.registry.models.items() if name != 'ha.instance'}
            self.startPatcher(patch.object(self.registry, 'models', models))
        for call in calls:
            self.assertIsNone(call.result(10))
        self.assertEqual(written, [], 'the tables are gone')
        for thread in executor._threads:
            thread.join(10)
            self.assertFalse(thread.is_alive())

    def test_the_hook_waits_for_the_connection_of_another_process(self):
        instance = self.env['ha.instance'].create({
            'name': 'Uninstall', 'api_url': 'http://ha.invalid:8123', 'api_token': 'token', 'active': False})
        claim = self._acquire(instance.id)
        with patch.object(manager, 'WS_THREAD_JOIN_TIMEOUT', 0), self.assertLogs(MANAGER_LOGGER, 'WARNING'):
            self.assertFalse(manager.wait_for_released_claims(self.env))
        timer = threading.Timer(0.3, claim.release)
        timer.start()
        self.addCleanup(timer.join)
        self.assertTrue(manager.wait_for_released_claims(self.env))
        self.assertIsNotNone(self._acquire(instance.id))

    def test_the_last_write_ends_before_the_claim_is_released(self):
        service = service_module.HassWebSocketService(db_name='unused', instance_id=INSTANCE_ID)
        started, ended = threading.Event(), []

        def write():
            started.set()
            time.sleep(0.4)
            ended.append(True)

        async def main():
            service._create_task(service._run_sync(write))
            while not started.is_set():
                await asyncio.sleep(0.01)
            with self.assertLogs(SERVICE_LOGGER, 'WARNING'), patch.object(asyncio, 'wait', no_time):
                await service.drain(5)

        async def no_time(tasks, timeout):
            return set(), tasks
        asyncio.run(main())
        self.assertEqual(ended, [True])


@tagged('post_install', '-at_install', 'ha_ws_connection')
class TestDashboardStatus(_ClaimMixin, HttpCase):

    def test_the_dashboard_shows_the_reason(self):
        self.env['res.lang']._activate_lang('zh_TW')
        self.env['ha.instance'].search([]).active = False
        instance = self.env['ha.instance'].create({
            'name': 'Status', 'api_url': 'http://status.invalid:8123', 'api_token': 'token'})
        self.env['res.users'].with_context(no_reset_password=True).create({
            'name': 'Status', 'login': 'ha_status', 'password': 'ha_status', 'lang': 'zh_TW',
            'groups_id': [(6, 0, [self.env.ref('odoo_ha_addon.group_ha_manager').id])],
        })
        claim = self._acquire(instance.id)
        claim.write_state({'status': 'error', 'reason': 'auth', 'next_attempt': time.time() + 300})
        action = self.env.ref('odoo_ha_addon.ha_instance_dashboard_action')
        self.browser_js(f'/odoo/action-{action.id}', """
            (async () => {
                let opened = false;
                for (let i = 0; i < 100; i++) {
                    const button = document.querySelector(".card-footer button .fa-dashboard")?.closest("button");
                    if (button && !opened) {
                        opened = true;
                        button.click();
                    }
                    const text = document.querySelector(".websocket-status")?.textContent || "";
                    if (text.includes("未連線") && text.includes("不接受這個存取令牌")) {
                        console.log("test successful");
                        return;
                    }
                    await new Promise((resolve) => setTimeout(resolve, 100));
                }
                console.error("status: " + document.querySelector(".websocket-status")?.textContent);
            })();
        """, login='ha_status')
