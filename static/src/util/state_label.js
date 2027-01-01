/** @odoo-module **/

import { _t } from "@web/core/l10n/translation";

// 這些 domain 的 state 是使用者或裝置自訂的內容（數值、文字、選項），除了無效狀態外一律照原樣顯示
const FREE_TEXT_DOMAINS = new Set([
  "sensor",
  "number",
  "input_number",
  "counter",
  "text",
  "input_text",
  "select",
  "input_select",
]);

// 這些 domain 的 state 是數值
const NUMERIC_DOMAINS = new Set(["sensor", "number", "input_number", "counter"]);

/**
 * 去掉浮點運算留下的尾數（21.400000000000002 → 21.4）；其他文字照原樣回傳
 */
function trimFloatTail(state) {
  const size = Math.abs(Number(state));
  if (!/^-?\d+\.\d{10,}$/.test(state) || size < 1e-6 || size >= 1e9) {
    return state;
  }
  return String(Number(Number(state).toPrecision(12)));
}

/**
 * 將 Home Assistant 的狀態值轉成使用者語言的顯示名稱
 *
 * 只用於顯示：儲存、比較與呼叫服務一律使用原始狀態值。
 * Odoo 18 前端所有模組共用同一份詞彙表（同樣的原文只有一個譯文會生效），
 * 所以原文避開 "Medium"、"Opening" 這類核心模組譯法不同的短詞（核心有同樣原文時譯文要相同）。
 *
 * 後端（Portal 樣板）使用 ha.entity 的 _get_state_label()，兩邊的對照表要一致。
 *
 * @param {string} state - 原始狀態值（例如 "on"、"unavailable"）
 * @param {string} [domain] - 實體的 domain
 * @returns {string} 顯示名稱；沒有對照的狀態照原樣回傳
 */
export function stateLabel(state, domain) {
  if (typeof state !== "string") {
    return state ?? "";
  }
  // 在呼叫時才取翻譯，這時語言檔已經載入
  const invalidLabels = {
    unavailable: _t("Not available"),
    unknown: _t("Unknown"),
  };
  const labels = {
    on: _t("On"),
    off: _t("Off"),
    open: _t("Open"),
    opening: _t("Opening now"),
    closed: _t("Closed"),
    closing: _t("Closing now"),
    locked: _t("Locked"),
    locking: _t("Locking"),
    unlocked: _t("Unlocked"),
    unlocking: _t("Unlocking"),
    home: _t("At home"),
    not_home: _t("Away from home"),
    playing: _t("Playing"),
    paused: _t("Paused"),
    idle: _t("Idle"),
    standby: _t("Standby"),
    docked: _t("Docked"),
    cleaning: _t("Cleaning"),
    returning: _t("Returning to dock"),
    error: _t("Error"),
    auto: _t("Auto"),
    cool: _t("Cool mode"),
    heat: _t("Heat mode"),
    heat_cool: _t("Heat/Cool mode"),
    dry: _t("Dry mode"),
    fan_only: _t("Fan only"),
    low: _t("Low speed"),
    medium: _t("Medium speed"),
    high: _t("High speed"),
  };
  const key = state.toLowerCase();
  if (Object.hasOwn(invalidLabels, key)) {
    return invalidLabels[key];
  }
  if (NUMERIC_DOMAINS.has(domain)) {
    return trimFloatTail(state);
  }
  if (FREE_TEXT_DOMAINS.has(domain) || !Object.hasOwn(labels, key)) {
    return state;
  }
  return labels[key];
}

/**
 * 媒體播放器重複按鈕的提示文字
 * @param {string} [mode] - HA 的 repeat 屬性：off / all / one
 * @returns {string}
 */
export function repeatTitle(mode = "off") {
  const titles = {
    off: _t("Repeat: off"),
    all: _t("Repeat: all"),
    one: _t("Repeat: one"),
  };
  return titles[mode] || _t("Repeat: %s", mode);
}

/**
 * 狀態加上單位，例如 "21.4 °C"；不是數值的狀態（無法使用、未知）沒有單位
 */
export function stateWithUnit(state, domain, attributes) {
  const label = stateLabel(state, domain);
  const unit = attributes?.unit_of_measurement;
  return unit && state !== "" && Number.isFinite(Number(state)) ? `${label} ${unit}` : label;
}
