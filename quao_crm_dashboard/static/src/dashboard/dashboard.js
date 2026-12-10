/** @odoo-module **/

import { Component, onWillStart, useState } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { formatCurrency } from "@web/core/currency";

const DEFAULT_FILTERS = {
    period: "month",
    date_from: "",
    date_to: "",
    user_id: "",
    project_id: "",
    source_id: "",
    status: "all",
    priority: "",
};

export class QuaoCrmDashboard extends Component {
    static template = "quao_crm_dashboard.Dashboard";
    static props = ["*"];

    setup() {
        this.orm = useService("orm");
        this.action = useService("action");
        this.state = useState({
            options: null,
            data: null,
            loading: true,
            tab: "distribution",
            filters: { ...DEFAULT_FILTERS },
        });
        onWillStart(async () => {
            this.state.options = await this.orm.call("quao.crm.dashboard", "get_filter_options", []);
            await this.load();
        });
    }

    async load() {
        const f = this.state.filters;
        if (f.period === "custom" && (!f.date_from || !f.date_to)) {
            return; // wait until both dates are chosen
        }
        this.state.loading = true;
        try {
            this.state.data = await this.orm.call("quao.crm.dashboard", "get_dashboard_data", [{ ...f }]);
        } finally {
            this.state.loading = false;
        }
    }

    onFilterChange() {
        // Let t-model update the state first, then reload.
        Promise.resolve().then(() => this.load());
    }

    reset() {
        Object.assign(this.state.filters, DEFAULT_FILTERS);
        this.load();
    }

    setTab(key) {
        this.state.tab = key;
    }

    get activeTab() {
        const tabs = this.state.data ? this.state.data.tabs : [];
        return tabs.find((t) => t.key === this.state.tab) || tabs[0];
    }

    blockClass(block) {
        return block.type === "bars" ? "o_quao_half" : "o_quao_full";
    }

    fmt(cell) {
        if (!cell) {
            return "";
        }
        const v = cell.v;
        switch (cell.f) {
            case "money":
                return formatCurrency(v || 0, this.state.data.currency_id, { digits: [16, 0] });
            case "pct":
                return `${v}%`;
            case "hours":
                return `${v} h`;
            case "text":
                return v === undefined || v === null ? "" : String(v);
            default:
                return v === undefined || v === null ? "" : String(v);
        }
    }

    isClickable(cell) {
        return Boolean(cell && cell.d && cell.v);
    }

    cellClass(cell) {
        const classes = [cell && cell.f === "text" ? "text-start" : "text-end"];
        if (this.isClickable(cell)) {
            classes.push("o_quao_link");
        }
        return classes.join(" ");
    }

    barWidth(block, item) {
        if (!block.max) {
            return "0%";
        }
        return `${Math.max(item.cell.v ? 2 : 0, (100 * (item.cell.v || 0)) / block.max)}%`;
    }

    open(cell, title) {
        if (!this.isClickable(cell)) {
            return;
        }
        this.action.doAction({
            type: "ir.actions.act_window",
            name: title,
            res_model: cell.m || "crm.lead",
            domain: cell.d,
            views: [
                [false, "list"],
                [false, "form"],
            ],
            target: "current",
            context: { active_test: false, create: false },
        });
    }
}

registry.category("actions").add("quao_crm_dashboard", QuaoCrmDashboard);
