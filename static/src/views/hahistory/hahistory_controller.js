/** @odoo-module */

import { _t } from "@web/core/l10n/translation";
import { Layout } from "@web/search/layout";
import { useService } from "@web/core/utils/hooks";
import {
  Component,
  onWillStart,
  onWillUpdateProps,
  onWillUnmount,
  status,
  useState,
} from "@odoo/owl";
import { standardViewProps } from "@web/views/standard_view_props";
import { SearchBar } from "@web/search/search_bar/search_bar";
import { useSearchBarToggler } from "@web/search/search_bar/search_bar_toggler";
import { useSetupAction } from "@web/search/action_hook";
import { CogMenu } from "@web/search/cog_menu/cog_menu";
import { debug } from "../../util/debug";

export class HaHistoryController extends Component {
  static template = "odoo_ha_addon.HaHistoryController";
  static props = {
    ...standardViewProps,
    archInfo: Object,
    Model: Function,
    Renderer: Function,
  };

  static components = { Layout, SearchBar, CogMenu };

  setup() {
    this.orm = useService("orm");
    this.haDataService = useService("ha_data");
    this.notification = useService("notification");
    this.searchBarToggler = useSearchBarToggler();
    debug("<HaHistoryController/> props:", this.props);

    // 從 props.context 讀取初始 displayMode（Dashboard 恢復時會傳入）
    // updateKey 用於強制 renderer 更新（當 model.records 變化時）
    this.state = useState({
      displayMode: this.props.context?.hahistory_displayMode || "separate",
      updateKey: 0,
    });

    this.model = new this.props.Model(this.orm, this.props.resModel, this.props.archInfo, this.haDataService);

    // 整合 Odoo action 系統，讓 Dashboard 能保存/恢復狀態
    useSetupAction({
      getContext: () => ({
        hahistory_displayMode: this.state.displayMode,
      }),
    });

    // 訂閱歷史記錄更新（通過 Service callback）
    this.historyUpdateHandler = async () => {
      debug("HaHistory: Reloading history data");
      await this.refreshHistory();
    };
    this.haDataService.onGlobalState(
      "history_update",
      this.historyUpdateHandler
    );

    // 訂閱所有實體更新（也需要重新載入歷史）
    this.entityUpdateHandler = async () => {
      debug("HaHistory: Entity updated, clearing cache and reloading");
      this.haDataService.clearCache();
      await this.refreshHistory();
    };
    this.haDataService.onGlobalState(
      "entity_update_all",
      this.entityUpdateHandler
    );

    // 訂閱實例切換（需要重新載入該實例的歷史記錄）
    this.instanceSwitchedHandler = async ({ instanceId, instanceName }) => {
      debug(`HaHistory: Instance switched to ${instanceName}, reloading history data`);
      this.haDataService.clearCache();
      await this.refreshHistory();
    };
    this.haDataService.onGlobalState(
      "instance_switched",
      this.instanceSwitchedHandler
    );

    onWillStart(async () => {
      // 若有設定 search domain 的過濾條件，this.props.domain 就會有值
      await this.model.loadHistory(this.props.domain);
    });

    onWillUpdateProps(async (nextProps) => {
      if (!this.model.needsLoad(nextProps.domain)) {
        return;
      }
      try {
        await this.reloadHistory(nextProps.domain);
      } catch (error) {
        // 不可拋出例外：OWL 會放棄這次更新，之後切換顯示方式與自動重畫都不會生效
        this.showLoadError(error);
      }
    });

    // 清理函數
    onWillUnmount(() => {
      this.closeLoadError?.();
      this.haDataService.offGlobalState(
        "history_update",
        this.historyUpdateHandler
      );
      this.haDataService.offGlobalState(
        "entity_update_all",
        this.entityUpdateHandler
      );
      this.haDataService.offGlobalState(
        "instance_switched",
        this.instanceSwitchedHandler
      );
      debug("HaHistory: Cleanup complete");
    });
  }

  /**
   * 載入歷史記錄並更新圖表；圖表已是目前篩選的結果時，收起先前的載入失敗通知
   * @param {array} [domain] 省略時沿用目前的篩選
   */
  async reloadHistory(domain) {
    await this.model.loadHistory(domain);
    if (this.model.isCurrent) {
      this.closeLoadError?.();
    }
    this.state.updateKey++; // 強制 renderer 更新
  }

  /**
   * 資料更新時自動重新載入。目前的篩選還沒載入成功過時，再次失敗只更新同一則通知，
   * 不會每次都跳出錯誤視窗
   */
  async refreshHistory() {
    try {
      await this.reloadHistory();
    } catch (error) {
      if (this.model.isCurrent) {
        throw error;
      }
      this.showLoadError(error);
    }
  }

  showLoadError(error) {
    console.error("HaHistory: Failed to load the filter:", error);
    if (status(this) === "destroyed") {
      return;
    }
    this.closeLoadError?.();
    this.closeLoadError = this.notification.add(
      _t("The charts still show the previous result. Press Enter in the search box to try again."),
      { title: _t("The filter could not be loaded"), type: "danger", sticky: true }
    );
  }

  /**
   * 設置 displayMode（由 Renderer 調用）
   */
  setDisplayMode(mode) {
    this.state.displayMode = mode;
  }
}
