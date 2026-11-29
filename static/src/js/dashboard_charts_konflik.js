/** @odoo-module **/

// KPI, grafik, dan tabel Peta Potensi Konflik. Semuanya dihitung dari data yang sama dengan peta.

import {
    TINGKAT_KONFLIK, VERIFIKASI_KONFLIK, STATUS_KONFLIK,
    fetchKonflik, inScope, highestFirst, openKonflik, konflikFlags,
} from './dashboard_layer_konflik';
import { escapeHtml } from './dashboard_helpers';

const PAGE_SIZE = 10;
const CATEGORY_COLORS = ['#8A6410', '#C99A2E', '#3D3022', '#B07F10', '#8C6A3A',
                         '#D4A537', '#5A4530', '#E3CF9D', '#26211A'];
const TOOLTIP_STYLE = {
    backgroundColor: '#fff', borderColor: '#E3DDD0', borderWidth: 1,
    textStyle: { color: '#26211A', fontSize: 12 },
};

// ── KPI ──────────────────────────────────────────────────────────────────────
export async function konflikKpiCards(ctx) {
    const items = inScope(ctx, await fetchKonflik(ctx));
    const card = (icon, color, label, list) => ({
        icon, color, label, value: list.length,
        action: { model: 'petapantau.potensi_konflik', domain: [['id', 'in', list.map((it) => it.id)]] },
    });
    return [
        card('fa-comments', '#8A6410', 'Total Isu', items),
        card('fa-exclamation-circle', TINGKAT_KONFLIK.KRISIS.color, 'Krisis',
            items.filter((it) => it.tingkat === 'KRISIS')),
        card('fa-fire', TINGKAT_KONFLIK.MEMANAS.color, 'Memanas',
            items.filter((it) => it.tingkat === 'MEMANAS')),
        card('fa-question-circle', '#1D1A15', 'Belum Diverifikasi',
            items.filter((it) => it.verifikasi === 'BELUM')),
        card('fa-hourglass-end', TINGKAT_KONFLIK.KRISIS.color, 'Isu Terlantar',
            items.filter((it) => it.terlantar)),
        card('fa-calendar-times-o', TINGKAT_KONFLIK.MEMANAS.color, 'Isu Lewat Tenggat',
            items.filter((it) => it.tindakan_terlambat)),
    ];
}

// ── Grafik ───────────────────────────────────────────────────────────────────
function _chart(ctx, property, el) {
    if (ctx[property]) ctx[property].dispose();
    ctx[property] = echarts.init(el);
    return ctx[property];
}

// Satu isu dihitung sekali per wilayah, meski mengenai beberapa desa di dalamnya
function _groupByRegion(ctx, items) {
    const [idKey, nameKey] = ctx.drillKecamatanId ? ['desa_id', 'desa']
        : ctx.drillKabupatenId ? ['kecamatan_id', 'kecamatan'] : ['kabupaten_id', 'kabupaten'];
    const regions = new Map();
    for (const item of items) {
        const seen = new Set();
        for (const w of item.wilayah) {
            if (ctx.drillKecamatanId && w.kecamatan_id !== ctx.drillKecamatanId) continue;
            if (!ctx.drillKecamatanId && ctx.drillKabupatenId && w.kabupaten_id !== ctx.drillKabupatenId) continue;
            if (seen.has(w[idKey])) continue;
            seen.add(w[idKey]);
            if (!regions.has(w[idKey])) regions.set(w[idKey], { name: w[nameKey], total: 0, levels: {} });
            const region = regions.get(w[idKey]);
            region.total += 1;
            region.levels[item.tingkat] = (region.levels[item.tingkat] || 0) + 1;
        }
    }
    return [...regions.values()].sort((a, b) => b.total - a.total);
}

export async function updateKonflikCharts(ctx, mode) {
    const row = ctx.chartKonflikRowRef?.el;
    if (!row) return;
    if (mode !== 'konflik') {
        if (ctx.currentMode !== 'konflik') row.style.display = 'none';
        return;
    }
    row.style.display = 'flex';
    if (typeof echarts === 'undefined') return;

    const ver = ctx._modeVersion;
    let items;
    try {
        items = inScope(ctx, await fetchKonflik(ctx));
    } catch (error) {
        console.error('Grafik potensi konflik gagal dimuat:', error);
        return;
    }
    if (ctx._modeVersion !== ver || ctx.currentMode !== 'konflik') return;

    const unit = ctx.drillKecamatanId ? 'Desa/Kelurahan' : ctx.drillKabupatenId ? 'Kecamatan' : 'Kabupaten/Kota';
    const title = ctx.chartKonflikBarTitleRef?.el;
    if (title) title.innerHTML = `<i class="fa fa-bar-chart"></i> Isu per ${unit} menurut Tingkat`;

    const regions = _groupByRegion(ctx, items).slice(0, 15);
    const levels = Object.entries(TINGKAT_KONFLIK);
    _chart(ctx, '_echartsKonflikBar', ctx.chartKonflikBarRef.el).setOption({
        tooltip: { trigger: 'axis', axisPointer: { type: 'shadow' }, ...TOOLTIP_STYLE },
        legend: { bottom: 0, icon: 'circle', itemWidth: 8, itemHeight: 8, textStyle: { fontSize: 11, color: '#6B6256' } },
        grid: { left: 10, right: 16, top: 10, bottom: 36, containLabel: true },
        xAxis: {
            type: 'category', data: regions.map((r) => r.name), axisTick: { show: false },
            axisLabel: { rotate: 35, fontSize: 10, color: '#666', interval: 0 },
        },
        yAxis: { type: 'value', minInterval: 1, axisLabel: { fontSize: 10, color: '#888' } },
        series: levels.map(([key, level]) => ({
            name: level.label, type: 'bar', stack: 'isu', barMaxWidth: 36,
            itemStyle: { color: level.color },
            data: regions.map((r) => r.levels[key] || 0),
        })),
    });

    const byCategory = new Map();
    for (const item of items) byCategory.set(item.kategori, (byCategory.get(item.kategori) || 0) + 1);
    _chart(ctx, '_echartsKonflikDonut', ctx.chartKonflikDonutRef.el).setOption({
        tooltip: { trigger: 'item', ...TOOLTIP_STYLE, formatter: '{b}: {c} ({d}%)' },
        legend: {
            type: 'plain', orient: 'horizontal', left: 'center', bottom: 4, width: '92%',
            icon: 'circle', itemWidth: 8, itemHeight: 8, textStyle: { fontSize: 11, color: '#6B6256' },
        },
        color: CATEGORY_COLORS,
        series: [{
            type: 'pie', radius: ['38%', '60%'], center: ['50%', '40%'],
            label: { show: true, formatter: '{c}', fontSize: 11 },
            data: [...byCategory].map(([name, value]) => ({ name, value })),
        }],
    });
}

export function disposeKonflikCharts(ctx) {
    for (const property of ['_echartsKonflikBar', '_echartsKonflikDonut']) {
        if (ctx[property]) {
            ctx[property].dispose();
            ctx[property] = null;
        }
    }
}

// ── Tabel ────────────────────────────────────────────────────────────────────
function _activityCell(it) {
    const age = it.hari_tanpa_aktivitas ? `${it.hari_tanpa_aktivitas} hari lalu` : 'Hari ini';
    return `${age} ${konflikFlags(it)}`;
}

export async function updateKonflikTable(ctx, mode, page) {
    const row = ctx.tableKonflikRowRef?.el;
    const body = ctx.tableKonflikBodyRef?.el;
    if (!row || !body) return;
    if (mode !== 'konflik') {
        if (ctx.currentMode !== 'konflik') row.style.display = 'none';
        return;
    }
    row.style.display = 'flex';

    const ver = ctx._modeVersion;
    let items;
    try {
        items = highestFirst(inScope(ctx, await fetchKonflik(ctx)));
    } catch (error) {
        console.error('Tabel potensi konflik gagal dimuat:', error);
        body.innerHTML = '<div style="text-align:center;padding:24px;">Gagal memuat data</div>';
        return;
    }
    if (ctx._modeVersion !== ver || ctx.currentMode !== 'konflik') return;

    const pages = Math.max(1, Math.ceil(items.length / PAGE_SIZE));
    const current = Math.min(page || ctx._konflikPage || 1, pages);
    ctx._konflikPage = current;
    const offset = (current - 1) * PAGE_SIZE;
    const headers = ['#', 'Kode', 'Judul Isu', 'Kategori', 'Tingkat', 'Verifikasi', 'Penanganan',
                     'Penanggung Jawab', 'Aktivitas Terakhir', 'Wilayah'];
    const rows = items.slice(offset, offset + PAGE_SIZE).map((it, i) => `
        <tr class="petapantau-table-row" data-id="${it.id}" style="cursor:pointer;">
            <td class="petapantau-td">${offset + i + 1}</td>
            <td class="petapantau-td petapantau-td--mono">${escapeHtml(it.code)}</td>
            <td class="petapantau-td petapantau-td--wrap">${escapeHtml(it.name)}</td>
            <td class="petapantau-td petapantau-td--wrap">${escapeHtml(it.kategori)}</td>
            <td class="petapantau-td"><span class="petapantau-konflik-tag"
                style="background:${TINGKAT_KONFLIK[it.tingkat].color};">${TINGKAT_KONFLIK[it.tingkat].label}</span></td>
            <td class="petapantau-td">${VERIFIKASI_KONFLIK[it.verifikasi]}</td>
            <td class="petapantau-td">${STATUS_KONFLIK[it.status]}</td>
            <td class="petapantau-td">${escapeHtml(it.penanggung_jawab)}</td>
            <td class="petapantau-td">${_activityCell(it)}</td>
            <td class="petapantau-td petapantau-td--wrap">${escapeHtml(it.wilayah_ringkas)}</td>
        </tr>`).join('');

    const lastRow = Math.min(offset + PAGE_SIZE, items.length);
    const infoHtml = `Menampilkan&nbsp;<b>${offset + 1}–${lastRow}</b>&nbsp;dari&nbsp;<b>${items.length}</b>&nbsp;isu`;
    const info = items.length ? infoHtml : 'Tidak ada data';
    const headerCells = headers.map((h) => `<th class="petapantau-th">${h}</th>`).join('');
    const emptyRow = `<tr><td colspan="${headers.length}" style="text-align:center;padding:24px;">Tidak ada data</td></tr>`;
    const tableRows = rows || emptyRow;

    body.innerHTML = `
        <div class="petapantau-table-toolbar">
            <span class="petapantau-table-info">${info}</span>
            <div class="petapantau-table-pagination">
                <button class="petapantau-page-btn" data-action="prev" ${current <= 1 ? 'disabled' : ''}><i class="fa fa-chevron-left"></i></button>
                <span class="petapantau-page-info">Hal. ${current} / ${pages}</span>
                <button class="petapantau-page-btn" data-action="next" ${current >= pages ? 'disabled' : ''}><i class="fa fa-chevron-right"></i></button>
            </div>
        </div>
        <div class="petapantau-table-wrapper">
            <table class="petapantau-table">
                <thead><tr>${headerCells}</tr></thead>
                <tbody>${tableRows}</tbody>
            </table>
        </div>`;

    body.querySelectorAll('.petapantau-table-row').forEach((tr) => {
        tr.addEventListener('click', () => openKonflik(ctx, parseInt(tr.dataset.id)));
    });
    body.querySelector('[data-action="prev"]')?.addEventListener('click', () => updateKonflikTable(ctx, mode, current - 1));
    body.querySelector('[data-action="next"]')?.addEventListener('click', () => updateKonflikTable(ctx, mode, current + 1));
}
