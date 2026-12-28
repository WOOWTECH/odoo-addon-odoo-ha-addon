# -*- coding: utf-8 -*-
# Part of odoo_ha_addon. See LICENSE file for full copyright and licensing details.
"""Bilingual texts: English source, Traditional Chinese in i18n/zh_TW.po."""
import re
from pathlib import Path

import polib

from odoo.tests import HttpCase, TransactionCase, tagged
from odoo.tools import file_path

from odoo.addons.odoo_ha_addon.models.common.websocket_client import WebSocketClient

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
