# -*- coding: utf-8 -*-
# Part of odoo_ha_addon. See LICENSE file for full copyright and licensing details.
"""Exact numbers, units and times on the controls, and the guided entity group setup"""
from datetime import datetime

from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import TransactionCase, tagged

from .test_security_sweep_20261107 import _ControllerCase, _HAFixtureMixin


@tagged('post_install', '-at_install', 'ha_controls')
class TestStateWithUnit(TransactionCase):

    def test_numbers_have_a_unit(self):
        for state, unit, shown in (
            ('260', 'W', '260 W'), ('21.400000000000002', '°C', '21.4 °C'), ('260', None, '260'),
            ('unavailable', 'W', 'Not available'), ('unknown', 'W', 'Unknown'), (False, 'W', ''),
        ):
            with self.subTest(state=state, unit=unit):
                entity = self.env['ha.entity'].new({
                    'domain': 'sensor', 'entity_state': state, 'attributes': {'unit_of_measurement': unit}})
                self.assertEqual(entity._get_state_with_unit(), shown)


@tagged('post_install', '-at_install', 'ha_controls')
class TestEntityGroupSetup(_HAFixtureMixin, TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._setup_ha_fixture()

    def _wizard(self, user, **values):
        return self.env['ha.entity.group.setup.wizard'].with_user(user).create({
            'name': 'Guided', 'ha_instance_id': self.inst_a.id, 'user_ids': [(6, 0, self.ha_user2.ids)],
            'device_ids': [(6, 0, self.device_d.ids)], **values})

    def _groups(self):
        return self.env['ha.entity.group'].search([('name', '=', 'Guided')])

    def test_creates_exactly_what_was_confirmed(self):
        self.assertFalse(self.env['ha.entity'].with_user(self.ha_user2).search([('id', '=', self.light_a.id)]))
        wizard = self._wizard(self.manager, entity_ids=[(6, 0, self.number_n.ids)])
        wizard.action_review()
        self.assertEqual(wizard.granted_entity_ids, self.light_a + self.switch_b + self.number_n)
        self.assertFalse(self._groups(), "nothing is granted before the confirmation")
        # A device that gets another entity in the meantime does not grant it
        self.script_c.with_context(from_ha_sync=True).device_id = self.device_d
        wizard.action_create_group()
        group = self._groups()
        self.assertEqual(group.user_ids, self.ha_user2)
        self.assertEqual(group.entity_ids, self.light_a + self.switch_b + self.number_n)
        visible = self.env['ha.entity'].with_user(self.ha_user2).search([('ha_instance_id', '=', self.inst_a.id)])
        self.assertEqual(visible, group.entity_ids)

    def test_nothing_is_preselected(self):
        values = self.env['ha.entity.group.setup.wizard'].with_user(self.manager).default_get(
            ['user_ids', 'device_ids', 'entity_ids'])
        self.assertFalse(any(values.values()), values)
        for missing in ('user_ids', 'device_ids'):
            with self.subTest(missing=missing), self.assertRaises(UserError):
                self._wizard(self.manager, **{missing: [(5,)]}).action_review()

    def test_confirmation_is_required(self):
        wizard = self._wizard(self.manager)
        with self.assertRaises(UserError):
            wizard.action_create_group()
        wizard.action_review()
        wizard.action_back()
        with self.assertRaises(UserError):
            wizard.action_create_group()
        self.assertFalse(self._groups())

    def test_role_is_only_given_by_administrators(self):
        users = [(6, 0, (self.internal + self.ha_user2).ids)]
        wizard = self._wizard(self.manager, user_ids=users)
        self.assertEqual(wizard.new_role_user_ids, self.internal)
        wizard.action_review()
        with self.assertRaises(UserError) as error:
            wizard.action_create_group()
        self.assertIn(self.internal.name, str(error.exception))
        self.assertFalse(self.internal.has_group('odoo_ha_addon.group_ha_user'))
        self.assertFalse(self._groups())

        self.manager.groups_id = [(4, self.env.ref('base.group_erp_manager').id)]
        wizard.action_create_group()
        self.assertTrue(self.internal.has_group('odoo_ha_addon.group_ha_user'))
        self.assertFalse(self.internal.has_group('odoo_ha_addon.group_ha_manager'))
        self.assertEqual(self._groups().user_ids, self.internal + self.ha_user2)

    def test_only_managers_and_only_internal_users(self):
        for user in (self.ha_user, self.internal, self.portal_share):
            with self.subTest(user=user.login), self.assertRaises(AccessError):
                self._wizard(user)
        with self.assertRaises(ValidationError):
            self._wizard(self.manager, user_ids=[(6, 0, self.portal_share.ids)])

    def test_entities_of_another_instance_are_refused(self):
        wizard = self._wizard(self.manager, entity_ids=[(6, 0, self.lock_other.ids)])
        wizard.action_review()
        with self.assertRaises(ValidationError):
            wizard.action_create_group()


@tagged('post_install', '-at_install', 'ha_controls')
class TestNumberControl(_ControllerCase):
    """In a browser (skipped where there is none)"""

    # 3000 steps on a slider of some 200 pixels: 260 cannot be reached by dragging
    SCRIPT = """
        (async () => {
            const until = async (condition) => {
                for (let i = 0; i < 100; i++) {
                    const value = condition();
                    if (value) {
                        return value;
                    }
                    await new Promise((resolve) => setTimeout(resolve, 100));
                }
                throw new Error("timeout: " + condition + document.body.textContent.slice(0, 1500));
            };
            const box = () => document.querySelector(".number-controller input[type=number]:not(:disabled)");
            const slider = () => document.querySelector(".number-controller input[type=range]");
            const text = () => document.querySelector(".number-controller").textContent.replace(/\\s+/g, " ");
            const enter = (input, value) => {
                input.value = value;
                input.dispatchEvent(new Event("input", { bubbles: true }));
                input.dispatchEvent(new Event("change", { bubbles: true }));
            };
            await until(() => box()?.value === "260" && slider().value === "260" && text().includes("260 W"));
            await until(() => document.body.textContent.includes("Last updated"));
            enter(box(), "252.35");
            await until(() => box()?.value === "252.35" && text().includes("252.35 W"));
            await until(() => slider().disabled === false);
            const plus = document.querySelector(".number-controller .fa-plus").closest("button");
            plus.click();
            await until(() => box()?.value === "253.35");
            enter(box(), "");
            await until(() => box()?.value !== "");
            console.log("test successful");
        })().catch((error) => console.error(error.message));
    """

    def setUp(self):
        super().setUp()
        self.number_n.with_context(from_ha_sync=True).write({
            'entity_state': '260', 'last_changed': datetime(2026, 1, 15, 4, 30),
            'attributes': {'min': 0, 'max': 3000, 'step': 1, 'unit_of_measurement': 'W'}})

    def _values(self):
        return [call['service_data']['value'] for call in self._service_calls()]

    def test_exact_numbers_in_the_backend(self):
        self.manager.password = self.manager.login
        action = self.env['ir.actions.act_window'].create({
            'name': 'Number', 'res_model': 'ha.entity', 'view_mode': 'kanban',
            'domain': [('id', '=', self.number_n.id)]})
        self.browser_js(f'/odoo/action-{action.id}', self.SCRIPT, login=self.manager.login)
        self.assertEqual(self._values(), [252.35, 253.35])

    def test_exact_numbers_on_the_portal(self):
        self.env['ha.entity.share'].create({
            'entity_id': self.number_n.id, 'user_id': self.portal_share.id, 'permission': 'control'})
        self.portal_share.password = self.portal_share.login
        self.browser_js(f'/my/ha/{self.inst_a.id}/entity/{self.number_n.id}', self.SCRIPT,
                        login=self.portal_share.login)
        self.assertEqual(self._values(), [252.35, 253.35])
