/** @odoo-module **/

// KPI, grafik, agenda mendatang, dan tabel Peta Pariwisata. Sumber datanya sama dengan peta.
// Catatan: jangan menyarangkan template string (dirusak pemadat aset Odoo).

import { escapeHtml } from './dashboard_helpers';
import { KESIAPAN, fetchWisata, inScope, butuhPerhatian, openRecord } from './dashboard_layer_wisata';

const PAGE_SIZE = 10;
const CHART_STATUS = ['SIAP', 'SEBAGIAN', 'BELUM'];

function _belumSiap(items) {
    return items.filter((it) => it.status === 'BELUM' || it.status === 'SEBAGIAN');
}

// Satu kejadian yang dekat dengan dua destinasi dihitung sekali
function _kejadianUnik(items) {
    return new Set(items.flatMap((it) => it.kejadian_ref)).size;
}

export async function wisataKpiCards(ctx) {
    const data = await fetchWisata(ctx);
    const items = inScope(ctx, data.items);
    const list = (label, ids) => ({
        model: 'petapantau.destinasi_wisata', domain: [['id', 'in', ids]],
    });
    const belum = _belumSiap(items);
    return [
        { icon: 'fa-camera', color: '#8A6410', label: 'Destinasi', value: items.length,
          action: list('Destinasi', items.map((it) => it.id)) },
        { icon: 'fa-calendar', color: '#1D1A15', label: 'Agenda 30 Hari ke Depan', value: data.agenda_30_hari,
          action: { model: 'petapantau.agenda_wisata', domain: [['waktu', 'in', ['AKAN', 'BERLANGSUNG']]] } },
        { icon: 'fa-clock-o', color: KESIAPAN.BELUM.color, label: 'Belum Siap', value: belum.length,
          action: { model: 'petapantau.kesiapan_wisata',
                    domain: [['id', 'in', belum.map((it) => it.kesiapan_id)]] } },
        { icon: 'fa-exclamation-circle', color: '#B07F10', label: 'Kejadian di Sekitar', value: _kejadianUnik(items),
          action: null },
    ];
}

function _chart(ctx, property, el) {
    if (ctx[property]) ctx[property].dispose();
    ctx[property] = echarts.init(el);
    return ctx[property];
}

function _renderAgenda(ctx, data) {
    const el = ctx.wisataAgendaRef?.el;
    if (!el) return;
    const rows = data.agenda_mendatang.map((a) => {
        const kapan = a.hari_lagi > 0 ? `${a.hari_lagi} hari lagi` : 'Berlangsung';
        const aktif = data.agenda && data.agenda.id === a.id ? 'is-active' : '';
        return `
            <button type="button" class="petapantau-wisata-agenda ${aktif}" data-id="${a.id}">
                <strong>${escapeHtml(a.name)}</strong>
                <span>${escapeHtml(a.mulai)} s/d ${escapeHtml(a.selesai)} - ${kapan}</span>
                <span>${a.siap} dari ${a.jumlah} destinasi siap</span>
            </button>`;
    }).join('');
    el.innerHTML = rows || '<div class="petapantau-wisata-kosong">Belum ada agenda mendatang.</div>';
    el.querySelectorAll('.petapantau-wisata-agenda').forEach((button) => {
        button.addEventListener('click', () => openRecord(ctx, 'petapantau.agenda_wisata', parseInt(button.dataset.id)));
    });
}

export async function updateWisataCharts(ctx, mode) {
    const row = ctx.chartWisataRowRef?.el;
    if (!row) return;
    if (mode !== 'wisata') {
        if (ctx.currentMode !== 'wisata') row.style.display = 'none';
        return;
    }
    row.style.display = 'flex';
    const ver = ctx._modeVersion;
    let data;
    try {
        data = await fetchWisata(ctx);
    } catch (error) {
        console.error('Grafik pariwisata gagal dimuat:', error);
        return;
    }
    if (ctx._modeVersion !== ver || ctx.currentMode !== 'wisata') return;
    _renderAgenda(ctx, data);
    if (typeof echarts === 'undefined') return;

    const involved = inScope(ctx, data.items).filter((it) => CHART_STATUS.includes(it.status));
    const names = [...new Set(involved.map((it) => it.penanggung_jawab))].sort();
    const title = ctx.chartWisataTitleRef?.el;
    if (title) {
        const agenda = data.agenda ? data.agenda.name : 'tidak ada agenda';
        title.innerHTML = `<i class="fa fa-bar-chart"></i> Kesiapan per Penanggung Jawab (${escapeHtml(agenda)})`;
    }
    _chart(ctx, '_echartsWisata', ctx.chartWisataBarRef.el).setOption({
        tooltip: {
            trigger: 'axis', axisPointer: { type: 'shadow' }, backgroundColor: '#fff', borderColor: '#E3DDD0',
            borderWidth: 1, textStyle: { color: '#26211A', fontSize: 12 },
            // nama penanggung jawab berasal dari data: harus di-escape
            formatter: (params) => {
                const lines = params.map((p) => `${p.marker} ${escapeHtml(p.seriesName)}: <b>${p.value}</b>`);
                return [escapeHtml(params[0]?.name), ...lines].join('<br/>');
            },
        },
        legend: { bottom: 0, icon: 'circle', itemWidth: 8, itemHeight: 8, textStyle: { fontSize: 11, color: '#6B6256' } },
        grid: { left: 10, right: 16, top: 10, bottom: 36, containLabel: true },
        xAxis: { type: 'category', data: names, axisTick: { show: false },
                 axisLabel: { rotate: 30, fontSize: 10, color: '#666', interval: 0 } },
        yAxis: { type: 'value', minInterval: 1, axisLabel: { fontSize: 10, color: '#888' } },
        series: CHART_STATUS.map((key) => ({
            name: KESIAPAN[key].label, type: 'bar', stack: 'kesiapan', barMaxWidth: 36,
            itemStyle: { color: KESIAPAN[key].color },
            data: names.map((n) => involved.filter((it) => it.penanggung_jawab === n && it.status === key).length),
        })),
    });
}

export function disposeWisataCharts(ctx) {
    if (ctx._echartsWisata) {
        ctx._echartsWisata.dispose();
        ctx._echartsWisata = null;
    }
}

function _row(it, nomor) {
    const status = KESIAPAN[it.status];
    const rekap = it.rekap;
    const kejadian = rekap
        ? `${rekap.kriminalitas.jumlah} / ${rekap.lalu_lintas.jumlah} / ${rekap.bencana.jumlah}` : '-';
    const patroli = rekap && rekap.patroli.titik
        ? `${rekap.patroli.titik} titik, ${rekap.patroli.terakhir}` : 'Tidak ada';
    const progres = it.kesiapan_id ? it.butir_selesai : '-';
    return `
        <tr class="petapantau-table-row" data-id="${it.id}" style="cursor:pointer;">
            <td class="petapantau-td">${nomor}</td>
            <td class="petapantau-td petapantau-td--wrap">${escapeHtml(it.name)}</td>
            <td class="petapantau-td">${escapeHtml(it.jenis)}</td>
            <td class="petapantau-td">${escapeHtml(it.penanggung_jawab)}</td>
            <td class="petapantau-td"><span class="petapantau-konflik-tag" style="background:${status.color};">${status.label}</span></td>
            <td class="petapantau-td">${escapeHtml(progres)}</td>
            <td class="petapantau-td">${kejadian}</td>
            <td class="petapantau-td">${escapeHtml(patroli)}</td>
        </tr>`;
}

export async function updateWisataTable(ctx, mode, page) {
    const row = ctx.tableWisataRowRef?.el;
    const body = ctx.tableWisataBodyRef?.el;
    if (!row || !body) return;
    if (mode !== 'wisata') {
        if (ctx.currentMode !== 'wisata') row.style.display = 'none';
        return;
    }
    row.style.display = 'flex';
    const ver = ctx._modeVersion;
    let data;
    try {
        data = await fetchWisata(ctx);
    } catch (error) {
        console.error('Tabel pariwisata gagal dimuat:', error);
        body.innerHTML = '<div style="text-align:center;padding:24px;">Gagal memuat data</div>';
        return;
    }
    if (ctx._modeVersion !== ver || ctx.currentMode !== 'wisata') return;

    const items = butuhPerhatian(inScope(ctx, data.items));
    const pages = Math.max(1, Math.ceil(items.length / PAGE_SIZE));
    const current = Math.min(page || ctx._wisataPage || 1, pages);
    ctx._wisataPage = current;
    const offset = (current - 1) * PAGE_SIZE;
    const rows = items.slice(offset, offset + PAGE_SIZE).map((it, i) => _row(it, offset + i + 1)).join('');
    const headers = ['#', 'Destinasi', 'Jenis', 'Penanggung Jawab', 'Kesiapan', 'Butir Selesai',
                     'Sekitar: Kriminal / Lalin / Bencana', 'Patroli di Sekitar'];
    const headerCells = headers.map((h) => `<th class="petapantau-th">${h}</th>`).join('');
    const emptyRow = '<tr><td colspan="8" style="text-align:center;padding:24px;">Tidak ada data</td></tr>';
    const tableRows = rows || emptyRow;
    const info = `${items.length} destinasi. Kejadian dan patroli: ${data.periode.dari} s/d ${data.periode.sampai}`;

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
        tr.addEventListener('click', () => openRecord(ctx, 'petapantau.destinasi_wisata', parseInt(tr.dataset.id)));
    });
    body.querySelector('[data-action="prev"]')?.addEventListener('click', () => updateWisataTable(ctx, mode, current - 1));
    body.querySelector('[data-action="next"]')?.addEventListener('click', () => updateWisataTable(ctx, mode, current + 1));
}
