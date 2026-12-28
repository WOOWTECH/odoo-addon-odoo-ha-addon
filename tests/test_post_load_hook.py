# -*- coding: utf-8 -*-
# Part of odoo_ha_addon. See LICENSE file for full copyright and licensing details.
"""post_load hook: which databases it may touch, and when."""
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import odoo
from odoo.tests import TransactionCase, tagged
from odoo.tools import config

from odoo.addons.odoo_ha_addon import hooks
from odoo.addons.odoo_ha_addon.models.common import websocket_thread_manager


@tagged('post_install', '-at_install')
class TestPostLoadHook(TransactionCase):

    def _run_hook(self, states, loading=()):
        """Run the hook in a process where ``states`` = {database: (installed, busy)}.

        Returns the databases whose registry was loaded and the number of
        times the service was started."""
        registry_class = MagicMock()
        registry_class.registries.d = {name: SimpleNamespace(ready=False) for name in loading}
        registry_class.return_value.cursor.return_value.__enter__.return_value = self.env.cr
        with patch.object(odoo.service.db, 'list_dbs', return_value=list(states)), \
             patch.object(hooks, '_module_state', side_effect=states.__getitem__), \
             patch.object(odoo.modules.registry, 'Registry', registry_class), \
             patch.object(websocket_thread_manager, 'start_websocket_service') as start:
            hooks.post_load_hook()
        return [call.args[0] for call in registry_class.call_args_list], start.call_count

    def setUp(self):
        super().setUp()
        self.env['ha.instance'].create({
            'name': 'Post Load', 'api_url': 'http://127.0.0.1:9', 'api_token': 'token', 'active': True,
        })

    def test_starts_only_databases_with_the_module(self):
        states = {'current': (True, False), 'with': (True, False), 'without': (False, False), 'upgrading': (True, True)}
        self.assertEqual(self._run_hook(states, loading=['current']), (['with'], 1))

    def test_loads_nothing_during_init_or_update(self):
        for option in ('init', 'update'):
            with self.subTest(option=option), patch.dict(config.options, {option: {'all': 1}}):
                self.assertEqual(self._run_hook({'with': (True, False)}), ([], 0))

    def test_loads_nothing_while_the_current_database_installs(self):
        """Installation from the Apps page: no -i / -u on the command line"""
        states = {'current': (False, True), 'with': (True, False)}
        self.assertEqual(self._run_hook(states, loading=['current']), ([], 0))

    def test_vacuum_is_not_an_installation(self):
        """(Auto)vacuum and ANALYZE hold this lock on the table they work on"""
        self.env.cr.execute("LOCK TABLE ir_module_module IN SHARE UPDATE EXCLUSIVE MODE")
        self.assertEqual(tuple(hooks._module_state(self.env.cr.dbname)), (True, False))

    def test_module_state_is_read_without_a_registry(self):
        with patch.object(odoo.modules.registry, 'Registry', side_effect=AssertionError('registry loaded')):
            self.assertEqual(tuple(hooks._module_state(self.env.cr.dbname)), (True, False))
            # Uncommitted: only the lock tells the other connection
            self.env.cr.execute("UPDATE ir_module_module SET state = state WHERE name = 'base'")
            self.assertTrue(hooks._module_state(self.env.cr.dbname)[1])
