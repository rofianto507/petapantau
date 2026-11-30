/** @odoo-module **/

import { escapeHtml } from './dashboard_helpers';

/**
 * Peta Potensi Konflik
 *
 * Yang diwarnai hanya bentuk area asli tiap isu (warna = tingkat eskalasi). Wilayah tampil
 * sebagai garis batas saja, tanpa arsiran dan angka, agar tidak bersaing dengan area isu.
 * Satu data hasil query dipakai bersama oleh peta, KPI, grafik, dan tabel.
 */

export const TINGKAT_KONFLIK = {
    KRISIS:  { label: 'Krisis',       color: '#B00020', rank: 4 },
    MEMANAS: { label: 'Memanas',      color: '#F26A00', rank: 3 },
    LATEN:   { label: 'Laten',        color: '#E0A800', rank: 2 },
    PASCA:   { label: 'Pascakonflik', color: '#607D8B', rank: 1 },
};
export const VERIFIKASI_KONFLIK = {
    BELUM: 'Belum Diverifikasi', TERVERIFIKASI: 'Terverifikasi', TIDAK_TERBUKTI: 'Tidak Terbukti',
};
export const STATUS_KONFLIK = { DIPANTAU: 'Dipantau', DITANGANI: 'Ditangani', SELESAI: 'Selesai' };

const AREA_PANE = 'petapantauKonflikPane';
const LEVELS = {
    kabupaten: { model: 'petapantau.kabupaten', key: 'kabupaten_id', group: 'kabupatenLayerGroup', labels: 'kabupatenLabelGroup' },
    kecamatan: { model: 'petapantau.kecamatan', key: 'kecamatan_id', group: 'kecamatanLayerGroup', labels: 'kecamatanLabelGroup' },
    desa:      { model: 'petapantau.desa',      key: 'desa_id',      group: 'desaLayerGroup',      labels: 'desaLabelGroup' },
};

export function konflikFilters(ctx) {
    const verifikasi = ctx.filterVerifikasi?.el?.value || '';
    const status = ctx.filterPenanganan?.el?.value || '';
    return {
        kategori_id: parseInt(ctx.filterKategori?.el?.value) || false,
        tingkat: ctx.filterState?.el?.value || '',
        verifikasi,   // '' = tanpa yang tidak terbukti, 'SEMUA' = semua
        status,       // '' = belum selesai, 'SEMUA' = semua
    };
}

// Satu query per kombinasi mode+filter; dipakai bersama peta, KPI, grafik, dan tabel
export function fetchKonflik(ctx) {
    const filters = konflikFilters(ctx);
    const key = `${ctx._modeVersion}|${JSON.stringify(filters)}`;
    if (ctx._konflikKey !== key) {
        ctx._konflikKey = key;
        ctx._konflikPromise = ctx.orm.call('petapantau.potensi_konflik', 'get_dashboard_data', [filters])
            .catch((error) => {
                ctx._konflikKey = null;
                throw error;
            });
    }
    return ctx._konflikPromise;
}

// Isu dalam wilayah drill-down saat ini
export function inScope(ctx, items) {
    if (ctx.drillKecamatanId) {
        return items.filter((it) => it.wilayah.some((w) => w.kecamatan_id === ctx.drillKecamatanId));
    }
    if (ctx.drillKabupatenId) {
        return items.filter((it) => it.wilayah.some((w) => w.kabupaten_id === ctx.drillKabupatenId));
    }
    return items;
}

export function highestFirst(items) {
    return [...items].sort((a, b) =>
        TINGKAT_KONFLIK[b.tingkat].rank - TINGKAT_KONFLIK[a.tingkat].rank
        || (b.tanggal || '').localeCompare(a.tanggal || ''));
}

export function openKonflik(ctx, id) {
    ctx.action.doAction({
        type: 'ir.actions.act_window', res_model: 'petapantau.potensi_konflik',
        res_id: id, views: [[false, 'form']], target: 'current',
    });
}

// Tanda peringatan penanganan (dipakai di popup dan tabel)
export function konflikFlags(it) {
    const flags = [];
    if (it.terlantar) flags.push(_flag('is-stale', `Terlantar ${it.hari_tanpa_aktivitas} hari`));
    if (it.tindakan_terlambat) flags.push(_flag('is-late', `${it.tindakan_terlambat} tindakan lewat tenggat`));
    return flags.join(' ');
}

function _flag(variant, text) {
    return `<span class="petapantau-konflik-flag ${variant}">${text}</span>`;
}

// ── Legenda ──────────────────────────────────────────────────────────────────
function _addLegend(ctx) {
    const Legend = L.Control.extend({
        onAdd() {
            const div = L.DomUtil.create('div', 'petapantau-legend petapantau-legend--konflik');
            const legendItems = Object.values(TINGKAT_KONFLIK).map((t) => `
                <li><span class="petapantau-legend-swatch" style="background:${t.color};"></span> <span class="petapantau-legend-label">${t.label}</span></li>`).join('');
            div.innerHTML = `
                <div class="petapantau-legend-title"><i class="fa fa-comments"></i> Tingkat Eskalasi</div>
                <ul class="petapantau-legend-list">
                    ${legendItems}
                    <li><span class="petapantau-legend-swatch petapantau-konflik-dashed"></span>
                        <span class="petapantau-legend-label">Belum diverifikasi</span></li>
                </ul>
`;
            L.DomEvent.disableClickPropagation(div);
            L.DomEvent.disableScrollPropagation(div);
            return div;
        },
    });
    ctx._konflikLegend = new Legend({ position: 'bottomright' });
    ctx._konflikLegend.addTo(ctx.map);
}

export function removeKonflikLayer(ctx) {
    if (ctx._konflikAreas) { ctx._konflikAreas.remove(); ctx._konflikAreas = null; }
    if (ctx._konflikLegend) { ctx._konflikLegend.remove(); ctx._konflikLegend = null; }
}

// ── Titik di dalam area (untuk area bertumpuk) ───────────────────────────────
function _inRing(x, y, ring) {
    let inside = false;
    for (let i = 0, j = ring.length - 1; i < ring.length; j = i++) {
        const [xi, yi] = ring[i];
        const [xj, yj] = ring[j];
        if ((yi > y) !== (yj > y) && x < ((xj - xi) * (y - yi)) / (yj - yi) + xi) inside = !inside;
    }
    return inside;
}

function _contains(geometry, latlng) {
    const polygons = geometry.type === 'MultiPolygon' ? geometry.coordinates : [geometry.coordinates];
    return polygons.some((rings) => _inRing(latlng.lng, latlng.lat, rings[0])
        && !rings.slice(1).some((hole) => _inRing(latlng.lng, latlng.lat, hole)));
}

// ── Popup isu pada titik yang diklik ─────────────────────────────────────────
// Catatan: jangan menyarangkan template string. Pemadat JS Odoo membuang spasi di dalamnya.
function _popupInfo(icon, label, value) {
    return `
        <span class="petapantau-konflik-info" title="${label}">
            <i class="fa ${icon}" aria-hidden="true"></i>
            <span>${escapeHtml(value)}</span>
        </span>`;
}

// Isi satu isu: label status, judul, lalu rincian berikon yang sejajar
function _popupSummary(it) {
    const tingkat = TINGKAT_KONFLIK[it.tingkat];
    const verifikasiClass = it.verifikasi === 'TERVERIFIKASI' ? 'is-verified' : 'is-unverified';
    const rows = [
        _popupInfo('fa-tag', 'Kategori', it.kategori),
        _popupInfo('fa-shield', 'Penanggung jawab', it.penanggung_jawab),
        _popupInfo('fa-map-marker', 'Wilayah terdampak', it.wilayah_ringkas),
    ].join('');
    const flags = konflikFlags(it);
    return `
        <span class="petapantau-konflik-chips">
            <span class="petapantau-konflik-tag" style="background:${tingkat.color};">${tingkat.label}</span>
            <span class="petapantau-konflik-chip ${verifikasiClass}">${VERIFIKASI_KONFLIK[it.verifikasi]}</span>
            <span class="petapantau-konflik-chip">${STATUS_KONFLIK[it.status]}</span>
            ${flags}
        </span>
        <span class="petapantau-konflik-title">${escapeHtml(it.name)}</span>
        ${rows}`;
}

function _popupSingle(it) {
    const summary = _popupSummary(it);
    return `<div class="petapantau-konflik-single">${summary}</div>`;
}

function _popupEntry(it) {
    const summary = _popupSummary(it);
    return `
        <button type="button" class="petapantau-konflik-item" data-id="${it.id}">
            ${summary}
            <span class="petapantau-konflik-more">${escapeHtml(it.code)} · Lihat detail <i class="fa fa-angle-right"></i></span>
        </button>`;
}

function _addAction(footer, variant, icon, label, onClick) {
    const button = L.DomUtil.create('button', `petapantau-konflik-action is-${variant}`, footer);
    button.type = 'button';
    const iconEl = L.DomUtil.create('i', `fa ${icon}`, button);
    iconEl.setAttribute('aria-hidden', 'true');
    L.DomUtil.create('span', '', button).textContent = label;
    L.DomEvent.on(button, 'click', onClick);
}

function _showAreaPopup(ctx, latlng, items, drill) {
    const hits = highestFirst(items.filter((it) => _contains(it.shape, latlng)));
    if (!hits.length) return;

    const single = hits.length === 1;
    const box = L.DomUtil.create('div', 'petapantau-popup petapantau-konflik-popup');
    const heading = single ? escapeHtml(hits[0].code) : `${hits.length} isu di titik ini`;
    const content = single ? _popupSingle(hits[0]) : hits.map(_popupEntry).join('');
    box.innerHTML = `
        <div class="petapantau-popup-header">
            <i class="fa fa-comments"></i>
            <strong>${heading}</strong>
        </div>
        <div class="petapantau-konflik-list">${content}</div>`;
    box.querySelectorAll('.petapantau-konflik-item').forEach((button) => {
        L.DomEvent.on(button, 'click', () => openKonflik(ctx, parseInt(button.dataset.id)));
    });

    // Area menutupi poligon wilayah: sediakan jalan drill-down dari popup
    const target = drill && drill.targets.find((t) => _contains(t.geometry, latlng));
    if (single || target) {
        const footer = L.DomUtil.create('div', 'petapantau-konflik-actions', box);
        if (single) {
            _addAction(footer, 'primary', 'fa-external-link', 'Lihat Detail Isu',
                () => openKonflik(ctx, hits[0].id));
        }
        if (target) {
            _addAction(footer, 'secondary', 'fa-search-plus', `Rincian wilayah ${target.name}`, () => {
                ctx.map.closePopup();
                drill.open(target);
            });
        }
    }

    L.popup({
        minWidth: 300, maxWidth: 300, autoPanPadding: [16, 16],
        className: 'petapantau-leaflet-popup petapantau-konflik-leaflet-popup',
    }).setLatLng(latlng).setContent(box).openOn(ctx.map);
}

function _drawAreas(ctx, items, drill) {
    if (!ctx.map.getPane(AREA_PANE)) {
        const pane = ctx.map.createPane(AREA_PANE);
        pane.style.zIndex = 420;   // di atas wilayah, di bawah label dan marker
    }
    if (ctx._konflikAreas) ctx._konflikAreas.remove();
    ctx._konflikAreas = L.featureGroup().addTo(ctx.map);

    // Tingkat terendah digambar lebih dulu agar yang tertinggi berada paling atas
    for (const item of highestFirst(items).reverse()) {
        const tingkat = TINGKAT_KONFLIK[item.tingkat];
        L.geoJSON(item.shape, {
            pane: AREA_PANE,
            style: {
                pane: AREA_PANE,
                color: tingkat.color,
                weight: 2.5,
                fillColor: tingkat.color,
                fillOpacity: 0.38,
                dashArray: item.verifikasi === 'TERVERIFIKASI' ? null : '6 5',
            },
            onEachFeature: (_feature, layer) => {
                layer.bindTooltip(`${escapeHtml(item.name)} (${tingkat.label})`, { sticky: true });
                layer.on('click', (e) => {
                    L.DomEvent.stopPropagation(e);
                    _showAreaPopup(ctx, e.latlng, items, drill);
                });
            },
        }).addTo(ctx._konflikAreas);
    }
}

// ── Ringkasan isu per wilayah (muncul saat kursor di atas wilayah) ───────────
function _tooltipRow(tingkat, count) {
    return `
        <div class="petapantau-konflik-tip-row">
            <i style="background:${tingkat.color};"></i><span>${tingkat.label}</span><b>${count}</b>
        </div>`;
}

function _regionTooltip(name, items) {
    const rows = Object.entries(TINGKAT_KONFLIK).map(([key, tingkat]) => {
        const count = items.filter((it) => it.tingkat === key).length;
        return count ? _tooltipRow(tingkat, count) : '';
    }).join('');
    const total = items.length ? `${items.length} isu konflik` : 'Tidak ada isu konflik';
    const unverified = items.filter((it) => it.verifikasi === 'BELUM').length;
    const noteHtml = `<div class="petapantau-konflik-tip-note">${unverified} belum diverifikasi</div>`;
    const note = unverified ? noteHtml : '';
    return `
        <div class="petapantau-konflik-tip">
            <strong>${escapeHtml(name)}</strong>
            <div class="petapantau-konflik-tip-total">${total}</div>
            ${rows}
            ${note}
        </div>`;
}

// ── Lapisan wilayah satu tingkat ─────────────────────────────────────────────
async function _renderLevel(ctx, level, domain, ver) {
    const config = LEVELS[level];
    const [all, regions] = await Promise.all([
        fetchKonflik(ctx),
        ctx.orm.searchRead(config.model, domain, ['id', 'name', 'geometry']),
    ]);
    if (ctx._modeVersion !== ver) return null;

    const items = inScope(ctx, all).map((it) => {
        try {
            return { ...it, shape: JSON.parse(it.geometry) };
        } catch (_) {
            return null;
        }
    }).filter(Boolean);

    const features = regions.filter((region) => region.geometry).map((region) => ({
        type: 'Feature',
        geometry: JSON.parse(region.geometry),
        properties: { id: region.id, name: region.name },
    }));

    for (const other of Object.values(LEVELS)) {
        ctx[other.group].clearLayers();
        ctx[other.labels].clearLayers();
    }
    ctx.summaryMarkerGroup.clearLayers();
    ctx.markerLayerGroup.clearLayers();

    const next = { kabupaten: _openKabupaten, kecamatan: _openKecamatan }[level];
    const geoLayer = L.geoJSON({ type: 'FeatureCollection', features }, {
        // Isian transparan (bukan dimatikan) agar seluruh bidang wilayah tetap bisa diklik
        style: () => ({ color: '#555555', weight: 1.5, opacity: 1, fillOpacity: 0 }),
        onEachFeature: (feature, layer) => {
            const props = feature.properties;
            // Satu isu dihitung sekali per wilayah, sesuai filter yang sedang aktif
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

    const drill = next && {
        targets: features.map((f) => ({
            id: f.properties.id, name: f.properties.name, geometry: f.geometry,
            bounds: L.geoJSON(f.geometry).getBounds(),
        })),
        open: (target) => next(ctx, target),
    };
    _drawAreas(ctx, items, drill);
    return geoLayer;
}

// ── Navigasi antar tingkat ───────────────────────────────────────────────────
function _setBreadcrumb(ctx, trail) {
    ctx._updateBreadcrumb('<i class="fa fa-comments"></i> Peta Potensi Konflik');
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
    ctx._konflikPage = 1;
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
        console.error('Gagal memuat peta potensi konflik:', error);
    }
}

async function _openKabupaten(ctx, kabupaten) {
    const ver = ctx._modeVersion;
    ctx.drillKabupatenId = kabupaten.id;
    ctx.drillKecamatanId = null;
    ctx.currentLevel = 'kecamatan';
    ctx.map.closePopup();
    ctx._fitBoundsZoomedIn(kabupaten.bounds, { padding: [40, 40] });
    _setBreadcrumb(ctx, [kabupaten.name]);
    _setBackButton(ctx, 'Kembali ke Peta Kabupaten', async () => {
        await _showProvince(ctx);
        _refreshPanels(ctx);
    });
    try {
        await _renderLevel(ctx, 'kecamatan', [['kabupaten_id', '=', kabupaten.id]], ver);
        _refreshPanels(ctx);
    } catch (error) {
        console.error('Gagal memuat kecamatan potensi konflik:', error);
    }
}

async function _openKecamatan(ctx, kecamatan) {
    const ver = ctx._modeVersion;
    const kabupatenId = ctx.drillKabupatenId;
    ctx.drillKecamatanId = kecamatan.id;
    ctx.currentLevel = 'desa';
    ctx.map.closePopup();
    ctx.map.fitBounds(kecamatan.bounds, { padding: [40, 40] });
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
        console.error('Gagal memuat desa potensi konflik:', error);
    }
}

export async function loadModeKonflik(ctx) {
    ctx._konflikPage = 1;
    _addLegend(ctx);
    await _showProvince(ctx);
}

// Dipakai untuk memulihkan posisi dashboard (dashboard_state.js)
export { _openKabupaten as openKonflikKabupaten, _openKecamatan as openKonflikKecamatan };
