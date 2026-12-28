# -*- coding: utf-8 -*-
# Part of odoo_ha_addon. See LICENSE file for full copyright and licensing details.

"""
Integration tests for Portal /my/ha routes.

This module tests the portal integration for accessing shared HA entities
and entity groups via the /my account page:
- /my/ha route (instance list)
- /my/ha/<instance_id> route (entity/group tabs)
- Access control for users with/without shares
- Tab switching functionality
"""

from datetime import timedelta

from lxml import html

from odoo.tests import HttpCase, tagged
from odoo import Command, fields


def _allow_portal_languages(env):
    """Let users read the portal pages in their language, en_US or zh_TW.

    With ``website`` installed the page language is one of the website's
    languages, not any active language: a website set up in another language
    only would render the page in that language.
    """
    for code in ('en_US', 'zh_TW'):
        lang = env['res.lang']._activate_lang(code)
        if 'website' in env:
            env['website'].search([]).write({'language_ids': [Command.link(lang.id)]})
    env['ir.module.module']._load_module_terms(['odoo_ha_addon'], ['zh_TW'])


@tagged('post_install', '-at_install')
class TestPortalMyHaRoutes(HttpCase):
    """Integration tests for /my/ha portal routes"""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        # Create test HA instances
        cls.ha_instance_1 = cls.env['ha.instance'].create({
            'name': 'My HA Test Instance 1',
            'api_url': 'http://my-ha-test-1.local:8123',
            'api_token': 'my_ha_test_token_1',
            'active': True,
        })
        cls.ha_instance_2 = cls.env['ha.instance'].create({
            'name': 'My HA Test Instance 2',
            'api_url': 'http://my-ha-test-2.local:8123',
            'api_token': 'my_ha_test_token_2',
            'active': True,
        })

        # Create a portal user
        cls.portal_user = cls.env['res.users'].create({
            'name': 'Portal My HA Test User',
            'login': 'portal_my_ha_user',
            'password': 'portal_my_ha_password',
            'groups_id': [(6, 0, [cls.env.ref('base.group_portal').id])],
        })

        # The texts asserted below are translated: read the pages in English
        _allow_portal_languages(cls.env)
        # Create another portal user with no shares
        cls.portal_user_no_shares = cls.env['res.users'].create({
            'name': 'Portal No Shares User',
            'login': 'portal_no_shares_user',
            'lang': 'en_US',
            'password': 'portal_no_shares_password',
            'groups_id': [(6, 0, [cls.env.ref('base.group_portal').id])],
        })

    def test_my_ha_with_shares(self):
        """Test /my/ha page shows instances when user has shares"""
        # Create an entity and share it
        entity = self.env['ha.entity'].sudo().create({
            'name': 'My HA Test Entity',
            'entity_id': 'sensor.my_ha_test',
            'domain': 'sensor',
            'entity_state': '25.5',
            'ha_instance_id': self.ha_instance_1.id,
        })

        self.env['ha.entity.share'].sudo().create({
            'entity_id': entity.id,
            'user_id': self.portal_user.id,
            'permission': 'view',
        })

        self.authenticate('portal_my_ha_user', 'portal_my_ha_password')

        url = '/my/ha'
        response = self.url_open(url)

        self.assertEqual(
            response.status_code,
            200,
            "Should be able to access /my/ha with shares"
        )
        self.assertIn(
            'My HA Test Instance 1',
            response.text,
            "Should display instance name"
        )

    def test_my_ha_no_shares(self):
        """Test /my/ha page shows empty state when user has no shares"""
        self.authenticate('portal_no_shares_user', 'portal_no_shares_password')

        url = '/my/ha'
        response = self.url_open(url)

        self.assertEqual(
            response.status_code,
            200,
            "Should load /my/ha page even without shares"
        )
        # /my/ha is an instance card hub since the Odoo 18 portal refactor
        # (commit 04a026f); its empty state text changed with it.
        self.assertIn(
            'No Home Assistant devices shared with you yet.',
            response.text,
            "Should show empty state message"
        )
        self.assertNotIn('My HA Test Instance', response.text)

    def test_my_ha_multiple_instances(self):
        """Test /my/ha page shows multiple instances"""
        # Create entities in both instances
        entity_1 = self.env['ha.entity'].sudo().create({
            'name': 'Multi Instance Entity 1',
            'entity_id': 'sensor.multi_1',
            'domain': 'sensor',
            'ha_instance_id': self.ha_instance_1.id,
        })
        entity_2 = self.env['ha.entity'].sudo().create({
            'name': 'Multi Instance Entity 2',
            'entity_id': 'sensor.multi_2',
            'domain': 'sensor',
            'ha_instance_id': self.ha_instance_2.id,
        })

        # Share both with the user
        self.env['ha.entity.share'].sudo().create({
            'entity_id': entity_1.id,
            'user_id': self.portal_user.id,
            'permission': 'view',
        })
        self.env['ha.entity.share'].sudo().create({
            'entity_id': entity_2.id,
            'user_id': self.portal_user.id,
            'permission': 'view',
        })

        self.authenticate('portal_my_ha_user', 'portal_my_ha_password')

        url = '/my/ha'
        response = self.url_open(url)

        self.assertEqual(response.status_code, 200)
        self.assertIn(
            'My HA Test Instance 1',
            response.text,
            "Should display first instance"
        )
        self.assertIn(
            'My HA Test Instance 2',
            response.text,
            "Should display second instance"
        )

    def test_my_ha_unauthenticated_redirect(self):
        """Test unauthenticated access to /my/ha redirects to login"""
        url = '/my/ha'
        response = self.url_open(url, allow_redirects=False)

        self.assertIn(
            response.status_code,
            [302, 303],
            "Unauthenticated user should be redirected"
        )


@tagged('post_install', '-at_install')
class TestPortalMyHaInstanceDetail(HttpCase):
    """Integration tests for /my/ha/<instance_id> route"""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.ha_instance = cls.env['ha.instance'].create({
            'name': 'Instance Detail Test',
            'api_url': 'http://instance-detail-test.local:8123',
            'api_token': 'instance_detail_token',
            'active': True,
        })

        cls.portal_user = cls.env['res.users'].create({
            'name': 'Instance Detail Test User',
            'login': 'instance_detail_user',
            'password': 'instance_detail_password',
            'groups_id': [(6, 0, [cls.env.ref('base.group_portal').id])],
        })

    def test_my_ha_instance_with_entities(self):
        """Test instance detail page shows entities"""
        entity = self.env['ha.entity'].sudo().create({
            'name': 'Instance Detail Entity',
            'entity_id': 'sensor.instance_detail',
            'domain': 'sensor',
            'entity_state': 'active',
            'ha_instance_id': self.ha_instance.id,
        })

        self.env['ha.entity.share'].sudo().create({
            'entity_id': entity.id,
            'user_id': self.portal_user.id,
            'permission': 'view',
        })

        self.authenticate('instance_detail_user', 'instance_detail_password')

        url = f'/my/ha/{self.ha_instance.id}'
        response = self.url_open(url)

        self.assertEqual(
            response.status_code,
            200,
            "Should access instance detail page"
        )
        self.assertIn(
            'Instance Detail Entity',
            response.text,
            "Should display entity name"
        )
        self.assertIn(
            'Instance Detail Test',
            response.text,
            "Should display instance name"
        )

    def test_my_ha_instance_with_groups(self):
        """Test instance detail page shows groups"""
        group = self.env['ha.entity.group'].sudo().create({
            'name': 'Instance Detail Group',
            'description': 'Test group for detail page',
            'ha_instance_id': self.ha_instance.id,
        })

        self.env['ha.entity.share'].sudo().create({
            'group_id': group.id,
            'user_id': self.portal_user.id,
            'permission': 'control',
        })

        self.authenticate('instance_detail_user', 'instance_detail_password')

        url = f'/my/ha/{self.ha_instance.id}?tab=groups'
        response = self.url_open(url)

        self.assertEqual(response.status_code, 200)
        self.assertIn(
            'Instance Detail Group',
            response.text,
            "Should display group name"
        )

    def test_my_ha_instance_no_access(self):
        """Test instance detail page returns 403 when user has no shares"""
        # Create a new user with no shares for this instance
        no_access_user = self.env['res.users'].create({
            'name': 'No Access User',
            'login': 'no_access_instance_user',
            'password': 'no_access_password',
            'groups_id': [(6, 0, [self.env.ref('base.group_portal').id])],
        })

        self.authenticate('no_access_instance_user', 'no_access_password')

        url = f'/my/ha/{self.ha_instance.id}'
        response = self.url_open(url)

        self.assertEqual(
            response.status_code,
            403,
            "Should return 403 when user has no shares for instance"
        )

    def test_my_ha_instance_not_found(self):
        """Test instance detail page returns 404 for non-existent instance"""
        # Create entity share so user has some access
        entity = self.env['ha.entity'].sudo().create({
            'name': 'Not Found Test Entity',
            'entity_id': 'sensor.not_found_test',
            'domain': 'sensor',
            'ha_instance_id': self.ha_instance.id,
        })
        self.env['ha.entity.share'].sudo().create({
            'entity_id': entity.id,
            'user_id': self.portal_user.id,
            'permission': 'view',
        })

        self.authenticate('instance_detail_user', 'instance_detail_password')

        url = '/my/ha/999999'
        response = self.url_open(url)

        self.assertEqual(
            response.status_code,
            404,
            "Should return 404 for non-existent instance"
        )

    def test_my_ha_instance_tab_switching(self):
        """Test tab switching between entities and groups"""
        entity = self.env['ha.entity'].sudo().create({
            'name': 'Tab Test Entity',
            'entity_id': 'sensor.tab_test',
            'domain': 'sensor',
            'ha_instance_id': self.ha_instance.id,
        })
        group = self.env['ha.entity.group'].sudo().create({
            'name': 'Tab Test Group',
            'ha_instance_id': self.ha_instance.id,
        })

        self.env['ha.entity.share'].sudo().create({
            'entity_id': entity.id,
            'user_id': self.portal_user.id,
            'permission': 'view',
        })
        self.env['ha.entity.share'].sudo().create({
            'group_id': group.id,
            'user_id': self.portal_user.id,
            'permission': 'view',
        })

        self.authenticate('instance_detail_user', 'instance_detail_password')

        # Test entities tab (default)
        url_entities = f'/my/ha/{self.ha_instance.id}?tab=entities'
        response_entities = self.url_open(url_entities)

        self.assertEqual(response_entities.status_code, 200)
        self.assertIn(
            'Tab Test Entity',
            response_entities.text,
            "Entities tab should show entity"
        )

        # Test groups tab
        url_groups = f'/my/ha/{self.ha_instance.id}?tab=groups'
        response_groups = self.url_open(url_groups)

        self.assertEqual(response_groups.status_code, 200)
        self.assertIn(
            'Tab Test Group',
            response_groups.text,
            "Groups tab should show group"
        )


@tagged('post_install', '-at_install')
class TestPortalMyHaExpiredShares(HttpCase):
    """Integration tests for expired shares in /my/ha routes"""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.ha_instance = cls.env['ha.instance'].create({
            'name': 'Expired Share Test Instance',
            'api_url': 'http://expired-share-test.local:8123',
            'api_token': 'expired_share_token',
            'active': True,
        })

        # The texts asserted below are translated: read the pages in English
        _allow_portal_languages(cls.env)
        cls.portal_user = cls.env['res.users'].create({
            'name': 'Expired Share Test User',
            'login': 'expired_share_user',
            'lang': 'en_US',
            'password': 'expired_share_password',
            'groups_id': [(6, 0, [cls.env.ref('base.group_portal').id])],
        })

    def test_my_ha_excludes_expired_shares(self):
        """Test /my/ha excludes expired shares from count"""
        # Create active share
        active_entity = self.env['ha.entity'].sudo().create({
            'name': 'Active Entity',
            'entity_id': 'sensor.active_entity',
            'domain': 'sensor',
            'ha_instance_id': self.ha_instance.id,
        })
        self.env['ha.entity.share'].sudo().create({
            'entity_id': active_entity.id,
            'user_id': self.portal_user.id,
            'permission': 'view',
        })

        # Create expired share
        expired_entity = self.env['ha.entity'].sudo().create({
            'name': 'Expired Entity',
            'entity_id': 'sensor.expired_entity',
            'domain': 'sensor',
            'ha_instance_id': self.ha_instance.id,
        })
        self.env['ha.entity.share'].sudo().create({
            'entity_id': expired_entity.id,
            'user_id': self.portal_user.id,
            'permission': 'view',
            'expiry_date': fields.Datetime.now() - timedelta(days=1),
        })

        self.authenticate('expired_share_user', 'expired_share_password')

        # Check /my/ha
        url = '/my/ha'
        response = self.url_open(url)

        self.assertEqual(response.status_code, 200)
        # The hub lists instance cards with per-type counts (entity names
        # are on the instance detail page): only the active share counts.
        self.assertIn('Expired Share Test Instance', response.text)
        self.assertRegex(
            response.text, r'\b1\s+entities,',
            "Hub should count only the non-expired entity share"
        )
        self.assertNotIn('Expired Entity', response.text)

        # Check instance detail excludes expired
        url_detail = f'/my/ha/{self.ha_instance.id}'
        response_detail = self.url_open(url_detail)

        self.assertEqual(response_detail.status_code, 200)
        self.assertIn('Active Entity', response_detail.text)
        self.assertNotIn(
            'Expired Entity',
            response_detail.text,
            "Should NOT show expired entity"
        )

    def test_my_ha_instance_only_expired_returns_403(self):
        """Test instance detail returns 403 when all shares are expired"""
        # Create only expired share
        expired_entity = self.env['ha.entity'].sudo().create({
            'name': 'Only Expired Entity',
            'entity_id': 'sensor.only_expired',
            'domain': 'sensor',
            'ha_instance_id': self.ha_instance.id,
        })
        self.env['ha.entity.share'].sudo().create({
            'entity_id': expired_entity.id,
            'user_id': self.portal_user.id,
            'permission': 'view',
            'expiry_date': fields.Datetime.now() - timedelta(days=1),
        })

        # Create a new user specifically for this test
        user_only_expired = self.env['res.users'].create({
            'name': 'Only Expired User',
            'login': 'only_expired_user',
            'password': 'only_expired_password',
            'groups_id': [(6, 0, [self.env.ref('base.group_portal').id])],
        })

        # Create expired share for this new user
        expired_entity_2 = self.env['ha.entity'].sudo().create({
            'name': 'Only Expired Entity 2',
            'entity_id': 'sensor.only_expired_2',
            'domain': 'sensor',
            'ha_instance_id': self.ha_instance.id,
        })
        self.env['ha.entity.share'].sudo().create({
            'entity_id': expired_entity_2.id,
            'user_id': user_only_expired.id,
            'permission': 'view',
            'expiry_date': fields.Datetime.now() - timedelta(days=1),
        })

        self.authenticate('only_expired_user', 'only_expired_password')

        url = f'/my/ha/{self.ha_instance.id}'
        response = self.url_open(url)

        self.assertEqual(
            response.status_code,
            403,
            "Should return 403 when all shares are expired"
        )


@tagged('post_install', '-at_install')
class TestPortalMyHaPermissionDisplay(HttpCase):
    """Integration tests for permission display in /my/ha routes"""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.ha_instance = cls.env['ha.instance'].create({
            'name': 'Permission Display Test',
            'api_url': 'http://permission-display.local:8123',
            'api_token': 'permission_display_token',
            'active': True,
        })

        cls.portal_user = cls.env['res.users'].create({
            'name': 'Permission Display User',
            'login': 'permission_display_user',
            'password': 'permission_display_password',
            'lang': 'en_US',
            'groups_id': [(6, 0, [cls.env.ref('base.group_portal').id])],
        })
        _allow_portal_languages(cls.env)

    def _permission_badges(self, permission):
        """Share an entity, a group and a device with ``permission``.

        Return {(page, language): (text, classes)} of the permission badge on
        their pages; it is found by its label, "Permission"."""
        entity = self.env['ha.entity'].sudo().create({
            # Neither the name nor the ID may contain a permission
            'name': 'Badge Entity',
            'entity_id': 'switch.badge',
            'domain': 'switch',
            'entity_state': 'on',
            'ha_instance_id': self.ha_instance.id,
        })
        group = self.env['ha.entity.group'].sudo().create({
            'name': 'Badge Group',
            'ha_instance_id': self.ha_instance.id,
        })
        device = self.env['ha.device'].sudo().create({
            'name': 'Badge Device',
            'device_id': 'badge_device',
            'ha_instance_id': self.ha_instance.id,
        })
        self.env['ha.entity.share'].sudo().create([
            {field: record.id, 'user_id': self.portal_user.id, 'permission': permission}
            for field, record in (('entity_id', entity), ('group_id', group), ('device_id', device))
        ])
        result = {}
        for lang, label in (('en_US', 'Permission'), ('zh_TW', '權限')):
            self.portal_user.lang = lang
            self.authenticate('permission_display_user', 'permission_display_password')
            for page, record in (('entity', entity), ('group', group), ('device', device)):
                response = self.url_open(f'/my/ha/{self.ha_instance.id}/{page}/{record.id}')
                self.assertEqual(response.status_code, 200)
                badges = html.fromstring(response.text).xpath(
                    f"//span[normalize-space()='{label}']/following-sibling::span[contains(@class, 'badge')]"
                )
                self.assertEqual(len(badges), 1, (page, lang))
                result[page, lang] = badges[0].text_content().strip(), badges[0].get('class').split()
        return result

    def _check_permission_badges(self, permission, texts, color):
        badges = self._permission_badges(permission)
        self.assertEqual(len(badges), 6)
        for (page, lang), (text, classes) in badges.items():
            with self.subTest(page=page, lang=lang):
                self.assertEqual(text, texts[lang])
                self.assertIn(color, classes)

    def test_my_ha_shows_view_permission(self):
        """The pages of a shared entity, group and device show the view permission"""
        self._check_permission_badges('view', {'en_US': 'View', 'zh_TW': '檢視'}, 'text-bg-secondary')

    def test_my_ha_shows_control_permission(self):
        """The pages of a shared entity, group and device show the control permission"""
        self._check_permission_badges('control', {'en_US': 'Control', 'zh_TW': '控制'}, 'text-bg-success')

    def test_my_ha_shows_entity_state(self):
        """Test instance detail shows entity state"""
        entity = self.env['ha.entity'].sudo().create({
            'name': 'State Display Entity',
            'entity_id': 'sensor.state_display',
            'domain': 'sensor',
            'entity_state': '42.5',
            'ha_instance_id': self.ha_instance.id,
        })

        self.env['ha.entity.share'].sudo().create({
            'entity_id': entity.id,
            'user_id': self.portal_user.id,
            'permission': 'view',
        })

        self.authenticate('permission_display_user', 'permission_display_password')

        url = f'/my/ha/{self.ha_instance.id}'
        response = self.url_open(url)

        self.assertEqual(response.status_code, 200)
        self.assertIn(
            '42.5',
            response.text,
            "Should display entity state"
        )
