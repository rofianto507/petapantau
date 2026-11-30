/** @odoo-module **/

/**
 * Ingatan posisi dashboard. Disimpan saat dashboard ditinggalkan (mis. membuka detail data) dan
 * dipulihkan saat dibuka lagi, lewat breadcrumb, tombol Back, menu Dashboard, maupun muat ulang.
 * Disimpan di sessionStorage (per tab), terpisah per pengguna; isinya hanya pilihan tampilan dan
 * ID wilayah, tanpa data kejadian.
 *
 * Catatan: jangan menyarangkan template string (dirusak pemadat aset Odoo).
 */

import { user } from "@web/core/user";

import { escapeHtml } from "./dashboard_helpers";
import { drillDownKecamatan, drillDownDesa } from "./dashboard_layer_umum";
import { drillDownKriminalKecamatan, drillDownKriminalDesa, getKriminalFilters } from "./dashboard_layer_kriminal";
import { drillDownBencanaKecamatan, drillDownBencanaKelurahan, getBencanaFilters } from "./dashboard_layer_bencana";
import { drillDownLalinKecamatan, drillDownLalinKelurahan, getLalinFilters } from "./dashboard_layer_lalin";
import { drillDownLokasiKecamatan, drillDownLokasiKelurahan, getLokasiFilters } from "./dashboard_layer_lokasi";
import { drillDownPatroliKecamatan, drillDownPatroliKelurahan, getPatroliFilters } from "./dashboard_layer_patroli";
import { openKonflikKabupaten, openKonflikKecamatan } from "./dashboard_layer_konflik";
import { openWisataKabupaten, openWisataKecamatan } from "./dashboard_layer_wisata";
import { openPendidikanKabupaten, openPendidikanKecamatan } from "./dashboard_layer_pendidikan";
import { updatePendidikanTable } from "./dashboard_charts_pendidikan";
import { updateKriminalTable } from "./dashboard_charts_kriminal";
import { updateBencanaTable } from "./dashboard_charts_bencana";
import { updateLalinTable } from "./dashboard_charts_lalin";
import { updateLokasiTable } from "./dashboard_charts_lokasi";
import { updatePatroliTable } from "./dashboard_charts_patroli";
import { updateKonflikTable } from "./dashboard_charts_konflik";
import { updateWisataTable } from "./dashboard_charts_wisata";

const VERSION = 1;

// Nama ref pada komponen untuk setiap dropdown filter
const SELECTS = [
    "filterJenisLP", "filterTahun", "filterPolres", "filterKategori", "filterSubKategori",
    "filterState", "filterVerifikasi", "filterPenanganan", "filterAgenda",
];

const TABLES = {
    kriminal: ["_kriminalTablePage", updateKriminalTable],
    bencana: ["_bencanaTablePage", updateBencanaTable],
    lalin: ["_lalinTablePage", updateLalinTable],
    lokasi: ["_lokasiTablePage", updateLokasiTable],
    patroli: ["_patroliTablePage", updatePatroliTable],
    konflik: ["_konflikPage", updateKonflikTable],
    wisata: ["_wisataPage", updateWisataTable],
    pendidikan: ["_pendidikanPage", updatePendidikanTable],
};

// Mode berpeta titik: drill-down cukup memerlukan id, nama, dan batas wilayah
const SIMPLE_DRILL = {
    konflik: [openKonflikKabupaten, openKonflikKecamatan],
    wisata: [openWisataKabupaten, openWisataKecamatan],
    pendidikan: [openPendidikanKabupaten, openPendidikanKecamatan],
};

// Mode berpeta pilihan: judul breadcrumb dan fungsi drill-down yang sama dengan klik pengguna
const CHOROPLETH = {
    kriminal: ["fa-exclamation-triangle", "Peta Kriminal", getKriminalFilters,
               drillDownKriminalKecamatan, drillDownKriminalDesa],
    bencana: ["fa-bolt", "Peta Bencana", getBencanaFilters, drillDownBencanaKecamatan, drillDownBencanaKelurahan],
    lalin: ["fa-car", "Peta Lalu Lintas", getLalinFilters, drillDownLalinKecamatan, drillDownLalinKelurahan],
    lokasi: ["fa-map-marker", "Peta Lokasi Penting", getLokasiFilters,
             drillDownLokasiKecamatan, drillDownLokasiKelurahan],
    patroli: ["fa-binoculars", "Peta Patroli", getPatroliFilters,
              drillDownPatroliKecamatan, drillDownPatroliKelurahan],
};

function _key() {
    return `petapantau.dashboard.${user.userId}.${user.activeCompany?.id || 0}`;
}

export function readDashboardState() {
    try {
        const state = JSON.parse(sessionStorage.getItem(_key()));
        return state && state.version === VERSION && state.mode ? state : null;
    } catch (_) {
        return null;
    }
}

export function saveDashboardState(ctx) {
    // Belum selesai memuat / memulihkan: posisi tersimpan sebelumnya jangan ditimpa
    if (!ctx._stateReady || !ctx.map) return;
    const mode = ctx.currentMode;
    const filters = {};
    for (const name of SELECTS) filters[name] = ctx[name]?.el?.value || "";
    const drill = mode === "umum"
        ? { ...(ctx._umumDrill || {}) }
        : { kab: ctx.drillKabupatenId, kec: ctx.drillKecamatanId };
    const center = ctx.map.getCenter();
    const table = TABLES[mode];
    const state = {
        version: VERSION,
        mode,
        filters,
        drill,
        dateFrom: ctx.activeDateFrom || "",
        dateTo: ctx.activeDateTo || "",
        view: { lat: center.lat, lng: center.lng, zoom: ctx.map.getZoom() },
        expanded: !!ctx.mapWrapperRef.el?.classList.contains("petapantau-map-wrapper--expanded"),
        heatView: ctx.heatView || "wilayah",
        overlay: [...(ctx.lokasiOverlaySelected || [])],
        pendidikanLayers: ctx.pendidikanLayers,
        page: table ? ctx[table[0]] || 1 : 1,
        scrollTop: ctx._scrollTop || 0,
    };
    try {
        sessionStorage.setItem(_key(), JSON.stringify(state));
    } catch (_) {
        // mode privat / penyimpanan penuh: dashboard tetap berjalan tanpa ingatan posisi
    }
}

// Nilai yang sudah tidak ada pada pilihan (data dihapus) diabaikan
function _setSelect(ctx, name, value) {
    const el = ctx[name]?.el;
    if (!el || el.disabled || value === undefined) return;
    if ([...el.options].some((option) => option.value === value)) el.value = value;
}

async function _restoreFilters(ctx, state) {
    const mode = state.mode;
    if (mode !== "umum") await ctx._updateFilterVisibility(mode);    // mengisi pilihan milik mode ini
    for (const name of SELECTS) {
        if (name !== "filterSubKategori") _setSelect(ctx, name, state.filters[name]);
    }
    if (mode === "kriminal") {
        await ctx._populateSubKategori();    // pilihannya bergantung pada kategori
        _setSelect(ctx, "filterSubKategori", state.filters.filterSubKategori);
    }
    ctx.activeDateFrom = state.dateFrom;
    ctx.activeDateTo = state.dateTo;
    if (ctx._fp) {
        ctx._suppressDateChange = true;
        const dates = [state.dateFrom, state.dateTo].filter(Boolean);
        if (dates.length) ctx._fp.setDate(dates, false);
        else ctx._fp.clear();
        ctx._suppressDateChange = false;
    }
}

function _findPolygon(group, id) {
    let found = null;
    group.eachLayer((geo) => geo.eachLayer?.((layer) => {
        if (layer.feature?.properties.id === id) found = layer;
    }));
    return found;
}

// Mengulang drill-down kabupaten lalu kecamatan. Berhenti bila wilayahnya sudah tidak ada
// atau pengguna sudah berpindah mode selagi menunggu.
async function _restoreDrill(ctx, mode, drill, isStale) {
    if (!drill?.kab) return;
    const kabLayer = _findPolygon(ctx.kabupatenLayerGroup, drill.kab);
    if (!kabLayer) return;
    const kab = kabLayer.feature.properties;

    if (SIMPLE_DRILL[mode]) {
        const [openKab, openKec] = SIMPLE_DRILL[mode];
        await openKab(ctx, { id: kab.id, name: kab.name, bounds: kabLayer.getBounds() });
        if (isStale() || !drill.kec) return;
        const layer = _findPolygon(ctx.kecamatanLayerGroup, drill.kec);
        if (layer) {
            const props = layer.feature.properties;
            await openKec(ctx, { id: props.id, name: props.name, bounds: layer.getBounds() });
        }
        return;
    }

    const config = CHOROPLETH[mode];
    const [icon, title] = config || ["fa-map", "Peta Umum"];
    const tipe = kab.type === "KOTA" ? "Kota" : "Kabupaten";
    ctx._updateBreadcrumb(`<i class="fa ${icon}"></i> ${title}`);
    ctx._appendBreadcrumb(`<i class="fa fa-map-marker"></i> ${tipe} ${escapeHtml(kab.name)}`);
    const filters = config ? config[2](ctx) : null;
    if (config) await config[3](ctx, kab, kabLayer, filters);
    else await drillDownKecamatan(ctx, kab, kabLayer);

    if (isStale() || !drill.kec) return;
    const kecLayer = _findPolygon(ctx.kecamatanLayerGroup, drill.kec);
    if (!kecLayer) return;
    const kec = kecLayer.feature.properties;
    ctx._appendBreadcrumb(`<i class="fa fa-map"></i> Kec. ${escapeHtml(kec.name)}`);
    if (config) await config[4](ctx, kec, kecLayer, filters, kab, kabLayer);
    else await drillDownDesa(ctx, kec, kecLayer, kab);
}

export async function restoreDashboardState(ctx, state) {
    const mode = state.mode;
    ctx.currentMode = mode;
    for (const item of ctx.sidebarRef.el.querySelectorAll(".petapantau-nav-item")) {
        item.classList.toggle("active", item.dataset.mode === mode);
    }
    const startVersion = ctx._modeVersion;
    await _restoreFilters(ctx, state);
    if (ctx._modeVersion !== startVersion) return;    // pengguna sudah memilih menu lain

    const loading = ctx._switchMode(mode);
    const version = ctx._modeVersion;
    const isStale = () => ctx._modeVersion !== version;
    await loading;
    if (isStale()) return;
    await _restoreDrill(ctx, mode, state.drill, isStale);
    await ctx._chartsDone;    // tunggu semua grafik/tabel agar halaman tabel tidak tertimpa halaman 1
    if (isStale()) return;

    const table = TABLES[mode];
    if (table && state.page > 1) await table[1](ctx, mode, state.page);
    if (state.expanded) {
        ctx.mapWrapperRef.el?.classList.add("petapantau-map-wrapper--expanded");
        if (ctx._expandControl) {
            ctx._expandControl.btn.title = "Kembalikan Ukuran";
            ctx._expandControl.btn.innerHTML = '<i class="fa fa-compress"></i>';
        }
    }
    // dua frame: tata letak (tinggi grafik, tabel, peta) selesai dihitung sebelum posisi diterapkan
    await new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)));
    if (isStale()) return;
    ctx.map.invalidateSize();
    ctx.map.setView([state.view.lat, state.view.lng], state.view.zoom, { animate: false });
    const scroller = ctx.sidebarRef.el.closest(".petapantau-dashboard")?.querySelector(".petapantau-main-content");
    if (scroller) scroller.scrollTop = state.scrollTop;
}
