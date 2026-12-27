/** @odoo-module */

import { registry } from "@web/core/registry";
import { HaHistoryController } from "./hahistory_controller";
import { HaHistoryArchParser } from "./hahistory_arch_parser";
import { HaHistoryRenderer } from "./hahistory_renderer";
import { HaHistoryModel } from "./hahistory_model";

export const haHistoryView = {
  type: "hahistory",
  display_name: "HaHistory",
  icon: "fa fa-line-chart",
  multiRecord: true,
  searchMenuTypes: ["filter", "groupBy", "favorite"], // 這和預設值一樣
  Controller: HaHistoryController,
  ArchParser: HaHistoryArchParser,
  Model: HaHistoryModel,
  Renderer: HaHistoryRenderer,

  props(genericProps, view) {
    const { ArchParser } = view;
    const { arch } = genericProps;
    const archInfo = new ArchParser().parse(arch);

    // 會送給 <HaHistoryController/> 的 props
    return {
      ...genericProps,
      Model: view.Model,
      Renderer: view.Renderer,
      archInfo,
    };
  },
};

registry.category("views").add("hahistory", haHistoryView);
