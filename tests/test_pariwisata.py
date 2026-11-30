"""Tes hak akses dan aturan data Pariwisata (tidak bergantung pada data demo)."""
import json
from datetime import timedelta
from unittest.mock import patch

from shapely.geometry import Point, box, mapping, shape

from odoo import fields
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import Form, TransactionCase, new_test_user, tagged

DITOLAK = (AccessError, UserError, ValidationError)


@tagged('post_install', '-at_install', 'petapantau')
class TestPariwisata(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        env = cls.env
        cls.Dest = env['petapantau.destinasi_wisata']
        cls.Lokasi = env['petapantau.lokasi_penting']
        cls.jenis = env.ref('petapantau.jenis_destinasi_budaya')
        cls.polres_a = env.ref('petapantau.polresta_yogyakarta')
        cls.polres_b = env.ref('petapantau.polresta_sleman')
        Polsek = env['petapantau.polsek']
        cls.polsek_a = Polsek.search([('polres_id', '=', cls.polres_a.id), ('name', 'ilike', 'Gondokusuman')], limit=1)
        cls.polsek_a2 = Polsek.search([('polres_id', '=', cls.polres_a.id), ('id', '!=', cls.polsek_a.id)], limit=1)
        cls.polsek_b = Polsek.search([('polres_id', '=', cls.polres_b.id)], limit=1)
        Desa = env['petapantau.desa']
        cls.desa_a = Desa.search([('kecamatan_id.polsek_id', '=', cls.polsek_a.id)], order='code', limit=1)
        cls.desa_b = Desa.search([('kecamatan_id.polsek_id', '=', cls.polsek_b.id)], order='code', limit=1)

        def titik(desa):
            p = shape(json.loads(desa.geometry)).representative_point()
            return round(p.y, 6), round(p.x, 6)

        cls.titik_a, cls.titik_b = titik(cls.desa_a), titik(cls.desa_b)
        y, x = cls.titik_a
        cls.area_lintas = json.dumps(mapping(box(x - 0.008, y - 0.004, x + 0.008, y + 0.014)))
        kategori = env['petapantau.kategori_lokasi'].create({'name': 'Wisata Uji', 'untuk_wisata': True})

        def lokasi(nama, desa, titik_):
            return cls.Lokasi.create({
                'nama_lokasi': nama, 'kategori_id': kategori.id, 'latitude': titik_[0], 'longitude': titik_[1],
                'kabupaten_id': desa.kecamatan_id.kabupaten_id.id, 'kecamatan_id': desa.kecamatan_id.id,
                'desa_id': desa.id})

        cls.lok_a = lokasi('Objek Uji A', cls.desa_a, cls.titik_a)
        cls.lok_a2 = lokasi('Objek Uji A2', cls.desa_a, cls.titik_a)
        cls.lok_b = lokasi('Objek Uji B', cls.desa_b, cls.titik_b)

        def user(login, group, **values):
            return new_test_user(env, login=login, groups='base.group_user,petapantau.%s' % group, **values)

        cls.admin = user('uji.w.admin', 'group_admin')
        cls.pamobvit = user('uji.w.pamobvit', 'group_subdit_pamobvit')
        cls.u_polres_a = user('uji.w.polres.a', 'group_polres', polres_id=cls.polres_a.id)
        cls.u_polres_b = user('uji.w.polres.b', 'group_polres', polres_id=cls.polres_b.id)
        cls.u_polsek_a = user('uji.w.polsek.a', 'group_polsek', polres_id=cls.polres_a.id,
                              polsek_id=cls.polsek_a.id)
        cls.u_polres_kosong = user('uji.w.polres.kosong', 'group_polres')
        cls.viewer = user('uji.w.viewer', 'group_viewer')
        cls.subdit_lain = (user('uji.w.subdit', 'group_subdit') | user('uji.w.intel', 'group_subdit_intel')
                           | user('uji.w.patroli', 'group_subdit_patroli'))

    def api(self, user):
        return self.Dest.with_user(user)

    def vals(self, **values):
        data = {'name': 'Destinasi uji', 'jenis_id': self.jenis.id,
                'latitude': self.titik_a[0], 'longitude': self.titik_a[1]}
        data.update(values)
        return data

    def assertDitolak(self, fungsi, jenis=DITOLAK):
        self.env.flush_all()
        self.env.invalidate_all()
        try:
            with self.env.cr.savepoint():
                fungsi()
                self.env.flush_all()
        except jenis:
            self.env.invalidate_all()
            return
        self.fail('Tindakan seharusnya ditolak')

    # ── Lokasi ───────────────────────────────────────────────────────────────
    def test_titik_area_dan_radius(self):
        titik = self.api(self.u_polsek_a).create(self.vals())
        self.assertEqual((titik.bentuk, titik.sudo().wilayah_ids.desa_id), ('TITIK', self.desa_a))
        titik.write({'area_geojson': self.area_lintas})
        self.assertEqual(titik.bentuk, 'AREA')
        self.assertGreaterEqual(len(titik.sudo().wilayah_ids.kecamatan_id), 2)
        self.assertGreater(titik.luas_ha, 0)
        self.assertIn('Bentuk area', str(titik.wilayah_preview))
        for radius in (10, 6000):
            self.assertDitolak(lambda: titik.write({'radius_m': radius}), ValidationError)

    def test_area_mengisi_latitude_longitude(self):
        bidang = shape(json.loads(self.area_lintas))
        dest = self.api(self.u_polsek_a).create(self.vals(latitude=0, longitude=0, area_geojson=self.area_lintas))
        self.assertTrue(bidang.contains(Point(dest.longitude, dest.latitude)))
        self.assertEqual((dest.posisi_lat, dest.posisi_lng), (dest.latitude, dest.longitude))
        # isian manual tidak berlaku selama area ada
        dest.write({'latitude': self.titik_b[0], 'longitude': self.titik_b[1]})
        self.assertTrue(bidang.contains(Point(dest.longitude, dest.latitude)))
        # area dihapus: titik terakhir dipakai sebagai lokasi bentuk titik
        # (diuji dengan pengelola: titik wakil area lintas wilayah bisa berada di luar wilkum satwil)
        dest = dest.with_user(self.pamobvit)
        titik = (dest.latitude, dest.longitude)
        dest.write({'area_geojson': False})
        self.assertEqual((dest.bentuk, dest.latitude, dest.longitude), ('TITIK',) + titik)

    def test_form_area_langsung_mengisi_koordinat(self):
        bidang = shape(json.loads(self.area_lintas))
        with Form(self.api(self.pamobvit)) as form:
            form.name = 'Form area'
            form.jenis_id = self.jenis
            form.area_geojson = self.area_lintas    # seperti yang dikirim widget gambar
            self.assertTrue(bidang.contains(Point(form.longitude, form.latitude)))
        data = form.record.sudo()
        self.assertTrue(bidang.contains(Point(data.longitude, data.latitude)))

    # ── Analisis AI mode Pariwisata (panggilan Gemini selalu ditiru) ─────────
    def _siapkan_ai(self):
        milik_polsek, milik_sleman = self._dua_destinasi()
        milik_polsek.sudo().write({
            'name': 'ZZRAHASIA Kawasan Satu', 'waktu_ramai': 'ZZRAHASIA ramai', 'akses_masuk': 'ZZRAHASIA akses',
            'pos_pengamanan': 'ZZRAHASIA pos', 'keterangan': 'ZZRAHASIA ket'})
        milik_sleman.sudo().write({'name': 'ZZRAHASIA Kawasan Dua'})
        agenda = self._agenda(name='ZZRAHASIA agenda', keterangan='ZZRAHASIA agenda ket')
        agenda.tambah_destinasi((milik_polsek | milik_sleman).ids)
        lembar = self.env['petapantau.kesiapan_wisata'].search([('destinasi_id', '=', milik_polsek.id)])
        lembar.sudo().write({'catatan': 'ZZRAHASIA lembar'})
        lembar.item_ids[:1].sudo().write({'status': 'PROSES', 'jumlah': 98765, 'catatan': 'ZZRAHASIA butir'})
        self.env['petapantau.lokasi_penting'].search([]).sudo().write({'nama_lokasi': 'ZZRAHASIA lokasi'})
        self.env.flush_all()
        return milik_polsek, milik_sleman, agenda

    def _ai(self, user):
        return self.env['petapantau.ai_analisis'].with_user(user)

    def test_ai_wisata_tidak_mengirim_teks_isian(self):
        milik_polsek, milik_sleman, agenda = self._siapkan_ai()
        konteks = {'mode': 'wisata', 'filters': {'agenda_id': str(agenda.id)}}
        for user in (self.pamobvit, self.viewer, self.u_polsek_a):
            hasil = self._ai(user).pratinjau(konteks)
            for terlarang in ('ZZRAHASIA', '98765', str(self.titik_a[0]), str(self.titik_a[1])):
                self.assertNotIn(terlarang, hasil['data'], (user.login, terlarang))
        data = json.loads(self._ai(self.pamobvit).pratinjau(konteks)['data'])
        self.assertEqual(data['peta'], 'Peta Pariwisata')
        self.assertTrue(data['daftar_periksa'])
        self.assertEqual([d['kode'] for d in data['rincian_destinasi']][:2], ['DTW-01', 'DTW-02'])
        # satwil hanya merekap destinasi yang boleh dibacanya
        satwil = json.loads(self._ai(self.u_polsek_a).pratinjau(konteks)['data'])
        self.assertEqual(satwil['total_destinasi'],
                         len(self.api(self.u_polsek_a).get_dashboard_data({'agenda_id': agenda.id})['items']))
        self.assertLess(satwil['total_destinasi'], data['total_destinasi'])
        for user in self.subdit_lain:
            self.assertDitolak(lambda: self._ai(user).pratinjau(konteks), AccessError)

    def test_ai_wisata_mengembalikan_nama_destinasi(self):
        milik_polsek, _lain, agenda = self._siapkan_ai()
        self.env['ir.config_parameter'].sudo().set_param('petapantau.gemini_api_key', 'kunci-uji')
        jawaban = {'judul': 'Kesiapan DTW-01', 'status': 'perlu_perhatian', 'alasan_status': 'a',
                   'ringkasan': 'dtw 01 belum siap; DTW-999 tidak dikenal', 'temuan': [],
                   'wilayah_prioritas': [{'wilayah': 'DTW-01', 'alasan': 'x'}], 'rekomendasi': []}

        class Respons:
            def raise_for_status(self):
                pass

            def json(self):
                return {'candidates': [{'content': {'parts': [{'text': json.dumps(jawaban)}]}}]}

        konteks = {'mode': 'wisata', 'filters': {'agenda_id': agenda.id}}
        dikirim = json.loads(self._ai(self.u_polsek_a).pratinjau(konteks)['data'])
        with patch('odoo.addons.petapantau.models.ai_analisis.requests.post', return_value=Respons()) as post:
            hasil = self._ai(self.u_polsek_a).analisis(konteks)
        kiriman = json.dumps(post.call_args.kwargs['json'])
        self.assertNotIn('ZZRAHASIA', kiriman)
        self.assertIn('DTW-01', kiriman)
        record = self.env['petapantau.ai_analisis'].browse(hasil['id'])
        isi = json.loads(record.hasil_json)
        self.assertEqual(record.mode, 'wisata')
        self.assertIn('ZZRAHASIA agenda', record.cakupan)
        self.assertNotIn('ZZRAHASIA', record.data_json)
        nama = isi['wilayah_prioritas'][0]['wilayah']
        self.assertTrue(nama.startswith('ZZRAHASIA Kawasan'), nama)
        self.assertIn(nama, record.judul)
        self.assertEqual(isi['ringkasan'], '%s belum siap; DTW-999 tidak dikenal' % nama)
        self.assertEqual(dikirim['total_destinasi'], len(dikirim['rincian_destinasi']))
        rincian = record.data_laporan()['lampiran'][-1]
        self.assertTrue(all(baris[0].startswith('ZZRAHASIA Kawasan') for baris in rincian['baris']), rincian)
        self.assertIn('Daftar periksa kesiapan (jumlah destinasi)',
                      [blok['judul'] for blok in record.data_laporan()['lampiran']])

    def test_ai_wisata_tanpa_destinasi_ditolak(self):
        self.assertDitolak(lambda: self._ai(self.u_polres_kosong).pratinjau({'mode': 'wisata'}), UserError)

    # ── Menggeser titik utama dari form destinasi ────────────────────────────
    def _titik_desa_lain(self):
        """Desa lain yang masih di wilkum polsek A, beserta titik di dalamnya."""
        desa = self.env['petapantau.desa'].search(
            [('kecamatan_id.polsek_id', '=', self.polsek_a.id), ('id', '!=', self.desa_a.id)],
            order='code', limit=1)
        point = shape(json.loads(desa.geometry)).representative_point()
        return desa, (round(point.y, 6), round(point.x, 6))

    def _posisi(self, lokasi):
        data = lokasi.sudo()
        return (round(data.latitude, 6), round(data.longitude, 6))

    def test_geser_titik_utama_mengubah_lokasi_penting(self):
        dest = self.api(self.u_polsek_a).create(self.vals(lokasi_utama_id=self.lok_a.id))
        desa, titik = self._titik_desa_lain()
        self.assertTrue(dest.titik_bisa_diubah)
        with Form(dest) as form:
            form.titik_lat, form.titik_lng = titik
        self.env.flush_all()
        self.assertEqual(self._posisi(self.lok_a), titik)
        self.assertEqual(self.lok_a.sudo().desa_id, desa)
        self.assertEqual((round(dest.posisi_lat, 6), round(dest.posisi_lng, 6)), titik)
        self.assertEqual(dest.sudo().wilayah_ids.desa_id, desa)
        self.assertIn('dipindahkan', ''.join(dest.sudo().message_ids.mapped('body')))

    def test_geser_titik_dibatasi_wilayah_dan_hak_akses(self):
        dest = self.api(self.u_polsek_a).create(self.vals(lokasi_utama_id=self.lok_a.id))
        luar = {'titik_lat': self.titik_b[0], 'titik_lng': self.titik_b[1]}
        self.assertDitolak(lambda: dest.write(luar), AccessError)
        self.assertDitolak(lambda: dest.write({'titik_lat': -6.2, 'titik_lng': 106.8}), ValidationError)
        self.assertDitolak(lambda: dest.write({'titik_lat': 0, 'titik_lng': 0}), ValidationError)
        _desa, titik = self._titik_desa_lain()
        dalam = {'titik_lat': titik[0], 'titik_lng': titik[1]}
        for user in (self.viewer, self.u_polres_b):
            self.assertDitolak(lambda: dest.with_user(user).write(dict(dalam)), AccessError)
        self.assertEqual(self._posisi(self.lok_a), self.titik_a)
        self.assertFalse(dest.with_user(self.viewer).titik_bisa_diubah)
        dest.with_user(self.admin).write(dict(luar))
        self.assertEqual(self._posisi(self.lok_a), self.titik_b)

    def test_pamobvit_hanya_boleh_menggeser_posisi_lokasi_tersambung(self):
        dest = self.api(self.u_polsek_a).create(self.vals(lokasi_utama_id=self.lok_a.id))
        lama = self.lok_a.sudo().read(['nama_lokasi', 'kategori_id', 'state', 'code'])[0]
        pamobvit = dest.with_user(self.pamobvit)
        self.assertTrue(pamobvit.titik_bisa_diubah)
        with Form(pamobvit) as form:
            form.titik_lat, form.titik_lng = self.titik_b    # pengelola boleh lintas wilayah
        self.env.flush_all()
        self.assertEqual(self._posisi(self.lok_a), self.titik_b)
        self.assertEqual(self.lok_a.sudo().desa_id, self.desa_b)
        self.assertEqual(dest.sudo().wilayah_ids.desa_id, self.desa_b)
        self.assertEqual(self.lok_a.sudo().read(['nama_lokasi', 'kategori_id', 'state', 'code'])[0], lama)
        self.assertIn(self.pamobvit.partner_id, dest.sudo().message_ids.mapped('author_id'))
        # luar DIY tetap ditolak
        self.assertDitolak(lambda: pamobvit.write({'titik_lat': -6.2, 'titik_lng': 106.8}), ValidationError)
        # Data Lokasi Penting tetap tidak dapat diubah langsung: tersambung maupun tidak, termasuk posisinya
        for lokasi in (self.lok_a, self.lok_b):
            for vals in ({'latitude': self.titik_a[0]}, {'nama_lokasi': 'x'}, {'state': 'NON AKTIF'}):
                self.assertDitolak(lambda: lokasi.with_user(self.pamobvit).write(dict(vals)), AccessError)
        self.assertEqual(self._posisi(self.lok_b), self.titik_b)

    def test_ganti_titik_utama_tidak_memindahkan_lokasi(self):
        dest = self.api(self.u_polsek_a).create(self.vals(lokasi_utama_id=self.lok_a.id))
        with Form(dest) as form:
            form.lokasi_utama_id = self.lok_a2.with_user(self.u_polsek_a)
        self.assertEqual(self._posisi(self.lok_a), self.titik_a)
        self.assertEqual(self._posisi(self.lok_a2), self.titik_a)

    def test_lokasi_wajib_dan_dalam_diy(self):
        self.assertDitolak(lambda: self.api(self.pamobvit).create(
            self.vals(latitude=0, longitude=0)), ValidationError)
        self.assertDitolak(lambda: self.api(self.pamobvit).create(
            self.vals(latitude=-6.2, longitude=106.8)), ValidationError)

    # ── Hak akses ────────────────────────────────────────────────────────────
    def test_form_mengisi_penanggung_jawab(self):
        harapan = [(self.u_polsek_a, ('POLSEK', self.polsek_a)),
                   (self.u_polres_a, ('POLRES', self.env['petapantau.polsek'])),
                   (self.pamobvit, ('POLDA', self.env['petapantau.polsek']))]
        for user, (level, polsek) in harapan:
            with Form(self.api(user)) as form:
                form.name = 'Form %s' % user.login
                form.jenis_id = self.jenis
                form.latitude, form.longitude = self.titik_a
            data = form.record.sudo()
            self.assertEqual((data.level_pj, data.pj_polsek_id), (level, polsek), user.login)
            self.assertTrue(data.code.startswith('WIS'))
            self.assertTrue(data.wilayah_ids)

    def test_pilihan_penanggung_jawab_dan_wilkum(self):
        for user, values in [
            (self.u_polsek_a, {'level_pj': 'POLSEK', 'pj_polsek_id': self.polsek_a2.id, 'pj_polres_id': self.polres_a.id}),
            (self.u_polsek_a, {'level_pj': 'POLDA'}),
            (self.u_polres_a, {'level_pj': 'POLRES', 'pj_polres_id': self.polres_b.id}),
            (self.u_polres_a, {'level_pj': 'POLSEK', 'pj_polsek_id': self.polsek_b.id, 'pj_polres_id': self.polres_a.id}),
            (self.u_polsek_a, {'latitude': self.titik_b[0], 'longitude': self.titik_b[1]}),
        ]:
            self.assertDitolak(lambda: self.api(user).create(self.vals(**values)))
        bawahan = self.api(self.u_polres_a).create(self.vals(level_pj='POLSEK', pj_polsek_id=self.polsek_a.id))
        self.assertEqual(bawahan.sudo().pj_polsek_id, self.polsek_a)
        self.assertDitolak(lambda: bawahan.write(
            {'level_pj': 'POLSEK', 'pj_polsek_id': self.polsek_b.id, 'pj_polres_id': self.polres_b.id}))

    def test_visibilitas_dan_hanya_baca(self):
        dest = {
            'polsek': self.api(self.u_polsek_a).create(self.vals(name='milik polsek')),
            'polres': self.api(self.u_polres_a).create(self.vals(name='milik polres')),
            'polda': self.api(self.pamobvit).create(self.vals(name='milik polda', area_geojson=self.area_lintas)),
            'sleman': self.api(self.pamobvit).create(self.vals(
                name='milik sleman', level_pj='POLRES', pj_polres_id=self.polres_b.id,
                latitude=self.titik_b[0], longitude=self.titik_b[1])),
        }
        ids = [d.id for d in dest.values()]
        harapan = {self.admin: set(dest), self.pamobvit: set(dest), self.viewer: set(dest),
                   self.u_polsek_a: {'polsek'}, self.u_polres_a: {'polsek', 'polres'},
                   self.u_polres_b: {'sleman'}, self.u_polres_kosong: set()}
        self.env.flush_all()
        self.env.invalidate_all()
        for user, nama in harapan.items():
            wajib = {dest[n].id for n in nama}
            self.assertEqual(set(self.api(user).search([('id', 'in', ids)]).ids), wajib, user.login)
            baris = self.env['petapantau.destinasi_wilayah'].with_user(user).search([('destinasi_id', 'in', ids)])
            self.assertEqual(set(baris.sudo().destinasi_id.ids), wajib, user.login)
        lihat = dest['polda'].with_user(self.viewer)
        self.assertDitolak(lambda: lihat.write({'name': 'x'}), AccessError)
        self.assertDitolak(lambda: self.api(self.viewer).create(self.vals()), AccessError)
        for user in self.subdit_lain:
            self.assertDitolak(lambda: self.api(user).search([]), AccessError)

    def test_tidak_bisa_dihapus_bisa_diarsipkan(self):
        dest = self.api(self.u_polsek_a).create(self.vals())
        for user in (self.u_polsek_a, self.pamobvit, self.admin):
            self.assertDitolak(dest.with_user(user).unlink, AccessError)
        dest.action_archive()
        self.assertFalse(self.api(self.u_polsek_a).search([('id', '=', dest.id)]))
        dest.action_unarchive()
        self.assertTrue(self.api(self.u_polsek_a).search([('id', '=', dest.id)]))

    # ── Sambungan Lokasi Penting ─────────────────────────────────────────────
    def test_titik_utama_mengisi_posisi_dan_mengikuti_perubahan(self):
        with Form(self.api(self.u_polsek_a)) as form:
            form.jenis_id = self.jenis
            form.lokasi_utama_id = self.lok_a.with_user(self.u_polsek_a)
            self.assertEqual(form.name, 'Objek Uji A')
        dest = form.record
        self.assertEqual((round(dest.posisi_lat, 6), round(dest.posisi_lng, 6)), self.titik_a)
        self.lok_a.write({
            'latitude': self.titik_b[0], 'longitude': self.titik_b[1],
            'kabupaten_id': self.desa_b.kecamatan_id.kabupaten_id.id,
            'kecamatan_id': self.desa_b.kecamatan_id.id, 'desa_id': self.desa_b.id})
        self.env.flush_all()
        self.assertEqual(round(dest.sudo().posisi_lat, 6), self.titik_b[0])
        self.assertEqual(dest.sudo().wilayah_ids.desa_id, self.desa_b)
        # koreksi ke posisi tidak sah tidak boleh menghalangi pengeditan Lokasi Penting
        with self.assertLogs('odoo.addons.petapantau.models.destinasi_wisata', 'WARNING'):
            self.lok_a.write({'latitude': -6.2, 'longitude': 106.8})
        self.assertEqual(dest.sudo().wilayah_ids.desa_id, self.desa_b)
        self.assertDitolak(self.lok_a.with_user(self.admin).unlink, Exception)

    def test_satu_titik_satu_destinasi(self):
        pertama = self.api(self.pamobvit).create(self.vals(
            lokasi_utama_id=self.lok_a.id, lokasi_lain_ids=[(6, 0, [self.lok_a2.id])]))
        for values in ({'lokasi_utama_id': self.lok_a.id}, {'lokasi_utama_id': self.lok_a2.id},
                       {'lokasi_lain_ids': [(6, 0, [self.lok_a2.id])]}):
            self.assertDitolak(lambda: self.api(self.pamobvit).create(self.vals(**values)), ValidationError)
        self.assertDitolak(lambda: pertama.write({'lokasi_lain_ids': [(4, self.lok_a.id)]}), ValidationError)
        pertama.action_archive()   # destinasi yang diarsipkan tetap memegang titiknya
        self.assertDitolak(lambda: self.api(self.pamobvit).create(
            self.vals(lokasi_utama_id=self.lok_a.id)), ValidationError)

    def test_satwil_tidak_bisa_menautkan_titik_di_luar_aksesnya(self):
        for values in ({'lokasi_utama_id': self.lok_b.id}, {'lokasi_lain_ids': [(6, 0, [self.lok_b.id])]}):
            self.assertDitolak(lambda: self.api(self.u_polsek_a).create(self.vals(**values)), AccessError)
        dest = self.api(self.u_polsek_a).create(self.vals())
        self.assertDitolak(lambda: dest.write({'lokasi_lain_ids': [(4, self.lok_b.id)]}), AccessError)

    def test_destinasi_tetap_terbaca_bila_titik_di_luar_akses_satwil(self):
        """Pamobvit boleh menautkan titik luar wilkum; satwil penanggung jawab tetap bisa membuka form."""
        dest = self.api(self.pamobvit).create(self.vals(
            level_pj='POLSEK', pj_polsek_id=self.polsek_a.id, pj_polres_id=self.polres_a.id,
            lokasi_lain_ids=[(6, 0, [self.lok_b.id])]))
        self.env.flush_all()
        self.env.invalidate_all()
        data = dest.with_user(self.u_polsek_a).web_read({
            'name': {}, 'akses_info': {}, 'wilayah_preview': {},
            'lokasi_utama_id': {'fields': {'display_name': {}}},
            'lokasi_lain_ids': {'fields': {'display_name': {}}}})
        self.assertEqual(data[0]['name'], 'Destinasi uji')
        dest.with_user(self.u_polsek_a).write({'keterangan': 'diubah satwil'})

    def test_pamobvit_hanya_membaca_lokasi_penting(self):
        semua = self.lok_a | self.lok_b
        self.assertEqual(self.Lokasi.with_user(self.pamobvit).search([('id', 'in', semua.ids)]), semua)
        self.assertDitolak(lambda: self.lok_a.with_user(self.pamobvit).write({'nama_lokasi': 'x'}), AccessError)
        for user in self.subdit_lain:
            self.assertFalse(self.Lokasi.with_user(user).search([('id', 'in', semua.ids)]), user.login)
        nama = self.lok_a.with_user(self.pamobvit).with_context(tampilkan_nama_lokasi=True).display_name
        self.assertIn('Objek Uji A', nama)
        cari = self.Lokasi.with_user(self.pamobvit).with_context(tampilkan_nama_lokasi=True)
        self.assertIn(self.lok_b.id, [r[0] for r in cari.name_search('Uji B')])

    def test_notifikasi_tidak_bocor(self):
        dest = self.api(self.u_polsek_a).create(self.vals())
        luar = self.u_polres_b.partner_id | self.subdit_lain.partner_id
        pesan = dest.message_post(body='catatan', message_type='comment', subtype_xmlid='mail.mt_comment',
                                  partner_ids=(luar | self.pamobvit.partner_id).ids)
        penerima = {d['id'] for d in dest._notify_get_recipients(pesan, {})}
        self.assertFalse(penerima & set(luar.ids))
        self.assertIn(self.pamobvit.partner_id.id, penerima)

    # ── Agenda & kesiapan ────────────────────────────────────────────────────
    def _agenda(self, **values):
        today = fields.Date.today()
        data = {'name': 'Agenda uji', 'jenis': 'LIBUR', 'tanggal_mulai': today + timedelta(days=10),
                'tanggal_selesai': today + timedelta(days=14)}
        data.update(values)
        return self.env['petapantau.agenda_wisata'].with_user(self.pamobvit).create(data)

    def _dua_destinasi(self):
        milik_polsek = self.api(self.u_polsek_a).create(self.vals(name='milik polsek'))
        milik_sleman = self.api(self.pamobvit).create(self.vals(
            name='milik sleman', level_pj='POLRES', pj_polres_id=self.polres_b.id,
            latitude=self.titik_b[0], longitude=self.titik_b[1]))
        return milik_polsek, milik_sleman

    def _lembar(self, agenda, destinasi):
        return self.env['petapantau.kesiapan_wisata'].sudo().search(
            [('agenda_id', '=', agenda.id), ('destinasi_id', '=', destinasi.id)])

    def test_agenda_hanya_dikelola_pengelola(self):
        agenda = self._agenda()
        self.assertTrue(agenda.code.startswith('AGW'))
        Agenda = self.env['petapantau.agenda_wisata']
        for user in (self.u_polsek_a, self.u_polres_a, self.viewer):
            self.assertDitolak(lambda: Agenda.with_user(user).create(
                {'name': 'x', 'jenis': 'ACARA', 'tanggal_mulai': '2030-01-01', 'tanggal_selesai': '2030-01-02'}),
                AccessError)
            self.assertDitolak(lambda: agenda.with_user(user).write({'name': 'x'}), AccessError)
            self.assertEqual(agenda.with_user(user).name, 'Agenda uji')
        self.assertDitolak(lambda: self._agenda(tanggal_selesai=fields.Date.today()), ValidationError)
        for user in (self.pamobvit, self.admin):
            self.assertDitolak(agenda.with_user(user).unlink, AccessError)
        for user in self.subdit_lain:
            self.assertDitolak(lambda: Agenda.with_user(user).search([]), AccessError)

    def test_tambah_destinasi_membuat_lembar_dari_template(self):
        agenda, (a, b) = self._agenda(), self._dua_destinasi()
        for user in (self.u_polsek_a, self.viewer):
            self.assertDitolak(lambda: agenda.with_user(user).tambah_destinasi([a.id]), AccessError)
        wizard = self.env['petapantau.wisata.tambah.wizard'].with_user(self.pamobvit).create(
            {'agenda_id': agenda.id, 'destinasi_ids': [(6, 0, [a.id, b.id])]})
        wizard.action_simpan()
        self.assertEqual(len(agenda.sudo().kesiapan_ids), 2)
        jumlah = self.env['petapantau.template_kesiapan'].search_count([])
        lembar = self._lembar(agenda, a)
        self.assertEqual((len(lembar.item_ids), lembar.status), (jumlah, 'BELUM'))
        agenda.tambah_destinasi([a.id])   # tidak boleh ganda
        self.assertEqual(len(agenda.sudo().kesiapan_ids), 2)
        # mengubah template tidak mengubah lembar yang sudah ada
        self.env.ref('petapantau.template_kesiapan_pos').name = 'Diganti'
        self.assertNotIn('Diganti', lembar.item_ids.mapped('name'))
        with self.assertRaises(AccessError):
            self.env['petapantau.kesiapan_wisata'].with_user(self.pamobvit).create(
                {'agenda_id': agenda.id, 'destinasi_id': a.id})

    def test_kesiapan_dibatasi_satwil(self):
        agenda, (a, b) = self._agenda(), self._dua_destinasi()
        agenda.tambah_destinasi([a.id, b.id])
        la, lb = self._lembar(agenda, a), self._lembar(agenda, b)
        self.env.flush_all()
        self.env.invalidate_all()
        Lembar, Butir = self.env['petapantau.kesiapan_wisata'], self.env['petapantau.kesiapan_item']
        harapan = {self.admin: la | lb, self.pamobvit: la | lb, self.viewer: la | lb,
                   self.u_polsek_a: la, self.u_polres_a: la, self.u_polres_b: lb,
                   self.u_polres_kosong: Lembar}
        for user, wajib in harapan.items():
            # tiap permintaan web memakai cache baru; daftar one2many tidak boleh terbawa antarpengguna di tes
            self.env.invalidate_all()
            self.assertEqual(set(Lembar.with_user(user).search([('agenda_id', '=', agenda.id)]).ids),
                             set(wajib.ids), user.login)
            terlihat = Butir.with_user(user).search([('kesiapan_id', 'in', (la | lb).ids)])
            self.assertEqual(set(terlihat.sudo().kesiapan_id.ids), set(wajib.ids), user.login)
            rekap = agenda.with_user(user)
            self.assertEqual((rekap.jumlah_destinasi, rekap.jumlah_belum), (len(wajib), len(wajib)), user.login)
            data = rekap.web_read({'jumlah_destinasi': {}, 'kesiapan_ids': {'fields': {
                'destinasi_id': {'fields': {'display_name': {}}}, 'pj_label': {}, 'status': {}}}})
            self.assertEqual(len(data[0]['kesiapan_ids']), len(wajib), user.login)
        butir_lain = lb.item_ids[0]
        self.assertDitolak(lambda: butir_lain.with_user(self.u_polsek_a).write({'status': 'PROSES'}), AccessError)
        self.assertDitolak(lambda: lb.with_user(self.u_polsek_a).write({'catatan': 'x'}), AccessError)
        self.assertDitolak(lambda: la.item_ids[0].with_user(self.viewer).write({'status': 'PROSES'}), AccessError)

    def test_isian_butir_dan_status_lembar(self):
        agenda, (a, _b) = self._agenda(), self._dua_destinasi()
        agenda.tambah_destinasi([a.id])
        lembar = self._lembar(agenda, a).with_user(self.u_polsek_a)
        personel = lembar.item_ids.filtered('minta_jumlah')[:1]
        lain = lembar.item_ids - personel
        self.assertDitolak(lambda: personel.write({'status': 'SELESAI'}), ValidationError)
        self.assertDitolak(lambda: lain[0].write({'status': 'TIDAK_PERLU'}), ValidationError)
        self.assertDitolak(lambda: personel.write({'jumlah': -1}), ValidationError)
        for values in ({'name': 'x'}, {'minta_jumlah': False}, {'diubah_oleh': self.admin.id}):
            self.assertDitolak(lambda: personel.write(values), AccessError)
        self.assertDitolak(lambda: lembar.write({'destinasi_id': _b.id}), AccessError)
        self.assertDitolak(lambda: lembar.write({'item_ids': [fields.Command.delete(lain[0].id)]}), AccessError)
        self.assertDitolak(lambda: lembar.write({'item_ids': [fields.Command.create({'name': 'baru'})]}), AccessError)

        personel.write({'status': 'SELESAI', 'jumlah': 12, 'catatan': 'unsur gabungan'})
        self.assertEqual(lembar.status, 'SEBAGIAN')
        self.assertEqual(personel.sudo().diubah_oleh, self.u_polsek_a)
        jejak = ' '.join(lembar.sudo().message_ids.mapped('body'))
        self.assertIn('unsur gabungan', jejak)
        lain[0].write({'status': 'TIDAK_PERLU', 'catatan': 'tidak relevan'})
        lain[1:].write({'status': 'SELESAI'})
        self.assertEqual((lembar.status, lembar.progres), ('SIAP', 100))
        # semua "Tidak Perlu" tidak boleh dianggap siap
        lembar.item_ids.write({'status': 'TIDAK_PERLU', 'catatan': 'uji'})
        self.assertEqual((lembar.status, lembar.progres), ('SEBAGIAN', 0))

    def test_lembar_terkunci_setelah_agenda_lewat(self):
        agenda, (a, _b) = self._agenda(), self._dua_destinasi()
        agenda.tambah_destinasi([a.id])
        lembar = self._lembar(agenda, a)
        kemarin = fields.Date.today() - timedelta(days=2)
        agenda.write({'tanggal_mulai': kemarin - timedelta(days=3), 'tanggal_selesai': kemarin})
        self.env.flush_all()
        self.env.invalidate_all()
        butir = lembar.item_ids[1]
        self.assertTrue(lembar.with_user(self.u_polsek_a).terkunci)
        self.assertDitolak(lambda: butir.with_user(self.u_polsek_a).write({'status': 'PROSES'}), AccessError)
        self.assertDitolak(lambda: lembar.with_user(self.u_polsek_a).write({'catatan': 'x'}), AccessError)
        butir.with_user(self.pamobvit).write({'status': 'PROSES'})
        self.assertEqual(agenda.waktu, 'LEWAT')
        self.assertIn(agenda, self.env['petapantau.agenda_wisata'].search([('waktu', '=', 'LEWAT')]))
        self.assertNotIn(agenda, self.env['petapantau.agenda_wisata'].search(
            [('waktu', 'in', ['AKAN', 'BERLANGSUNG'])]))

    def test_keluarkan_hanya_lembar_kosong(self):
        agenda, (a, b) = self._agenda(), self._dua_destinasi()
        agenda.tambah_destinasi([a.id, b.id])
        la, lb = self._lembar(agenda, a), self._lembar(agenda, b)
        self.assertDitolak(lambda: la.with_user(self.u_polsek_a).action_keluarkan(), AccessError)
        la.item_ids[1].with_user(self.u_polsek_a).write({'status': 'PROSES'})
        self.assertDitolak(lambda: la.with_user(self.pamobvit).action_keluarkan(), UserError)
        lb.with_user(self.pamobvit).action_keluarkan()
        self.assertFalse(lb.exists())
        self.assertTrue(la.exists())

    # ── Dashboard & rekap sekitar ────────────────────────────────────────────
    RAHASIA = 'ZZRAHASIA'

    def _kriminal(self, titik, desa, hari=5):
        sumber = self.env['petapantau.sumber_dokumen'].create(
            {'name': 'Sumber uji', 'tipe_sumber': 'KRIMINALITAS', 'tahun': str(fields.Date.today().year)})
        subdit = self.env['petapantau.subdit'].create({'name': 'Subdit uji'})
        status = self.env['petapantau.sub_status_perkara'].create({'name': 'Lidik uji', 'status_perkara': 'PROSES'})
        kategori = self.env['petapantau.kategori_kriminal'].create({'name': 'Kategori Uji Rekap'})
        return self.env['petapantau.kriminalitas'].create({
            'no_lp': '%s/%s/%d' % (self.RAHASIA, titik, hari), 'tempat_kejadian': self.RAHASIA,
            'korban': self.RAHASIA, 'latitude': titik[0], 'longitude': titik[1], 'kategori_id': kategori.id,
            'tanggal_kejadian': fields.Datetime.now() - timedelta(days=hari),
            'sumber_dokumen_id': sumber.id, 'subdit_id': subdit.id, 'sub_status_perkara_id': status.id,
            'kabupaten_id': desa.kecamatan_id.kabupaten_id.id, 'kecamatan_id': desa.kecamatan_id.id,
            'desa_id': desa.id})

    def _data(self, user, dest, **filters):
        hasil = self.api(user).get_dashboard_data(filters)
        return hasil, next((i for i in hasil['items'] if i['id'] == dest.id), None)

    def test_rekap_menghitung_dalam_radius_dan_periode(self):
        dest = self.api(self.u_polsek_a).create(self.vals(radius_m=300))
        _h, sebelum = self._data(self.u_polsek_a, dest)
        awal = sebelum['rekap']['kriminalitas']['jumlah']
        y, x = self.titik_a
        self._kriminal((y + 0.001, x), self.desa_a)          # sekitar 110 m: terhitung
        self._kriminal((y + 0.010, x), self.desa_a, hari=6)  # sekitar 1,1 km: di luar radius
        self._kriminal((y, x + 0.001), self.desa_a, hari=200)  # di luar periode
        self.env.flush_all()
        _h, sesudah = self._data(self.u_polsek_a, dest)
        self.assertEqual(sesudah['rekap']['kriminalitas']['jumlah'], awal + 1)
        _h, panjang = self._data(self.u_polsek_a, dest, date_from=str(fields.Date.today() - timedelta(days=365)))
        self.assertEqual(panjang['rekap']['kriminalitas']['jumlah'], awal + 2)

    def test_rekap_sama_untuk_semua_peran_tanpa_membuka_detail(self):
        dest = self.api(self.pamobvit).create(self.vals(
            level_pj='POLSEK', pj_polsek_id=self.polsek_a.id, pj_polres_id=self.polres_a.id))
        self._kriminal((self.titik_a[0] + 0.001, self.titik_a[1]), self.desa_a)
        self.env.flush_all()
        rekap = []
        for user in (self.admin, self.pamobvit, self.u_polres_a, self.u_polsek_a, self.viewer):
            self.env.invalidate_all()
            hasil, item = self._data(user, dest)
            rekap.append(item['rekap'])
            teks = json.dumps(hasil)
            for terlarang in (self.RAHASIA, 'no_lp', 'tempat_kejadian', 'korban'):
                self.assertNotIn(terlarang, teks, user.login)
        self.assertTrue(all(r == rekap[0] for r in rekap))
        self.assertGreaterEqual(rekap[0]['kriminalitas']['jumlah'], 1)
        self.assertEqual(set(rekap[0]['kriminalitas']), {'jumlah', 'kategori', 'jam'})
        self.assertEqual(set(rekap[0]['patroli']), {'titik', 'terakhir'})

    def test_dashboard_hanya_destinasi_yang_boleh_dibaca(self):
        a, b = self._dua_destinasi()
        for user, wajib in [(self.u_polsek_a, {a.id}), (self.u_polres_b, {b.id}), (self.viewer, {a.id, b.id}),
                            (self.u_polres_kosong, set())]:
            self.env.invalidate_all()
            hasil = self.api(user).get_dashboard_data({})
            self.assertEqual({i['id'] for i in hasil['items']} & {a.id, b.id}, wajib, user.login)
        for user in self.subdit_lain:
            self.assertDitolak(lambda: self.api(user).get_dashboard_data({}), AccessError)
            self.assertDitolak(lambda: self.api(user).get_agenda_pilihan(), AccessError)

    def test_status_kesiapan_di_dashboard(self):
        agenda, (a, b) = self._agenda(), self._dua_destinasi()
        agenda.tambah_destinasi([a.id])
        self._lembar(agenda, a).item_ids[1].write({'status': 'PROSES'})
        hasil = self.api(self.pamobvit).get_dashboard_data({'agenda_id': agenda.id})
        status = {i['id']: i['status'] for i in hasil['items']}
        self.assertEqual((status[a.id], status[b.id]), ('SEBAGIAN', 'TIDAK_TERLIBAT'))
        saring = self.api(self.pamobvit).get_dashboard_data({'agenda_id': agenda.id, 'kesiapan': 'SEBAGIAN'})
        self.assertIn(a.id, [i['id'] for i in saring['items']])
        self.assertNotIn(b.id, [i['id'] for i in saring['items']])
        self.api(self.pamobvit).get_dashboard_data({'agenda_id': 'x', 'jenis_id': '1 OR 1', 'date_from': 'zz'})

    def test_jangkauan_area_dan_radius_satwil_dibatasi(self):
        """Mencegah satwil menambah bidang di lokasi jauh untuk menggali rekap kejadiannya."""
        y, x = self.titik_a
        by, bx = self.titik_b

        def kotak(lat, lng, d=0.0015):
            return mapping(box(lng - d, lat - d, lng + d, lat + d))['coordinates']

        jauh = json.dumps({'type': 'MultiPolygon', 'coordinates': [kotak(y, x), kotak(by, bx)]})
        for user in (self.u_polsek_a, self.u_polres_a):
            self.assertDitolak(lambda: self.api(user).create(self.vals(area_geojson=jauh)), ValidationError)
            self.assertDitolak(lambda: self.api(user).create(self.vals(radius_m=2500)), ValidationError)
        dest = self.api(self.u_polsek_a).create(self.vals())
        self.assertDitolak(lambda: dest.write({'area_geojson': jauh}), ValidationError)
        self.assertDitolak(lambda: dest.write({'radius_m': 4000}), ValidationError)
        self.assertTrue(self.api(self.pamobvit).create(self.vals(area_geojson=jauh, radius_m=4000)))

    def test_data_kalender_mengikuti_hak_akses(self):
        agenda, (a, b) = self._agenda(), self._dua_destinasi()
        agenda.tambah_destinasi([a.id, b.id])
        self._lembar(agenda, a).item_ids[1].write({'status': 'PROSES'})
        self.env.flush_all()
        for user, wajib in [(self.pamobvit, {a.id, b.id}), (self.u_polsek_a, {a.id}), (self.u_polres_b, {b.id}),
                            (self.u_polres_kosong, set())]:
            self.env.invalidate_all()
            kalender = self.api(user).get_dashboard_data({})['kalender']
            item = next(x for x in kalender['agenda'] if x['id'] == agenda.id)
            self.assertEqual({x['destinasi_id'] for x in item['lembar']} & {a.id, b.id}, wajib, user.login)
            self.assertFalse(any(x['siap'] for x in item['lembar'] if x['destinasi_id'] in wajib))
        # filter kesiapan tidak mempersempit kalender; rentang minimal enam bulan
        kalender = self.api(self.pamobvit).get_dashboard_data({'kesiapan': 'SIAP'})['kalender']
        item = next(x for x in kalender['agenda'] if x['id'] == agenda.id)
        self.assertEqual({x['destinasi_id'] for x in item['lembar']} & {a.id, b.id}, {a.id, b.id})
        dari, sampai = fields.Date.to_date(kalender['dari']), fields.Date.to_date(kalender['sampai'])
        self.assertEqual(dari.day, 1)
        self.assertTrue(150 <= (sampai - dari).days <= 400, (dari, sampai))
