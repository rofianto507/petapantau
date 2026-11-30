/** @odoo-module **/

import { escapeHtml } from './dashboard_helpers';

import { initLokasiOverlay, updateLokasiOverlayMarkers } from './dashboard_overlay_lokasi';
import { fmtTanggal, renderKabupatenSummaryMarkers, renderSummaryMarkers, wibDateStartUtc, wibDateEndUtc } from './dashboard_helpers';

/**
 * Peta Lalu Lintas
 * Choropleth per kabupaten/kecamatan/desa — warna berdasarkan jumlah kejadian lalin.
 */

// ── Skala warna (sama dengan kriminalitas) ───────────────────────────────────
export const LALIN_COLORS = [
    { min: 2001, max: Infinity, color: '#1D1A15', label: '> 2.000 Kejadian' },
    { min: 1001, max: 2000,     color: '#5A4530', label: '> 1.000 Kejadian' },
    { min:  501, max: 1000,     color: '#8C6A3A', label: '> 500 Kejadian'   },
    { min:    1, max:  500,     color: '#D1B88A', label: '>= 1 Kejadian'    },
    { min:    0, max:    0,     color: '#EFE6D2', label: 'Tidak Ada Kejadian' },
];

export function getLalinColor(jumlah) {
    for (const tier of LALIN_COLORS) {
        if (jumlah >= tier.min) return tier.color;
    }
    return '#EFE6D2';
}

// ── Legend ───────────────────────────────────────────────────────────────────
export function addLalinLegend(ctx) {
    if (ctx.lalinLegend) { ctx.lalinLegend.remove(); ctx.lalinLegend = null; }
    const LalinLegend = L.Control.extend({
        onAdd() {
            const div = L.DomUtil.create('div', 'petapantau-legend petapantau-legend--lalin');
            const legendItems = LALIN_COLORS.map(t => `
                <li> <span class="petapantau-legend-swatch" style="background:${t.color};"></span> <span class="petapantau-legend-label">${t.label}</span> </li>`).join('');
            div.innerHTML = `
                <div class="petapantau-legend-title">
                    <i class="fa fa-car"></i> Legenda Lalu Lintas
                </div>
                <ul class="petapantau-legend-list">
                    ${legendItems}
                </ul>`;
            L.DomEvent.disableClickPropagation(div);
            L.DomEvent.disableScrollPropagation(div);
            return div;
        },
        onRemove() {}
    });
    ctx.lalinLegend = new LalinLegend({ position: 'bottomright' });
    ctx.lalinLegend.addTo(ctx.map);
}

export function removeLalinLegend(ctx) {
    if (ctx.lalinLegend) { ctx.lalinLegend.remove(); ctx.lalinLegend = null; }
}

// ── Helpers filter ───────────────────────────────────────────────────────────
function _getActiveFilters(ctx) {
    return {
        tahun:       ctx.filterTahun?.el?.value       || '',
        kabupatenId: ctx.filterKabupaten?.el?.value   ? parseInt(ctx.filterKabupaten.el.value)  : null,
        dateFrom:    ctx.activeDateFrom                || '',
        dateTo:      ctx.activeDateTo                  || '',
        kategoriId:  ctx.filterKategori?.el?.value    ? parseInt(ctx.filterKategori.el.value)   : null,
        stateValue:  ctx.filterState?.el?.value       || '',
    };
}

function _buildDomain(filters, extraDomain = []) {
    const domain = [...extraDomain];
    if (filters.tahun)      domain.push(['tahun', '=',  filters.tahun]);
    if (filters.dateFrom)   domain.push(['tanggal_kejadian',        '>=', wibDateStartUtc(filters.dateFrom)]);
    if (filters.dateTo)     domain.push(['tanggal_kejadian',        '<=', wibDateEndUtc(filters.dateTo)]);
    if (filters.kategoriId) domain.push(['kategori_id',             '=',  filters.kategoriId]);
    if (filters.stateValue) domain.push(['state',                   '=',  filters.stateValue]);
    return domain;
}

// ── Sumber data heatmap: filter aktif + cakupan drill-down saat ini ─────────
export function getLalinHeatSource(ctx) {
    const filters = _getActiveFilters(ctx);
    const scope = [];
    if (ctx.drillKecamatanId)      scope.push(['kecamatan_id', '=', ctx.drillKecamatanId]);
    else if (ctx.drillKabupatenId) scope.push(['kabupaten_id', '=', ctx.drillKabupatenId]);
    else if (filters.kabupatenId)  scope.push(['kabupaten_id', '=', filters.kabupatenId]);
    return {
        model: 'petapantau.lalu_lintas',
        domain: _buildDomain(filters, scope),
        unit: 'kejadian',
        order: 'tanggal_kejadian desc',
    };
}

function _periodeLabel(filters) {
    const parts = [];
    if (filters.tahun)    parts.push(`Tahun ${filters.tahun}`);
    if (filters.dateFrom) parts.push(`dari ${filters.dateFrom}`);
    if (filters.dateTo)   parts.push(`s/d ${filters.dateTo}`);
    return parts.length ? parts.join(', ') : 'Semua Periode';
}

function _buildKasusMap(groups, field) {
    const m = {};
    for (const g of groups) {
        if (!g[field]) continue;
        const id = Array.isArray(g[field]) ? g[field][0] : g[field];
        m[id] = g.__count || 0;
    }
    return m;
}

// ── Marker ───────────────────────────────────────────────────────────────────
async function _loadLalinMarkers(ctx, domain, limit) {
    ctx.markerLayerGroup.clearLayers();

    const searchOpts = limit ? { limit, order: 'tanggal_kejadian desc' } : { order: 'tanggal_kejadian desc' };
    const [categories, records] = await Promise.all([
        ctx.orm.searchRead('petapantau.kategori_lalu_lintas', [], ['id', 'icon']),
        ctx.orm.searchRead(
            'petapantau.lalu_lintas',
            [['latitude', '!=', 0], ['longitude', '!=', 0], ...domain],
            ['id', 'code', 'nama_lokasi', 'latitude', 'longitude',
             'kategori_id', 'jenis_jalan_id', 'penyebab', 'state', 'tanggal_kejadian'],
            searchOpts,
        ),
    ]);
    const categoryIconMap = {};
    for (const cat of categories) {
        categoryIconMap[cat.id] = cat.icon || 'fa-car';
    }

    records.forEach(r => {
        const stateColor  = r.state === 'PROSES' ? '#8C6A3A' : '#1D1A15';
        const stateLabel  = r.state === 'PROSES' ? 'Proses' : 'Selesai';
        const kategori    = Array.isArray(r.kategori_id) ? r.kategori_id[1] : '-';
        const jenisJalan  = Array.isArray(r.jenis_jalan_id) ? r.jenis_jalan_id[1] : '-';
        const penyebab    = r.penyebab ? r.penyebab.slice(0, 60) + (r.penyebab.length > 60 ? '…' : '') : '-';
        const tglKejadian = fmtTanggal(r.tanggal_kejadian);

        const katId  = Array.isArray(r.kategori_id) ? r.kategori_id[0] : null;
        const faIcon = (katId && categoryIconMap[katId]) ? categoryIconMap[katId] : 'fa-car';

        const icon = L.divIcon({
            className: '',
            html: `<div class="petapantau-bencana-marker" style="border-color:${stateColor};">
                       <i class="fa ${escapeHtml(faIcon)}" style="color:${stateColor};"></i>
                   </div>`,
            iconSize:   [24, 24],
            iconAnchor: [12, 12],
        });

        const marker = L.marker([r.latitude, r.longitude], { icon });
        marker.bindPopup(`
            <div class="petapantau-popup">
                <div class="petapantau-popup-header" style="background:#5C4000;">
                    <i class="fa ${escapeHtml(faIcon)}"></i>
                    <strong>${escapeHtml(r.code)}</strong>
                </div>
                <div id="lalin-foto-wrap-${r.id}" class="petapantau-popup-foto">
                    <div class="petapantau-popup-foto-spinner">
                        <i class="fa fa-circle-o-notch fa-spin"></i>
                    </div>
                </div>
                <div class="petapantau-popup-body">
                    <table>
                        <tr><td><i class="fa fa-map-marker"></i> Lokasi</td><td><strong>${escapeHtml(r.nama_lokasi || '-')}</strong></td></tr>
                        <tr><td><i class="fa fa-calendar"></i> Tanggal</td><td><strong>${tglKejadian}</strong></td></tr>
                        <tr><td><i class="fa fa-list"></i> Kategori</td><td><strong>${escapeHtml(kategori)}</strong></td></tr>
                        <tr><td><i class="fa fa-road"></i> Jenis Jalan</td><td><strong>${escapeHtml(jenisJalan)}</strong></td></tr>
                        <tr><td><i class="fa fa-info-circle"></i> Penyebab</td><td><strong>${escapeHtml(penyebab)}</strong></td></tr>
                        <tr><td><i class="fa fa-flag"></i> Status</td><td><strong style="color:${stateColor};">${stateLabel}</strong></td></tr>
                    </table>
                </div>
                <div class="petapantau-popup-footer">
                    <button class="petapantau-btn-detail" style="background:#5C4000;" id="btn-detail-lalin-${r.id}">
                        <i class="fa fa-external-link"></i> Lihat Detail
                    </button>
                </div>
            </div>
        `, { maxWidth: 300, className: 'petapantau-leaflet-popup' });

        marker.on('popupopen', () => {
            // Lazy-load foto
            const fotoWrap = document.getElementById(`lalin-foto-wrap-${r.id}`);
            if (fotoWrap) {
                const img = document.createElement('img');
                img.className = 'petapantau-popup-foto-img';
                img.alt = 'Foto Lalin';
                const spinner = fotoWrap.querySelector('.petapantau-popup-foto-spinner');
                img.onload = () => {
                    if (img.naturalWidth > 1) {
                        fotoWrap.appendChild(img);
                        img.style.display = 'block';
                        if (spinner) spinner.style.display = 'none';
                    } else {
                        fotoWrap.style.display = 'none';
                    }
                };
                img.onerror = () => { fotoWrap.style.display = 'none'; };
                img.src = `/web/image/petapantau.lalu_lintas/${r.id}/foto`;
            }
            // Bind tombol detail
            setTimeout(() => {
                const btn = document.getElementById(`btn-detail-lalin-${r.id}`);
                if (btn) btn.addEventListener('click', () => ctx.action.doAction({
                    type: 'ir.actions.act_window',
                    res_model: 'petapantau.lalu_lintas',
                    res_id: r.id,
                    views: [[false, 'form']],
                    target: 'current',
                }));
            }, 0);
        });

        ctx.markerLayerGroup.addLayer(marker);
    });
}

// ════════════════════════════════════════════════════════════════════════════
// LEVEL 1 — KABUPATEN
// ════════════════════════════════════════════════════════════════════════════
export async function loadModeLalin(ctx) {
    const ver = ctx._modeVersion;
    addLalinLegend(ctx);
    ctx.currentLevel = 'kabupaten';

    const filters    = _getActiveFilters(ctx);
    const baseDomain = filters.kabupatenId ? [['kabupaten_id', '=', filters.kabupatenId]] : [];

    try {
        const kabDomain = filters.kabupatenId ? [['id', '=', filters.kabupatenId]] : [];
        const [groups, records] = await Promise.all([
            ctx.orm.call(
                'petapantau.lalu_lintas',
                'read_group',
                [_buildDomain(filters, baseDomain), ['kabupaten_id'], ['kabupaten_id']],
                { lazy: false }
            ),
            ctx.orm.searchRead(
                'petapantau.kabupaten',
                kabDomain,
                ['id', 'code', 'name', 'type', 'kecamatan_ids', 'geometry'],
            ),
        ]);
        const kasusMap = _buildKasusMap(groups, 'kabupaten_id');

        const features = records
            .filter(r => r.geometry)
            .map(r => {
                try {
                    const jumlah = kasusMap[r.id] || 0;
                    return {
                        type: 'Feature',
                        geometry: JSON.parse(r.geometry),
                        properties: {
                            id: r.id, code: r.code, name: r.name, type: r.type,
                            jumlah_kecamatan: r.kecamatan_ids ? r.kecamatan_ids.length : 0,
                            jumlah_kasus: jumlah,
                            color: getLalinColor(jumlah),
                        }
                    };
                } catch (e) {
                    console.warn(`Gagal parse geometry kabupaten: ${r.name}`, e);
                    return null;
                }
            })
            .filter(Boolean);

        if (!features.length) return;

        const geoLayer = L.geoJSON({ type: 'FeatureCollection', features }, {
            style: f => ({ color: '#555', weight: 1.5, opacity: 1, fillColor: f.properties.color, fillOpacity: 0.45 }),
            onEachFeature: (feature, layer) => {
                const props = feature.properties;

                layer.on('add', () => {
                    const bounds = layer.getBounds();
                    const label = L.marker(bounds.getCenter(), {
                        icon: L.divIcon({ className: 'kabupaten-label', html: `<span>${escapeHtml(props.name)}</span>`, iconSize: null }),
                        interactive: false, zIndexOffset: -100,
                    });
                    label._polygonBounds = bounds;
                    ctx.kabupatenLabelGroup.addLayer(label);
                });

                layer.on('mouseover', () => { layer.setStyle({ weight: 2.5, fillOpacity: 0.65 }); layer.bringToFront(); });
                layer.on('mouseout',  () => { layer.setStyle({ weight: 1.5, fillOpacity: 0.45 }); });
                layer.on('click',     e  => _showLalinKabupatenPopup(ctx, e, props, layer, filters));
            }
        });

        if (ctx._modeVersion !== ver) return;
        ctx.kabupatenLayerGroup.addLayer(geoLayer);
        ctx._fitBoundsZoomedIn(geoLayer.getBounds());
        renderKabupatenSummaryMarkers(ctx, geoLayer, filters, 'jumlah_kasus',
            `<i class="fa fa-car"></i> Peta Lalu Lintas`,
            'fa-map-marker', drillDownLalinKecamatan);
    } catch (error) {
        console.error('Gagal memuat data lalu lintas:', error);
    }
    if (ctx._modeVersion !== ver) return;
    await initLokasiOverlay(ctx);
}

// ── Popup Kabupaten ──────────────────────────────────────────────────────────
function _showLalinKabupatenPopup(ctx, e, props, layer, filters) {
    const tipeLabel  = props.type === 'KOTA' ? 'Kota' : 'Kabupaten';
    const kasusLabel = props.jumlah_kasus > 0
        ? `<strong style="color:${props.color};">${props.jumlah_kasus.toLocaleString('id-ID')} Kejadian</strong>`
        : `<strong style="color:#1D1A15;">Tidak Ada Kejadian</strong>`;

    const popup = L.popup({ maxWidth: 280, className: 'petapantau-leaflet-popup' })
        .setLatLng(e.latlng)
        .setContent(`
            <div class="petapantau-popup">
                <div class="petapantau-popup-header" style="background:#5C4000;">
                    <i class="fa fa-car"></i>
                    <strong>${escapeHtml(tipeLabel)} ${escapeHtml(props.name)}</strong>
                </div>
                <div class="petapantau-popup-body">
                    <table>
                        <tr><td><i class="fa fa-barcode"></i> Kode</td><td><strong>${escapeHtml(props.code)}</strong></td></tr>
                        <tr><td><i class="fa fa-calendar"></i> Periode</td><td><strong>${escapeHtml(_periodeLabel(filters))}</strong></td></tr>
                        <tr><td><i class="fa fa-list"></i> Kecamatan</td><td><strong>${props.jumlah_kecamatan} Kecamatan</strong></td></tr>
                        <tr><td><i class="fa fa-car" style="color:#8C6A3A;"></i> Kejadian</td><td>${kasusLabel}</td></tr>
                    </table>
                </div>
                <div class="petapantau-popup-footer">
                    <button class="petapantau-btn-detail" style="background:#5C4000;" id="btn-lalin-kec-${props.id}">
                        <i class="fa fa-search-plus"></i> Lihat Detail Kecamatan
                    </button>
                </div>
            </div>
        `);

    popup.once('add', () => {
        setTimeout(() => {
            const btn = document.getElementById(`btn-lalin-kec-${props.id}`);
            if (btn) {
                btn.addEventListener('click', () => {
                    ctx.map.closePopup();
                    ctx._updateBreadcrumb(`<i class="fa fa-car"></i> Peta Lalu Lintas`);
                    ctx._appendBreadcrumb(`<i class="fa fa-map-marker"></i> ${escapeHtml(tipeLabel)} ${escapeHtml(props.name)}`);
                    drillDownLalinKecamatan(ctx, props, layer, filters);
                });
            }
        }, 0);
    });

    popup.openOn(ctx.map);
}

// ════════════════════════════════════════════════════════════════════════════
// LEVEL 2 — KECAMATAN
// ════════════════════════════════════════════════════════════════════════════
export async function drillDownLalinKecamatan(ctx, kabProps, kabLayer, filters) {
    ctx.currentLevel = 'kecamatan';
    ctx.kabupatenLayerGroup.clearLayers();
    ctx.kabupatenLabelGroup.clearLayers();
    ctx.kecamatanLayerGroup.clearLayers();
    ctx.kecamatanLabelGroup.clearLayers();

    ctx._fitBoundsZoomedIn(kabLayer.getBounds(), { padding: [40, 40] });

    try {
        const domain = _buildDomain(filters, [['kabupaten_id', '=', kabProps.id]]);
        const [groups, records] = await Promise.all([
            ctx.orm.call(
                'petapantau.lalu_lintas',
                'read_group',
                [domain, ['kecamatan_id'], ['kecamatan_id']],
                { lazy: false }
            ),
            ctx.orm.searchRead(
                'petapantau.kecamatan',
                [['kabupaten_id', '=', kabProps.id]],
                ['id', 'code', 'name', 'desa_ids', 'geometry'],
            ),
        ]);
        const kasusMap = _buildKasusMap(groups, 'kecamatan_id');

        const features = records
            .filter(r => r.geometry)
            .map(r => {
                try {
                    const jumlah = kasusMap[r.id] || 0;
                    return {
                        type: 'Feature',
                        geometry: JSON.parse(r.geometry),
                        properties: {
                            id: r.id, code: r.code, name: r.name,
                            jumlah_desa: r.desa_ids ? r.desa_ids.length : 0,
                            jumlah_kasus: jumlah,
                            color: getLalinColor(jumlah),
                        }
                    };
                } catch (e) {
                    console.warn(`Gagal parse geometry kecamatan: ${r.name}`, e);
                    return null;
                }
            })
            .filter(Boolean);

        if (!features.length) {
            await loadModeLalin(ctx);
            return;
        }

        const geoLayer = L.geoJSON({ type: 'FeatureCollection', features }, {
            style: f => ({ color: '#555', weight: 1.5, opacity: 1, fillColor: f.properties.color, fillOpacity: 0.45 }),
            onEachFeature: (feature, layer) => {
                const props = feature.properties;

                layer.on('add', () => {
                    const bounds = layer.getBounds();
                    const label = L.marker(bounds.getCenter(), {
                        icon: L.divIcon({ className: 'kabupaten-label', html: `<span>${escapeHtml(props.name)}</span>`, iconSize: null }),
                        interactive: false, zIndexOffset: -100,
                    });
                    label._polygonBounds = bounds;
                    ctx.kecamatanLabelGroup.addLayer(label);
                });

                layer.on('mouseover', () => { layer.setStyle({ weight: 2.5, fillOpacity: 0.65 }); layer.bringToFront(); });
                layer.on('mouseout',  () => { layer.setStyle({ weight: 1.5, fillOpacity: 0.45 }); });
                layer.on('click',     e  => _showLalinKecamatanPopup(ctx, e, props, layer, filters, kabProps, kabLayer));
            }
        });

        ctx.kecamatanLayerGroup.addLayer(geoLayer);
        renderSummaryMarkers(ctx, geoLayer, 'jumlah_kasus', (props, polygonLayer) => {
            ctx._appendBreadcrumb(`<i class="fa fa-map"></i> Kec. ${escapeHtml(props.name)}`);
            drillDownLalinKelurahan(ctx, props, polygonLayer, filters, kabProps, kabLayer);
        });
        _addLalinBackButton(ctx, 'kabupaten', { kabProps, kabLayer, filters });

        ctx.drillKabupatenId = kabProps.id;
        ctx.drillKecamatanId = null;
        if (ctx.filterKabupaten?.el) ctx.filterKabupaten.el.value = String(kabProps.id);
        ctx._updateFilterSummary(ctx.currentMode);
        ctx._updateKpiCards(ctx.currentMode);
        ctx._updateCharts(ctx.currentMode);
        updateLokasiOverlayMarkers(ctx);
    } catch (error) {
        console.error('Gagal memuat data kecamatan lalu lintas:', error);
    }
}

// ── Popup Kecamatan ──────────────────────────────────────────────────────────
function _showLalinKecamatanPopup(ctx, e, props, layer, filters, kabProps, kabLayer) {
    const kasusLabel = props.jumlah_kasus > 0
        ? `<strong style="color:${props.color};">${props.jumlah_kasus.toLocaleString('id-ID')} Kejadian</strong>`
        : `<strong style="color:#1D1A15;">Tidak Ada Kejadian</strong>`;

    const popup = L.popup({ maxWidth: 280, className: 'petapantau-leaflet-popup' })
        .setLatLng(e.latlng)
        .setContent(`
            <div class="petapantau-popup">
                <div class="petapantau-popup-header" style="background:#5C4000;">
                    <i class="fa fa-map"></i>
                    <strong>Kec. ${escapeHtml(props.name)}</strong>
                </div>
                <div class="petapantau-popup-body">
                    <table>
                        <tr><td><i class="fa fa-barcode"></i> Kode</td><td><strong>${escapeHtml(props.code)}</strong></td></tr>
                        <tr><td><i class="fa fa-calendar"></i> Periode</td><td><strong>${escapeHtml(_periodeLabel(filters))}</strong></td></tr>
                        <tr><td><i class="fa fa-home"></i> Desa/Kel.</td><td><strong>${props.jumlah_desa} Desa/Kelurahan</strong></td></tr>
                        <tr><td><i class="fa fa-car" style="color:#8C6A3A;"></i> Kejadian</td><td>${kasusLabel}</td></tr>
                    </table>
                </div>
                <div class="petapantau-popup-footer">
                    <button class="petapantau-btn-detail" style="background:#5C4000;" id="btn-lalin-desa-${props.id}">
                        <i class="fa fa-search-plus"></i> Lihat Detail Desa/Kelurahan
                    </button>
                </div>
            </div>
        `);

    popup.once('add', () => {
        setTimeout(() => {
            const btn = document.getElementById(`btn-lalin-desa-${props.id}`);
            if (btn) {
                btn.addEventListener('click', () => {
                    ctx.map.closePopup();
                    ctx._appendBreadcrumb(`<i class="fa fa-map"></i> Kec. ${escapeHtml(props.name)}`);
                    drillDownLalinKelurahan(ctx, props, layer, filters, kabProps, kabLayer);
                });
            }
        }, 0);
    });

    popup.openOn(ctx.map);
}

// ════════════════════════════════════════════════════════════════════════════
// LEVEL 3 — DESA/KELURAHAN
// ════════════════════════════════════════════════════════════════════════════
export async function drillDownLalinKelurahan(ctx, kecProps, kecLayer, filters, kabProps, kabLayer) {
    ctx.currentLevel = 'desa';
    ctx.kecamatanLayerGroup.clearLayers();
    ctx.kecamatanLabelGroup.clearLayers();
    ctx.desaLayerGroup.clearLayers();
    ctx.desaLabelGroup.clearLayers();

    ctx.map.fitBounds(kecLayer.getBounds(), { padding: [40, 40] });

    try {
        const domain = _buildDomain(filters, [['kecamatan_id', '=', kecProps.id]]);
        const [groups, records] = await Promise.all([
            ctx.orm.call(
                'petapantau.lalu_lintas',
                'read_group',
                [domain, ['desa_id'], ['desa_id']],
                { lazy: false }
            ),
            ctx.orm.searchRead(
                'petapantau.desa',
                [['kecamatan_id', '=', kecProps.id]],
                ['id', 'code', 'name', 'type', 'geometry'],
            ),
        ]);
        const kasusMap = _buildKasusMap(groups, 'desa_id');

        const features = records
            .filter(r => r.geometry)
            .map(r => {
                try {
                    const jumlah = kasusMap[r.id] || 0;
                    return {
                        type: 'Feature',
                        geometry: JSON.parse(r.geometry),
                        properties: {
                            id: r.id, code: r.code, name: r.name, type: r.type,
                            jumlah_kasus: jumlah,
                            color: getLalinColor(jumlah),
                        }
                    };
                } catch (e) {
                    console.warn(`Gagal parse geometry desa: ${r.name}`, e);
                    return null;
                }
            })
            .filter(Boolean);

        if (!features.length) {
            drillDownLalinKecamatan(ctx, kabProps, kabLayer, filters);
            return;
        }

        const geoLayer = L.geoJSON({ type: 'FeatureCollection', features }, {
            style: f => ({ color: '#555', weight: 1.5, opacity: 1, fillColor: f.properties.color, fillOpacity: 0.45 }),
            onEachFeature: (feature, layer) => {
                const props = feature.properties;

                layer.on('add', () => {
                    const bounds = layer.getBounds();
                    const label = L.marker(bounds.getCenter(), {
                        icon: L.divIcon({ className: 'kabupaten-label', html: `<span>${escapeHtml(props.name)}</span>`, iconSize: null }),
                        interactive: false, zIndexOffset: -100,
                    });
                    label._polygonBounds = bounds;
                    ctx.desaLabelGroup.addLayer(label);
                });

                layer.on('mouseover', () => { layer.setStyle({ weight: 2.5, fillOpacity: 0.65 }); layer.bringToFront(); });
                layer.on('mouseout',  () => { layer.setStyle({ weight: 1.5, fillOpacity: 0.45 }); });
                layer.on('click',     e  => _showLalinDesaPopup(ctx, e, props, filters));
            }
        });

        ctx.desaLayerGroup.addLayer(geoLayer);
        await _loadLalinMarkers(ctx, _buildDomain(filters, [['kecamatan_id', '=', kecProps.id]]));
        _addLalinBackButton(ctx, 'kecamatan', { kecProps, kecLayer, filters, kabProps, kabLayer });

        ctx.drillKecamatanId = kecProps.id;
        ctx._updateKpiCards(ctx.currentMode);
        ctx._updateCharts(ctx.currentMode);
        updateLokasiOverlayMarkers(ctx);
    } catch (error) {
        console.error('Gagal memuat data desa lalu lintas:', error);
    }
}

// ── Popup Desa ───────────────────────────────────────────────────────────────
function _showLalinDesaPopup(ctx, e, props, filters) {
    const tipeLabel  = props.type === 'KELURAHAN' ? 'Kelurahan' : 'Desa';
    const kasusLabel = props.jumlah_kasus > 0
        ? `<strong style="color:${props.color};">${props.jumlah_kasus.toLocaleString('id-ID')} Kejadian</strong>`
        : `<strong style="color:#1D1A15;">Tidak Ada Kejadian</strong>`;

    L.popup({ maxWidth: 280, className: 'petapantau-leaflet-popup' })
        .setLatLng(e.latlng)
        .setContent(`
            <div class="petapantau-popup">
                <div class="petapantau-popup-header" style="background:#5C4000;">
                    <i class="fa fa-home"></i>
                    <strong>${escapeHtml(tipeLabel)} ${escapeHtml(props.name)}</strong>
                </div>
                <div class="petapantau-popup-body">
                    <table>
                        <tr><td><i class="fa fa-barcode"></i> Kode</td><td><strong>${escapeHtml(props.code)}</strong></td></tr>
                        <tr><td><i class="fa fa-tag"></i> Tipe</td><td><strong>${escapeHtml(tipeLabel)}</strong></td></tr>
                        <tr><td><i class="fa fa-calendar"></i> Periode</td><td><strong>${escapeHtml(_periodeLabel(filters))}</strong></td></tr>
                        <tr><td><i class="fa fa-car" style="color:#8C6A3A;"></i> Kejadian</td><td>${kasusLabel}</td></tr>
                    </table>
                </div>
            </div>
        `)
        .openOn(ctx.map);
}

// ── Back Button ──────────────────────────────────────────────────────────────
function _addLalinBackButton(ctx, targetLevel, backCtx) {
    if (ctx.backButton) { ctx.backButton.remove(); ctx.backButton = null; }

    const labelMap = {
        kabupaten: 'Kembali ke Peta Kabupaten',
        kecamatan: 'Kembali ke Peta Kecamatan',
    };

    const BackControl = L.Control.extend({
        onAdd: () => {
            const btn = L.DomUtil.create('button', 'petapantau-btn-back');
            btn.innerHTML = `<i class="fa fa-arrow-left"></i> ${labelMap[targetLevel] || 'Kembali'}`;
            L.DomEvent.on(btn, 'click', async (ev) => {
                L.DomEvent.stopPropagation(ev);
                ctx.map.closePopup();
                if (ctx.backButton) { ctx.backButton.remove(); ctx.backButton = null; }

                if (targetLevel === 'kabupaten') {
                    ctx.kecamatanLayerGroup.clearLayers();
                    ctx.kecamatanLabelGroup.clearLayers();
                    ctx.drillKabupatenId = null;
                    ctx.drillKecamatanId = null;
                    if (ctx.filterKabupaten?.el) ctx.filterKabupaten.el.value = '';
                    ctx._updateBreadcrumb(`<i class="fa fa-car"></i> Peta Lalu Lintas`);
                    ctx._updateFilterSummary(ctx.currentMode);
                    await loadModeLalin(ctx);
                    ctx._updateKpiCards(ctx.currentMode);
                    ctx._updateCharts(ctx.currentMode);
                } else if (targetLevel === 'kecamatan' && backCtx) {
                    ctx.desaLayerGroup.clearLayers();
                    ctx.desaLabelGroup.clearLayers();
                    ctx.drillKecamatanId = null;
                    const items = ctx.breadcrumbRef.el.querySelectorAll('.petapantau-breadcrumb-item');
                    if (items.length > 1) {
                        items[items.length - 1].previousSibling?.remove();
                        items[items.length - 1].remove();
                    }
                    await drillDownLalinKecamatan(ctx, backCtx.kabProps, backCtx.kabLayer, backCtx.filters);
                }
            });
            return btn;
        },
        onRemove: () => {}
    });

    ctx.backButton = new BackControl({ position: 'topleft' });
    ctx.backButton.addTo(ctx.map);
}

// Dipakai untuk memulihkan posisi dashboard (dashboard_state.js)
export { _getActiveFilters as getLalinFilters };
