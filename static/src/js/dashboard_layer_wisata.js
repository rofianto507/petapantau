/** @odoo-module **/

/**
 * Peta Pariwisata
 *
 * Warna destinasi menunjukkan KESIAPAN untuk agenda terpilih, bukan tingkat kerawanan.
 * Wilayah tampil sebagai garis batas; jumlah destinasi muncul saat kursor di atas wilayah.
 * Satu hasil query dipakai bersama oleh peta, KPI, grafik, dan tabel.
 * Catatan: jangan menyarangkan template string (dirusak pemadat aset Odoo).
 */

import { escapeHtml } from './dashboard_helpers';
import { addLapisanControl, refreshLapisan, removeLapisan } from './dashboard_overlay_lapisan';

export const KESIAPAN = {
    SIAP: { label: 'Siap', color: '#2E7D32', rank: 4 },
    SEBAGIAN: { label: 'Sebagian', color: '#F26A00', rank: 2 },
    BELUM: { label: 'Belum Disusun', color: '#B00020', rank: 1 },
    TIDAK_TERLIBAT: { label: 'Tidak Terlibat', color: '#78909C', rank: 5 },
    TANPA_AGENDA: { label: 'Tanpa Agenda', color: '#78909C', rank: 6 },
};

const PANE = 'petapantauWisataPane';                  // area: di bawah heatmap dan titik lapisan
const MARKER_PANE = 'petapantauWisataPenandaPane';    // penanda destinasi: selalu paling atas
const LEVELS = {
    kabupaten: { model: 'petapantau.kabupaten', key: 'kabupaten_id', group: 'kabupatenLayerGroup', labels: 'kabupatenLabelGroup' },
    kecamatan: { model: 'petapantau.kecamatan', key: 'kecamatan_id', group: 'kecamatanLayerGroup', labels: 'kecamatanLabelGroup' },
    desa:      { model: 'petapantau.desa',      key: 'desa_id',      group: 'desaLayerGroup',      labels: 'desaLabelGroup' },
};

export function wisataFilters(ctx) {
    return {
        agenda_id: parseInt(ctx.filterAgenda?.el?.value) || false,
        jenis_id: parseInt(ctx.filterKategori?.el?.value) || false,
        polres_id: ctx._polresFilterId || false,
        kesiapan: ctx.filterState?.el?.value || '',
        date_from: ctx.activeDateFrom || '',
        date_to: ctx.activeDateTo || '',
    };
}

export function fetchWisata(ctx) {
    const filters = wisataFilters(ctx);
    const key = `${ctx._modeVersion}|${JSON.stringify(filters)}`;
    if (ctx._wisataKey !== key) {
        ctx._wisataKey = key;
        ctx._wisataPromise = ctx.orm.call('petapantau.destinasi_wisata', 'get_dashboard_data', [filters])
            .catch((error) => {
                ctx._wisataKey = null;
                throw error;
            });
    }
    return ctx._wisataPromise;
}

export function inScope(ctx, items) {
    if (ctx.drillKecamatanId) {
        return items.filter((it) => it.wilayah.some((w) => w.kecamatan_id === ctx.drillKecamatanId));
    }
    if (ctx.drillKabupatenId) {
        return items.filter((it) => it.wilayah.some((w) => w.kabupaten_id === ctx.drillKabupatenId));
    }
    return items;
}

// Yang paling perlu dikerjakan di atas
export function butuhPerhatian(items) {
    return [...items].sort((a, b) =>
        KESIAPAN[a.status].rank - KESIAPAN[b.status].rank || a.progres - b.progres || a.name.localeCompare(b.name));
}

export function openRecord(ctx, model, id) {
    ctx.action.doAction({
        type: 'ir.actions.act_window', res_model: model, res_id: id, views: [[false, 'form']], target: 'current',
    });
}

function _jarak(meter) {
    return meter >= 1000 ? `${(meter / 1000).toFixed(1)} km` : `${meter} m`;
}

// ── Legenda ──────────────────────────────────────────────────────────────────
function _addLegend(ctx) {
    const Legend = L.Control.extend({
        onAdd() {
            const div = L.DomUtil.create('div', 'petapantau-legend petapantau-legend--wisata');
            const keys = ['SIAP', 'SEBAGIAN', 'BELUM', 'TIDAK_TERLIBAT'];
            const entries = keys.map((k) => `
                <li><span class="petapantau-legend-swatch" style="background:${KESIAPAN[k].color};"></span>
                    <span class="petapantau-legend-label">${KESIAPAN[k].label}</span></li>`).join('');
            div.innerHTML = `
                <div class="petapantau-legend-title"><i class="fa fa-camera"></i> Kesiapan Pengamanan</div>
                <ul class="petapantau-legend-list">${entries}</ul>`;
            L.DomEvent.disableClickPropagation(div);
            L.DomEvent.disableScrollPropagation(div);
            return div;
        },
    });
    ctx._wisataLegend = new Legend({ position: 'bottomright' });
    ctx._wisataLegend.addTo(ctx.map);
}

export function removeWisataLayer(ctx) {
    removeLapisan(ctx);
    if (ctx._wisataGroup) { ctx._wisataGroup.remove(); ctx._wisataGroup = null; }
    if (ctx._wisataRing) { ctx._wisataRing.remove(); ctx._wisataRing = null; }
    if (ctx._wisataLegend) { ctx._wisataLegend.remove(); ctx._wisataLegend = null; }
}

// ── Popup destinasi ──────────────────────────────────────────────────────────
function _barisRekap(icon, label, nilai, rincian) {
    return `
        <div class="petapantau-wisata-baris">
            <i class="fa ${icon}"></i>
            <span><b>${escapeHtml(label)}: ${escapeHtml(nilai)}</b><small>${escapeHtml(rincian)}</small></span>
        </div>`;
}

function _kategoriTeks(item) {
    return item.kategori.map((k) => `${k.nama} ${k.jumlah}`).join(', ');
}

function _rekapHtml(rekap) {
    if (!rekap) return '<div class="petapantau-wisata-catatan">Lokasi destinasi tidak terbaca.</div>';
    const jamPadat = [...rekap.kriminalitas.jam].sort((a, b) => b.jumlah - a.jumlah)[0];
    const jamTeks = rekap.kriminalitas.jumlah ? `. Terbanyak pukul ${jamPadat.jam} WIB` : '';
    const rows = [
        _barisRekap('fa-exclamation-triangle', 'Kriminalitas', rekap.kriminalitas.jumlah,
            _kategoriTeks(rekap.kriminalitas) + jamTeks),
        _barisRekap('fa-car', 'Lalu lintas', rekap.lalu_lintas.jumlah, _kategoriTeks(rekap.lalu_lintas)),
        _barisRekap('fa-bolt', 'Bencana', rekap.bencana.jumlah, _kategoriTeks(rekap.bencana)),
        _barisRekap('fa-binoculars', 'Titik patroli', rekap.patroli.titik,
            rekap.patroli.terakhir ? `Terakhir ${rekap.patroli.terakhir}` : ''),
    ];
    const label = { polisi: ['fa-shield', 'Polisi terdekat'], rumah_sakit: ['fa-hospital-o', 'RS terdekat'] };
    for (const [key, info] of Object.entries(rekap.fasilitas)) {
        rows.push(_barisRekap(label[key][0], label[key][1], info.nama, `Garis lurus ${_jarak(info.jarak_m)}`));
    }
    return rows.join('');
}

function _addAction(footer, variant, text, onClick) {
    const button = L.DomUtil.create('button', `petapantau-konflik-action is-${variant}`, footer);
    button.type = 'button';
    button.textContent = text;
    L.DomEvent.on(button, 'click', onClick);
}

function _showRing(ctx, item) {
    if (ctx._wisataRing) { ctx._wisataRing.remove(); ctx._wisataRing = null; }
    if (!item.zona) return;
    ctx._wisataRing = L.geoJSON(JSON.parse(item.zona), {
        pane: PANE, interactive: false,
        style: { pane: PANE, color: '#1D1A15', weight: 1.5, dashArray: '4 5', fillOpacity: 0 },
    }).addTo(ctx.map);
}

function _showPopup(ctx, latlng, item, data) {
    _showRing(ctx, item);
    const status = KESIAPAN[item.status];
    const progres = item.kesiapan_id ? `${item.butir_selesai} butir selesai` : '';
    const agendaTeks = data.agenda ? `Agenda: ${data.agenda.name}` : 'Tidak ada agenda terpilih';
    const rekap = _rekapHtml(item.rekap);
    const box = L.DomUtil.create('div', 'petapantau-popup petapantau-konflik-popup');
    box.innerHTML = `
        <div class="petapantau-popup-header"><i class="fa fa-camera"></i><strong>${escapeHtml(item.name)}</strong></div>
        <div class="petapantau-wisata-isi">
            <div class="petapantau-konflik-chips">
                <span class="petapantau-konflik-tag" style="background:${status.color};">${status.label}</span>
                <span class="petapantau-konflik-chip">${escapeHtml(item.jenis)}</span>
            </div>
            <div class="petapantau-wisata-catatan">${escapeHtml(agendaTeks)} ${escapeHtml(progres)}</div>
            <div class="petapantau-wisata-catatan">${escapeHtml(item.penanggung_jawab)} - ${escapeHtml(item.wilayah_ringkas)}</div>
            <div class="petapantau-wisata-judul">Kejadian di sekitar (radius ${item.radius_m} m)</div>
            <div class="petapantau-wisata-catatan">${escapeHtml(data.periode.dari)} s/d ${escapeHtml(data.periode.sampai)}</div>
            ${rekap}
        </div>`;
    const footer = L.DomUtil.create('div', 'petapantau-konflik-actions', box);
    if (item.kesiapan_id) {
        _addAction(footer, 'primary', 'Buka Lembar Kesiapan',
            () => openRecord(ctx, 'petapantau.kesiapan_wisata', item.kesiapan_id));
    }
    _addAction(footer, 'secondary', 'Buka Destinasi',
        () => openRecord(ctx, 'petapantau.destinasi_wisata', item.id));
    L.popup({
        minWidth: 300, maxWidth: 300, autoPanPadding: [16, 16],
        className: 'petapantau-leaflet-popup petapantau-konflik-leaflet-popup',
    }).setLatLng(latlng).setContent(box).openOn(ctx.map);
}

function _drawDestinations(ctx, items, data) {
    if (!ctx.map.getPane(PANE)) {
        const pane = ctx.map.createPane(PANE);
        pane.style.zIndex = 420;
    }
    if (!ctx.map.getPane(MARKER_PANE)) {
        const pane = ctx.map.createPane(MARKER_PANE);
        pane.style.zIndex = 470;    // di atas heatmap (450) dan titik lapisan (460)
    }
    if (ctx._wisataGroup) ctx._wisataGroup.remove();
    ctx._wisataGroup = L.featureGroup().addTo(ctx.map);
    for (const item of butuhPerhatian(items).reverse()) {
        const color = KESIAPAN[item.status].color;
        const tooltip = `${escapeHtml(item.name)} (${KESIAPAN[item.status].label})`;
        const onClick = (e) => {
            L.DomEvent.stopPropagation(e);
            _showPopup(ctx, e.latlng, item, data);
        };
        if (item.area) {
            L.geoJSON(JSON.parse(item.area), {
                pane: PANE,
                style: { pane: PANE, color, weight: 2.5, fillColor: color, fillOpacity: 0.4 },
                onEachFeature: (_feature, layer) => {
                    layer.bindTooltip(tooltip, { sticky: true });
                    layer.on('click', onClick);
                },
            }).addTo(ctx._wisataGroup);
        }
        // Penanda selalu ada (juga untuk area) agar destinasi kecil terlihat saat peta dilihat dari jauh
        const center = item.area ? L.geoJSON(JSON.parse(item.area)).getBounds().getCenter()
            : L.latLng(item.lat, item.lng);
        L.circleMarker(center, {
            pane: MARKER_PANE, radius: 9, color: '#fff', weight: 2.5, fillColor: color, fillOpacity: 1,
        }).bindTooltip(tooltip, { sticky: true }).on('click', onClick).addTo(ctx._wisataGroup);
    }
}

// ── Lapisan wilayah ──────────────────────────────────────────────────────────
function _regionTooltip(name, items) {
    const rows = Object.entries(KESIAPAN).map(([key, status]) => {
        const count = items.filter((it) => it.status === key).length;
        if (!count) return '';
        return `
            <div class="petapantau-konflik-tip-row">
                <i style="background:${status.color};"></i><span>${status.label}</span><b>${count}</b>
            </div>`;
    }).join('');
    const total = items.length ? `${items.length} destinasi wisata` : 'Tidak ada destinasi';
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
        fetchWisata(ctx),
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
            const inside = items.filter((it) => it.wilayah.some((w) => w[config.key] === props.id));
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
    _drawDestinations(ctx, items, data);
    return geoLayer;
}

// ── Navigasi ─────────────────────────────────────────────────────────────────
function _setBreadcrumb(ctx, trail) {
    ctx._updateBreadcrumb('<i class="fa fa-camera"></i> Peta Pariwisata');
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
    ctx._wisataPage = 1;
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
        if (geoLayer?.getLayers().length) ctx.map.fitBounds(geoLayer.getBounds(), { padding: [10, 10] });
    } catch (error) {
        console.error('Gagal memuat peta pariwisata:', error);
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
        console.error('Gagal memuat kecamatan pariwisata:', error);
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
        console.error('Gagal memuat desa pariwisata:', error);
    }
}

export async function loadModeWisata(ctx) {
    ctx._wisataPage = 1;
    _addLegend(ctx);
    addLapisanControl(ctx);
    await _showProvince(ctx);
    refreshLapisan(ctx);
}

// Dipakai untuk memulihkan posisi dashboard (dashboard_state.js)
export { _openKabupaten as openWisataKabupaten, _openKecamatan as openWisataKecamatan };
