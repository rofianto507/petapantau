/** @odoo-module **/

/**
 * Peta Pembinaan Pendidikan
 *
 * Warna titik menunjukkan STATUS PEMBINAAN sekolah/kampus, bukan tingkat kerawanan.
 * Wilayah tampil sebagai garis batas; jumlah per status muncul saat kursor di atas wilayah.
 * Kejadian di sekitar hanya diambil saat popup dibuka, sebagai bahan memilih topik.
 * Catatan: jangan menyarangkan template string (dirusak pemadat aset Odoo).
 */

import { escapeHtml } from './dashboard_helpers';
import { addPendidikanOverlayControl, refreshPendidikanOverlay, removePendidikanOverlay } from './dashboard_overlay_pendidikan';

export const STATUS_PEMBINAAN = {
    BELUM: { label: 'Belum Pernah', color: '#B00020' },
    ULANG: { label: 'Perlu Diulang', color: '#F26A00' },
    SUDAH: { label: 'Sudah Dibina', color: '#2E7D32' },
};

const PANE = 'petapantauPendidikanPane';
const LEVELS = {
    kabupaten: { model: 'petapantau.kabupaten', key: 'kabupaten_id', group: 'kabupatenLayerGroup', labels: 'kabupatenLabelGroup' },
    kecamatan: { model: 'petapantau.kecamatan', key: 'kecamatan_id', group: 'kecamatanLayerGroup', labels: 'kecamatanLabelGroup' },
    desa:      { model: 'petapantau.desa',      key: 'desa_id',      group: 'desaLayerGroup',      labels: 'desaLabelGroup' },
};

export function pendidikanFilters(ctx) {
    return {
        kategori_id: parseInt(ctx.filterKategori?.el?.value) || false,
        polres_id: ctx._polresFilterId || false,
        status: ctx.filterState?.el?.value || '',
    };
}

export function fetchPendidikan(ctx) {
    const filters = pendidikanFilters(ctx);
    const key = `${ctx._modeVersion}|${JSON.stringify(filters)}`;
    if (ctx._pendidikanKey !== key) {
        ctx._pendidikanKey = key;
        ctx._pendidikanPromise = ctx.orm.call('petapantau.kegiatan_pembinaan', 'get_dashboard_data', [filters])
            .catch((error) => {
                ctx._pendidikanKey = null;
                throw error;
            });
    }
    return ctx._pendidikanPromise;
}

export function inScope(ctx, items) {
    if (ctx.drillKecamatanId) return items.filter((it) => it.kecamatan_id === ctx.drillKecamatanId);
    if (ctx.drillKabupatenId) return items.filter((it) => it.kabupaten_id === ctx.drillKabupatenId);
    return items;
}

// Daftar kegiatan satu sekolah; tombol "Baru" di daftar itu sudah terisi sekolahnya
export function openRiwayat(ctx, item) {
    ctx.action.doAction({
        type: 'ir.actions.act_window', name: `Pembinaan: ${item.name}`,
        res_model: 'petapantau.kegiatan_pembinaan', view_mode: 'list,form',
        views: [[false, 'list'], [false, 'form']],
        domain: [['lokasi_id', '=', item.id]], context: { default_lokasi_id: item.id }, target: 'current',
    });
}

function _catatKegiatan(ctx, item) {
    ctx.action.doAction({
        type: 'ir.actions.act_window', res_model: 'petapantau.kegiatan_pembinaan',
        views: [[false, 'form']], context: { default_lokasi_id: item.id }, target: 'current',
    });
}

// ── Legenda ──────────────────────────────────────────────────────────────────
function _addLegend(ctx) {
    const Legend = L.Control.extend({
        onAdd() {
            const div = L.DomUtil.create('div', 'petapantau-legend petapantau-legend--pendidikan');
            const entries = Object.values(STATUS_PEMBINAAN).map((s) => `
                <li><span class="petapantau-legend-swatch" style="background:${s.color};"></span>
                    <span class="petapantau-legend-label">${s.label}</span></li>`).join('');
            div.innerHTML = `
                <div class="petapantau-legend-title"><i class="fa fa-graduation-cap"></i> Status Pembinaan</div>
                <ul class="petapantau-legend-list">${entries}</ul>`;
            L.DomEvent.disableClickPropagation(div);
            L.DomEvent.disableScrollPropagation(div);
            return div;
        },
    });
    ctx._pendidikanLegend = new Legend({ position: 'bottomright' });
    ctx._pendidikanLegend.addTo(ctx.map);
}

export function removePendidikanLayer(ctx) {
    removePendidikanOverlay(ctx);
    if (ctx._pendidikanGroup) { ctx._pendidikanGroup.remove(); ctx._pendidikanGroup = null; }
    if (ctx._pendidikanLegend) { ctx._pendidikanLegend.remove(); ctx._pendidikanLegend = null; }
}

// ── Popup sekolah/kampus ─────────────────────────────────────────────────────
function _baris(icon, judul, rincian) {
    return `
        <div class="petapantau-wisata-baris">
            <i class="fa ${icon}"></i>
            <span><b>${escapeHtml(judul)}</b><small>${escapeHtml(rincian)}</small></span>
        </div>`;
}

function _riwayatHtml(item) {
    if (!item.riwayat.length) {
        return '<div class="petapantau-wisata-catatan">Belum ada kegiatan pembinaan yang tercatat.</div>';
    }
    return item.riwayat.map((r) => _baris('fa-check', `${r.tanggal} - ${r.topik}`,
        `${r.pelaksana}, ${r.peserta} peserta`)).join('');
}

function _sekitarHtml(sekitar) {
    if (!sekitar) {
        return '<div class="petapantau-wisata-catatan">Tidak tersedia: titik lokasi kosong atau tidak sesuai kecamatannya.</div>';
    }
    const teks = (data) => data.kategori.map((k) => `${k.nama} ${k.jumlah}`).join(', ');
    return _baris('fa-exclamation-triangle', `Kriminalitas: ${sekitar.kriminalitas.jumlah}`, teks(sekitar.kriminalitas))
        + _baris('fa-car', `Lalu lintas: ${sekitar.lalu_lintas.jumlah}`, teks(sekitar.lalu_lintas));
}

function _addAction(footer, variant, text, onClick) {
    const button = L.DomUtil.create('button', `petapantau-konflik-action is-${variant}`, footer);
    button.type = 'button';
    button.textContent = text;
    L.DomEvent.on(button, 'click', onClick);
}

function _showPopup(ctx, latlng, item) {
    const status = STATUS_PEMBINAAN[item.status];
    const box = L.DomUtil.create('div', 'petapantau-popup petapantau-konflik-popup');
    box.innerHTML = `
        <div class="petapantau-popup-header"><i class="fa fa-graduation-cap"></i><strong>${escapeHtml(item.name)}</strong></div>
        <div class="petapantau-wisata-isi">
            <div class="petapantau-konflik-chips">
                <span class="petapantau-konflik-tag" style="background:${status.color};">${status.label}</span>
                <span class="petapantau-konflik-chip">${escapeHtml(item.kategori)}</span>
            </div>
            <div class="petapantau-wisata-catatan">Kec. ${escapeHtml(item.kecamatan)}, ${escapeHtml(item.kabupaten)}</div>
            <div class="petapantau-wisata-judul">Pembinaan terakhir (${item.jumlah_kegiatan} kegiatan tercatat)</div>
            ${_riwayatHtml(item)}
            <div class="petapantau-wisata-judul">Kejadian di sekitar (bahan memilih topik)</div>
            <div class="petapantau-pendidikan-sekitar petapantau-wisata-catatan">Memuat...</div>
        </div>`;
    const footer = L.DomUtil.create('div', 'petapantau-konflik-actions', box);
    if (item.boleh_catat) _addAction(footer, 'primary', 'Catat Kegiatan', () => _catatKegiatan(ctx, item));
    _addAction(footer, 'secondary', 'Riwayat Pembinaan', () => openRiwayat(ctx, item));
    const popup = L.popup({
        minWidth: 300, maxWidth: 300, autoPanPadding: [16, 16],
        className: 'petapantau-leaflet-popup petapantau-konflik-leaflet-popup',
    }).setLatLng(latlng).setContent(box).openOn(ctx.map);

    const target = box.querySelector('.petapantau-pendidikan-sekitar');
    ctx.orm.call('petapantau.kegiatan_pembinaan', 'get_sekitar', [item.id]).then((sekitar) => {
        const periode = sekitar
            ? `<div class="petapantau-wisata-catatan">Radius ${sekitar.radius_m} m, ${sekitar.bulan} bulan terakhir</div>` : '';
        target.className = 'petapantau-pendidikan-sekitar';
        target.innerHTML = periode + _sekitarHtml(sekitar);
        popup.update();    // ukuran popup berubah setelah isinya datang
    }).catch((error) => {
        console.error('Gagal memuat kejadian di sekitar:', error);
        target.textContent = 'Gagal memuat.';
    });
}

function _drawPoints(ctx, items) {
    if (!ctx.map.getPane(PANE)) {
        const pane = ctx.map.createPane(PANE);
        pane.style.zIndex = 470;    // di atas heatmap (450) dan titik lapisan (460)
    }
    if (ctx._pendidikanGroup) ctx._pendidikanGroup.remove();
    ctx._pendidikanGroup = L.featureGroup().addTo(ctx.map);
    // data sudah terurut dari yang paling perlu didatangi: digambar terbalik agar berada paling atas
    for (const item of [...items].reverse()) {
        if (!item.lat || !item.lng) continue;
        const status = STATUS_PEMBINAAN[item.status];
        L.circleMarker([item.lat, item.lng], {
            pane: PANE, radius: 8, color: '#fff', weight: 2.5, fillColor: status.color, fillOpacity: 1,
        }).bindTooltip(`${escapeHtml(item.name)} (${status.label})`, { sticky: true })
            .on('click', (e) => {
                L.DomEvent.stopPropagation(e);
                _showPopup(ctx, e.latlng, item);
            }).addTo(ctx._pendidikanGroup);
    }
}

// ── Lapisan wilayah ──────────────────────────────────────────────────────────
function _regionTooltip(name, items) {
    const rows = Object.entries(STATUS_PEMBINAAN).map(([key, status]) => {
        const count = items.filter((it) => it.status === key).length;
        if (!count) return '';
        return `
            <div class="petapantau-konflik-tip-row">
                <i style="background:${status.color};"></i><span>${status.label}</span><b>${count}</b>
            </div>`;
    }).join('');
    const total = items.length ? `${items.length} sekolah/kampus` : 'Tidak ada sekolah/kampus';
    return `
        <div class="petapantau-konflik-tip">
            <strong>${escapeHtml(name)}</strong>
            <div class="petapantau-konflik-tip-total">${total}</div>
            ${rows}
        </div>`;
}

async function _renderLevel(ctx, level, domain, ver) {
    const config = LEVELS[level];
    const [data, regions] = await Promise.all([
        fetchPendidikan(ctx),
        ctx.orm.searchRead(config.model, domain, ['id', 'name', 'geometry']),
    ]);
    if (ctx._modeVersion !== ver) return null;
    const items = inScope(ctx, data.items);

    for (const other of Object.values(LEVELS)) {
        ctx[other.group].clearLayers();
        ctx[other.labels].clearLayers();
    }
    ctx.summaryMarkerGroup.clearLayers();
    ctx.markerLayerGroup.clearLayers();

    const next = { kabupaten: _openKabupaten, kecamatan: _openKecamatan }[level];
    const features = regions.filter((r) => r.geometry).map((r) => ({
        type: 'Feature', geometry: JSON.parse(r.geometry), properties: { id: r.id, name: r.name },
    }));
    const geoLayer = L.geoJSON({ type: 'FeatureCollection', features }, {
        style: () => ({ color: '#555555', weight: 1.5, opacity: 1, fillOpacity: 0 }),
        onEachFeature: (feature, layer) => {
            const props = feature.properties;
            const inside = items.filter((it) => it[config.key] === props.id);
            layer.bindTooltip(_regionTooltip(props.name, inside), { sticky: true, direction: 'top', offset: [0, -8] });
            layer.on('add', () => {
                const bounds = layer.getBounds();
                const label = L.marker(bounds.getCenter(), {
                    icon: L.divIcon({ className: 'kabupaten-label', html: `<span>${escapeHtml(props.name)}</span>`, iconSize: null }),
                    interactive: false, zIndexOffset: -100,
                });
                label._polygonBounds = bounds;
                ctx[config.labels].addLayer(label);
            });
            layer.on('mouseover', () => layer.setStyle({ weight: 3 }));
            layer.on('mouseout', () => layer.setStyle({ weight: 1.5 }));
            if (next) layer.on('click', () => next(ctx, { id: props.id, name: props.name, bounds: layer.getBounds() }));
        },
    });
    ctx[config.group].addLayer(geoLayer);
    _drawPoints(ctx, items);
    return geoLayer;
}

// ── Navigasi ─────────────────────────────────────────────────────────────────
function _setBreadcrumb(ctx, trail) {
    ctx._updateBreadcrumb('<i class="fa fa-graduation-cap"></i> Peta Pembinaan Pendidikan');
    for (const text of trail) ctx._appendBreadcrumb(`<i class="fa fa-map-marker"></i> ${escapeHtml(text)}`);
}

function _setBackButton(ctx, label, onBack) {
    if (ctx.backButton) { ctx.backButton.remove(); ctx.backButton = null; }
    if (!label) return;
    const BackControl = L.Control.extend({
        onAdd: () => {
            const button = L.DomUtil.create('button', 'petapantau-btn-back');
            button.type = 'button';
            button.innerHTML = `<i class="fa fa-arrow-left"></i> ${label}`;
            L.DomEvent.on(button, 'click', (ev) => {
                L.DomEvent.stop(ev);
                ctx.map.closePopup();
                onBack();
            });
            return button;
        },
    });
    ctx.backButton = new BackControl({ position: 'topleft' });
    ctx.backButton.addTo(ctx.map);
}

function _refreshPanels(ctx) {
    ctx._pendidikanPage = 1;
    ctx._updateKpiCards(ctx.currentMode);
    ctx._updateCharts(ctx.currentMode);
}

async function _showProvince(ctx) {
    const ver = ctx._modeVersion;
    ctx.drillKabupatenId = null;
    ctx.drillKecamatanId = null;
    ctx.currentLevel = 'kabupaten';
    _setBreadcrumb(ctx, []);
    _setBackButton(ctx, null);
    try {
        const geoLayer = await _renderLevel(ctx, 'kabupaten', [], ver);
        if (geoLayer?.getLayers().length) ctx._fitBoundsZoomedIn(geoLayer.getBounds());
    } catch (error) {
        console.error('Gagal memuat peta pendidikan:', error);
    }
}

async function _openKabupaten(ctx, kabupaten) {
    const ver = ctx._modeVersion;
    ctx.drillKabupatenId = kabupaten.id;
    ctx.drillKecamatanId = null;
    ctx.currentLevel = 'kecamatan';
    ctx.map.closePopup();
    ctx.map.fitBounds(kabupaten.bounds, { padding: [30, 30] });
    _setBreadcrumb(ctx, [kabupaten.name]);
    _setBackButton(ctx, 'Kembali ke Peta Kabupaten', async () => {
        await _showProvince(ctx);
        _refreshPanels(ctx);
    });
    try {
        await _renderLevel(ctx, 'kecamatan', [['kabupaten_id', '=', kabupaten.id]], ver);
        _refreshPanels(ctx);
    } catch (error) {
        console.error('Gagal memuat kecamatan pendidikan:', error);
    }
}

async function _openKecamatan(ctx, kecamatan) {
    const ver = ctx._modeVersion;
    const kabupatenId = ctx.drillKabupatenId;
    ctx.drillKecamatanId = kecamatan.id;
    ctx.currentLevel = 'desa';
    ctx.map.closePopup();
    ctx.map.fitBounds(kecamatan.bounds, { padding: [30, 30] });
    ctx._appendBreadcrumb(`<i class="fa fa-map"></i> Kec. ${escapeHtml(kecamatan.name)}`);
    _setBackButton(ctx, 'Kembali ke Peta Kecamatan', async () => {
        const [record] = await ctx.orm.searchRead('petapantau.kabupaten', [['id', '=', kabupatenId]], ['name', 'geometry']);
        if (!record) return _showProvince(ctx);
        await _openKabupaten(ctx, {
            id: kabupatenId, name: record.name, bounds: L.geoJSON(JSON.parse(record.geometry)).getBounds(),
        });
    });
    try {
        await _renderLevel(ctx, 'desa', [['kecamatan_id', '=', kecamatan.id]], ver);
        _refreshPanels(ctx);
    } catch (error) {
        console.error('Gagal memuat desa pendidikan:', error);
    }
}

export async function loadModePendidikan(ctx) {
    ctx._pendidikanPage = 1;
    _addLegend(ctx);
    addPendidikanOverlayControl(ctx);
    await _showProvince(ctx);
    refreshPendidikanOverlay(ctx);
}

// Dipakai untuk memulihkan posisi dashboard (dashboard_state.js)
export { _openKabupaten as openPendidikanKabupaten, _openKecamatan as openPendidikanKecamatan };
