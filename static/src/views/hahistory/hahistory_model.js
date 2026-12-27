/** @odoo-module */

import { debug } from "../../util/debug";

export class HaHistoryModel {
  constructor(orm, resModel, archInfo, haDataService) {
    this.orm = orm;
    this.resModel = resModel;
    this.haDataService = haDataService;

    const { domains, limit, maxPointsPerEntity } = archInfo;
    this.domains = domains;
    this.limit = limit;
    this.maxPointsPerEntity = maxPointsPerEntity || 500;

    this.searchDomain = [];
    this.lastRequest = null;

    this.records = [];
  }

  /**
   * 載入歷史記錄；較早送出的請求可能較晚回來，只採用最後一次的結果
   *
   * @param {array} [domain] 這裡的 domain 是指 search domain，https://learnopenerp.blogspot.com/2021/08/list-of-search-domain-operators-odoo.html
   *   省略時沿用上一次的 domain（資料更新時重新載入）
   */
  async loadHistory(domain = this.searchDomain) {
    this.searchDomain = domain;
    debug("get_downsampled_history HaHistory", {
      domain: domain,
      supported_domains: this.domains,
      max_points: this.maxPointsPerEntity,
    });

    const request = this.orm.call(
      this.resModel,
      "get_downsampled_history",
      [domain, this.domains, this.maxPointsPerEntity]
    );
    this.lastRequest = request;
    try {
      const records = await request;
      if (request === this.lastRequest) {
        this.records = records;
      }
    } catch (error) {
      if (request === this.lastRequest) {
        throw error;
      }
    }
  }
}
