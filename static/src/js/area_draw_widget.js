/** @odoo-module **/

/**
 * Widget field "area_draw": menggambar satu atau beberapa area poligon.
 * Nilai disimpan sebagai teks GeoJSON (Polygon / MultiPolygon).
 */

import { Component, onMounted, onWillUnmount, useEffect, useRef, useState } from "@odoo/owl";
import { loadJS } from "@web/core/assets";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { standardFieldProps } from "@web/views/fields/standard_field_props";

const EDITABLE_LIBRARY = "/petapantau/static/lib/leaflet/leaflet.editable.js";
const AREA_STYLE = { color: "#8A6410", weight: 2.5, fillColor: "#D4A537", fillOpacity: 0.3 };
const SELECTED_STYLE = { color: "#B00020", weight: 3.5, fillColor: "#B00020", fillOpacity: 0.25 };
const GUIDE_STYLE = { color: "#37474F", weight: 1, opacity: 0.7, fill: false, interactive: false };

export class AreaDrawWidget extends Component {
    static template = "petapantau.AreaDrawWidget";
    static props = { ...standardFieldProps };

    setup() {
        this.mapContainer = useRef("mapContainer");
        this.orm = useService("orm");
        this.state = useState({
            ready: false, drawing: false, parts: 0, selected: false,
            guide: false, loadingGuide: false, error: "",
        });
        this.map = null;
        this.areas = null;
        this.draft = null;
        this.selectedLayer = null;
        this.guideLayer = null;
        this.lastValue = undefined;   // nilai yang sedang tergambar, agar tidak digambar ulang

        onMounted(() => this._initMap());
        useEffect(
            () => { this._render(); },
            () => [this.value, this.props.readonly, this.state.ready]
        );
        onWillUnmount(() => {
            this.resizeObserver?.disconnect();
            if (this.map) {
                this.map.remove();
                this.map = null;
            }
        });
    }

    get value() {
        return this.props.record.data[this.props.name] || "";
    }

    async _initMap() {
        try {
            // Dimuat saat diperlukan: modul lain dapat mengganti global `L` setelah bundle aset
            if (!L.Editable) await loadJS(EDITABLE_LIBRARY);
        } catch (error) {
            console.error("Leaflet.Editable gagal dimuat", error);
            this.state.error = "Alat gambar gagal dimuat. Muat ulang halaman.";
        }
        if (!this.mapContainer.el) return;

        this.map = L.map(this.mapContainer.el, {
            editable: !!L.Editable,
            doubleClickZoom: false,
        }).setView([-7.8754, 110.4262], 10);
        L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
            attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>',
        }).addTo(this.map);
        this.areas = L.featureGroup().addTo(this.map);

        this.map.on("editable:drawing:commit", (e) => {
            if (e.layer !== this.draft) return;
            const layer = this.draft;
            this.draft = null;
            this.state.drawing = false;
            this._addPart(layer);
            layer.enableEdit();
            this._save();
        });
        this.map.on("editable:vertex:dragend editable:vertex:deleted editable:vertex:new editable:dragend", () => {
            if (!this.state.drawing) this._save();
        });

        this.resizeObserver = new ResizeObserver(() => this.map?.invalidateSize());
        this.resizeObserver.observe(this.mapContainer.el);
        this.state.ready = true;
    }

    _render() {
        if (!this.map || !this.state.ready) return;
        const value = this.value;
        const mode = `${this.props.readonly}|${value}`;
        if (mode === this.lastValue) return;
        this.lastValue = mode;

        this._stopDraft();
        this.areas.clearLayers();
        this.selectedLayer = null;
        this.state.selected = false;

        let polygons = [];
        try {
            const geojson = value ? JSON.parse(value) : null;
            if (geojson?.type === "Polygon") polygons = [geojson.coordinates];
            else if (geojson?.type === "MultiPolygon") polygons = geojson.coordinates;
        } catch (_) {
            this.state.error = "Data area tidak dapat dibaca.";
        }

        for (const rings of polygons) {
            // GeoJSON [lng, lat] dengan titik penutup -> Leaflet [lat, lng] tanpa titik penutup
            const latlngs = rings.map((ring) => ring.slice(0, -1).map(([lng, lat]) => [lat, lng]));
            const layer = L.polygon(latlngs, { ...AREA_STYLE });
            this._addPart(layer);
            if (!this.props.readonly && layer.enableEdit && this.map.editTools) layer.enableEdit();
        }
        this.state.parts = this.areas.getLayers().length;
        if (this.state.parts) {
            this.map.fitBounds(this.areas.getBounds(), { padding: [30, 30], maxZoom: 16, animate: false });
        }
    }

    _addPart(layer) {
        this.areas.addLayer(layer);
        layer.on("click", () => this._select(layer));
        this.state.parts = this.areas.getLayers().length;
    }

    _select(layer) {
        if (this.props.readonly || this.state.drawing) return;
        this.selectedLayer?.setStyle(AREA_STYLE);
        this.selectedLayer = this.selectedLayer === layer ? null : layer;
        this.selectedLayer?.setStyle(SELECTED_STYLE);
        this.state.selected = !!this.selectedLayer;
    }

    _serialize() {
        const polygons = [];
        for (const layer of this.areas.getLayers()) {
            const rings = layer.getLatLngs()
                .filter((ring) => ring.length >= 3)
                .map((ring) => {
                    const coords = ring.map((p) => [+p.lng.toFixed(6), +p.lat.toFixed(6)]);
                    coords.push([...coords[0]]);
                    return coords;
                });
            if (rings.length) polygons.push(rings);
        }
        if (!polygons.length) return false;
        return JSON.stringify(polygons.length === 1
            ? { type: "Polygon", coordinates: polygons[0] }
            : { type: "MultiPolygon", coordinates: polygons });
    }

    _save() {
        const value = this._serialize();
        this.lastValue = `${this.props.readonly}|${value || ""}`;
        this.state.parts = this.areas.getLayers().length;
        this.props.record.update({ [this.props.name]: value });
    }

    _stopDraft() {
        if (!this.draft) return;
        const layer = this.draft;
        this.draft = null;
        this.map.editTools.stopDrawing();
        layer.disableEdit();
        layer.remove();
        this.state.drawing = false;
    }

    // ── Tombol ───────────────────────────────────────────────────────────────
    onDraw() {
        if (!this.map?.editTools) return;
        this.state.error = "";
        if (this.selectedLayer) this._select(this.selectedLayer);
        this.state.drawing = true;
        this.draft = this.map.editTools.startPolygon(null, { ...AREA_STYLE });
    }

    onFinish() {
        const points = this.draft?.getLatLngs()[0]?.length || 0;
        if (points < 3) {
            this.state.error = "Area membutuhkan minimal 3 titik.";
            return;
        }
        this.state.error = "";
        this.map.editTools.commitDrawing();
    }

    onUndoPoint() {
        const editor = this.draft?.editor;
        if (editor && this.draft.getLatLngs()[0]?.length) editor.pop();
    }

    onCancel() {
        this.state.error = "";
        this._stopDraft();
    }

    onDeleteSelected() {
        if (!this.selectedLayer) return;
        this.selectedLayer.disableEdit?.();
        this.areas.removeLayer(this.selectedLayer);
        this.selectedLayer = null;
        this.state.selected = false;
        this._save();
    }

    onFit() {
        if (this.areas?.getLayers().length) this.map.fitBounds(this.areas.getBounds(), { padding: [30, 30] });
    }

    async onToggleGuide() {
        if (this.guideLayer) {
            if (this.map.hasLayer(this.guideLayer)) this.guideLayer.remove();
            else this.guideLayer.addTo(this.map);
            this.state.guide = this.map.hasLayer(this.guideLayer);
            return;
        }
        this.state.loadingGuide = true;
        try {
            const desas = await this.orm.searchRead("petapantau.desa", [["geometry", "!=", false]],
                ["name", "geometry"]);
            if (!this.map) return;
            const features = desas.map((d) => ({
                type: "Feature", geometry: JSON.parse(d.geometry), properties: { name: d.name },
            }));
            this.guideLayer = L.geoJSON(features, { style: GUIDE_STYLE, interactive: false }).addTo(this.map);
            this.guideLayer.bringToBack();
            this.state.guide = true;
        } catch (error) {
            console.error("Gagal memuat batas desa", error);
            this.state.error = "Batas desa gagal dimuat.";
        } finally {
            this.state.loadingGuide = false;
        }
    }
}

registry.category("fields").add("area_draw", {
    component: AreaDrawWidget,
    displayName: "Gambar Area",
    supportedTypes: ["text"],
});
