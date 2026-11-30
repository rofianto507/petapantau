"""Titik lapisan peta (patroli dan kriminalitas) untuk pengelola peta tematik yang tidak berhak
membaca data aslinya: Subdit Binmas (Pembinaan Pendidikan) dan Subdit Pamobvit (Pariwisata).

HAK AKSES MEREKA TIDAK DITAMBAH. Data dibaca dengan sudo di sini saja dan hanya mengembalikan posisi,
jenis kejadian, dan waktu (patroli: posisi dan waktu). Tidak pernah id, No. LP, korban, uraian,
personel, atau catatan. Peran lain membaca langsung dengan hak aksesnya sendiri, jadi ditolak di sini.
Karena melewati record rule, setiap tambahan kolom atau peran harus diputuskan pemilik sistem.
"""
from datetime import datetime, time, timedelta

from odoo import api, fields, models
from odoo.exceptions import AccessError

GRUP_BERHAK = ('petapantau.group_subdit_binmas', 'petapantau.group_subdit_pamobvit')
BATAS_TITIK = {'patroli': 3000, 'titik': 3000, 'heat': 20000}    # sama dengan batas di browser
WIB = timedelta(hours=7)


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


class LapisanPeta(models.AbstractModel):
    _name = 'petapantau.lapisan_peta'
    _description = 'Lapisan Peta Tematik (akses ringkas)'

    @api.model
    def get_lapisan(self, filters=None):
        """Domain disusun di server; dari pengguna hanya diterima tanggal dan id wilayah/Polres.

        Model abstrak tidak punya hak akses (ACL), sehingga pemeriksaan grup di bawah adalah
        SATU-SATUNYA pagar: jangan dipindahkan atau dilonggarkan.
        """
        if not any(self.env.user.has_group(grup) for grup in GRUP_BERHAK):
            raise AccessError('Lapisan ini khusus Subdit Binmas dan Subdit Pamobvit.')
        filters = filters or {}
        dari, sampai = _tanggal(filters.get('date_from')), _tanggal(filters.get('date_to'))
        minta = [nama for nama in BATAS_TITIK if nama in (filters.get('lapisan') or [])]

        def periode(field):
            domain = [('latitude', '!=', 0), ('longitude', '!=', 0)]
            if dari:
                domain.append((field, '>=', datetime.combine(dari, time()) - WIB))
            if sampai:
                domain.append((field, '<=', datetime.combine(sampai, time(23, 59, 59)) - WIB))
            return domain

        krim = periode('tanggal_kejadian')
        if _int(filters.get('polres_id')):
            krim.append(('polres_id', '=', _int(filters['polres_id'])))
        for kunci in ('kecamatan_id', 'kabupaten_id'):
            if _int(filters.get(kunci)):
                krim.append((kunci, '=', _int(filters[kunci])))
                break
        patroli = periode('tanggal')
        if _int(filters.get('polres_id')):
            patroli.append(('patroli_id.polres_id', '=', _int(filters['polres_id'])))

        hasil = {}
        for nama in minta:
            if nama == 'patroli':
                model, domain, waktu, kolom = 'petapantau.lokasi_patroli', patroli, 'tanggal', []
            else:
                model, domain, waktu = 'petapantau.kriminalitas', krim, 'tanggal_kejadian'
                kolom = ['kategori_id', 'sub_kategori_id'] if nama == 'titik' else []
            Model = self.env[model].sudo()
            rows = Model.search_read(domain, ['latitude', 'longitude', waktu] + kolom,
                                     limit=BATAS_TITIK[nama], order=waktu + ' desc')
            records = []
            for row in rows:
                item = {'latitude': row['latitude'], 'longitude': row['longitude']}
                if nama != 'heat':    # heatmap cukup posisi
                    item[waktu] = fields.Datetime.to_string(row[waktu]) if row[waktu] else False
                if nama == 'titik':
                    jenis = row['sub_kategori_id'] or row['kategori_id']
                    item['jenis'] = jenis[1] if jenis else ''
                records.append(item)
            hasil[nama] = {'total': Model.search_count(domain), 'records': records}
        return hasil
