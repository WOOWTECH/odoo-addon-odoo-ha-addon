/** @odoo-module **/

import { _t } from "@web/core/l10n/translation";
import { formatDateTime } from "@web/core/l10n/dates";

const { DateTime } = luxon;

/**
 * 將後端給的 UTC 時間顯示成使用者時區的時間
 *
 * @param {string|DateTime|false} value - ISO 8601（有時區）、Odoo 格式 "YYYY-MM-DD HH:MM:SS"（UTC），
 *   或 Odoo 視圖記錄的 DateTime
 * @returns {string} 使用者語言格式的時間；無法解析時照原樣回傳
 */
export function formatUtcDateTime(value) {
  if (!value) {
    return "";
  }
  if (value instanceof DateTime) {
    return formatDateTime(value);
  }
  const date = DateTime.fromISO(value.replace(" ", "T"), { zone: "utc" });
  return date.isValid ? formatDateTime(date) : value;
}

/**
 * 資料太久沒更新時的警示文字（與連線狀態分開判斷）
 *
 * @param {{status: string, updated_at: string|false}} [freshness] - 後端 get_data_freshness() 的結果
 * @returns {string} 資料正常時為空字串
 */
export function staleDataText(freshness) {
  if (freshness?.status === "stale") {
    return _t("The data may be out of date. Last updated: %s", formatUtcDateTime(freshness.updated_at));
  }
  if (freshness?.status === "never") {
    return _t("No data has been received from Home Assistant yet");
  }
  return "";
}
