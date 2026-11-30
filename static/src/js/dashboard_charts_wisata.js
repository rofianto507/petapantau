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

// ── Kalender heatmap (pola: contoh ECharts "calendar-heatmap") ───────────────
// Warna hari mengikuti kesiapan destinasi yang diamankan pada hari itu, sama seperti legenda peta.
const HARI_KELAS = {
    TANPA_DESTINASI: { value: 0, label: 'Ada agenda, tanpa destinasi', color: '#B0BEC5' },
    BELUM: { value: 1, label: 'Belum ada yang siap', color: KESIAPAN.BELUM.color },
    SEBAGIAN: { value: 2, label: 'Sebagian siap', color: KESIAPAN.SEBAGIAN.color },
    SIAP: { value: 3, label: 'Semua siap', color: KESIAPAN.SIAP.color },
};
const NAMA_HARI = ['Min', 'Sen', 'Sel', 'Rab', 'Kam', 'Jum', 'Sab'];
const NAMA_BULAN = ['Jan', 'Feb', 'Mar', 'Apr', 'Mei', 'Jun', 'Jul', 'Agu', 'Sep', 'Okt', 'Nov', 'Des'];

// Legenda dibuat sebagai HTML karena legenda ECharts tidak turun baris saat kartu menyempit
function _renderLegendaKalender(ctx) {
    const el = ctx.wisataKalenderLegendaRef?.el;
    if (!el) return;
    el.innerHTML = Object.values(HARI_KELAS)
        .map((k) => `<span><i style="background:${k.color};"></i>${k.label}</span>`)
        .join('');
}

// Bingkai "hari ini" mengikuti ukuran sel kalender, yang berubah sesuai lebar kartu
function _bingkaiHariIni(params, api) {
    const [x, y] = api.coord([api.value(0)]);
    const { cellWidth, cellHeight } = params.coordSys;
    return {
        type: 'rect',
        shape: { x: x - cellWidth / 2 + 1, y: y - cellHeight / 2 + 1, width: cellWidth - 2, height: cellHeight - 2 },
        style: { fill: 'none', stroke: '#1D1A15', lineWidth: 2.5 },
    };
}

// Tanggal dihitung dalam UTC agar tidak bergeser karena zona waktu browser
function _keTanggal(iso) {
    return new Date(`${iso}T00:00:00Z`);
}

function _tanggalTeks(iso) {
    const d = _keTanggal(iso);
    return `${NAMA_HARI[d.getUTCDay()]}, ${d.getUTCDate()} ${NAMA_BULAN[d.getUTCMonth()]} ${d.getUTCFullYear()}`;
}

// Saat drill-down, hanya destinasi di wilayah yang sedang dibuka yang dihitung
function _destinasiDalamWilayah(ctx, kalender) {
    if (!ctx.drillKabupatenId && !ctx.drillKecamatanId) return null;
    const cocok = (w) => ctx.drillKecamatanId
        ? w.kecamatan_id === ctx.drillKecamatanId : w.kabupaten_id === ctx.drillKabupatenId;
    return new Set(kalender.wilayah.filter((d) => d.wilayah.some(cocok)).map((d) => d.destinasi_id));
}

// tanggal -> { agenda: [...], destinasi: Map(id -> siap pada SEMUA agenda hari itu) }
function _perHari(ctx, kalender) {
    const diizinkan = _destinasiDalamWilayah(ctx, kalender);
    const hari = new Map();
    const awal = _keTanggal(kalender.dari);
    const akhir = _keTanggal(kalender.sampai);
    for (const agenda of kalender.agenda) {
        const lembar = agenda.lembar.filter((x) => !diizinkan || diizinkan.has(x.destinasi_id));
        const siap = lembar.filter((x) => x.siap).length;
        const mulai = new Date(Math.max(_keTanggal(agenda.mulai), awal));
        const selesai = new Date(Math.min(_keTanggal(agenda.selesai), akhir));
        for (let d = mulai; d <= selesai; d = new Date(d.getTime() + 86400000)) {
            const kunci = d.toISOString().slice(0, 10);
            if (!hari.has(kunci)) hari.set(kunci, { agenda: [], destinasi: new Map() });
            const info = hari.get(kunci);
            info.agenda.push({ id: agenda.id, name: agenda.name, jumlah: lembar.length, siap });
            for (const x of lembar) {
                info.destinasi.set(x.destinasi_id, (info.destinasi.get(x.destinasi_id) ?? true) && x.siap);
            }
        }
    }
    return hari;
}

function _kelasHari(info) {
    const total = info.destinasi.size;
    if (!total) return HARI_KELAS.TANPA_DESTINASI;
    const siap = [...info.destinasi.values()].filter(Boolean).length;
    if (siap === total) return HARI_KELAS.SIAP;
    return siap ? HARI_KELAS.SEBAGIAN : HARI_KELAS.BELUM;
}

function _tooltipHari(tanggal, info, hariIni) {
    const judul = tanggal === hariIni ? `${_tanggalTeks(tanggal)} (hari ini)` : _tanggalTeks(tanggal);
    if (!info) return `<b>${judul}</b><br/>Tidak ada agenda`;
    // nama agenda berasal dari data: harus di-escape
    const baris = info.agenda.map((a) => `${escapeHtml(a.name)}: ${a.siap} dari ${a.jumlah} destinasi siap`);
    return [`<b>${judul}</b>`, ...baris, '<i>Klik untuk membuka agenda</i>'].join('<br/>');
}

function _renderKalender(ctx, data) {
    const el = ctx.chartWisataKalenderRef?.el;
    if (!el || typeof echarts === 'undefined') return;
    const kalender = data.kalender;
    const hari = _perHari(ctx, kalender);
    const seri = [...hari].map(([tanggal, info]) => ({ value: [tanggal, _kelasHari(info).value] }));
    // Lapisan di atas seri utama: bingkai hari ini, juga bila tanpa agenda
    const penandaHariIni = [[kalender.hari_ini, 1]];

    _renderLegendaKalender(ctx);
    const chart = _chart(ctx, '_echartsWisataKalender', el);
    chart.setOption({
        tooltip: {
            backgroundColor: '#fff', borderColor: '#E3DDD0', borderWidth: 1,
            textStyle: { color: '#26211A', fontSize: 12 }, confine: true,
            formatter: (p) => _tooltipHari(p.value[0], hari.get(p.value[0]), kalender.hari_ini),
        },
        visualMap: {
            show: false, type: 'piecewise', seriesIndex: 0,
            pieces: Object.values(HARI_KELAS).map((k) => ({ value: k.value, label: k.label, color: k.color })),
        },
        calendar: {
            top: 28, left: 38, right: 12, cellSize: ['auto', 24],
            range: [kalender.dari, kalender.sampai],
            splitLine: { lineStyle: { color: '#8A6410', width: 1.5 } },
            itemStyle: { color: '#fff', borderColor: '#E3DDD0', borderWidth: 1 },
            yearLabel: { show: false },
            monthLabel: { nameMap: NAMA_BULAN, fontSize: 11, color: '#26211A' },
            dayLabel: { firstDay: 1, nameMap: NAMA_HARI, fontSize: 10, color: '#6B6256' },
        },
        series: [
            { type: 'heatmap', coordinateSystem: 'calendar', data: seri },
            { type: 'custom', coordinateSystem: 'calendar', data: penandaHariIni, renderItem: _bingkaiHariIni, z: 5 },
        ],
    });
    chart.off('click');
    chart.on('click', (p) => {
        const info = hari.get(p.value?.[0]);
        if (!info) return;
        if (info.agenda.length === 1) {
            openRecord(ctx, 'petapantau.agenda_wisata', info.agenda[0].id);
            return;
        }
        // Beberapa agenda pada hari yang sama: tampilkan daftarnya
        ctx.action.doAction({
            type: 'ir.actions.act_window', name: `Agenda ${_tanggalTeks(p.value[0])}`,
            res_model: 'petapantau.agenda_wisata', view_mode: 'list,form',
            views: [[false, 'list'], [false, 'form']],
            domain: [['id', 'in', info.agenda.map((a) => a.id)]], target: 'current',
        });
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
    _renderKalender(ctx, data);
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
    for (const property of ['_echartsWisata', '_echartsWisataKalender']) {
        if (ctx[property]) {
            ctx[property].dispose();
            ctx[property] = null;
        }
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
