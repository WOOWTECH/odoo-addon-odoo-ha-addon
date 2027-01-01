# -*- coding: utf-8 -*-
# Part of odoo_ha_addon. See LICENSE file for full copyright and licensing details.
"""Exact numbers, units and times on the controls, and the guided entity group setup"""
from datetime import datetime
from unittest.mock import patch

from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import TransactionCase, tagged
from odoo.tests.common import ChromeBrowser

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

    def test_confirmation_cannot_be_skipped_or_changed(self):
        wizard = self._wizard(self.manager)
        for values in ({'state': 'confirm'}, {'granted_entity_ids': [(6, 0, self.number_n.ids)]}):
            with self.subTest(values=values), self.assertRaises(UserError):
                wizard.write(values)
            with self.subTest(create=values), self.assertRaises(UserError):
                self._wizard(self.manager, **values)
        wizard.action_review()
        with self.assertRaises(UserError):
            wizard.write({'granted_entity_ids': [(4, self.number_n.id)]})
        for values in ({'user_ids': [(6, 0, self.ha_user.ids)]}, {'entity_ids': [(4, self.number_n.id)]}):
            with self.subTest(changed=values):
                wizard.action_review()
                wizard.write(values)
                with self.assertRaises(UserError):
                    wizard.action_create_group()
        self.assertFalse(self._groups())
        # The name is not part of what is granted
        wizard.action_review()
        wizard.write({'name': 'Guided'})
        wizard.action_create_group()
        self.assertEqual(self._groups().entity_ids, self.light_a + self.switch_b + self.number_n)
        self.assertEqual(self._groups().user_ids, self.ha_user)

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
            await until(() => box()?.value === "260" && slider().value === "260" && text().includes("260W"));
            await until(() => document.body.textContent.includes("Last updated"));
            enter(box(), "252.35");
            await until(() => box()?.value === "252.35" && text().includes("252.35W"));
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


@tagged('post_install', '-at_install', 'ha_controls')
class TestTypedNumbers(_ControllerCase):
    """
    With the keyboard of the browser: setting the value of an input and sending
    its events skips what the browser does with an unfinished number like "-"
    """

    SCRIPT = """
        (async () => {
            const until = async (what, condition) => {
                for (let i = 0; i < 100; i++) {
                    if (condition()) {
                        return;
                    }
                    await new Promise((resolve) => setTimeout(resolve, 100));
                }
                throw new Error("timeout: " + what + " " + document.body.textContent.slice(0, 1500));
            };
            const box = () => document.querySelector(".entity-controller input[type=number], .portal-entity-controller input[type=number]");
            const type = async (...keys) => {
                await until("enabled input", () => box()?.matches(":enabled") && box().value !== "");
                box().focus();
                box().select();
                for (const key of keys) {
                    console.debug("keyboard", key);
                    // As slow as a person: the page is rendered again after every key
                    await new Promise((resolve) => setTimeout(resolve, 100));
                }
                await until("the input is left", () => document.activeElement !== box());
            };
            const message = () => document.body.textContent.includes("The value must be between -30 and 30.");

            await type("-", "1", "8", "Tab");
            await until("negative", () => box().value === "-18");
            await type("-", "2", ".", "5", "Tab");
            await until("decimal", () => box().value === "-2.5");
            await type("-", "Tab");
            await until("only a minus sign", () => box().value !== "" && !box().validity.badInput);
            await type("Backspace", "Tab");
            await until("emptied", () => box().value !== "");
            if (message()) {
                throw new Error("unexpected message");
            }
            await type("9", "9", "Tab");
            await until("message", message);
            await until("the current value", () => box().value !== "99");
            await type("1", "e", "1", "Tab");
            await until("exponent", () => box().value === "10" && !message());
            console.log("test successful");
        })().catch((error) => console.error(error.message));
    """
    DISABLED = """
        (async () => {
            const controls = () => [...document.querySelectorAll(
                ".number-controller button, .number-controller input, .temperature-control button, .temperature-control input")];
            for (let i = 0; !controls().length; i++) {
                if (i === 100) {
                    throw new Error("timeout: " + document.body.textContent.slice(0, 1500));
                }
                await new Promise((resolve) => setTimeout(resolve, 100));
            }
            const enabled = controls().filter((control) => !control.matches(":disabled"));
            if (enabled.length) {
                throw new Error("enabled: " + enabled.map((control) => control.outerHTML));
            }
            console.log("test successful");
        })().catch((error) => console.error(error.message));
    """

    NO_NUMBER = """
        (async () => {
            const until = async (what, condition) => {
                for (let i = 0; i < 100; i++) {
                    if (condition()) {
                        return;
                    }
                    await new Promise((resolve) => setTimeout(resolve, 100));
                }
                throw new Error("timeout: " + what + " " + document.body.textContent.slice(0, 1500));
            };
            const box = () => document.querySelector(".entity-controller input[type=number], .portal-entity-controller input[type=number]");
            const steps = () => [...box().parentElement.querySelectorAll("button")];
            await until("the input", () => box()?.matches(":enabled") && box().value === "");
            if (steps().length !== 2 || !steps().every((button) => button.matches(":disabled") && button.title)) {
                throw new Error("the steps are not disabled");
            }
            box().value = "7";
            box().dispatchEvent(new Event("input", { bubbles: true }));
            box().dispatchEvent(new Event("change", { bubbles: true }));
            await new Promise((resolve) => setTimeout(resolve, 1500));
            console.log("test successful");
        })().catch((error) => console.error(error.message));
    """

    def setUp(self):
        super().setUp()
        temperature = {'temperature': 5, 'min_temp': -30, 'max_temp': 30, 'target_temp_step': 0.5}
        self.entities = self.number_n + self.env['ha.entity'].create([{
            'name': domain, 'entity_id': f'{domain}.typed', 'domain': domain, 'entity_state': state,
            'ha_instance_id': self.inst_a.id, 'attributes': temperature,
        } for domain, state in (('climate', 'heat'), ('water_heater', 'eco'))])
        self.number_n.with_context(from_ha_sync=True).write({
            'entity_state': '5', 'attributes': {'min': -30, 'max': 30, 'step': 0.5}})
        for entity in self.entities:
            self.env['ha.entity.share'].create({
                'entity_id': entity.id, 'user_id': self.portal_share.id, 'permission': 'control'})
        self.manager.password = self.manager.login
        self.portal_share.password = self.portal_share.login

        handle_console = ChromeBrowser._handle_console

        def keyboard(browser, type, args=None, **kwargs):
            if type != 'debug' or not args or args[0].get('value') != 'keyboard':
                return handle_console(browser, type, args, **kwargs)
            key = args[1]['value']
            code = {'Tab': 9, 'Backspace': 8}.get(key)
            params = {'key': key, 'windowsVirtualKeyCode': code} if code else {'key': key, 'text': key}
            browser._websocket_send('Input.dispatchKeyEvent', params={'type': 'keyDown', **params})
            browser._websocket_send('Input.dispatchKeyEvent', params={'type': 'keyUp', 'key': key})
        patch.object(ChromeBrowser, '_handle_console', keyboard).start()  # stopped by _ControllerCase

    def _pages(self, entity):
        action = self.env['ir.actions.act_window'].create({
            'name': 'Typed', 'res_model': 'ha.entity', 'view_mode': 'kanban', 'domain': [('id', '=', entity.id)]})
        return ((f'/odoo/action-{action.id}', self.manager.login),
                (f'/my/ha/{self.inst_a.id}/entity/{entity.id}', self.portal_share.login))

    def test_only_what_was_typed_is_sent(self):
        for entity in self.entities:
            for url, login in self._pages(entity):
                with self.subTest(domain=entity.domain, login=login):
                    self.ws_calls.clear()
                    self.browser_js(url, self.SCRIPT, login=login)
                    data = [call['service_data'] for call in self._service_calls()]
                    self.assertEqual([values.get('value', values.get('temperature')) for values in data], [-18, -2.5, 10])

    def test_nothing_can_be_sent_to_a_missing_device(self):
        for entity in self.entities:
            entity.with_context(from_ha_sync=True).entity_state = 'unavailable'
            for url, login in self._pages(entity):
                with self.subTest(domain=entity.domain, login=login):
                    self.browser_js(url, self.DISABLED, login=login)

    def test_without_a_number_only_the_steps_are_disabled(self):
        """The state is unknown until the first command, a climate device that is off has no target temperature"""
        nothing = {'temperature': None, 'min_temp': -30, 'max_temp': 30}
        for entity, state in zip(self.entities, ('unknown', 'off', 'unknown')):
            entity.with_context(from_ha_sync=True).write({
                'entity_state': state, 'attributes': {**entity.attributes, **nothing}})
            for url, login in self._pages(entity):
                with self.subTest(domain=entity.domain, login=login):
                    self.ws_calls.clear()
                    self.browser_js(url, self.NO_NUMBER, login=login)
                    [call] = self._service_calls()
                    self.assertIn(7, call['service_data'].values())


@tagged('post_install', '-at_install', 'ha_controls')
class TestClicks(_ControllerCase):
    """Buttons and switches in the list of cards and in the form: one command each, and no card is opened"""

    SCRIPT = """
        (async () => {
            const until = async (what, condition) => {
                for (let i = 0; i < 100; i++) {
                    if (condition()) {
                        return;
                    }
                    await new Promise((resolve) => setTimeout(resolve, 100));
                }
                throw new Error("timeout: " + what + " " + document.body.textContent.slice(0, 1500));
            };
            const controls = () => [...document.querySelectorAll(
                ".entity-controller .fa-plus, .entity-controller input[type=checkbox], .entity-controller button")]
                .map((element) => element.closest("button") || element);
            await until("a control", () => controls().some((control) => !control.matches(":disabled")));
            const card = Boolean(document.querySelector(".o_kanban_view"));
            const path = location.pathname;
            const plus = document.querySelector(".entity-controller .fa-plus")?.closest("button");
            (plus || controls()[0]).click();
            await new Promise((resolve) => setTimeout(resolve, 1500));
            document.querySelector(".entity-demo-widget h6").click();
            await new Promise((resolve) => setTimeout(resolve, 1500));
            if (location.pathname !== path || Boolean(document.querySelector(".o_kanban_view")) !== card) {
                throw new Error("another page was opened: " + location.pathname);
            }
            console.log("test successful");
        })().catch((error) => console.error(error.message));
    """

    def test_every_click_is_sent_once(self):
        self.manager.password = self.manager.login
        button = self.env['ha.entity'].create({
            'name': 'Button', 'entity_id': 'button.click', 'domain': 'button', 'entity_state': 'unknown',
            'ha_instance_id': self.inst_a.id})
        self.number_n.with_context(from_ha_sync=True).write({
            'entity_state': '5', 'attributes': {'min': 0, 'max': 10, 'step': 1}})
        for entity, state, services in (
            (self.switch_b, 'off', ('toggle', 'turn_on')),
            # Some devices have no state before the first command
            (self.switch_b, 'unknown', ('toggle', 'turn_on')),
            (button, 'unknown', ('press',)),
            (self.number_n, '5', ('set_value',)),
        ):
            entity.with_context(from_ha_sync=True).entity_state = state
            views = self.env['ir.actions.act_window'].create([{
                'name': 'Click', 'res_model': 'ha.entity', 'view_mode': mode, 'domain': [('id', '=', entity.id)],
            } for mode in ('kanban,form', 'form')])
            for url in (f'/odoo/action-{views[0].id}', f'/odoo/action-{views[1].id}/{entity.id}'):
                with self.subTest(entity=entity.entity_id, state=state, url=url):
                    self.ws_calls.clear()
                    self.browser_js(url, self.SCRIPT, login=self.manager.login)
                    [call] = self._service_calls()
                    self.assertEqual((call['domain'], call['service_data']['entity_id']), (entity.domain, entity.entity_id))
                    self.assertIn(call['service'], services)
