# -*- coding: utf-8 -*-
# Part of odoo_ha_addon. See LICENSE file for full copyright and licensing details.
"""Bilingual texts: English source, Traditional Chinese in i18n/zh_TW.po."""
import re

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

    def test_websocket_errors_follow_the_language(self):
        self.env['res.lang']._activate_lang('zh_TW')
        for lang, text in (('en_US', 'The WebSocket service is not connected'), ('zh_TW', 'WebSocket 服務未連線')):
            client = WebSocketClient(self.env(context={'lang': lang}), instance_id=0)
            client._is_websocket_running = lambda: False
            result = client.call_websocket_api('ping', {})
            self.assertFalse(result['success'])
            self.assertIn(text, result['error'])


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
