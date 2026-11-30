/** @odoo-module **/

// Panel Analisis AI di sisi kanan dashboard. Seluruh teks (termasuk jawaban AI) ditampilkan
// lewat t-esc, sehingga tidak pernah diperlakukan sebagai HTML.

import { Component, onWillDestroy, useState } from "@odoo/owl";
import { useService } from "@web/core/utils/hooks";

const STATUS = { baik: "Baik", perlu_perhatian: "Perlu Perhatian", kritis: "Kritis" };

export class DashboardAiPanel extends Component {
    static template = "petapantau.DashboardAiPanel";
    static props = {
        getContext: Function,   // mode, filter, dan drill-down dashboard saat ini
        bus: Object,            // memberi tahu saat cakupan dashboard berubah
    };

    setup() {
        this.orm = useService("orm");
        this.action = useService("action");
        this.state = useState({
            open: false, loading: false, error: "",
            info: null, history: [], expandedId: null, dataId: null, pdfId: null,
            mode: "umum", scope: "", preview: "",
        });
        const onContext = () => {
            // Pratinjau lama tidak lagi sesuai dengan layar
            this.state.preview = "";
            this.state.error = "";
            this._readContext();
        };
        this.props.bus.addEventListener("context-changed", onContext);
        onWillDestroy(() => this.props.bus.removeEventListener("context-changed", onContext));
    }

    _readContext() {
        const context = this.props.getContext();
        this.state.mode = context.mode;
        this.state.scope = context.label;
        return context;
    }

    get blocked() {
        const info = this.state.info;
        if (!info || this.state.mode === "pendidikan") return true;
        return !info.has_key || (this.state.mode === "konflik" && !info.konflik_diizinkan);
    }

    statusLabel(status) {
        return STATUS[status] || "-";
    }

    formatDate(value) {
        const date = new Date(`${value.replace(" ", "T")}Z`);
        return isNaN(date.getTime()) ? value
            : date.toLocaleString("id-ID", { dateStyle: "medium", timeStyle: "short" });
    }

    async onToggle() {
        this.state.open = !this.state.open;
        if (!this.state.open) return;
        this._readContext();
        try {
            this.state.info = await this.orm.call("petapantau.ai_analisis", "get_panel_info", []);
            await this._loadHistory();
        } catch (error) {
            this.state.error = this._message(error);
        }
    }

    async _loadHistory() {
        this.state.history = await this.orm.call("petapantau.ai_analisis", "riwayat", []);
    }

    _message(error) {
        return error?.data?.message || error?.message || "Terjadi kesalahan.";
    }

    async onPreview() {
        if (this.state.preview) {
            this.state.preview = "";
            return;
        }
        const context = this._readContext();
        this.state.error = "";
        try {
            const result = await this.orm.call("petapantau.ai_analisis", "pratinjau", [context]);
            this.state.preview = result.data;
        } catch (error) {
            this.state.error = this._message(error);
        }
    }

    async onAnalyze() {
        if (this.state.loading || this.blocked) return;
        const context = this._readContext();
        this.state.loading = true;
        this.state.error = "";
        try {
            const result = await this.orm.call("petapantau.ai_analisis", "analisis", [context]);
            if (result.error) {
                this.state.error = result.error;
            } else {
                await this._loadHistory();
                this.state.expandedId = result.id;
            }
        } catch (error) {
            this.state.error = this._message(error);
        } finally {
            this.state.loading = false;
        }
    }

    onToggleReport(id) {
        this.state.expandedId = this.state.expandedId === id ? null : id;
        this.state.dataId = null;
    }

    onToggleData(id) {
        this.state.dataId = this.state.dataId === id ? null : id;
    }

    async onCopy(report) {
        const r = report.hasil;
        const lines = [
            r.judul, `${report.cakupan} (${this.formatDate(report.tanggal)})`,
            `Status: ${this.statusLabel(r.status)} - ${r.alasan_status || ""}`, "", r.ringkasan || "", "", "Temuan:",
            ...(r.temuan || []).map((t) => `- ${t.judul}: ${t.detail}`),
        ];
        if ((r.wilayah_prioritas || []).length) {
            lines.push("", "Wilayah prioritas:", ...r.wilayah_prioritas.map((w) => `- ${w.wilayah}: ${w.alasan}`));
        }
        lines.push("", "Rekomendasi:",
            ...(r.rekomendasi || []).map((x) => `- [${x.prioritas}] ${x.aksi} (${x.alasan})`));
        if (r.catatan_data) lines.push("", `Catatan data: ${r.catatan_data}`);
        lines.push("", "Dibuat dengan bantuan AI; periksa kembali sebelum dipakai.");
        try {
            await navigator.clipboard.writeText(lines.join("\n"));
        } catch (_) {
            this.state.error = "Tidak dapat menyalin otomatis di browser ini.";
        }
    }

    // Laporan bawaan Odoo: server memeriksa bahwa pengguna memang boleh membaca analisis ini
    async onDownloadPdf(id) {
        if (this.state.pdfId) return;
        this.state.pdfId = id;
        this.state.error = "";
        try {
            await this.action.doAction("petapantau.action_report_ai_analisis", {
                additionalContext: { active_id: id, active_ids: [id], active_model: "petapantau.ai_analisis" },
            });
        } catch (error) {
            this.state.error = `Gagal membuat PDF. ${this._message(error)}`;
        } finally {
            this.state.pdfId = null;
        }
    }

    async onDelete(id) {
        if (!window.confirm("Hapus riwayat analisis ini? Tindakan ini tidak bisa dibatalkan.")) return;
        try {
            await this.orm.unlink("petapantau.ai_analisis", [id]);
            await this._loadHistory();
        } catch (error) {
            this.state.error = this._message(error);
        }
    }

    onOpenSettings() {
        this.action.doAction("petapantau.action_petapantau_ai_settings");
    }
}
