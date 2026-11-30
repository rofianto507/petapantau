"""Data dashboard Pariwisata, termasuk rekap "kejadian di sekitar" destinasi.

REKAP SEKITAR dihitung server dengan sudo (keputusan: pilihan A) agar lengkap dan sama untuk
semua peran yang boleh membuka destinasinya. Karena melewati record rule, yang dikembalikan HANYA:
jumlah, nama kategori, rentang jam, jumlah titik patroli dan tanggal terakhirnya, serta nama dan
jarak kantor polisi / rumah sakit terdekat. TIDAK PERNAH id, kode, No. LP, alamat, koordinat, atau
teks apa pun dari kejadian. Rekap hanya untuk destinasi yang boleh dibaca pengguna.
"""
import json
from collections import Counter
from datetime import date, datetime, time, timedelta

from shapely.affinity import scale
from shapely.geometry import Point, mapping
from shapely.prepared import prep

from odoo import models, fields, api

from .konflik_geo import AreaError, METER_PER_DEGREE_LAT, METER_PER_DEGREE_LNG, parse_area, to_meter

WIB = timedelta(hours=7)
PERIODE_BAWAAN_HARI = 90
MAKS_KATEGORI = 5
MAKS_BARIS = 20000
IKON_POLISI = ('fa-shield',)
IKON_RS = ('fa-hospital-o',)
SUMBER_KEJADIAN = {
    'kriminalitas': 'petapantau.kriminalitas',
    'lalu_lintas': 'petapantau.lalu_lintas',
    'bencana': 'petapantau.bencana',
}


def _ke_derajat(geometry):
    return scale(geometry, xfact=1 / METER_PER_DEGREE_LNG, yfact=1 / METER_PER_DEGREE_LAT, origin=(0, 0))


def _int(value):
    try:
        return int(value) or False
    except (TypeError, ValueError):
        return False


def _tanggal(value):
    try:
        return fields.Date.to_date(value) if value else False
    except (TypeError, ValueError):
        return False


class DestinasiDashboard(models.Model):
    _inherit = 'petapantau.destinasi_wisata'

    # ── Zona sekitar destinasi (satuan meter) ────────────────────────────────
    def _zona(self):
        """(bentuk inti, zona = inti + radius). None bila lokasinya tidak terbaca."""
        self.ensure_one()
        if self.area_geojson:
            try:
                inti = parse_area(self.area_geojson)
            except AreaError:
                return None
        elif self.posisi_lat and self.posisi_lng:
            inti = to_meter(Point(self.posisi_lng, self.posisi_lat))
        else:
            return None
        return inti, inti.buffer(self.radius_m, quad_segs=12)

    @api.model
    def _titik_dalam(self, model, zona, domain, kolom):
        """Record (sudo) yang koordinatnya berada di dalam zona."""
        batas = _ke_derajat(zona).bounds
        domain = domain + [
            ('longitude', '>=', batas[0]), ('latitude', '>=', batas[1]),
            ('longitude', '<=', batas[2]), ('latitude', '<=', batas[3]),
        ]
        rows = self.env[model].sudo().search_read(domain, ['latitude', 'longitude'] + kolom, limit=MAKS_BARIS)
        siap = prep(zona)
        return [r for r in rows if siap.intersects(to_meter(Point(r['longitude'], r['latitude'])))]

    @api.model
    def _domain_periode(self, field, dari, sampai):
        return [(field, '>=', datetime.combine(dari, time()) - WIB),
                (field, '<=', datetime.combine(sampai, time(23, 59, 59)) - WIB)]

    @api.model
    def _fasilitas(self):
        """Kantor polisi dan rumah sakit aktif beserta posisinya (satuan meter)."""
        hasil = {}
        Lokasi = self.env['petapantau.lokasi_penting'].sudo()
        for kunci, ikon in (('polisi', IKON_POLISI), ('rumah_sakit', IKON_RS)):
            records = Lokasi.search([('kategori_id.icon', 'in', ikon), ('state', '=', 'AKTIF'),
                                     ('latitude', '!=', 0), ('longitude', '!=', 0)])
            hasil[kunci] = [(r.nama_lokasi, to_meter(Point(r.longitude, r.latitude))) for r in records]
        return hasil

    def _rekap_sekitar(self, zona_inti, zona, dari, sampai, fasilitas):
        """Rekap satu destinasi. Mengembalikan (data aman, kumpulan id untuk total unik)."""
        data, unik = {}, {}
        for kunci, model in SUMBER_KEJADIAN.items():
            rows = self._titik_dalam(model, zona, self._domain_periode('tanggal_kejadian', dari, sampai),
                                     ['kategori_id', 'tanggal_kejadian'])
            kategori = Counter(r['kategori_id'][1] if r['kategori_id'] else '(tidak diisi)' for r in rows)
            item = {'jumlah': len(rows),
                    'kategori': [{'nama': n, 'jumlah': j} for n, j in kategori.most_common(MAKS_KATEGORI)]}
            if kunci == 'kriminalitas':
                jam = Counter((r['tanggal_kejadian'] + WIB).hour // 4 for r in rows if r['tanggal_kejadian'])
                item['jam'] = [{'jam': '%02d-%02d' % (i * 4, i * 4 + 4), 'jumlah': jam.get(i, 0)}
                               for i in range(6)]
            data[kunci] = item
            unik[kunci] = {r['id'] for r in rows}

        titik = self._titik_dalam('petapantau.lokasi_patroli', zona,
                                  self._domain_periode('tanggal', dari, sampai), ['tanggal'])
        terakhir = max((r['tanggal'] for r in titik if r['tanggal']), default=None)
        data['patroli'] = {'titik': len(titik),
                           'terakhir': fields.Date.to_string(terakhir + WIB) if terakhir else ''}
        unik['patroli'] = {r['id'] for r in titik}

        data['fasilitas'] = {}
        for kunci, daftar in fasilitas.items():
            if daftar:
                nama, posisi = min(daftar, key=lambda f: zona_inti.distance(f[1]))
                data['fasilitas'][kunci] = {'nama': nama, 'jarak_m': int(round(zona_inti.distance(posisi)))}
        return data, unik

    @api.model
    def get_dashboard_data(self, filters=None):
        self.check_access('read')
        filters = filters or {}
        today = fields.Date.context_today(self)
        dari = _tanggal(filters.get('date_from')) or today - timedelta(days=PERIODE_BAWAAN_HARI)
        sampai = _tanggal(filters.get('date_to')) or today

        domain = []
        if _int(filters.get('jenis_id')):
            domain.append(('jenis_id', '=', _int(filters['jenis_id'])))
        if _int(filters.get('polres_id')):
            domain.append(('pj_polres_id', '=', _int(filters['polres_id'])))
        destinasi = self.search(domain)

        Agenda = self.env['petapantau.agenda_wisata']
        agendas = Agenda.search([], order='tanggal_mulai, id')
        mendatang = agendas.filtered(lambda a: a.tanggal_selesai >= today)
        pilihan = _int(filters.get('agenda_id'))
        agenda = agendas.filtered(lambda a: a.id == pilihan) if pilihan else mendatang[:1]

        Lembar = self.env['petapantau.kesiapan_wisata']
        lembar = {x.destinasi_id.id: x for x in Lembar.search(
            [('agenda_id', '=', agenda.id), ('destinasi_id', 'in', destinasi.ids)])} if agenda else {}

        # Baris wilayah dibaca sudo hanya untuk destinasi yang lolos record rule
        wilayah = {}
        for line in self.env['petapantau.destinasi_wilayah'].sudo().search(
                [('destinasi_id', 'in', destinasi.ids)]):
            wilayah.setdefault(line.destinasi_id.id, []).append({
                'desa_id': line.desa_id.id, 'kecamatan_id': line.kecamatan_id.id,
                'kabupaten_id': line.kabupaten_id.id, 'desa': line.nama_desa,
                'kecamatan': line.nama_kecamatan, 'kabupaten': line.nama_kabupaten,
            })

        status_filter = filters.get('kesiapan') or ''
        fasilitas = self._fasilitas()
        items, unik = [], {}
        for rec in destinasi:
            sheet = lembar.get(rec.id)
            status = sheet.status if sheet else ('TIDAK_TERLIBAT' if agenda else 'TANPA_AGENDA')
            if status_filter and status != status_filter:
                continue
            zona = rec._zona()
            rekap, ids = self._rekap_sekitar(zona[0], zona[1], dari, sampai, fasilitas) if zona else (None, {})
            for kunci, nilai in ids.items():
                unik.setdefault(kunci, {})[rec.id] = nilai
            items.append({
                'id': rec.id,
                'code': rec.code,
                'name': rec.name,
                'jenis': rec.jenis_id.name,
                'penanggung_jawab': rec.pj_label,
                'bentuk': rec.bentuk,
                'lat': rec.posisi_lat,
                'lng': rec.posisi_lng,
                'radius_m': rec.radius_m,
                'area': rec.area_geojson or '',
                'zona': json.dumps(mapping(_ke_derajat(zona[1]))) if zona else '',
                'waktu_ramai': rec.waktu_ramai or '',
                'pos_pengamanan': rec.pos_pengamanan or '',
                'wilayah_ringkas': rec.wilayah_ringkas or '',
                'wilayah': wilayah.get(rec.id, []),
                'status': status,
                'progres': sheet.progres if sheet else 0,
                'butir_selesai': sheet.ringkasan if sheet else '',
                'kesiapan_id': sheet.id if sheet else False,
                'rekap': rekap,
            })

        # Satu kejadian yang dekat dengan dua destinasi dikirim sebagai nomor urut anonim,
        # agar total bisa dihitung unik di browser tanpa membuka id kejadian
        nomor = {}
        for item in items:
            kunci_unik = []
            for kunci, per_destinasi in unik.items():
                if kunci == 'patroli':
                    continue
                for record_id in per_destinasi.get(item['id'], ()):
                    kunci_unik.append(nomor.setdefault((kunci, record_id), len(nomor) + 1))
            item['kejadian_ref'] = sorted(kunci_unik)

        return {
            'items': items,
            'agenda': {
                'id': agenda.id, 'name': agenda.name,
                'mulai': fields.Date.to_string(agenda.tanggal_mulai),
                'selesai': fields.Date.to_string(agenda.tanggal_selesai),
            } if agenda else False,
            'kalender': self._kalender(agendas, destinasi, today),
            'agenda_30_hari': len(mendatang.filtered(lambda a: a.tanggal_mulai <= today + timedelta(days=30))),
            'periode': {'dari': fields.Date.to_string(dari), 'sampai': fields.Date.to_string(sampai)},
        }

    @api.model
    def _kalender(self, agendas, destinasi, today):
        """Agenda untuk kalender: mulai awal bulan berjalan, minimal 6 bulan, maksimal 12 bulan.

        Mengikuti filter jenis dan Polres, tidak mengikuti filter kesiapan (yang hanya berlaku untuk
        agenda terpilih). Lembar dibaca dengan hak akses pengguna.
        """
        awal = today.replace(day=1)

        def akhir_bulan(bulan_ke):
            indeks = awal.month - 1 + bulan_ke
            return date(awal.year + indeks // 12, indeks % 12 + 1, 1) - timedelta(days=1)

        berikut = agendas.filtered(lambda a: a.tanggal_selesai >= awal)
        terjauh = max(berikut.mapped('tanggal_selesai'), default=awal)
        akhir = next((akhir_bulan(n) for n in range(6, 13) if akhir_bulan(n) >= terjauh), akhir_bulan(12))
        berikut = berikut.filtered(lambda a: a.tanggal_mulai <= akhir)

        per_agenda = {}
        lembar = self.env['petapantau.kesiapan_wisata'].search(
            [('agenda_id', 'in', berikut.ids), ('destinasi_id', 'in', destinasi.ids)])
        for sheet in lembar:
            per_agenda.setdefault(sheet.agenda_id.id, []).append(
                {'destinasi_id': sheet.destinasi_id.id, 'siap': sheet.status == 'SIAP'})
        wilayah = {}
        for line in self.env['petapantau.destinasi_wilayah'].sudo().search(
                [('destinasi_id', 'in', lembar.destinasi_id.ids)]):
            wilayah.setdefault(line.destinasi_id.id, []).append(
                {'kabupaten_id': line.kabupaten_id.id, 'kecamatan_id': line.kecamatan_id.id})
        return {
            'dari': fields.Date.to_string(awal),
            'sampai': fields.Date.to_string(akhir),
            'hari_ini': fields.Date.to_string(today),
            'agenda': [{
                'id': a.id, 'name': a.name,
                'mulai': fields.Date.to_string(a.tanggal_mulai),
                'selesai': fields.Date.to_string(a.tanggal_selesai),
                'lembar': per_agenda.get(a.id, []),
            } for a in berikut],
            'wilayah': [{'destinasi_id': k, 'wilayah': v} for k, v in wilayah.items()],
        }

    @api.model
    def get_agenda_pilihan(self):
        """Pilihan filter agenda: yang belum lewat lebih dulu."""
        self.check_access('read')
        today = fields.Date.context_today(self)
        agendas = self.env['petapantau.agenda_wisata'].search([], order='tanggal_mulai desc, id desc', limit=40)
        urut = agendas.sorted(lambda a: (a.tanggal_selesai < today,
                                         a.tanggal_mulai.toordinal() * (1 if a.tanggal_selesai >= today else -1)))
        return [{'id': a.id, 'name': a.name, 'lewat': a.tanggal_selesai < today} for a in urut]
