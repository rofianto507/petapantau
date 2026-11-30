/** @odoo-module **/

// KPI, grafik topik, dan tabel Peta Pembinaan Pendidikan. Sumber datanya sama dengan peta.
// Catatan: jangan menyarangkan template string (dirusak pemadat aset Odoo).

import { escapeHtml } from './dashboard_helpers';
import { STATUS_PEMBINAAN, fetchPendidikan, inScope, openRiwayat } from './dashboard_layer_pendidikan';

const PAGE_SIZE = 10;

export async function pendidikanKpiCards(ctx) {
    const data = await fetchPendidikan(ctx);
    const items = inScope(ctx, data.items);
    const kartu = (icon, color, label, daftar) => ({
        icon, color, label, value: daftar.length,
        action: { model: 'petapantau.lokasi_penting', domain: [['id', 'in', daftar.map((it) => it.id)]] },
    });
    const status = (key) => items.filter((it) => it.status === key);
    return [
        kartu('fa-graduation-cap', '#8A6410', 'Sekolah dan Kampus', items),
        kartu('fa-check-circle', STATUS_PEMBINAAN.SUDAH.color, 'Sudah Dibina', status('SUDAH')),
        kartu('fa-repeat', STATUS_PEMBINAAN.ULANG.color, 'Perlu Diulang', status('ULANG')),
        kartu('fa-exclamation-circle', STATUS_PEMBINAAN.BELUM.color, 'Belum Pernah', status('BELUM')),
    ];
}

function _renderTopik(ctx, data) {
    const el = ctx.chartPendidikanBarRef?.el;
    if (!el || typeof echarts === 'undefined') return;
    if (ctx._echartsPendidikan) ctx._echartsPendidikan.dispose();
    ctx._echartsPendidikan = echarts.init(el);
    const rows = [...data.per_topik].reverse();    // terbanyak di atas
    const kosong = {
        type: 'text', left: 'center', top: 'middle',
        style: { text: 'Belum ada kegiatan dalam 12 bulan terakhir', fill: '#6B6256', fontSize: 12 },
    };
    ctx._echartsPendidikan.setOption({
        graphic: rows.length ? [] : [kosong],
        tooltip: {
            trigger: 'axis', axisPointer: { type: 'shadow' }, backgroundColor: '#fff', borderColor: '#E3DDD0',
            borderWidth: 1, textStyle: { color: '#26211A', fontSize: 12 },
            // nama topik berasal dari data: harus di-escape
            formatter: (params) => `${escapeHtml(params[0]?.name)}: <b>${params[0]?.value}</b> kegiatan`,
        },
        grid: { left: 10, right: 40, top: 8, bottom: 8, containLabel: true },
        xAxis: { type: 'value', minInterval: 1, axisLabel: { fontSize: 10, color: '#888' } },
        yAxis: { type: 'category', data: rows.map((r) => r.nama), axisTick: { show: false },
                 axisLabel: { fontSize: 11, color: '#26211A', width: 190, overflow: 'truncate' } },
        series: [{
            type: 'bar', barMaxWidth: 22, data: rows.map((r) => r.jumlah),
            itemStyle: { color: '#8A6410' }, label: { show: true, position: 'right', fontSize: 11 },
        }],
    });
}

// Grafik topik mengikuti filter, tetapi tidak mengikuti drill-down wilayah
export async function updatePendidikanCharts(ctx, mode) {
    const row = ctx.chartPendidikanRowRef?.el;
    if (!row) return;
    if (mode !== 'pendidikan') {
        if (ctx.currentMode !== 'pendidikan') row.style.display = 'none';
        return;
    }
    row.style.display = 'flex';
    const ver = ctx._modeVersion;
    let data;
    try {
        data = await fetchPendidikan(ctx);
    } catch (error) {
        console.error('Grafik pendidikan gagal dimuat:', error);
        return;
    }
    if (ctx._modeVersion !== ver || ctx.currentMode !== 'pendidikan') return;
    _renderTopik(ctx, data);
}

export function disposePendidikanCharts(ctx) {
    if (ctx._echartsPendidikan) {
        ctx._echartsPendidikan.dispose();
        ctx._echartsPendidikan = null;
    }
}

function _row(it, nomor) {
    const status = STATUS_PEMBINAAN[it.status];
    return `
        <tr class="petapantau-table-row" data-id="${it.id}" style="cursor:pointer;">
            <td class="petapantau-td">${nomor}</td>
            <td class="petapantau-td petapantau-td--wrap">${escapeHtml(it.name)}</td>
            <td class="petapantau-td">${escapeHtml(it.kategori)}</td>
            <td class="petapantau-td">${escapeHtml(it.kecamatan)}</td>
            <td class="petapantau-td"><span class="petapantau-konflik-tag" style="background:${status.color};">${status.label}</span></td>
            <td class="petapantau-td">${escapeHtml(it.terakhir || '-')}</td>
            <td class="petapantau-td petapantau-td--wrap">${escapeHtml(it.topik_terakhir || '-')}</td>
            <td class="petapantau-td">${it.jumlah_kegiatan}</td>
        </tr>`;
}

export async function updatePendidikanTable(ctx, mode, page) {
    const row = ctx.tablePendidikanRowRef?.el;
    const body = ctx.tablePendidikanBodyRef?.el;
    if (!row || !body) return;
    if (mode !== 'pendidikan') {
        if (ctx.currentMode !== 'pendidikan') row.style.display = 'none';
        return;
    }
    row.style.display = 'flex';
    const ver = ctx._modeVersion;
    let data;
    try {
        data = await fetchPendidikan(ctx);
    } catch (error) {
        console.error('Tabel pendidikan gagal dimuat:', error);
        body.innerHTML = '<div style="text-align:center;padding:24px;">Gagal memuat data</div>';
        return;
    }
    if (ctx._modeVersion !== ver || ctx.currentMode !== 'pendidikan') return;

    const items = inScope(ctx, data.items);
    const pages = Math.max(1, Math.ceil(items.length / PAGE_SIZE));
    const current = Math.min(page || ctx._pendidikanPage || 1, pages);
    ctx._pendidikanPage = current;
    const offset = (current - 1) * PAGE_SIZE;
    const rows = items.slice(offset, offset + PAGE_SIZE).map((it, i) => _row(it, offset + i + 1)).join('');
    const headers = ['#', 'Sekolah / Kampus', 'Kategori', 'Kecamatan', 'Status', 'Kegiatan Terakhir',
                     'Topik Terakhir', 'Jumlah'];
    const headerCells = headers.map((h) => `<th class="petapantau-th">${h}</th>`).join('');
    const emptyRow = '<tr><td colspan="8" style="text-align:center;padding:24px;">Tidak ada data</td></tr>';
    const tableRows = rows || emptyRow;
    const info = `${items.length} sekolah/kampus. "Perlu Diulang": kegiatan terakhir lebih dari ${data.batas_bulan} bulan lalu`;

    body.innerHTML = `
        <div class="petapantau-table-toolbar">
            <span class="petapantau-table-info">${escapeHtml(info)}</span>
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
        const item = items.find((it) => it.id === parseInt(tr.dataset.id));
        tr.addEventListener('click', () => openRiwayat(ctx, item));
    });
    body.querySelector('[data-action="prev"]')?.addEventListener('click', () => updatePendidikanTable(ctx, mode, current - 1));
    body.querySelector('[data-action="next"]')?.addEventListener('click', () => updatePendidikanTable(ctx, mode, current + 1));
}
