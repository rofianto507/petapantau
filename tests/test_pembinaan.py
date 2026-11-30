"""Tes Pembinaan Pendidikan (tidak bergantung pada data demo)."""
import json
from datetime import timedelta
from unittest.mock import patch

from dateutil.relativedelta import relativedelta
from shapely.geometry import shape

from odoo import fields
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import Form, TransactionCase, new_test_user, tagged

DITOLAK = (AccessError, UserError, ValidationError)


@tagged('post_install', '-at_install', 'petapantau')
class TestPembinaan(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        env = cls.env
        cls.Kegiatan = env['petapantau.kegiatan_pembinaan']
        cls.topik = env.ref('petapantau.topik_pembinaan_narkoba')
        cls.polres_a = env.ref('petapantau.polresta_yogyakarta')
        cls.polres_b = env.ref('petapantau.polresta_sleman')
        Polsek = env['petapantau.polsek']
        cls.polsek_a = Polsek.search([('polres_id', '=', cls.polres_a.id), ('name', 'ilike', 'Gondokusuman')], limit=1)
        cls.polsek_a2 = Polsek.search([('polres_id', '=', cls.polres_a.id), ('id', '!=', cls.polsek_a.id)], limit=1)
        cls.polsek_b = Polsek.search([('polres_id', '=', cls.polres_b.id)], limit=1)
        Desa = env['petapantau.desa']
        cls.desa_a = Desa.search([('kecamatan_id.polsek_id', '=', cls.polsek_a.id)], order='code', limit=1)
        cls.desa_b = Desa.search([('kecamatan_id.polsek_id', '=', cls.polsek_b.id)], order='code', limit=1)
        cls.kat = env['petapantau.kategori_lokasi'].create({'name': 'Sekolah Uji', 'untuk_pendidikan': True})
        cls.kat_lain = env['petapantau.kategori_lokasi'].create({'name': 'Pasar Uji'})
        cls.sekolah_a = cls._lokasi('Sekolah Uji A', cls.desa_a)
        cls.sekolah_b = cls._lokasi('Sekolah Uji B', cls.desa_b)
        cls.pasar = cls._lokasi('Pasar Uji', cls.desa_a, kategori=cls.kat_lain)

        def user(login, group, **values):
            return new_test_user(env, login=login, groups='base.group_user,petapantau.%s' % group, **values)

        cls.admin = user('uji.p.admin', 'group_admin')
        cls.binmas = user('uji.p.binmas', 'group_subdit_binmas')
        cls.u_polres_a = user('uji.p.polres.a', 'group_polres', polres_id=cls.polres_a.id)
        cls.u_polres_b = user('uji.p.polres.b', 'group_polres', polres_id=cls.polres_b.id)
        cls.u_polsek_a = user('uji.p.polsek.a', 'group_polsek', polres_id=cls.polres_a.id,
                              polsek_id=cls.polsek_a.id)
        cls.u_kosong = user('uji.p.polres.kosong', 'group_polres')
        cls.viewer = user('uji.p.viewer', 'group_viewer')
        cls.subdit_lain = (user('uji.p.subdit', 'group_subdit') | user('uji.p.pamobvit', 'group_subdit_pamobvit')
                           | user('uji.p.intel', 'group_subdit_intel'))

    @classmethod
    def _titik(cls, desa):
        point = shape(json.loads(desa.geometry)).representative_point()
        return round(point.y, 6), round(point.x, 6)

    @classmethod
    def _lokasi(cls, nama, desa, kategori=None, titik=None):
        lat, lng = titik or cls._titik(desa)
        return cls.env['petapantau.lokasi_penting'].create({
            'nama_lokasi': nama, 'kategori_id': (kategori or cls.kat).id, 'latitude': lat, 'longitude': lng,
            'kabupaten_id': desa.kecamatan_id.kabupaten_id.id, 'kecamatan_id': desa.kecamatan_id.id,
            'desa_id': desa.id})

    def api(self, user):
        return self.Kegiatan.with_user(user)

    def vals(self, lokasi=None, hari=10, **values):
        data = {'lokasi_id': (lokasi or self.sekolah_a).id, 'topik_id': self.topik.id,
                'tanggal': fields.Date.today() - timedelta(days=hari), 'jumlah_peserta': 40}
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

    def dashboard(self, user, **filters):
        data = self.api(user).get_dashboard_data(dict(filters, kategori_id=self.kat.id))
        return {item['id']: item for item in data['items']}

    # ── Isian ────────────────────────────────────────────────────────────────
    def test_form_mengisi_pelaksana_otomatis(self):
        harapan = [(self.u_polsek_a, ('POLSEK', self.polsek_a)),
                   (self.u_polres_a, ('POLRES', self.env['petapantau.polsek'])),
                   (self.binmas, ('POLDA', self.env['petapantau.polsek']))]
        for user, (level, polsek) in harapan:
            with Form(self.api(user)) as form:
                form.lokasi_id = self.sekolah_a.with_user(user)
                form.topik_id = self.topik
            data = form.record.sudo()
            self.assertEqual((data.level_pj, data.pj_polsek_id), (level, polsek), user.login)
            self.assertTrue(data.code.startswith('PBN'))

    def test_isian_tidak_sah_ditolak(self):
        for values in ({'lokasi_id': self.pasar.id}, {'tanggal': fields.Date.today() + timedelta(days=2)},
                       {'jumlah_peserta': -1}):
            self.assertDitolak(lambda: self.api(self.binmas).create(self.vals(**values)), ValidationError)

    # ── Hak akses ────────────────────────────────────────────────────────────
    def test_catat_hanya_di_wilayah_dan_atas_nama_sendiri(self):
        for user, values in [
            (self.u_polsek_a, self.vals(self.sekolah_b)),                       # di luar wilayah
            (self.u_polres_a, self.vals(self.sekolah_b)),
            (self.u_polsek_a, self.vals(level_pj='POLDA')),                     # atas nama satuan lain
            (self.u_polsek_a, self.vals(level_pj='POLSEK', pj_polres_id=self.polres_a.id,
                                        pj_polsek_id=self.polsek_a2.id)),
            (self.u_polres_a, self.vals(level_pj='POLRES', pj_polres_id=self.polres_b.id)),
            (self.viewer, self.vals()),
        ]:
            self.assertDitolak(lambda: self.api(user).create(dict(values)), AccessError)
        # akun tanpa satuan: sudah ditolak pemeriksaan pelaksana sebelum record rule
        self.assertDitolak(lambda: self.api(self.u_kosong).create(self.vals()))
        bawahan = self.api(self.u_polres_a).create(self.vals(
            level_pj='POLSEK', pj_polsek_id=self.polsek_a.id))
        self.assertDitolak(lambda: bawahan.write({'lokasi_id': self.sekolah_b.id}), AccessError)
        self.assertDitolak(lambda: bawahan.write({'level_pj': 'POLDA'}), AccessError)

    def test_lihat_menurut_wilayah_ubah_menurut_pelaksana(self):
        oleh_polda = self.api(self.binmas).create(self.vals())
        oleh_polsek = self.api(self.u_polsek_a).create(self.vals())
        di_sleman = self.api(self.binmas).create(self.vals(self.sekolah_b))
        ids = (oleh_polda | oleh_polsek | di_sleman).ids
        harapan = {self.admin: ids, self.binmas: ids, self.viewer: ids,
                   self.u_polsek_a: [oleh_polda.id, oleh_polsek.id],
                   self.u_polres_a: [oleh_polda.id, oleh_polsek.id],
                   self.u_polres_b: [di_sleman.id], self.u_kosong: []}
        self.env.flush_all()
        self.env.invalidate_all()
        for user, boleh in harapan.items():
            self.assertEqual(set(self.api(user).search([('id', 'in', ids)]).ids), set(boleh), user.login)
        # kegiatan Polda di wilayahnya: boleh dilihat, tidak boleh diubah
        for user in (self.u_polsek_a, self.u_polres_a, self.viewer):
            self.assertDitolak(lambda: oleh_polda.with_user(user).write({'jumlah_peserta': 1}), AccessError)
        self.assertFalse(oleh_polda.with_user(self.u_polsek_a).ui_bisa_diubah)
        oleh_polsek.with_user(self.u_polres_a).write({'jumlah_peserta': 55})    # Polres membawahi Polsek
        oleh_polsek.with_user(self.u_polsek_a).action_archive()
        for user in self.subdit_lain:
            self.assertDitolak(lambda: self.api(user).search([]), AccessError)
            self.assertDitolak(lambda: self.api(user).get_dashboard_data({}), AccessError)
        for user in (self.admin, self.binmas, self.u_polsek_a):
            self.assertDitolak(oleh_polda.with_user(user).unlink, AccessError)

    def test_binmas_hanya_membaca_lokasi_penting(self):
        self.assertTrue(self.sekolah_b.with_user(self.binmas).read(['nama_lokasi']))
        self.assertDitolak(lambda: self.sekolah_b.with_user(self.binmas).write({'nama_lokasi': 'x'}), AccessError)

    # ── Dashboard ────────────────────────────────────────────────────────────
    def test_status_mengikuti_kegiatan_terakhir(self):
        today = fields.Date.today()
        batas = today - relativedelta(months=6)
        self.assertEqual(self.Kegiatan._status(None, today), 'BELUM')
        self.assertEqual(self.Kegiatan._status(batas, today), 'SUDAH')
        self.assertEqual(self.Kegiatan._status(batas - timedelta(days=1), today), 'ULANG')

        self.assertEqual(self.dashboard(self.binmas)[self.sekolah_a.id]['status'], 'BELUM')
        self.api(self.binmas).create(self.vals(hari=300))
        self.assertEqual(self.dashboard(self.binmas)[self.sekolah_a.id]['status'], 'ULANG')
        baru = self.api(self.u_polsek_a).create(self.vals(hari=5))
        item = self.dashboard(self.binmas)[self.sekolah_a.id]
        self.assertEqual((item['status'], item['jumlah_kegiatan']), ('SUDAH', 2))
        baru.action_archive()    # salah catat diarsipkan: tidak lagi dihitung
        self.assertEqual(self.dashboard(self.binmas)[self.sekolah_a.id]['status'], 'ULANG')

    def test_dashboard_sesuai_wilayah_dan_status_sama(self):
        self.api(self.binmas).create(self.vals())
        semua = self.dashboard(self.binmas)
        self.assertEqual(set(semua), {self.sekolah_a.id, self.sekolah_b.id})    # pasar tidak ikut
        self.assertEqual(list(semua)[0], self.sekolah_b.id)                     # belum pernah di atas
        for user in (self.admin, self.viewer):
            self.assertEqual({k: v['status'] for k, v in self.dashboard(user).items()},
                             {k: v['status'] for k, v in semua.items()})
        for user in (self.u_polsek_a, self.u_polres_a):
            items = self.dashboard(user)
            self.assertEqual(set(items), {self.sekolah_a.id}, user.login)
            self.assertEqual(items[self.sekolah_a.id]['status'], 'SUDAH', user.login)
        self.assertFalse(self.dashboard(self.viewer)[self.sekolah_a.id]['boleh_catat'])
        self.assertEqual(set(self.dashboard(self.binmas, status='BELUM')), {self.sekolah_b.id})
        self.assertEqual(set(self.dashboard(self.binmas, polres_id=self.polres_a.id)), {self.sekolah_a.id})

    def test_sekitar_hanya_angka_dan_tidak_bisa_dipakai_mengintip(self):
        lat, lng = self._titik(self.desa_a)
        self.env['petapantau.kriminalitas'].create({
            'no_lp': 'ZZRAHASIA/LP/1', 'jenis_lp': 'LP A',
            'sub_status_perkara_id': self.env['petapantau.sub_status_perkara'].create(
                {'name': 'Sub uji', 'status_perkara': 'PROSES'}).id, 'latitude': lat, 'longitude': lng,
            'tanggal_kejadian': fields.Datetime.now() - timedelta(days=3),
            'kategori_id': self.env['petapantau.kategori_kriminal'].create({'name': 'Kategori uji'}).id,
            'subdit_id': self.env['petapantau.subdit'].create({'name': 'Subdit uji'}).id,
            'sumber_dokumen_id': self.env['petapantau.sumber_dokumen'].create(
                {'name': 'Dok uji', 'tipe_sumber': 'KRIMINALITAS', 'tahun': str(fields.Date.today().year)}).id,
            'kabupaten_id': self.desa_a.kecamatan_id.kabupaten_id.id,
            'kecamatan_id': self.desa_a.kecamatan_id.id, 'desa_id': self.desa_a.id})
        self.env.flush_all()
        hasil = self.api(self.binmas).get_sekitar(self.sekolah_a.id)
        self.assertGreaterEqual(hasil['kriminalitas']['jumlah'], 1)
        self.assertIn('Kategori uji', json.dumps(hasil))
        self.assertNotIn('ZZRAHASIA', json.dumps(hasil))
        self.assertEqual(hasil, self.api(self.u_polsek_a).get_sekitar(self.sekolah_a.id))
        # lokasi milik wilayah lain, bukan sekolah, atau akun tanpa akses
        self.assertDitolak(lambda: self.api(self.u_polsek_a).get_sekitar(self.sekolah_b.id), AccessError)
        self.assertFalse(self.api(self.binmas).get_sekitar(self.pasar.id))
        for user in self.subdit_lain:
            self.assertDitolak(lambda: self.api(user).get_sekitar(self.sekolah_a.id), AccessError)
        # lokasi didaftarkan di wilayah sendiri tetapi titiknya di kecamatan lain: tidak dihitung
        palsu = self._lokasi('Titik palsu', self.desa_a, titik=self._titik(self.desa_b))
        self.assertFalse(self.api(self.u_polsek_a).get_sekitar(palsu.id))

    # ── Lapisan peta untuk Binmas & Pamobvit ─────────────────────────────────
    def _siapkan_lapisan(self):
        lat, lng = self._titik(self.desa_a)
        kategori = self.env['petapantau.kategori_kriminal'].create({'name': 'Kategori lapisan'})
        kasus = self.env['petapantau.kriminalitas'].create({
            'no_lp': 'ZZRAHASIA/LP/2', 'jenis_lp': 'LP A', 'korban': 'ZZRAHASIA korban',
            'latitude': lat, 'longitude': lng, 'tanggal_kejadian': '2021-03-10 05:00:00',
            'kategori_id': kategori.id,
            'sub_status_perkara_id': self.env['petapantau.sub_status_perkara'].create(
                {'name': 'Sub uji', 'status_perkara': 'PROSES'}).id,
            'subdit_id': self.env['petapantau.subdit'].create({'name': 'Subdit uji'}).id,
            'sumber_dokumen_id': self.env['petapantau.sumber_dokumen'].create(
                {'name': 'Dok uji', 'tipe_sumber': 'KRIMINALITAS', 'tahun': '2021'}).id,
            'kabupaten_id': self.desa_a.kecamatan_id.kabupaten_id.id,
            'kecamatan_id': self.desa_a.kecamatan_id.id, 'desa_id': self.desa_a.id})
        self.env.flush_all()
        # periode lampau agar tidak tercampur data lain
        filters = {'lapisan': ['patroli', 'titik', 'heat'], 'date_from': '2021-03-01', 'date_to': '2021-03-31'}
        return kasus, filters, (lat, lng)

    def test_lapisan_ringkas_hanya_posisi_jenis_waktu(self):
        kasus, filters, (lat, lng) = self._siapkan_lapisan()
        pamobvit = new_test_user(self.env, login='uji.p.lapisan',
                                 groups='base.group_user,petapantau.group_subdit_pamobvit')
        hasil = self._lapisan(self.binmas).get_lapisan(filters)
        self.assertEqual(self._lapisan(pamobvit).get_lapisan(filters), hasil)
        self.assertEqual(set(hasil), {'patroli', 'titik', 'heat'})
        self.assertEqual(hasil['titik']['total'], 1)
        self.assertEqual(hasil['titik']['records'], [{
            'latitude': lat, 'longitude': lng, 'tanggal_kejadian': '2021-03-10 05:00:00',
            'jenis': 'Kategori lapisan'}])
        self.assertEqual(hasil['heat']['records'], [{'latitude': lat, 'longitude': lng}])
        self.assertNotIn('ZZRAHASIA', json.dumps(hasil))
        # hak aksesnya sendiri tidak bertambah
        for user in (self.binmas, pamobvit):
            self.assertFalse(self.env['petapantau.kriminalitas'].with_user(user).search([('id', '=', kasus.id)]))
            self.assertDitolak(lambda: kasus.with_user(user).read(['no_lp']), AccessError)
            self.assertDitolak(lambda: self.env['petapantau.lokasi_patroli'].with_user(user).search([]),
                               AccessError)

    def _lapisan(self, user):
        return self.env['petapantau.lapisan_peta'].with_user(user)

    def test_lapisan_ringkas_filter_dan_peran_lain(self):
        _kasus, filters, _titik = self._siapkan_lapisan()
        api = self._lapisan(self.binmas)

        def jumlah(**tambahan):
            return api.get_lapisan(dict(filters, **tambahan))['titik']['total']

        self.assertEqual(jumlah(kecamatan_id=self.desa_a.kecamatan_id.id), 1)
        self.assertEqual(jumlah(kecamatan_id=self.desa_b.kecamatan_id.id), 0)
        self.assertEqual(jumlah(date_from='2021-04-01', date_to='2021-04-30'), 0)
        self.assertEqual(jumlah(polres_id="1 OR 1=1", domain=[('id', '>', 0)]), 1)    # isian ngawur diabaikan
        self.assertEqual(api.get_lapisan(dict(filters, lapisan=['patroli', 'lainnya'])).keys(), {'patroli'})
        self.assertEqual(api.get_lapisan({}), {})
        lain = (self.env.ref('base.user_admin') | self.admin | self.viewer | self.u_polres_a | self.u_polsek_a
                | new_test_user(self.env, login='uji.p.biasa', groups='base.group_user')
                | new_test_user(self.env, login='uji.p.sp', groups='base.group_user,petapantau.group_subdit_patroli')
                | self.subdit_lain.filtered(
                    lambda u: not u.has_group('petapantau.group_subdit_pamobvit')))
        for user in lain:
            if user.has_group('petapantau.group_subdit_binmas') or user.has_group('petapantau.group_subdit_pamobvit'):
                continue    # admin bawaan bisa saja diberi grup subdit di database tertentu
            self.assertDitolak(lambda: self._lapisan(user).get_lapisan(dict(filters)), AccessError)

    # ── Analisis AI (panggilan Gemini selalu ditiru) ─────────────────────────
    def _ai(self, user):
        return self.env['petapantau.ai_analisis'].with_user(user)

    def _konteks_ai(self):
        return {'mode': 'pendidikan', 'filters': {'kategori_id': str(self.kat.id)}}

    def _siapkan_ai(self):
        self.api(self.u_polsek_a).create(self.vals(hari=20, catatan='ZZRAHASIA catatan', jumlah_peserta=321))
        self.sekolah_a.write({'nama_lokasi': 'ZZRAHASIA Sekolah Satu', 'alamat_lengkap': 'ZZRAHASIA alamat',
                              'hp_kontak': 'ZZRAHASIA hp', 'keterangan': 'ZZRAHASIA ket'})
        self.sekolah_b.write({'nama_lokasi': 'ZZRAHASIA Sekolah Dua'})
        self.env.flush_all()

    def test_ai_tidak_mengirim_nama_dan_catatan(self):
        self._siapkan_ai()
        lat, lng = self._titik(self.desa_a)
        for user in (self.binmas, self.viewer, self.u_polsek_a):
            teks = self._ai(user).pratinjau(self._konteks_ai())['data']
            for terlarang in ('ZZRAHASIA', str(lat), str(lng)):
                self.assertNotIn(terlarang, teks, (user.login, terlarang))
        data = json.loads(self._ai(self.binmas).pratinjau(self._konteks_ai())['data'])
        self.assertEqual(data['peta'], 'Peta Pembinaan Pendidikan')
        self.assertEqual([s['kode'] for s in data['rincian_sekolah']], ['SKL-01', 'SKL-02'])
        self.assertEqual(data['rincian_sekolah'][0]['status'], 'Belum Pernah')
        self.assertEqual(data['kegiatan_12_bulan']['total_peserta'], 321)
        # satwil hanya merekap sekolah di wilayahnya
        satwil = json.loads(self._ai(self.u_polsek_a).pratinjau(self._konteks_ai())['data'])
        self.assertEqual(satwil['total_sekolah_dan_kampus'], 1)
        for user in self.subdit_lain:
            self.assertDitolak(lambda: self._ai(user).pratinjau(self._konteks_ai()), AccessError)
        self.assertDitolak(lambda: self._ai(self.u_kosong).pratinjau(self._konteks_ai()), UserError)

    def test_ai_mengembalikan_nama_sekolah(self):
        self._siapkan_ai()
        self.env['ir.config_parameter'].sudo().set_param('petapantau.gemini_api_key', 'kunci-uji')
        jawaban = {'judul': 'Prioritas SKL-01', 'status': 'perlu_perhatian', 'alasan_status': 'a',
                   'ringkasan': 'skl 02 sudah dibina; SKL-99 tidak dikenal', 'temuan': [],
                   'wilayah_prioritas': [{'wilayah': 'SKL-01', 'alasan': 'x'}], 'rekomendasi': []}

        class Respons:
            def raise_for_status(self):
                pass

            def json(self):
                return {'candidates': [{'content': {'parts': [{'text': json.dumps(jawaban)}]}}]}

        with patch('odoo.addons.petapantau.models.ai_analisis.requests.post', return_value=Respons()) as post:
            hasil = self._ai(self.binmas).analisis(self._konteks_ai())
        kiriman = post.call_args.kwargs['json']
        self.assertNotIn('ZZRAHASIA', json.dumps(kiriman))
        instruksi = kiriman['systemInstruction']['parts'][0]['text']
        self.assertIn('JANGAN melabeli sekolah', instruksi)
        self.assertNotIn('DTW-01', instruksi)    # instruksi pariwisata tidak ikut
        record = self.env['petapantau.ai_analisis'].browse(hasil['id'])
        isi = json.loads(record.hasil_json)
        self.assertEqual(record.mode, 'pendidikan')
        self.assertEqual(record.judul, 'Prioritas ZZRAHASIA Sekolah Dua')
        self.assertEqual(isi['wilayah_prioritas'][0]['wilayah'], 'ZZRAHASIA Sekolah Dua')
        self.assertEqual(isi['ringkasan'], 'ZZRAHASIA Sekolah Satu sudah dibina; SKL-99 tidak dikenal')
        self.assertNotIn('ZZRAHASIA', record.data_json)
        # lampiran PDF memakai nama dari padanan yang tersimpan di server
        rincian = record.data_laporan()['lampiran'][-1]
        self.assertEqual([b[0] for b in rincian['baris']], ['ZZRAHASIA Sekolah Dua', 'ZZRAHASIA Sekolah Satu'])
        self.assertFalse(record.data_laporan()['tanpa_nama'])
        record.sudo().alias_json = False    # riwayat lama tanpa padanan: tampil sebagai kode
        self.assertEqual(record.data_laporan()['lampiran'][-1]['baris'][0][0], 'SKL-01')
        self.assertTrue(record.data_laporan()['tanpa_nama'])
