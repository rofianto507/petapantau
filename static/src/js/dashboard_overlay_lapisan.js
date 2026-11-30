/** @odoo-module **/

/**
 * Lapisan tambahan peta Pariwisata dan Pembinaan Pendidikan: titik patroli, titik kriminalitas, dan
 * heatmap kriminalitas. Mengikuti rentang tanggal, filter Polres, dan wilayah drill-down (kriminalitas).
 * Data dibaca dengan HAK AKSES PENGGUNA (kecuali Subdit Binmas di peta pendidikan, lewat get_lapisan);
 * warna destinasi/sekolah tidak dipengaruhi lapisan ini.
 *
 * Catatan: jangan menyarangkan template string (dirusak pemadat aset Odoo).
 */

import { escapeHtml, wibDateStartUtc, wibDateEndUtc, fmtTanggalJam } from './dashboard_helpers';
import { createHeatLayer, heatIntensity, HEAT_STYLE } from './dashboard_heatmap';

const PANE = 'petapantauLapisanTitikPane';    // di bawah penanda destinasi/sekolah agar tetap bisa diklik
const MODE_LAPISAN = ['pendidikan', 'wisata'];
const BATAS_TITIK = 3000;
const BATAS_HEAT = 20000;
const WARNA = { patroli: '#1565C0', kriminal: '#6A1B9A' };

const PILIHAN = [
    ['patroli', 'Titik Patroli', WARNA.patroli],
    ['titik', 'Titik Kriminalitas', WARNA.kriminal],
    ['heat', 'Heatmap Kriminalitas', ''],
];

export function defaultLapisan() {
    return { patroli: false, titik: false, heat: false };
}

function _periode(ctx, field) {
    const domain = [];
    if (ctx.activeDateFrom) domain.push([field, '>=', wibDateStartUtc(ctx.activeDateFrom)]);
    if (ctx.activeDateTo) domain.push([field, '<=', wibDateEndUtc(ctx.activeDateTo)]);
    return domain;
}

const BERKOORDINAT = [['latitude', '!=', 0], ['longitude', '!=', 0]];

function _domainKriminal(ctx) {
    const domain = [..._periode(ctx, 'tanggal_kejadian'), ...BERKOORDINAT];
    if (ctx._polresFilterId) domain.push(['polres_id', '=', ctx._polresFilterId]);
    if (ctx.drillKecamatanId) domain.push(['kecamatan_id', '=', ctx.drillKecamatanId]);
    else if (ctx.drillKabupatenId) domain.push(['kabupaten_id', '=', ctx.drillKabupatenId]);
    return domain;
}

// Tidak dibatasi drill-down: patroli wilayah tetangga yang melintas dekat perbatasan tetap terlihat
function _domainPatroli(ctx) {
    const domain = [..._periode(ctx, 'tanggal'), ...BERKOORDINAT];
    if (ctx._polresFilterId) domain.push(['patroli_id.polres_id', '=', ctx._polresFilterId]);
    return domain;
}

function _hapusIsi(ctx) {
    for (const key of ['_pendTitik', '_pendHeat']) {
        if (ctx[key]) { ctx[key].remove(); ctx[key] = null; }
    }
    ctx._pendHeatPoints = [];
}

export function removeLapisan(ctx) {
    ctx._pendSeq = (ctx._pendSeq || 0) + 1;    // batalkan pemuatan yang masih berjalan
    _hapusIsi(ctx);
    if (ctx._pendControl) { ctx._pendControl.remove(); ctx._pendControl = null; }
}

// Subdit Pamobvit belum diberi hak atas data titik: tampilkan keterangan, bukan angka nol yang menyesatkan
function _terkunci(ctx) {
    return ctx.currentMode === 'wisata' && !!ctx._pamobvitSaja;
}

// ── Panel pilihan lapisan ────────────────────────────────────────────────────
export function addLapisanControl(ctx) {
    if (ctx._pendControl) ctx._pendControl.remove();
    const Control = L.Control.extend({
        options: { position: 'bottomleft' },
        onAdd: () => {
            const box = L.DomUtil.create('div', 'petapantau-legend petapantau-lapisan');
            L.DomEvent.disableClickPropagation(box);
            L.DomEvent.disableScrollPropagation(box);
            L.DomUtil.create('div', 'petapantau-legend-title', box).innerHTML = '<i class="fa fa-clone"></i> Lapisan';
            for (const [key, label, color] of PILIHAN) {
                const baris = L.DomUtil.create('label', 'petapantau-lapisan-baris', box);
                const input = L.DomUtil.create('input', '', baris);
                input.type = 'checkbox';
                input.dataset.layer = key;
                input.disabled = _terkunci(ctx);
                input.checked = !!ctx.lapisan[key] && !input.disabled;
                const tanda = L.DomUtil.create('i', color ? '' : 'is-heat', baris);
                if (color) tanda.style.background = color;
                L.DomUtil.create('span', '', baris).textContent = label;
                L.DomEvent.on(input, 'change', () => {
                    ctx.lapisan[key] = input.checked;
                    refreshLapisan(ctx);
                });
            }
            L.DomUtil.create('div', 'petapantau-lapisan-info', box);
            return box;
        },
    });
    ctx._pendControl = new Control();
    ctx._pendControl.addTo(ctx.map);
}

function _info(ctx, baris) {
    const el = ctx._pendControl?.getContainer().querySelector('.petapantau-lapisan-info');
    if (el) el.innerHTML = baris.map((teks) => `<div>${escapeHtml(teks)}</div>`).join('');
}

// Subdit Binmas tidak berhak membaca data kriminalitas/patroli: server hanya memberi posisi, jenis, waktu
function _muatBinmas(ctx, pilih) {
    return ctx.orm.call('petapantau.kegiatan_pembinaan', 'get_lapisan', [{
        lapisan: PILIHAN.map(([key]) => key).filter((key) => pilih[key]),
        date_from: ctx.activeDateFrom || '',
        date_to: ctx.activeDateTo || '',
        polres_id: ctx._polresFilterId || false,
        kabupaten_id: ctx.drillKabupatenId || false,
        kecamatan_id: ctx.drillKecamatanId || false,
    }]);
}

// Peran lain: dibaca langsung dengan hak akses pengguna
async function _muatSendiri(ctx, pilih) {
    const [patroli, titik, heat] = await Promise.all([
        pilih.patroli ? _muat(ctx, 'petapantau.lokasi_patroli', _domainPatroli(ctx),
            ['latitude', 'longitude', 'tanggal'], 'tanggal desc', BATAS_TITIK) : null,
        pilih.titik ? _muat(ctx, 'petapantau.kriminalitas', _domainKriminal(ctx),
            ['latitude', 'longitude', 'tanggal_kejadian', 'kategori_id', 'sub_kategori_id'],
            'tanggal_kejadian desc', BATAS_TITIK) : null,
        pilih.heat ? _muat(ctx, 'petapantau.kriminalitas', _domainKriminal(ctx),
            ['latitude', 'longitude'], 'tanggal_kejadian desc', BATAS_HEAT) : null,
    ]);
    return { patroli, titik, heat };
}

// ── Pemuatan ─────────────────────────────────────────────────────────────────
async function _muat(ctx, model, domain, fields, order, limit) {
    const [total, records] = await Promise.all([
        ctx.orm.searchCount(model, domain),
        ctx.orm.searchRead(model, domain, fields, { limit, order }),
    ]);
    return { total, records };
}

function _jumlahTeks(nama, hasil) {
    const fmt = (n) => n.toLocaleString('id-ID');
    const dipotong = hasil.records.length < hasil.total ? ` (digambar ${fmt(hasil.records.length)} terbaru)` : '';
    return `${fmt(hasil.total)} ${nama}${dipotong}`;
}

function _titik(record, color, radius, tooltip) {
    return L.circleMarker([record.latitude, record.longitude], {
        pane: PANE, radius, color: '#fff', weight: 1, fillColor: color, fillOpacity: 0.9,
    }).bindTooltip(tooltip, { sticky: true });
}

export async function refreshLapisan(ctx) {
    if (!MODE_LAPISAN.includes(ctx.currentMode) || !ctx._pendControl) return;
    const mode = ctx.currentMode;
    const seq = ctx._pendSeq = (ctx._pendSeq || 0) + 1;
    if (_terkunci(ctx)) {
        _hapusIsi(ctx);
        _info(ctx, ['Akun Subdit Pamobvit belum diberi hak melihat titik patroli dan kriminalitas.']);
        return;
    }
    const pilih = { ...ctx.lapisan };
    if (!pilih.patroli && !pilih.titik && !pilih.heat) {
        _hapusIsi(ctx);
        _info(ctx, []);
        return;
    }
    _info(ctx, ['Memuat...']);
    try {
        if (pilih.heat) await ctx._heatReady;    // library heatmap dimuat saat peta dibuat
        const ringkas = mode === 'pendidikan' && ctx._lapisanRingkas;
        const { patroli, titik, heat } = ringkas
            ? await _muatBinmas(ctx, pilih) : await _muatSendiri(ctx, pilih);
        // Hasil usang: filter, wilayah, mode, atau pilihan lapisan sudah berubah
        if (seq !== ctx._pendSeq || ctx.currentMode !== mode) return;
        _hapusIsi(ctx);
        const info = [];

        if (heat && typeof L.heatLayer === 'function' && ctx.map.getPane(HEAT_STYLE.pane)) {
            ctx._pendHeatPoints = heat.records.map((r) => [r.latitude, r.longitude]);
            ctx._pendHeat = createHeatLayer(ctx._pendHeatPoints, {
                radius: HEAT_STYLE.radius, blur: HEAT_STYLE.blur, minOpacity: 0.3, gradient: HEAT_STYLE.gradient,
                ...heatIntensity(ctx.map, ctx._pendHeatPoints),
            });
            ctx._pendHeat.addTo(ctx.map);
        } else if (heat) {
            info.push('Heatmap tidak dapat dimuat.');
        }

        if (!ctx.map.getPane(PANE)) ctx.map.createPane(PANE).style.zIndex = 460;
        ctx._pendTitik = L.layerGroup().addTo(ctx.map);
        for (const r of patroli?.records || []) {
            const waktu = r.tanggal ? fmtTanggalJam(r.tanggal) : '-';
            _titik(r, WARNA.patroli, 4, `Titik patroli, ${escapeHtml(waktu)}`).addTo(ctx._pendTitik);
        }
        for (const r of titik?.records || []) {
            const jenis = r.jenis || (r.sub_kategori_id || r.kategori_id || [0, 'Kriminalitas'])[1];
            const waktu = r.tanggal_kejadian ? fmtTanggalJam(r.tanggal_kejadian) : '-';
            const marker = _titik(r, WARNA.kriminal, 5, `${escapeHtml(jenis)}, ${escapeHtml(waktu)}`);
            if (r.id) {    // tanpa id (akses ringkas) tidak ada detail yang bisa dibuka
                marker.on('click', (e) => {
                    L.DomEvent.stopPropagation(e);
                    ctx.action.doAction({
                        type: 'ir.actions.act_window', res_model: 'petapantau.kriminalitas', res_id: r.id,
                        views: [[false, 'form']], target: 'current',
                    });
                });
            }
            marker.addTo(ctx._pendTitik);
        }

        if (patroli) info.push(_jumlahTeks('titik patroli', patroli));
        if (titik || heat) info.push(_jumlahTeks('kasus berkoordinat', titik || heat));
        info.push(ringkas ? 'Akses Binmas: hanya posisi, jenis, dan waktu.'
            : 'Hanya data yang boleh Anda lihat.');
        _info(ctx, info);

        if (!ctx._pendZoomTerpasang) {
            ctx._pendZoomTerpasang = true;
            ctx.map.on('zoomend', () => {
                if (ctx._pendHeat) ctx._pendHeat.setOptions(heatIntensity(ctx.map, ctx._pendHeatPoints));
            });
        }
    } catch (error) {
        console.error('Gagal memuat lapisan peta:', error);
        if (seq !== ctx._pendSeq) return;
        _hapusIsi(ctx);
        _info(ctx, ['Lapisan gagal dimuat.']);
    }
}
