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

    this.searchDomain = []; // 目前的篩選（可能還在載入，或載入失敗）
    this.loadedDomain = []; // this.records 所屬的篩選
    this.filterRequest = null; // 載入中的篩選變更
    this.lastRequestId = 0;
    this.loadedRequestId = 0;

    this.records = [];
    this.isRecording = true; // 使用者看得到的實體是否有任何一個開啟 Enable Record（沒有資料時才查詢）
  }

  /** this.records 是否為目前篩選的結果 */
  get isCurrent() {
    return this.loadedDomain === this.searchDomain;
  }

  /**
   * 是否需要載入這個篩選：與目前的篩選不同，或目前的篩選載入失敗（再套用一次就是重試）
   * @param {array} domain
   * @returns {boolean}
   */
  needsLoad(domain) {
    const failed = !this.filterRequest && !this.isCurrent;
    return failed || JSON.stringify(domain) !== JSON.stringify(this.searchDomain);
  }

  /**
   * 載入歷史記錄。較早送出的請求可能較晚回來：不採用舊篩選的結果，也不以舊結果覆蓋新結果
   *
   * 載入失敗時保留上一次成功載入的資料，並拋出例外；下次重新載入仍使用目前的篩選
   *
   * @param {array} [domain] 這裡的 domain 是指 search domain，https://learnopenerp.blogspot.com/2021/08/list-of-search-domain-operators-odoo.html
   *   省略時沿用目前的 domain（資料更新時重新載入）；若篩選變更還在載入，等它有結果後再載入
   */
  async loadHistory(domain) {
    if (domain) {
      this.searchDomain = [...domain];
    } else {
      while (this.filterRequest) {
        try {
          await this.filterRequest;
        } catch {
          // 由變更篩選的呼叫者處理
        }
      }
    }
    const searchDomain = this.searchDomain;
    debug("get_downsampled_history HaHistory", {
      domain: searchDomain,
      supported_domains: this.domains,
      max_points: this.maxPointsPerEntity,
    });

    const requestId = ++this.lastRequestId;
    const request = this.orm.call(
      this.resModel,
      "get_downsampled_history",
      [searchDomain, this.domains, this.maxPointsPerEntity]
    );
    if (domain) {
      this.filterRequest = request;
    }
    try {
      const records = await request;
      const isRecording = records.length > 0
        || (await this.orm.searchCount("ha.entity", [["enable_record", "=", true]], { limit: 1 })) > 0;
      if (searchDomain === this.searchDomain && requestId > this.loadedRequestId) {
        this.records = records;
        this.isRecording = isRecording;
        this.loadedDomain = searchDomain;
        this.loadedRequestId = requestId;
      }
    } catch (error) {
      if (requestId === this.lastRequestId) {
        throw error;
      }
    } finally {
      if (request === this.filterRequest) {
        this.filterRequest = null;
      }
    }
  }
}
