# -*- coding: utf-8 -*-
# Part of odoo_ha_addon. See LICENSE file for full copyright and licensing details.
"""
The charts of the history view: which chart an entity gets, the names inside
the timeline bars, and drawing while the chart libraries are still loading.

The browser tests need Chrome and websocket-client; Odoo skips them otherwise.
"""
import json
from datetime import timedelta

from odoo import fields
from odoo.tests import tagged

from .test_history_time_zone import LOGIN, HistoryBrowserCase, _create_instance

HELPERS = """
    const wait = (ms = 100) => new Promise((resolve) => setTimeout(resolve, ms));
    const waitFor = async (what, condition) => {
        for (let i = 0; i < 100; i++) {
            const result = condition();
            if (result) {
                return result;
            }
            await wait();
        }
        throw new Error("Timeout: " + what);
    };
    const cards = () => [...document.querySelectorAll(".hahistory-chart-card")];
    const chartOf = (card) => {
        const canvas = card.querySelector("canvas");
        return canvas && window.Chart?.getChart(canvas);
    };
    const allDrawn = () => cards().length && cards().every((card) => !card.querySelector("canvas") || chartOf(card));
    const toggle = () => document.querySelector(".hahistory-toolbar button").click();
"""


@tagged('post_install', '-at_install', 'ha_history')
class TestHistoryCharts(HistoryBrowserCase):

    def setUp(self):
        super().setUp()
        for lang in ('en_US', 'zh_TW'):
            self.env['res.lang']._activate_lang(lang)
        self.user = self.env['res.users'].with_context(no_reset_password=True).create({
            'name': LOGIN, 'login': LOGIN, 'password': LOGIN, 'lang': 'en_US',
            'groups_id': [(6, 0, [self.env.ref('odoo_ha_addon.group_ha_manager').id])],
        })
        self.env['ha.instance'].search([]).active = False
        self.instance = _create_instance(self.env)
        # "Today" would hide the records before midnight, "Available" the unavailable ones
        self.env.ref('odoo_ha_addon.entity_history_action').context = {}

    def _create_states(self, states):
        """states: {entity id: [(state, minutes ago), ...]}"""
        now = fields.Datetime.now()
        for entity_id, history in states.items():
            domain = entity_id.split('.')[0]
            entity = self.env['ha.entity'].create({
                'name': entity_id, 'entity_id': entity_id, 'domain': domain, 'ha_instance_id': self.instance.id,
            })
            self.env['ha.entity.history'].create([{
                'entity_id': entity.id, 'domain': domain, 'entity_state': state,
                'last_changed': now - timedelta(minutes=minutes),
            } for state, minutes in history])

    def test_switching_while_the_libraries_load(self):
        self._create_states({
            'switch.pump': [('on', 60), ('off', 30)], 'light.lamp': [('on', 60)], 'sensor.temp': [('20', 60), ('21', 30)],
        })
        self._browser_js('UTC', """
            (async () => {
                %s
                await waitFor("first charts", allDrawn);
                const { services } = odoo.__WOWL_DEBUG__.root.env;
                const load = services.chart.ensureChartJSLoaded;
                const closeGate = () => {
                    let open;
                    const gate = new Promise((resolve) => (open = resolve));
                    services.chart.ensureChartJSLoaded = async function () {
                        await gate;
                        return load.call(this);
                    };
                    return open;
                };

                let openGate = closeGate();
                const instances = () => document.querySelector(".o_list_view");
                const history = () => document.querySelector(".hahistory-toolbar");
                await services.action.doAction("odoo_ha_addon.action_ha_instance", { clearBreadcrumbs: true });
                await waitFor("instances", instances);
                await services.action.doAction("odoo_ha_addon.entity_history_action", { clearBreadcrumbs: true });
                await waitFor("history", history);
                const reload = async () => {
                    services.ha_data.triggerGlobalCallbacks("history_update", {});
                    await wait(150);
                };
                for (let i = 0; i < 3; i++) {
                    toggle();
                    await wait(150);
                    await reload();
                }
                if (cards().some(chartOf)) {
                    throw new Error("The test did not delay the libraries");
                }
                openGate();
                await waitFor("charts after loading", allDrawn);
                await wait(300);
                const canvases = document.querySelectorAll(".hahistory-chart-card canvas").length;
                if (canvases !== 3 || services.chart.chartInstances.size !== canvases) {
                    throw new Error(`${services.chart.chartInstances.size} charts on ${canvases} canvases`);
                }

                // Leaving the view while the libraries load
                openGate = closeGate();
                toggle();
                await wait(150);
                await services.action.doAction("odoo_ha_addon.action_ha_instance", { clearBreadcrumbs: true });
                await waitFor("instances", instances);
                openGate();
                await wait(500);
                if (services.chart.chartInstances.size) {
                    throw new Error(`${services.chart.chartInstances.size} charts are left`);
                }
                console.log("test successful");
            })();
        """ % HELPERS)

    def _check_model(self, code):
        """Run code with a HaHistoryModel whose calls are answered by hand"""
        self._browser_js('UTC', """
            (async () => {
                const { HaHistoryModel } = odoo.loader.modules.get("@odoo_ha_addon/views/hahistory/hahistory_model");
                const calls = [];
                const orm = { call: (model, method, [domain]) => new Promise((resolve, reject) => calls.push({ domain, resolve, reject })) };
                const model = new HaHistoryModel(orm, "ha.entity.history", { domains: ["switch"] }, {});
                const flush = () => new Promise((resolve) => setTimeout(resolve));
                const check = (what, actual, expected) => {
                    if (JSON.stringify(actual) !== JSON.stringify(expected)) {
                        throw new Error(`${what}: ${JSON.stringify(actual)} instead of ${JSON.stringify(expected)}`);
                    }
                };
                const failed = (load) => load.then(() => false, () => true);
                %s
                console.log("test successful");
            })();
        """ % code)

    def test_only_the_last_filter_counts(self):
        """The answer to an earlier filter may arrive last"""
        self._check_model("""
                const loads = [model.loadHistory(["first"]), model.loadHistory(["broken"]), model.loadHistory(["last"])];
                calls[1].reject(new Error("outdated"));
                calls[2].resolve(["last"]);
                await flush();
                calls[0].resolve(["first"]);
                await Promise.all(loads);
                check("records", model.records, ["last"]);

                // Reloads: an older answer does not replace a newer one, and a failure keeps what was loaded
                loads.push(model.loadHistory(), model.loadHistory(), failed(model.loadHistory()));
                check("domains", calls.slice(3).map((call) => call.domain), [["last"], ["last"], ["last"]]);
                calls[4].resolve(["newer"]);
                await flush();
                check("records before the last answer", model.records, ["newer"]);
                calls[3].resolve(["older"]);
                calls[5].reject(new Error("broken"));
                check("failed", await loads[5], true);
                await Promise.all(loads);
                check("records after a failure", model.records, ["newer"]);
        """)

    def test_a_failed_filter_can_be_applied_again(self):
        """After a failure the model is back at the filter of the records it shows"""
        self._check_model("""
                const first = model.loadHistory(["first"]);
                calls[0].resolve(["first"]);
                await first;

                const broken = failed(model.loadHistory(["second"]));
                calls[1].reject(new Error("no network"));
                check("failed", await broken, true);
                check("filter after the failure", [model.searchDomain, model.records], [["first"], ["first"]]);

                // The data changed: reload the filter that is shown
                const reload = model.loadHistory();
                check("reloaded filter", calls[2].domain, ["first"]);
                calls[2].resolve(["first again"]);
                await reload;
                check("reloaded records", model.records, ["first again"]);

                // The data changes while a filter loads: a failure of that reload does not lose the filter
                const second = model.loadHistory(["second"]);
                const late = failed(model.loadHistory());
                calls[3].resolve(["second"]);
                await second;
                await flush();
                check("reload after the filter", calls[4].domain, ["second"]);
                calls[4].reject(new Error("no network"));
                check("late failed", await late, true);
                check("filter after the reload", [model.searchDomain, model.records], [["second"], ["second"]]);
        """)

    def test_the_view_reloads_a_failed_filter(self):
        """The same with the search bar: remove a filter while the network is down, then remove it again"""
        self._create_states({'switch.today': [('on', 0)], 'switch.old': [('on', 3 * 24 * 60)]})
        self.env.ref('odoo_ha_addon.entity_history_action').context = {
            'search_default_available': 1, 'search_default_filter_today': 1,
        }
        self._browser_js('UTC', """
            (async () => {
                %s
                const titles = () => cards().map((card) => card.querySelector("h5").textContent.split("(")[0]).sort().join();
                const facets = () => [...document.querySelectorAll(".o_searchview_facet")];
                const removeToday = () => facets().find((facet) => facet.textContent.includes("Today"))
                    .querySelector(".o_facet_remove").click();
                await waitFor("today", () => titles() === "switch.today" && allDrawn());

                // The web client logs the lost connection; every other error fails the test
                const { send } = XMLHttpRequest.prototype;
                const { error } = console;
                console.error = (...args) => String(args).includes("ConnectionLostError") || error(...args);
                let aborted = 0;
                XMLHttpRequest.prototype.send = function (body) {
                    if (String(body).includes("get_downsampled_history")) {
                        aborted++;
                        return setTimeout(() => this.dispatchEvent(new Event("error")));
                    }
                    return send.apply(this, arguments);
                };
                removeToday();
                await waitFor("lost request", () => aborted);
                await wait(300);
                XMLHttpRequest.prototype.send = send;
                console.error = error;
                if (aborted !== 1 || titles() !== "switch.today" || facets().length !== 2) {
                    throw new Error(`After the failure: ${aborted} / ${titles()} / ${facets().length} filters`);
                }

                removeToday();
                await waitFor("all days", () => titles() === "switch.old,switch.today" && allDrawn());
                if (facets().length !== 1) {
                    throw new Error(`${facets().length} filters`);
                }
                console.log("test successful");
            })();
        """ % HELPERS)

    def test_charts_follow_the_states(self):
        """The type of chart, the names in the bars, the durations and the message without data"""
        view = self.env.ref('odoo_ha_addon.ha_entity_history_view_hahistory')
        view.arch = '<hahistory domain="sensor,switch,scene,select,weather,zone"/>'
        self._create_states({
            # The last bar is too narrow for a name
            'switch.pump': [('on', 600), ('unavailable', 300), ('off', 0)],
            'sensor.temp': [('20', 600), ('n/a', 400), ('21.5', 300)],
            'sensor.mode': [('eco', 600), ('eco', 450), ('boost', 300)],
            'scene.movie': [('2026-01-15T04:30:00+00:00', 600)],
            'select.level': [('1', 600), ('2', 300)],
            'select.program': [('1', 600), ('Quick wash', 300)],
            'select.gone': [('unavailable', 600)],
            'weather.never': [('unknown', 600), ('unavailable', 300)],
            'zone.home': [('3', 600), ('unknown', 400), ('4', 300)],
        })
        name = lambda entity_id: '%s(%s)' % (entity_id, entity_id)  # noqa: E731
        expected = {}
        for lang, on, gone, no_data, switches, sensors, scenes in (
            ('en_US', 'On', 'Not available', 'No chartable data', 'Switches', 'Sensors', 'Scenes'),
            ('zh_TW', '開', '不可用', '沒有可繪製成圖表的資料', '開關', '感測器', '場景'),
        ):
            scene = '2026-01-15T04:30:00+00:00'
            expected[lang] = {
                'separate': [
                    [name('switch.pump'), 'bar', [on, gone]],
                    [name('sensor.temp'), 'line', [20, None, 21.5]],
                    [name('sensor.mode'), 'bar', ['eco', 'boost']],
                    [name('scene.movie'), 'bar', [scene]],
                    [name('select.level'), 'line', [1, 2]],
                    [name('select.program'), 'bar', ['1', 'Quick wash']],
                    [name('select.gone'), no_data, []],
                    [name('weather.never'), no_data, []],
                    [name('zone.home'), 'line', [3, None, 4]],
                ],
                'combined': [
                    [switches, 'bar', [on, gone]],
                    [sensors, 'line', [20, None, 21.5]],
                    [sensors, 'bar', ['eco', 'boost']],
                    [scenes, 'bar', [scene]],
                    ['select', 'line', [1, 2]],
                    ['select', 'bar', ['1', 'Quick wash', gone]],
                    ['weather', no_data, []],
                    ['zone', 'line', [3, None, 4]],
                ],
                'durations': {
                    'en_US': ['On: 2d 3h', 'On: 5h 7m', 'On: 9m 8s', 'On: 5s'],
                    'zh_TW': ['開: 2 天 3 小時', '開: 5 小時 7 分', '開: 9 分 8 秒', '開: 5 秒'],
                }[lang],
            }
        for lang, texts in expected.items():
            self.user.lang = lang
            with self.subTest(lang=lang):
                self._browser_js('UTC', """
                    (async () => {
                        %s
                        const expected = %s;
                        const describe = (card) => {
                            const chart = chartOf(card);
                            const title = card.querySelector("h5").textContent;
                            if (!chart) {
                                return [title, card.querySelector(".hahistory-no-data").textContent, []];
                            }
                            const values = chart.config.type === "line"
                                ? chart.data.datasets.flatMap((dataset) => dataset.data.map((point) => point.y))
                                : chart.$datalabels._labels.filter((label) => label.visible())
                                    .sort((a, b) => a.$context.datasetIndex - b.$context.datasetIndex)
                                    .map((label) => label.model().lines.join("|"));
                            return [title, chart.config.type, values];
                        };
                        const sorted = (rows) => rows.sort((a, b) => {
                            const [x, y] = [a, b].map((row) => row.slice(0, 2).join(" "));
                            return (x > y) - (x < y);
                        });
                        for (const mode of ["separate", "combined"]) {
                            await waitFor(mode, allDrawn);
                            const actual = JSON.stringify(sorted(cards().map(describe)));
                            const wanted = JSON.stringify(sorted(expected[mode]));
                            if (actual !== wanted) {
                                throw new Error(`${mode}: ${actual} instead of ${wanted}`);
                            }
                            const card = cards().find((card) => chartOf(card)?.data.datasets[0].label == expected.durations[0].split(":")[0]);
                            const chart = chartOf(card);
                            const { label } = chart.options.plugins.tooltip.callbacks;
                            const durations = [183600, 18420, 548, 5].map(
                                (seconds) => label({ raw: [0, seconds * 1000], dataset: chart.data.datasets[0] }));
                            if (JSON.stringify(durations) !== JSON.stringify(expected.durations)) {
                                throw new Error(JSON.stringify(durations));
                            }
                            toggle();
                            await waitFor("other mode", () => !document.contains(card));
                        }
                        console.log("test successful");
                    })();
                """ % (HELPERS, json.dumps(texts)))

    def test_long_names_are_shortened(self):
        """A name that does not fit in its bar ends with an ellipsis; it never runs into the next bar"""
        self._create_states({'media_player.tv': [('x', 600)], 'vacuum.robot': [('docked', 600), ('returning', 60)]})
        self._browser_js('UTC', """
            (async () => {
                %s
                await waitFor("charts", allDrawn);
                const chart = cards().map(chartOf).find((chart) => chart.data.datasets.length === 2);
                const model = chart.$datalabels._labels.find((label) => label.$context.datasetIndex === 1).model();
                const text = model?.lines[0];
                const full = chart.data.datasets[1].label;
                const [bar] = chart.getDatasetMeta(1).data;
                const { width } = bar.getProps(["width"], true);
                if (!text?.endsWith("…") || !full.startsWith(text.slice(0, -1)) || text.length < 3) {
                    throw new Error(`${text} for ${full} in ${width} px`);
                }
                chart.ctx.font = model.font.string;
                if (chart.ctx.measureText(text).width > width) {
                    throw new Error(`${text} is wider than ${width} px`);
                }
                console.log("test successful");
            })();
        """ % HELPERS)
