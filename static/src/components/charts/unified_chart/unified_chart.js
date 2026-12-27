/** @odoo-module */

import { Component, useRef, onMounted, onPatched, onWillUnmount } from "@odoo/owl";
import { useService } from "@web/core/utils/hooks";
import { debug } from "../../../util/debug";

export class UnifiedChart extends Component {
  static template = "odoo_ha_addon.UnifiedChart";

  static props = {
    type: String,
    data: Object,
    options: Object,
  };

  setup() {
    this.chartRef = useRef("chart");
    this.chartService = useService("chart");
    this.chartInstance = null;
    // 最近一次繪製的編號：等待函式庫載入期間又要重畫或元件已移除時，較早的那次就作廢
    this.renderId = 0;

    onMounted(() => this.renderChart());
    // props 有變化才會 patch
    onPatched(() => this.renderChart());
    onWillUnmount(() => {
      this.renderId++;
      this.destroyChart();
    });
  }

  destroyChart() {
    if (this.chartInstance) {
      this.chartService.destroyChart(this.chartInstance);
      this.chartInstance = null;
    }
  }

  /**
   * 以目前的 props 重畫圖表
   */
  async renderChart() {
    const renderId = ++this.renderId;
    try {
      await this.chartService.ensureChartJSLoaded();
      if (renderId !== this.renderId) {
        debug("UnifiedChart: skipping an outdated rendering");
        return;
      }
      // 從這裡開始都是同步執行，同一個 canvas 不會同時有兩個圖表
      this.destroyChart();
      const { type, data, options } = this.props;
      this.chartInstance = this.chartService.createChart(this.chartRef.el, { type, data, options });
    } catch (error) {
      console.error("UnifiedChart creation failed:", error);
    }
  }
}
