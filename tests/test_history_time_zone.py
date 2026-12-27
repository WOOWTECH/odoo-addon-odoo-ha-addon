# -*- coding: utf-8 -*-
# Part of odoo_ha_addon. See LICENSE file for full copyright and licensing details.
"""
The history view in a browser east and west of UTC: the filters start at
midnight of the user, and the chart draws a record at the time the list shows.

The browser tests need Chrome and websocket-client; Odoo skips them otherwise.
"""
import json
from datetime import datetime, timedelta
from unittest.mock import patch

import pytz

from odoo import fields
from odoo.tests import HttpCase, TransactionCase, tagged
from odoo.tests.common import ChromeBrowser

LOGIN = 'ha_history_user'


def _create_instance(env, **values):
    return env['ha.instance'].create({
        'name': 'History', 'api_url': 'http://history.invalid:8123', 'api_token': 'token', **values,
    })


def _create_history(env, instance, entity_id, state, moment):
    domain = entity_id.split('.')[0]
    entity = env['ha.entity'].create({
        'name': entity_id, 'entity_id': entity_id, 'domain': domain, 'ha_instance_id': instance.id,
    })
    return env['ha.entity.history'].create({
        'entity_id': entity.id, 'domain': domain, 'entity_state': state, 'last_changed': moment,
    })


class HistoryBrowserCase(HttpCase):

    def _create_only_instance(self):
        """The history view shows only this instance, also when the database already has history"""
        self.env['ha.instance'].search([]).active = False
        instance = _create_instance(self.env)
        self.env.ref('odoo_ha_addon.entity_history_action').domain = str([('ha_instance_id', '=', instance.id)])
        return instance

    def _browser_js(self, tz, code):
        navigate_to = ChromeBrowser.navigate_to

        def navigate_in_time_zone(browser, *args, **kwargs):
            browser._websocket_request('Emulation.setTimezoneOverride', params={'timezoneId': tz})
            return navigate_to(browser, *args, **kwargs)

        with patch.object(ChromeBrowser, 'navigate_to', navigate_in_time_zone):
            self.browser_js(
                '/odoo/action-odoo_ha_addon.entity_history_action', code, login=LOGIN,
                ready="!!document.querySelector('.hahistory-toolbar')")


@tagged('post_install', '-at_install', 'ha_history')
class TestHistoryInBrowser(HistoryBrowserCase):

    def _check_time_zone(self, tz):
        self.env['res.users'].with_context(no_reset_password=True).create({
            'name': LOGIN, 'login': LOGIN, 'password': LOGIN, 'tz': tz,
            'groups_id': [(6, 0, [self.env.ref('odoo_ha_addon.group_ha_manager').id])],
        })
        instance = self._create_only_instance()
        zone = pytz.timezone(tz)
        today = datetime.now(zone).date()

        def midnight(days):
            local = zone.localize(datetime.combine(today + timedelta(days=days), datetime.min.time()))
            return local.astimezone(pytz.utc).replace(tzinfo=None)

        minute = timedelta(minutes=1)
        points = {}
        for entity_id, state, moment in (
            ('sensor.today', '21.5', midnight(0) + minute),
            ('switch.today', 'on', midnight(0) + minute),
            ('sensor.yesterday', '20.5', midnight(0) - minute),
        ):
            _create_history(self.env, instance, entity_id, state, moment)
            points['%s(%s)' % (entity_id, entity_id)] = {
                'x': int(pytz.utc.localize(moment).timestamp() * 1000),
                'label': pytz.utc.localize(moment).astimezone(zone).strftime('%Y-%m-%d %H:%M'),
            }
        points.pop('sensor.yesterday(sensor.yesterday)')

        start = {days: fields.Datetime.to_string(midnight(-days)) for days in (0, 1, 7, 30)}
        filters = {
            'filter_today': [['last_changed', '>=', start[0]]],
            'filter_yesterday': ['&', ['last_changed', '>=', start[1]], ['last_changed', '<', start[0]]],
            'filter_week': [['last_changed', '>=', start[7]]],
            'filter_month': [['last_changed', '>=', start[30]]],
        }
        arch = self.env.ref('odoo_ha_addon.ha_entity_history_view_search').arch
        self._browser_js(tz, """
            (async () => {
                const { Domain } = odoo.loader.modules.get("@web/core/domain");
                const problems = [];
                const check = (what, actual, expected) => {
                    if (JSON.stringify(actual) !== JSON.stringify(expected)) {
                        problems.push(`${what}: ${JSON.stringify(actual)} instead of ${JSON.stringify(expected)}`);
                    }
                };

                const arch = new DOMParser().parseFromString(%(arch)s, "text/xml");
                for (const [name, expected] of Object.entries(%(filters)s)) {
                    const filter = arch.querySelector(`filter[name=${name}]`);
                    check(name, new Domain(filter.getAttribute("domain")).toList({}), expected);
                }

                // The view opens with the filter "Today"
                const points = %(points)s;
                let charts = [];
                for (let i = 0; i < 100; i++) {
                    charts = [...document.querySelectorAll(".hahistory-chart-card")].map((card) => [
                        card.querySelector("h5").textContent,
                        window.Chart?.getChart(card.querySelector("canvas")),
                    ]);
                    if (charts.length && charts.every(([, chart]) => chart?.scales?.x)) {
                        break;
                    }
                    await new Promise((resolve) => setTimeout(resolve, 100));
                }
                check("charts", charts.map(([title]) => title).sort(), Object.keys(points).sort());
                for (const [title, chart] of charts) {
                    // A line chart has points {x, y}, a timeline has bars [start, end]
                    const value = chart.data.datasets[0].data[0];
                    const x = Array.isArray(value) ? value[0] : value.x;
                    const label = chart.scales.x._adapter.format(x, "yyyy-MM-dd HH:mm");
                    if (points[title]) {
                        check(title, { x, label }, points[title]);
                    }
                }
                if (problems.length) {
                    throw new Error(problems.join("\\n"));
                }
                console.log("test successful");
            })();
        """ % {'arch': json.dumps(arch), 'filters': json.dumps(filters), 'points': json.dumps(points)})

    def test_texts_follow_the_language(self):
        """Titles of the combined charts and names of the states; the records keep the raw state"""
        for lang in ('en_US', 'zh_TW'):
            self.env['res.lang']._activate_lang(lang)
        user = self.env['res.users'].with_context(no_reset_password=True).create({
            'name': LOGIN, 'login': LOGIN, 'password': LOGIN,
            'groups_id': [(6, 0, [self.env.ref('odoo_ha_addon.group_ha_manager').id])],
        })
        instance = self._create_only_instance()
        now = fields.Datetime.now()
        for entity_id, state in (
            ('switch.on', 'on'), ('light.off', 'off'), ('light.gone', 'unavailable'), ('light.odd', 'unknown'),
            ('climate.auto', 'auto'), ('sensor.value', '21.5'),
        ):
            _create_history(self.env, instance, entity_id, state, now)
        for lang, expected in (
            ('en_US', {'Switches': ['On'], 'Lights': ['Not available', 'Off', 'Unknown'], 'Climate': ['Auto'],
                       'Sensors': ['sensor.value(sensor.value)']}),
            ('zh_TW', {'開關': ['開'], '燈光': ['不可用', '關', '未知'], '空調': ['自動'],
                       '感測器': ['sensor.value(sensor.value)']}),
        ):
            user.lang = lang
            with self.subTest(lang=lang):
                self._browser_js('UTC', """
                    (async () => {
                        const wait = () => new Promise((resolve) => setTimeout(resolve, 200));
                        const ready = () => [...document.querySelectorAll(".hahistory-chart-card canvas")]
                            .filter((canvas) => window.Chart?.getChart(canvas)).length;
                        for (let i = 0; i < 50 && !ready(); i++) {
                            await wait();
                        }
                        // Without the filters, so that neither midnight nor "Available" hides a record
                        while (document.querySelector(".o_facet_remove")) {
                            document.querySelector(".o_facet_remove").click();
                            await wait();
                        }
                        document.querySelector(".hahistory-toolbar button").click();
                        const expected = %s;
                        const sorted = (texts) => JSON.stringify(Object.entries(texts).sort());
                        let texts;
                        for (let i = 0; i < 50; i++) {
                            texts = {};
                            for (const card of document.querySelectorAll(".hahistory-chart-card")) {
                                const chart = window.Chart?.getChart(card.querySelector("canvas"));
                                texts[card.querySelector("h5").textContent] =
                                    (chart?.data.datasets || []).map((dataset) => String(dataset.label)).sort();
                            }
                            if (sorted(texts) === sorted(expected)) {
                                console.log("test successful");
                                return;
                            }
                            await wait();
                        }
                        throw new Error(JSON.stringify(texts));
                    })();
                """ % json.dumps({title: sorted(labels) for title, labels in expected.items()}))

    def test_east_of_utc(self):
        self._check_time_zone('Asia/Taipei')

    def test_west_of_utc(self):
        self._check_time_zone('America/New_York')


@tagged('post_install', '-at_install', 'ha_history')
class TestHistoryTimes(TransactionCase):

    def test_times_do_not_depend_on_the_time_zone_of_postgresql(self):
        instance = _create_instance(self.env)
        moment = datetime(2026, 1, 15, 4, 30)
        records = _create_history(self.env, instance, 'sensor.pg_zone', '21.5', moment)
        records += _create_history(self.env, instance, 'switch.pg_zone', 'on', moment)
        for tz in ('UTC', 'Asia/Taipei', 'America/New_York'):
            self.env.cr.execute("SET LOCAL TIME ZONE %s", [tz])
            history = self.env['ha.entity.history'].get_downsampled_history(
                [('id', 'in', records.ids)], ['sensor', 'switch'])
            self.assertEqual(
                {(line['entity_id_string'], line['last_changed']) for line in history},
                {('sensor.pg_zone', '2026-01-15 04:30:00'), ('switch.pg_zone', '2026-01-15 04:30:00')}, tz)
