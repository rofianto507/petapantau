"""Pengumpul data REKAP untuk Analisis AI.

ATURAN PRIVASI (data ini dikirim ke layanan di luar server):
  * hanya angka rekap dan nama data master (wilayah, kategori, satuan);
  * TIDAK PERNAH nama orang, No. LP, alamat, koordinat, geometri, judul, atau teks bebas apa pun;
  * selalu memakai env pengguna (tanpa sudo) sehingga hak akses dan record rule tetap berlaku.
Tambahan field apa pun di sini harus lolos aturan di atas.

Pariwisata: nama destinasi adalah teks isian, jadi dikirim sebagai kode (DTW-01). Daftar padanannya
tetap di server dan dipakai untuk mengembalikan nama pada jawaban. Rekap "kejadian di sekitar" berasal
dari data dashboard Pariwisata (hanya angka, untuk destinasi yang boleh dibaca pengguna).

Pembinaan Pendidikan: nama sekolah/kampus juga teks isian, dikirim sebagai kode (SKL-01). Catatan
kegiatan tidak pernah ikut, dan tidak ada data pribadi pelajar.
"""
from collections import Counter
from datetime import datetime, time, timedelta

from dateutil.relativedelta import relativedelta

from odoo import api, fields, models
from odoo.exceptions import AccessError, UserError

WIB = timedelta(hours=7)
MAKS_BARIS = 15          # jumlah baris teratas per rincian
MAKS_DATA_WAKTU = 50000  # batas data untuk rincian bulan & jam
MAKS_DESTINASI = 40      # rincian per destinasi (yang paling perlu perhatian didahulukan)
MAKS_SEKOLAH = 40        # rincian per sekolah/kampus (yang paling perlu didatangi didahulukan)

PEMBINAAN_LABEL = {'BELUM': 'Belum Pernah', 'ULANG': 'Perlu Diulang', 'SUDAH': 'Sudah Dibina'}

KESIAPAN_LABEL = {
    'BELUM': 'Belum Disusun', 'SEBAGIAN': 'Sebagian', 'SIAP': 'Siap',
    'TIDAK_TERLIBAT': 'Tidak Terlibat', 'TANPA_AGENDA': 'Tanpa Agenda',
}
KESIAPAN_URUTAN = list(KESIAPAN_LABEL)

MODE_LABEL = {
    'umum': 'Peta Umum',
    'kriminal': 'Peta Kriminalitas',
    'bencana': 'Peta Bencana',
    'lalin': 'Peta Lalu Lintas',
    'patroli': 'Peta Patroli',
    'lokasi': 'Lokasi Penting',
    'konflik': 'Peta Potensi Konflik',
    'wisata': 'Peta Pariwisata',
    'pendidikan': 'Peta Pembinaan Pendidikan',
}


def _integer(value):
    try:
        return int(value) or False
    except (TypeError, ValueError):
        return False


def _tanggal(value):
    try:
        return fields.Date.to_date(value) if value else False
    except (TypeError, ValueError):
        return False


class AiData(models.AbstractModel):
    _name = 'petapantau.ai_data'
    _description = 'Data Rekap untuk Analisis AI'

    # ── Filter dari dashboard: hanya kunci yang dikenal, nilainya divalidasi ──
    @api.model
    def _bersihkan_konteks(self, konteks):
        konteks = konteks or {}
        mentah = konteks.get('filters') or {}
        tahun = str(mentah.get('tahun') or '')
        return {
            'mode': konteks.get('mode') if konteks.get('mode') in MODE_LABEL else 'umum',
            'kabupaten_id': _integer(konteks.get('kabupaten_id')),
            'kecamatan_id': _integer(konteks.get('kecamatan_id')),
            'tahun': tahun if tahun.isdigit() and len(tahun) == 4 else '',
            'date_from': _tanggal(mentah.get('date_from')),
            'date_to': _tanggal(mentah.get('date_to')),
            'polres_id': _integer(mentah.get('polres_id')),
            'kategori_id': _integer(mentah.get('kategori_id')),
            'sub_kategori_id': _integer(mentah.get('sub_kategori_id')),
            'jenis_lp': mentah.get('jenis_lp') if mentah.get('jenis_lp') in ('LP A', 'LP B') else '',
            'status': str(mentah.get('status') or '')[:20],
            'verifikasi': str(mentah.get('verifikasi') or '')[:20],
            'penanganan': str(mentah.get('penanganan') or '')[:20],
            'agenda_id': _integer(mentah.get('agenda_id')),
        }

    def _nama(self, model, record_id):
        if not record_id:
            return ''
        try:
            return self.env[model].browse(record_id).exists().name or ''
        except AccessError:
            return '(di luar akses)'

    # ── Pembantu domain & rekap ───────────────────────────────────────────────
    def _domain_waktu(self, k, field):
        domain = []
        if k['date_from']:
            domain.append((field, '>=', datetime.combine(k['date_from'], time()) - WIB))
        if k['date_to']:
            domain.append((field, '<=', datetime.combine(k['date_to'], time(23, 59, 59)) - WIB))
        return domain

    def _domain_wilayah(self, k, prefix=''):
        if k['kecamatan_id']:
            return [(prefix + 'kecamatan_id', '=', k['kecamatan_id'])]
        if k['kabupaten_id']:
            return [(prefix + 'kabupaten_id', '=', k['kabupaten_id'])]
        return []

    def _tingkat_wilayah(self, k):
        if k['kecamatan_id']:
            return 'desa_id', 'desa/kelurahan'
        if k['kabupaten_id']:
            return 'kecamatan_id', 'kecamatan'
        return 'kabupaten_id', 'kabupaten/kota'

    def _rekap(self, model, domain, field, aggregate='__count'):
        """Daftar [{'nama', 'jumlah'}] terurut. Nama relasi diambil dengan hak akses pengguna."""
        groups = self.env[model]._read_group(domain, [field], [aggregate])
        selection = dict(self.env[model]._fields[field].selection) if \
            self.env[model]._fields[field].type == 'selection' else {}
        rows = []
        for key, value in groups:
            if isinstance(key, models.BaseModel):
                try:
                    nama = key.display_name if key else '(tidak diisi)'
                except AccessError:
                    nama = '(di luar akses)'
            else:
                nama = selection.get(key, key) if key else '(tidak diisi)'
            rows.append({'nama': nama, 'jumlah': value or 0})
        rows.sort(key=lambda r: -r['jumlah'])
        return rows[:MAKS_BARIS]

    def _pola_waktu(self, model, domain, field, dengan_jam=True):
        records = self.env[model].search_read(domain + [(field, '!=', False)], [field],
                                              limit=MAKS_DATA_WAKTU, order=field + ' desc')
        waktu = [r[field] + WIB for r in records]
        bulan = Counter(w.strftime('%Y-%m') for w in waktu)
        hasil = {'per_bulan': [{'bulan': b, 'jumlah': bulan[b]} for b in sorted(bulan)][-24:]}
        if dengan_jam:
            jam = Counter(w.hour // 4 for w in waktu)
            hasil['per_rentang_jam_wib'] = [
                {'jam': '%02d.00-%02d.59' % (i * 4, i * 4 + 3), 'jumlah': jam.get(i, 0)} for i in range(6)]
        return hasil

    # ── Pintu masuk ───────────────────────────────────────────────────────────
    @api.model
    def kumpulkan(self, konteks):
        """Mengembalikan (konteks bersih, label cakupan, data rekap)."""
        k = self._bersihkan_konteks(konteks)
        mode = k['mode']
        wilayah = 'D.I. Yogyakarta'
        if k['kecamatan_id']:
            wilayah = 'Kecamatan %s' % self._nama('petapantau.kecamatan', k['kecamatan_id'])
        elif k['kabupaten_id']:
            wilayah = self._nama('petapantau.kabupaten', k['kabupaten_id'])

        data = getattr(self, '_data_%s' % mode)(k)
        label = ' - '.join(filter(None, [MODE_LABEL[mode], wilayah, k.get('label_tambahan')]))
        periode = []
        if k['tahun'] and mode in ('kriminal', 'bencana', 'lalin'):
            periode.append('tahun %s' % k['tahun'])
        if mode not in ('umum', 'lokasi', 'konflik') and (k['date_from'] or k['date_to']):
            periode.append('%s s/d %s' % (k['date_from'] or 'awal', k['date_to'] or 'sekarang'))
        data = {
            'peta': MODE_LABEL[mode],
            'cakupan_wilayah': wilayah,
            'periode': ', '.join(periode) or 'semua periode sesuai filter',
            'tanggal_analisis': fields.Date.to_string(fields.Date.context_today(self)),
            'catatan_cakupan': 'Hanya data yang boleh diakses pengguna peminta.',
            **data,
        }
        return k, label, data

    # ── Per mode (filter disamakan dengan KPI dashboard) ──────────────────────
    def _domain_kriminal(self, k):
        domain = self._domain_waktu(k, 'tanggal_kejadian') + self._domain_wilayah(k)
        for key, field in [('tahun', 'tahun'), ('polres_id', 'polres_id'), ('jenis_lp', 'jenis_lp'),
                           ('kategori_id', 'kategori_id'), ('sub_kategori_id', 'sub_kategori_id')]:
            if k[key]:
                domain.append((field, '=', k[key]))
        if k['status'] in ('PROSES', 'SELESAI'):
            domain.append(('status_perkara', '=', k['status']))
        return domain

    def _data_kriminal(self, k):
        model, domain = 'petapantau.kriminalitas', self._domain_kriminal(k)
        field, label = self._tingkat_wilayah(k)
        return {
            'total_kasus': self.env[model].search_count(domain),
            'per_status': self._rekap(model, domain, 'status_perkara'),
            'per_kategori': self._rekap(model, domain, 'kategori_id'),
            'per_sub_kategori': self._rekap(model, domain, 'sub_kategori_id'),
            'per_jenis_tkp': self._rekap(model, domain, 'jenis_tkp_id'),
            'tingkat_wilayah': label,
            'per_wilayah': self._rekap(model, domain, field),
            **self._pola_waktu(model, domain, 'tanggal_kejadian'),
        }

    def _domain_kejadian(self, k):
        domain = self._domain_waktu(k, 'tanggal_kejadian') + self._domain_wilayah(k)
        if k['tahun']:
            domain.append(('tahun', '=', k['tahun']))
        if k['kategori_id']:
            domain.append(('kategori_id', '=', k['kategori_id']))
        if k['status']:
            domain.append(('state', '=', k['status']))
        return domain

    def _data_bencana(self, k):
        model, domain = 'petapantau.bencana', self._domain_kejadian(k)
        field, label = self._tingkat_wilayah(k)
        return {
            'total_kejadian': self.env[model].search_count(domain),
            'per_status': self._rekap(model, domain, 'state'),
            'per_kategori': self._rekap(model, domain, 'kategori_id'),
            'tingkat_wilayah': label,
            'per_wilayah': self._rekap(model, domain, field),
            **self._pola_waktu(model, domain, 'tanggal_kejadian', dengan_jam=False),
        }

    def _data_lalin(self, k):
        model, domain = 'petapantau.lalu_lintas', self._domain_kejadian(k)
        field, label = self._tingkat_wilayah(k)
        return {
            'total_kejadian': self.env[model].search_count(domain),
            'per_status': self._rekap(model, domain, 'state'),
            'per_kategori': self._rekap(model, domain, 'kategori_id'),
            'per_jenis_jalan': self._rekap(model, domain, 'jenis_jalan_id'),
            'tingkat_wilayah': label,
            'per_wilayah': self._rekap(model, domain, field),
            **self._pola_waktu(model, domain, 'tanggal_kejadian'),
        }

    def _data_patroli(self, k):
        domain = self._domain_waktu(k, 'tanggal_mulai') + self._domain_wilayah(k)
        if k['polres_id']:
            domain.append(('polres_id', '=', k['polres_id']))
        if k['status'] in ('PROSES', 'SELESAI'):
            domain.append(('state', '=', k['status']))
        krim = self._domain_waktu(k, 'tanggal_kejadian') + self._domain_wilayah(k)
        if k['polres_id']:
            krim.append(('polres_id', '=', k['polres_id']))
        field, label = self._tingkat_wilayah(k)
        Patroli = self.env['petapantau.patroli']
        [(personel, titik)] = Patroli._read_group(domain, [], ['personel_count:sum', 'lokasi_count:sum'])
        hasil = {
            'total_kegiatan_patroli': Patroli.search_count(domain),
            'total_titik_lokasi': titik or 0,
            'total_keterlibatan_personel': personel or 0,
            'per_status': self._rekap(Patroli._name, domain, 'state'),
            'per_polres': self._rekap(Patroli._name, domain, 'polres_id'),
            'tingkat_wilayah': label,
            'patroli_per_wilayah': self._rekap(Patroli._name, domain, field),
            **self._pola_waktu(Patroli._name, domain, 'tanggal_mulai'),
        }
        try:
            Krim = self.env['petapantau.kriminalitas']
            hasil['pembanding_kriminalitas_periode_sama'] = {
                'total_kasus': Krim.search_count(krim),
                'per_wilayah': self._rekap(Krim._name, krim, field),
                **self._pola_waktu(Krim._name, krim, 'tanggal_kejadian'),
            }
        except AccessError:
            pass
        return hasil

    def _data_lokasi(self, k):
        model = 'petapantau.lokasi_penting'
        domain = self._domain_wilayah(k)
        if k['kategori_id']:
            domain.append(('kategori_id', '=', k['kategori_id']))
        if k['status']:
            domain.append(('state', '=', k['status']))
        field, label = self._tingkat_wilayah(k)
        return {
            'total_lokasi': self.env[model].search_count(domain),
            'per_kategori': self._rekap(model, domain, 'kategori_id'),
            'per_status': self._rekap(model, domain, 'state'),
            'tingkat_wilayah': label,
            'per_wilayah': self._rekap(model, domain, field),
        }

    def _data_umum(self, k):
        """Gambaran lintas modul tahun berjalan; modul yang tidak boleh dibaca dilewati."""
        tahun = k['tahun'] or str(fields.Date.context_today(self).year)
        hasil = {'tahun_data': tahun}
        for kunci, model, domain in [
            ('kriminalitas', 'petapantau.kriminalitas', [('tahun', '=', tahun)]),
            ('bencana', 'petapantau.bencana', [('tahun', '=', tahun)]),
            ('lalu_lintas', 'petapantau.lalu_lintas', [('tahun', '=', tahun)]),
            ('patroli_30_hari_terakhir', 'petapantau.patroli',
             [('tanggal_mulai', '>=', fields.Datetime.now() - timedelta(days=30))]),
        ]:
            try:
                domain = domain + self._domain_wilayah(k)
                hasil[kunci] = {
                    'total': self.env[model].search_count(domain),
                    'per_kabupaten': self._rekap(model, domain, 'kabupaten_id'),
                }
            except AccessError:
                continue
        return hasil

    def _data_wisata(self, k):
        """Rekap pengamanan pariwisata. Nama destinasi diganti kode; nama agenda, catatan, jumlah
        isian, waktu ramai, pos pengamanan, nama fasilitas, dan posisi tidak pernah ikut."""
        dashboard = self.env['petapantau.destinasi_wisata'].get_dashboard_data({
            'agenda_id': k['agenda_id'], 'jenis_id': k['kategori_id'], 'polres_id': k['polres_id'],
            'kesiapan': k['status'] if k['status'] in KESIAPAN_LABEL else '',
            'date_from': k['date_from'], 'date_to': k['date_to'],
        })
        items = dashboard['items']
        for kunci in ('kecamatan_id', 'kabupaten_id'):
            if k[kunci]:
                items = [i for i in items if any(w[kunci] == k[kunci] for w in i['wilayah'])]
                break
        if not items:
            raise UserError('Tidak ada destinasi wisata pada filter dan wilayah ini untuk dianalisis.')

        def kejadian(item):
            return len(item['kejadian_ref'])

        items = sorted(items, key=lambda i: (KESIAPAN_URUTAN.index(i['status']), i['progres'], -kejadian(i),
                                             i['code']))
        # Kode hanya berlaku untuk satu kiriman; padanannya tidak ikut dikirim
        alias = {'DTW-%02d' % nomor: item for nomor, item in enumerate(items, 1)}
        k['alias'] = {kode: item['name'] for kode, item in alias.items()}

        agenda = dashboard['agenda']
        data_agenda = 'Belum ada agenda pengamanan.'
        if agenda:
            record = self.env['petapantau.agenda_wisata'].browse(agenda['id'])
            k['label_tambahan'] = record.name    # hanya untuk judul riwayat di server
            today = fields.Date.context_today(self)
            data_agenda = {
                'jenis': dict(record._fields['jenis']._description_selection(self.env))[record.jenis],
                'mulai': agenda['mulai'], 'selesai': agenda['selesai'],
                'hari_menuju_mulai': (record.tanggal_mulai - today).days,
                'pelaksanaan': dict(record._fields['waktu']._description_selection(self.env))[record.waktu],
            }

        # Daftar periksa dibaca dengan hak akses pengguna
        Butir = self.env['petapantau.kesiapan_item']
        butir = Butir.search([('kesiapan_id', 'in', [i['kesiapan_id'] for i in items if i['kesiapan_id']])])
        label_butir = dict(Butir._fields['status']._description_selection(self.env))
        per_butir, belum_per_lembar = {}, {}
        for baris in butir:
            per_butir.setdefault(baris.name, Counter())[label_butir[baris.status]] += 1
            if baris.status in ('BELUM', 'PROSES'):
                belum_per_lembar.setdefault(baris.kesiapan_id.id, []).append(baris.name)

        def per(kunci):
            hitung = Counter(i[kunci] for i in items)
            return [{'nama': n, 'jumlah': j} for n, j in hitung.most_common(MAKS_BARIS)]

        id_key, name_key, tingkat_wilayah = ('desa_id', 'desa', 'desa/kelurahan') if k['kecamatan_id'] else \
            ('kecamatan_id', 'kecamatan', 'kecamatan') if k['kabupaten_id'] else \
            ('kabupaten_id', 'kabupaten', 'kabupaten/kota')
        wilayah = {}
        for item in items:
            for _id, nama in {(w[id_key], w[name_key]) for w in item['wilayah']
                              if (not k['kabupaten_id'] or w['kabupaten_id'] == k['kabupaten_id'])
                              and (not k['kecamatan_id'] or w['kecamatan_id'] == k['kecamatan_id'])}:
                row = wilayah.setdefault(_id, {'nama': nama, 'jumlah': 0, 'per_kesiapan': Counter()})
                row['jumlah'] += 1
                row['per_kesiapan'][KESIAPAN_LABEL[item['status']]] += 1

        def rincian(kode, item):
            hasil = {
                'kode': kode, 'jenis': item['jenis'], 'penanggung_jawab': item['penanggung_jawab'],
                'wilayah': item['wilayah_ringkas'], 'kesiapan': KESIAPAN_LABEL[item['status']],
            }
            if item['kesiapan_id']:
                hasil.update(butir_selesai=item['butir_selesai'],
                             butir_belum_selesai=belum_per_lembar.get(item['kesiapan_id'], []))
            rekap = item['rekap']
            if rekap:
                krim = rekap['kriminalitas']
                padat = max(krim['jam'], key=lambda j: j['jumlah'])
                hasil['sekitar'] = {
                    'radius_meter': item['radius_m'],
                    'kriminalitas': krim['jumlah'], 'kategori_kriminalitas': krim['kategori'],
                    'jam_kriminalitas_terbanyak_wib': padat['jam'] if krim['jumlah'] else '-',
                    'kecelakaan_lalu_lintas': rekap['lalu_lintas']['jumlah'],
                    'kategori_lalu_lintas': rekap['lalu_lintas']['kategori'],
                    'bencana': rekap['bencana']['jumlah'], 'kategori_bencana': rekap['bencana']['kategori'],
                    'titik_patroli': rekap['patroli']['titik'],
                    'patroli_terakhir': rekap['patroli']['terakhir'] or 'tidak ada pada periode ini',
                    # hanya jarak; nama fasilitas berasal dari isian Lokasi Penting
                    'jarak_meter_polisi_terdekat': rekap['fasilitas'].get('polisi', {}).get('jarak_m'),
                    'jarak_meter_rumah_sakit_terdekat': rekap['fasilitas'].get('rumah_sakit', {}).get('jarak_m'),
                }
            return hasil

        periode = dashboard['periode']
        return {
            'periode': 'kejadian dan patroli di sekitar destinasi %s s/d %s' % (periode['dari'], periode['sampai']),
            'petunjuk_data': 'Kesiapan adalah kelengkapan persiapan pengamanan, bukan tingkat kerawanan. '
                             'Kejadian di sekitar hanya berdasarkan jarak dan belum tentu terkait wisata.',
            'agenda': data_agenda,
            'total_destinasi': len(items),
            'per_kesiapan': [{'nama': KESIAPAN_LABEL[n], 'jumlah': j}
                             for n, j in Counter(i['status'] for i in items).most_common()],
            'per_jenis_destinasi': per('jenis'),
            'per_penanggung_jawab': per('penanggung_jawab'),
            'tingkat_wilayah': tingkat_wilayah,
            'per_wilayah': [{**row, 'per_kesiapan': dict(row['per_kesiapan'])} for row in
                            sorted(wilayah.values(), key=lambda r: -r['jumlah'])[:MAKS_BARIS]],
            'daftar_periksa': [{'butir': nama, 'per_status': dict(hitung)} for nama, hitung in per_butir.items()],
            'total_kejadian_unik_di_sekitar': len({ref for i in items for ref in i['kejadian_ref']}),
            'rincian_destinasi': [rincian(kode, item) for kode, item in list(alias.items())[:MAKS_DESTINASI]],
            'jumlah_destinasi_tanpa_rincian': max(len(items) - MAKS_DESTINASI, 0),
        }

    def _data_pendidikan(self, k):
        """Rekap pembinaan sekolah/kampus. Nama lembaga diganti kode; catatan kegiatan dan posisi
        tidak pernah ikut."""
        Kegiatan = self.env['petapantau.kegiatan_pembinaan']
        dashboard = Kegiatan.get_dashboard_data({
            'kategori_id': k['kategori_id'], 'polres_id': k['polres_id'], 'status': k['status'],
        })
        items = dashboard['items']    # sudah terurut dari yang paling perlu didatangi
        for kunci in ('kecamatan_id', 'kabupaten_id'):
            if k[kunci]:
                items = [i for i in items if i[kunci] == k[kunci]]
                break
        if not items:
            raise UserError('Tidak ada sekolah atau kampus pada filter dan wilayah ini untuk dianalisis.')

        # Kode hanya berlaku untuk satu kiriman; padanannya tidak ikut dikirim
        alias = {'SKL-%02d' % nomor: item for nomor, item in enumerate(items, 1)}
        k['alias'] = {kode: item['name'] for kode, item in alias.items()}

        today = fields.Date.context_today(self)
        sejak = today - relativedelta(months=12)
        # Kegiatan dibaca dengan hak akses pengguna
        kegiatan = Kegiatan.search([('lokasi_id', 'in', [i['id'] for i in items])], order='tanggal desc, id desc')
        setahun = kegiatan.filtered(lambda r: r.tanggal >= sejak)
        topik_per_lokasi = {}
        for baris in kegiatan:
            topik_per_lokasi.setdefault(baris.lokasi_id.id, []).append(baris.topik_id.name)

        def hitung(nilai):
            return [{'nama': n, 'jumlah': j} for n, j in Counter(nilai).most_common(MAKS_BARIS)]

        id_key, tingkat_wilayah = ('desa_id', 'desa/kelurahan') if k['kecamatan_id'] else \
            ('kecamatan_id', 'kecamatan') if k['kabupaten_id'] else ('kabupaten_id', 'kabupaten/kota')
        model_wilayah = {'desa_id': 'petapantau.desa', 'kecamatan_id': 'petapantau.kecamatan',
                         'kabupaten_id': 'petapantau.kabupaten'}[id_key]
        wilayah = {}
        for item in items:
            nama = self._nama(model_wilayah, item[id_key])
            row = wilayah.setdefault(item[id_key], {'nama': nama, 'jumlah': 0, 'per_status': Counter()})
            row['jumlah'] += 1
            row['per_status'][PEMBINAAN_LABEL[item['status']]] += 1

        def rincian(kode, item):
            hasil = {
                'kode': kode, 'jenis': item['kategori'], 'kecamatan': item['kecamatan'],
                'kabupaten': item['kabupaten'], 'status': PEMBINAAN_LABEL[item['status']],
                'jumlah_kegiatan_tercatat': item['jumlah_kegiatan'],
                'hari_sejak_kegiatan_terakhir':
                    (today - fields.Date.to_date(item['terakhir'])).days if item['terakhir'] else None,
                'topik_terakhir': item['topik_terakhir'] or '-',
                'topik_yang_pernah_diberikan': list(dict.fromkeys(topik_per_lokasi.get(item['id'], []))),
            }
            sekitar = Kegiatan.get_sekitar(item['id'])    # hanya angka dan nama kategori
            hasil['kejadian_sekitar'] = {
                'radius_meter': sekitar['radius_m'], 'bulan_terakhir': sekitar['bulan'],
                'kriminalitas': sekitar['kriminalitas'], 'lalu_lintas': sekitar['lalu_lintas'],
            } if sekitar else 'tidak tersedia'
            return hasil

        return {
            'periode': 'status pembinaan per %s; rekap kegiatan 12 bulan terakhir' % today,
            'petunjuk_data': 'Status menunjukkan pembinaan oleh kepolisian, bukan tingkat kerawanan sekolah. '
                             '"Perlu Diulang" berarti kegiatan terakhir lebih dari %d bulan lalu. Kejadian di '
                             'sekitar hanya berdasarkan jarak dan belum tentu melibatkan warga sekolah.'
                             % dashboard['batas_bulan'],
            'total_sekolah_dan_kampus': len(items),
            'per_status': hitung(PEMBINAAN_LABEL[i['status']] for i in items),
            'per_jenis': hitung(i['kategori'] for i in items),
            'tingkat_wilayah': tingkat_wilayah,
            'per_wilayah': [{**row, 'per_status': dict(row['per_status'])} for row in
                            sorted(wilayah.values(), key=lambda r: -r['jumlah'])[:MAKS_BARIS]],
            'kegiatan_12_bulan': {
                'total': len(setahun),
                'total_peserta': sum(setahun.mapped('jumlah_peserta')),
                'per_topik': hitung(r.topik_id.name for r in setahun),
                'per_satuan_pelaksana': hitung(r.pelaksana for r in setahun),
                'per_bulan': [{'bulan': b, 'jumlah': j} for b, j in
                              sorted(Counter(r.tanggal.strftime('%Y-%m') for r in setahun).items())],
            },
            'rincian_sekolah': [rincian(kode, item) for kode, item in list(alias.items())[:MAKS_SEKOLAH]],
            'jumlah_sekolah_tanpa_rincian': max(len(items) - MAKS_SEKOLAH, 0),
        }

    def _data_konflik(self, k):
        """Rekap potensi konflik. Judul, uraian, pemicu, sumber, kode, dan area tidak pernah dibaca ke hasil."""
        isu = self.env['petapantau.potensi_konflik'].get_dashboard_data({
            'kategori_id': k['kategori_id'], 'tingkat': k['status'],
            'verifikasi': k['verifikasi'], 'status': k['penanganan'],
        })
        if k['kecamatan_id']:
            isu = [i for i in isu if any(w['kecamatan_id'] == k['kecamatan_id'] for w in i['wilayah'])]
        elif k['kabupaten_id']:
            isu = [i for i in isu if any(w['kabupaten_id'] == k['kabupaten_id'] for w in i['wilayah'])]

        Model = self.env['petapantau.potensi_konflik']

        def per(kunci, field=None):
            label = dict(Model._fields[field].selection) if field else {}
            hitung = Counter(i[kunci] for i in isu)
            return [{'nama': label.get(n, n), 'jumlah': j} for n, j in hitung.most_common(MAKS_BARIS)]

        id_key, name_key, tingkat_wilayah = ('desa_id', 'desa', 'desa/kelurahan') if k['kecamatan_id'] else \
            ('kecamatan_id', 'kecamatan', 'kecamatan') if k['kabupaten_id'] else \
            ('kabupaten_id', 'kabupaten', 'kabupaten/kota')
        label_tingkat = dict(Model._fields['tingkat'].selection)
        wilayah = {}
        for item in isu:
            for key, name in {(w[id_key], w[name_key]) for w in item['wilayah']
                              if (not k['kabupaten_id'] or w['kabupaten_id'] == k['kabupaten_id'])
                              and (not k['kecamatan_id'] or w['kecamatan_id'] == k['kecamatan_id'])}:
                row = wilayah.setdefault(key, {'nama': name, 'jumlah': 0, 'per_tingkat': Counter()})
                row['jumlah'] += 1
                row['per_tingkat'][label_tingkat[item['tingkat']]] += 1

        tindakan = self.env['petapantau.konflik_tindakan'].search([('konflik_id', 'in', [i['id'] for i in isu])])
        jenis = Counter((t.jenis_id.name, dict(t._fields['status'].selection)[t.status]) for t in tindakan)
        return {
            'total_isu': len(isu),
            'per_tingkat_eskalasi': per('tingkat', 'tingkat'),
            'per_verifikasi': per('verifikasi', 'verifikasi'),
            'per_status_penanganan': per('status', 'status_penanganan'),
            'per_kategori': per('kategori'),
            'tingkat_wilayah': tingkat_wilayah,
            'per_wilayah': [{**row, 'per_tingkat': dict(row['per_tingkat'])} for row in
                            sorted(wilayah.values(), key=lambda r: -r['jumlah'])[:MAKS_BARIS]],
            'catatan_wilayah': 'Satu isu lintas wilayah dihitung di tiap wilayah yang terkena.',
            'isu_terlantar': sum(1 for i in isu if i['terlantar']),
            'definisi_terlantar': 'Krisis 7 hari atau Memanas 14 hari tanpa aktivitas penanganan.',
            'isu_dengan_tindakan_lewat_tenggat': sum(1 for i in isu if i['tindakan_terlambat']),
            'rencana_aksi_per_jenis_dan_status': [
                {'jenis': j, 'status': s, 'jumlah': n} for (j, s), n in jenis.most_common(MAKS_BARIS)],
        }
