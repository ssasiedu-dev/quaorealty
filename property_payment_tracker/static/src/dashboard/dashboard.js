/** @odoo-module **/

import { Component, onWillStart, useState } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { formatCurrency } from "@web/core/currency";
import { _t } from "@web/core/l10n/translation";

const STATUS_META = {
    paid: { label: _t("Paid"), color: "#157347" },
    partially_paid: { label: _t("Partially Paid"), color: "#d39b2a" },
    upcoming: { label: _t("Upcoming"), color: "#3949ab" },
    default: { label: _t("Default"), color: "#b42318" },
};

export class PropertyPaymentDashboard extends Component {
    static template = "property_payment_tracker.Dashboard";
    static props = ["*"];

    setup() {
        this.orm = useService("orm");
        this.action = useService("action");
        this.state = useState({ data: null, loading: true });
        onWillStart(() => this.load());
    }

    async load() {
        this.state.loading = true;
        this.state.data = await this.orm.call("property.payment.plan", "get_dashboard_data", []);
        this.state.loading = false;
    }

    fmt(amount) {
        return formatCurrency(amount || 0, this.state.data.currency_id, { digits: [16, 0] });
    }

    fmtShort(amount) {
        const a = Math.abs(amount || 0);
        if (a >= 1e9) return (amount / 1e9).toFixed(1) + "B";
        if (a >= 1e6) return (amount / 1e6).toFixed(1) + "M";
        if (a >= 1e3) return (amount / 1e3).toFixed(0) + "K";
        return String(Math.round(amount || 0));
    }

    pct(value) {
        return `${(value || 0).toFixed(0)}%`;
    }

    get chartMax() {
        const values = this.state.data.chart.flatMap((m) => [m.scheduled, m.collected]);
        return Math.max(1, ...values);
    }

    barHeight(value) {
        return `${Math.max(0, (100 * (value || 0)) / this.chartMax)}%`;
    }

    get statusList() {
        const counts = this.state.data.status_counts;
        const total = Object.values(counts).reduce((a, b) => a + b, 0);
        return Object.keys(STATUS_META).map((key) => ({
            key,
            ...STATUS_META[key],
            count: counts[key] || 0,
            pct: total ? (100 * (counts[key] || 0)) / total : 0,
        }));
    }

    get donutStyle() {
        let acc = 0;
        const stops = [];
        for (const s of this.statusList) {
            if (!s.pct) continue;
            stops.push(`${s.color} ${acc}% ${acc + s.pct}%`);
            acc += s.pct;
        }
        if (!stops.length) {
            stops.push("#e5e7eb 0% 100%");
        }
        return `background: conic-gradient(${stops.join(", ")});`;
    }

    openPlans(domain = [], name = _t("Payment Plans")) {
        this.action.doAction({
            type: "ir.actions.act_window",
            name,
            res_model: "property.payment.plan",
            views: [[false, "list"], [false, "kanban"], [false, "form"]],
            domain,
        });
    }

    openStatus(status) {
        this.openPlans(
            [["state", "in", ["running", "completed"]], ["payment_status", "=", status]],
            STATUS_META[status].label
        );
    }

    openPlan(id) {
        this.action.doAction({
            type: "ir.actions.act_window",
            res_model: "property.payment.plan",
            res_id: id,
            views: [[false, "form"]],
        });
    }

    openPayment(id) {
        this.action.doAction({
            type: "ir.actions.act_window",
            res_model: "account.payment",
            res_id: id,
            views: [[false, "form"]],
        });
    }

    openXmlAction(xmlId) {
        this.action.doAction(xmlId);
    }

    newPlan() {
        this.action.doAction({
            type: "ir.actions.act_window",
            res_model: "property.payment.plan",
            views: [[false, "form"]],
            target: "current",
        });
    }
}

registry.category("actions").add("property_payment_tracker.dashboard", PropertyPaymentDashboard);
