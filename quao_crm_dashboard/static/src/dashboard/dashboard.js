/** @odoo-module **/

import { Component, onWillStart, useState } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";

// Numbers always use comma thousands separators (1,250,000).
const NF_INT = new Intl.NumberFormat("en-US", { maximumFractionDigits: 0 });
const NF_1 = new Intl.NumberFormat("en-US", { maximumFractionDigits: 1 });
const NF_2 = new Intl.NumberFormat("en-US", { minimumFractionDigits: 0, maximumFractionDigits: 2 });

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

    fmtMoney(value) {
        const cur = (this.state.data && this.state.data.currency) || { symbol: "$", position: "before" };
        const amount = NF_INT.format(Math.abs(value || 0));
        const sign = value < 0 ? "-" : "";
        return cur.position === "after" ? `${sign}${amount} ${cur.symbol}` : `${sign}${cur.symbol}${amount}`;
    }

    fmt(cell) {
        if (!cell) {
            return "";
        }
        const v = cell.v;
        if (cell.f === "text") {
            return v === undefined || v === null ? "" : String(v);
        }
        if (v === "" || v === undefined || v === null || isNaN(Number(v))) {
            return v === undefined || v === null ? "" : String(v);
        }
        switch (cell.f) {
            case "money":
                return this.fmtMoney(Number(v));
            case "pct":
                return `${NF_1.format(v)}%`;
            case "hours":
                return `${NF_2.format(v)} h`;
            case "int":
                return NF_INT.format(v);
            default:
                return NF_1.format(v);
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
