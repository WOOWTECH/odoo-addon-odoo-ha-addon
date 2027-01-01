# -*- coding: utf-8 -*-
# Part of odoo_ha_addon. See LICENSE file for full copyright and licensing details.
"""A small Home Assistant on 127.0.0.1 that speaks the part of the WebSocket API the module uses"""
import asyncio
import json
import threading
import time

import websockets

TOKEN = 'fake-home-assistant-token'


def now():
    return time.strftime('%Y-%m-%dT%H:%M:%S.000000+00:00', time.gmtime())


class FakeHomeAssistant:
    """
    >>> with FakeHomeAssistant(states={'light.a': 'off'}) as home_assistant:
    ...     home_assistant.url, home_assistant.change('light.a', 'on')
    """

    def __init__(self, states=None, registries=None, refused=()):
        self.states = {}
        for entity_id, state in (states or {}).items():
            self._set(entity_id, state)
        self.registries = {'label': [], 'area': [], 'device': [], 'entity': [], **(registries or {})}
        self.commands = []  # everything that was received after the login
        self.refused = refused  # event types that cannot be subscribed
        self.history = {}  # {entity_id: [compressed state]}
        self.answers = True  # False: the connection stays open, but nothing is answered any more
        self._subscriptions = {}  # {(websocket, event type): subscription ID}
        self._ready = threading.Event()

    def __enter__(self):
        self._thread = threading.Thread(target=asyncio.run, args=(self._serve(),), daemon=True)
        self._thread.start()
        assert self._ready.wait(10)
        return self

    def __exit__(self, *exc_info):
        self._loop.call_soon_threadsafe(self._end.set)
        self._thread.join(10)

    async def _serve(self):
        self._loop, self._end = asyncio.get_running_loop(), asyncio.Event()
        async with websockets.serve(self._connection, '127.0.0.1', 0) as server:
            self.url = f'http://127.0.0.1:{server.sockets[0].getsockname()[1]}'
            self._ready.set()
            await self._end.wait()

    async def _connection(self, websocket, _path=None):
        await websocket.send(json.dumps({'type': 'auth_required', 'ha_version': '2026.12.0'}))
        if json.loads(await websocket.recv()).get('access_token') != TOKEN:
            await websocket.send(json.dumps({'type': 'auth_invalid', 'message': 'Invalid access token'}))
            return
        await websocket.send(json.dumps({'type': 'auth_ok'}))
        try:
            async for message in websocket:
                message = json.loads(message)
                self.commands.append(message)
                if self.answers:
                    await self._answer(websocket, message)
        except websockets.exceptions.ConnectionClosed:
            pass

    async def _answer(self, websocket, message):
        async def send(**answer):
            await websocket.send(json.dumps({'id': message['id'], **answer}))

        kind = message['type']
        if kind == 'ping':
            await send(type='pong')
        elif kind == 'subscribe_events' and message['event_type'] in self.refused:
            await send(type='result', success=False, error={'code': 'unauthorized', 'message': 'Unauthorized'})
        elif kind == 'subscribe_events':
            self._subscriptions[websocket, message['event_type']] = message['id']
            await send(type='result', success=True, result=None)
        elif kind == 'get_states':
            await send(type='result', success=True, result=list(self.states.values()))
        elif kind.endswith('_registry/list'):
            await send(type='result', success=True, result=self.registries[kind.split('/')[1].split('_')[0]])
        elif kind == 'config/entity_registry/get':
            [entry] = [entry for entry in self.registries['entity'] if entry['entity_id'] == message['entity_id']]
            await send(type='result', success=True, result=entry)
        elif kind == 'history/stream':
            await send(type='result', success=True, result=None)
            await send(type='event', event={'states': {
                entity_id: self.history.get(entity_id, []) for entity_id in message['entity_ids']}})
        elif kind == 'call_service' and message['service'] in ('turn_on', 'turn_off'):
            await send(type='result', success=True, result={'context': {}})
            await self._change(message['service_data']['entity_id'], message['service'].removeprefix('turn_'), {})
        elif kind == 'call_service':
            await send(type='result', success=False, error={
                'code': 'not_found', 'message': 'Service light.boom not found on http://internal.invalid:8123'})
        else:
            await send(type='result', success=False, error={'code': 'unknown_command', 'message': 'Unknown command.'})

    def _set(self, entity_id, state, attributes=None):
        moment = now()
        self.states[entity_id] = {
            'entity_id': entity_id, 'state': state, 'attributes': attributes or {},
            'last_changed': moment, 'last_updated': moment,
        }

    async def _change(self, entity_id, state, attributes):
        old = self.states.get(entity_id)
        self._set(entity_id, state, attributes)
        await self._event('state_changed', {
            'entity_id': entity_id, 'old_state': old, 'new_state': self.states[entity_id]})

    async def _event(self, event_type, data):
        for (websocket, subscribed), subscription in list(self._subscriptions.items()):
            if subscribed != event_type:
                continue
            try:
                await websocket.send(json.dumps({'id': subscription, 'type': 'event', 'event': {
                    'event_type': event_type, 'data': data, 'time_fired': now()}}))
            except websockets.exceptions.ConnectionClosed:
                del self._subscriptions[websocket, subscribed]

    def _run(self, coroutine):
        return asyncio.run_coroutine_threadsafe(coroutine, self._loop).result(10)

    def change(self, entity_id, state, attributes=None):
        self._run(self._change(entity_id, state, attributes))

    def change_at_once(self, states):
        async def change_all():
            await asyncio.gather(*[self._change(entity_id, state, {}) for entity_id, state in states])
        self._run(change_all())

    def event(self, event_type, data):
        self._run(self._event(event_type, data))

    def received(self, kind):
        return [message for message in self.commands if message['type'] == kind]
