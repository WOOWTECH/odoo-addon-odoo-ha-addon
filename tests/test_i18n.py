# -*- coding: utf-8 -*-
# Part of odoo_ha_addon. See LICENSE file for full copyright and licensing details.
"""Bilingual texts: English source, Traditional Chinese in i18n/zh_TW.po."""
import asyncio
import json
import re
from collections import defaultdict
from pathlib import Path
from unittest.mock import patch

import polib
import websockets
from websockets.exceptions import WebSocketException

from odoo.exceptions import ValidationError
from odoo.tests import HttpCase, TransactionCase, tagged
from odoo.tools import file_path
from odoo.tools.translate import code_translations

from odoo.addons.odoo_ha_addon.models.common.websocket_client import WebSocketClient
from odoo.addons.odoo_ha_addon.models.ha_entity import FREE_TEXT_DOMAINS

class FakeWebSocket:
    """Home Assistant's side of the connection: a list of answers, or an exception instead of one"""

    def __init__(self, replies):
        self.replies = list(replies)

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_exc):
        return False

    async def send(self, _message):
        pass

    async def recv(self):
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return json.dumps(reply)


CJK = re.compile('[\u3400-\u9fff]')


@tagged('post_install', '-at_install')
class TestI18n(TransactionCase):

    def test_source_texts_are_english_and_translated(self):
        pot = {e.msgid for e in polib.pofile(file_path('odoo_ha_addon/i18n/odoo_ha_addon.pot'))}
        entries = [e for e in polib.pofile(file_path('odoo_ha_addon/i18n/zh_TW.po')) if not e.obsolete]
        self.assertFalse([msgid for msgid in pot if CJK.search(msgid)])
        # Odoo drops every msgid of the .po that the .pot does not list
        self.assertEqual({e.msgid for e in entries}, pot)
        self.assertFalse([e.msgid for e in entries if not e.msgstr or e.fuzzy])

    def test_code_texts_carry_the_marker_of_their_language(self):
        """Odoo loads python texts by the comment odoo-python only, browser texts by odoo-javascript only"""
        for name in ('zh_TW.po', 'odoo_ha_addon.pot'):
            for entry in polib.pofile(file_path('odoo_ha_addon/i18n/' + name)):
                for source, _line in entry.occurrences:
                    if source.startswith('code:') and not entry.obsolete:
                        marker = 'odoo-python' if source.endswith('.py') else 'odoo-javascript'
                        self.assertIn(marker, entry.comment, '%s: %s (%s)' % (name, entry.msgid, source))

    def test_terms_are_used_consistently(self):
        """Label and instance as in Home Assistant; tags exist in Odoo only and have a word of their own"""
        terms = {e.msgid: e.msgstr for e in polib.pofile(file_path('odoo_ha_addon/i18n/zh_TW.po')) if not e.obsolete}
        self.assertEqual(
            [terms[term] for term in ('Label', 'Labels', 'Tags', 'Groups, Tags & Labels', 'Instance', 'Instances', 'Model', 'Models')],
            ['標籤', '標籤', '標記', '群組、標記與標籤', '實例', '實例', '型號', '資料模型'],
        )
        for source, text in terms.items():
            # Device is 裝置, user is 使用者
            self.assertNotRegex(text, '設備|用戶', source)
            words = set(re.findall('[a-z]+', source.lower()))
            with self.subTest(source=source):
                if words & {'tag', 'tags'} and 'mdi:tag' not in source:
                    self.assertIn('標記', text)
                    if not words & {'label', 'labels'}:
                        self.assertNotIn('標籤', text)
                if words & {'label', 'labels'}:
                    self.assertIn('標籤', text)
                if words & {'instance', 'instances'} and 'connection' not in words:
                    self.assertNotIn('連線', text)

    def test_titles_of_related_lists_follow_the_language(self):
        self.env['res.lang']._activate_lang('zh_TW')
        instance = self.env['ha.instance'].create({
            'name': 'Titles', 'api_url': 'http://127.0.0.1:9', 'api_token': 'token',
        })
        values = {'name': 'Kitchen', 'ha_instance_id': instance.id}
        entity = self.env['ha.entity'].create({**values, 'entity_id': 'switch.titles', 'domain': 'switch'})
        group = self.env['ha.entity.group'].create(values)
        for record, method, title, title_zh in (
            (entity, 'action_view_tags', 'Kitchen - Tags', 'Kitchen - 標記'),
            (group, 'action_view_tags', 'Kitchen - Tags', 'Kitchen - 標記'),
            (group, 'action_view_entities', 'Kitchen - Entities', 'Kitchen - 實體'),
            (self.env['ha.entity.tag'].create(values), 'action_view_entities', 'Kitchen - Entities', 'Kitchen - 實體'),
            (self.env['ha.entity.group.tag'].create(values), 'action_view_groups', 'Kitchen - Groups', 'Kitchen - 群組'),
            (self.env['ha.device.tag'].create(values), 'action_view_devices', 'Kitchen - Devices', 'Kitchen - 裝置'),
        ):
            with self.subTest(model=record._name, method=method):
                for lang, expected in (('en_US', title), ('zh_TW', title_zh)):
                    action = getattr(record.with_context(lang=lang), method)()
                    # The web client shows display_name, name only without it
                    self.assertEqual((action['name'], action['display_name']), (expected, expected))

    def test_websocket_errors_follow_the_language(self):
        self.env['res.lang']._activate_lang('zh_TW')
        for lang, text in (('en_US', 'The WebSocket service is not connected'), ('zh_TW', 'WebSocket 服務未連線')):
            client = WebSocketClient(self.env(context={'lang': lang}), instance_id=0)
            client._is_websocket_running = lambda: False
            result = client.call_websocket_api('ping', {})
            self.assertFalse(result['success'])
            self.assertIn(text, result['error'])

    def test_settings_validation_follows_the_language(self):
        self.env['res.lang']._activate_lang('zh_TW')
        instance = self.env['ha.instance'].create({
            'name': 'Settings', 'api_url': 'http://127.0.0.1:9', 'api_token': 'token',
        })
        filled = {'ha_name': 'Settings', 'ha_api_url': 'http://127.0.0.1:9', 'ha_api_token': 'token'}
        for values, text, text_zh in (
            ({'ha_name': False}, 'Instance name is required', '實例名稱為必填'),
            ({'ha_api_url': False}, 'API URL is required', 'API URL 為必填'),
            ({'ha_api_token': False}, 'Access token is required', '存取令牌為必填'),
            ({'ha_ws_heartbeat_interval': 61}, 'WebSocket heartbeat interval must be between 1 and 60 seconds.',
             'WebSocket 心跳間隔必須介於 1 到 60 秒。'),
        ):
            for lang, expected in (('en_US', text), ('zh_TW', text_zh)):
                settings = self.env['res.config.settings'].with_context(lang=lang).new({
                    'ha_instance_id': instance.id, **filled, **values,
                })
                with self.subTest(lang=lang, text=text), self.assertRaises(ValidationError) as error:
                    settings._check_required_fields()
                    settings._check_heartbeat_interval()
                self.assertEqual(error.exception.args[0], expected)

    def test_connection_test_follows_the_language(self):
        """Every answer of the connection test, as the notification shows it"""
        self.env['res.lang']._activate_lang('zh_TW')
        instance = self.env['ha.instance'].create({
            'name': 'Connection', 'api_url': 'http://127.0.0.1:9', 'api_token': 'token',
        })
        hello = {'type': 'auth_required', 'ha_version': '2026.1.0'}
        not_ha = 'The server at this API URL does not answer like Home Assistant.'
        not_ha_zh = '這個 API URL 的伺服器回應不像 Home Assistant。'
        refused = 'Authentication failed: Home Assistant did not accept the access token.'
        refused_zh = '驗證失敗：Home Assistant 不接受這個存取令牌。'
        for replies, text, text_zh in (
            ([hello, {'type': 'auth_ok'}], 'Connected to Home Assistant 2026.1.0', '已連線至 Home Assistant 2026.1.0'),
            ([{'type': 'auth_required'}, {'type': 'auth_ok'}], 'Connected to Home Assistant Unknown', '已連線至 Home Assistant 未知'),
            ([{'type': 'result'}], not_ha, not_ha_zh),
            ([hello, {'type': 'auth_invalid', 'message': 'Invalid password'}],
             refused, refused_zh),
            ([hello, {'type': 'auth_invalid'}], refused, refused_zh),
            ([asyncio.TimeoutError()], 'Connection timed out: Home Assistant did not answer in time',
             '連線逾時：Home Assistant 沒有及時回應'),
            ([WebSocketException('broken')], not_ha, not_ha_zh),
            ([OSError('refused http://10.0.0.5')],
             'Home Assistant cannot be reached. Please check that it is running and that the API URL is correct.',
             '無法連線到 Home Assistant。請確認它正在執行，且 API URL 正確。'),
        ):
            for lang, expected in (('en_US', text), ('zh_TW', text_zh)):
                with self.subTest(lang=lang, text=text), \
                        patch.object(websockets, 'connect', return_value=FakeWebSocket(replies)):
                    action = instance.with_context(lang=lang).action_test_connection()
                    self.assertEqual(action['params']['message'], expected)
                    self.assertEqual(action['params']['type'], 'success' if replies[-1] == {'type': 'auth_ok'} else 'danger')
        draft = self.env['ha.instance'].new({'name': 'Draft', 'api_url': 'ftp://ha'})
        self.assertEqual(draft.with_context(lang='zh_TW').test_connection()['message'], '無效的 API URL 格式：ftp://ha')


    def test_web_terms_agree_with_the_other_modules(self):
        """The web client keeps one dictionary for all modules: a term translated twice has to be translated alike"""
        def terms(module):
            messages = code_translations.get_web_translations(module, 'zh_TW')['messages']
            return {message['id']: message['string'] for message in messages}

        ours = terms('odoo_ha_addon')
        self.assertIn('Not available', ours)
        # The other modules do not always agree either ("Loading...")
        theirs = defaultdict(set)
        for module in self.env['ir.module.module'].search([('state', '=', 'installed'), ('name', '!=', 'odoo_ha_addon')]):
            for term, text in terms(module.name).items():
                theirs[term].add(text)
        self.assertFalse({term: (text, theirs[term]) for term, text in ours.items()
                          if term in theirs and text not in theirs[term]})

    def test_state_names(self):
        self.env['res.lang']._activate_lang('zh_TW')
        entity = self.env['ha.entity'].new({'domain': 'light'})
        for domain, state, name, name_zh in (
            ('light', 'on', 'On', '開'),
            ('light', 'off', 'Off', '關'),
            ('light', 'unavailable', 'Not available', '不可用'),
            ('sensor', 'unknown', 'Unknown', '未知'),
            ('climate', 'heat_cool', 'Heat/Cool mode', '冷暖氣模式'),
            ('device_tracker', 'not_home', 'Away from home', '外出'),
            # What a user or a device wrote is shown as it is
            ('sensor', 'on', 'on', 'on'),
            ('input_select', 'home', 'home', 'home'),
            ('sensor', '21.5', '21.5', '21.5'),
            ('vacuum', 'some_new_state', 'some_new_state', 'some_new_state'),
            ('light', False, '', ''),
        ):
            entity.update({'domain': domain, 'entity_state': state})
            with self.subTest(domain=domain, state=state):
                self.assertEqual(entity.with_context(lang='en_US')._get_state_label(), name)
                self.assertEqual(entity.with_context(lang='zh_TW')._get_state_label(), name_zh)
                self.assertEqual(entity.entity_state, state)

    def test_state_names_are_the_same_in_python_and_javascript(self):
        script = Path(file_path('odoo_ha_addon/static/src/util/state_label.js')).read_text(encoding='utf-8')
        names = re.findall(r'^    (\w+): _t\("([^"]+)"\),$', script.split('export function repeatTitle')[0], re.M)
        self.assertGreater(len(names), 25)
        for state, name in names:
            entity = self.env['ha.entity'].new({'domain': 'light', 'entity_state': state})
            self.assertEqual(entity.with_context(lang='en_US')._get_state_label(), name)
        source = Path(file_path('odoo_ha_addon/models/ha_entity.py')).read_text(encoding='utf-8')
        body = source.split('def _get_state_label')[1].split('}.get(key, state)')[0]
        self.assertEqual(set(re.findall(r"'(\w+)': _\(", body)), {state for state, _name in names})
        free_text = re.search(r'FREE_TEXT_DOMAINS = new Set\(\[(.*?)\]\)', script, re.S).group(1)
        self.assertEqual(set(re.findall(r'"(\w+)"', free_text)), FREE_TEXT_DOMAINS)


@tagged('post_install', '-at_install')
class TestBrowserConsole(TransactionCase):

    def test_nothing_is_logged_when_the_assets_load(self):
        """A statement at the top level of a script runs on every backend page"""
        for path in Path(file_path('odoo_ha_addon/static/src')).rglob('*.js'):
            self.assertNotRegex(path.read_text(encoding='utf-8'), r'(?m)^(debug\w*|console\.\w+)\(', path.name)


@tagged('post_install', '-at_install')
class TestI18nPortal(HttpCase):

    def test_portal_pages_load_the_web_translations(self):
        self.env['res.lang']._activate_lang('zh_TW')
        # The dictionary a portal page loads; asked over HTTP because website's
        # part of it needs a real request
        response = self.url_open('/website/translations/1?lang=zh_TW')
        response.raise_for_status()
        modules = response.json()['modules']
        self.assertIn('odoo_ha_addon', modules)
        terms = {m['id']: m['string'] for m in modules['odoo_ha_addon']['messages']}
        self.assertEqual(terms['At home'], '在家')
        self.assertEqual(terms['Next track'], '下一首')
        # Terms Odoo core translates differently must not come from this module
        for term in ('Next', 'Previous', 'Home', 'Away', 'Clear', 'Press', 'Area', 'Reverse', 'Unassigned'):
            self.assertNotIn(term, terms)
