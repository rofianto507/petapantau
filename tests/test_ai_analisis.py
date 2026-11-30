"""Tes Analisis AI. Tidak ada permintaan jaringan: panggilan ke Gemini selalu ditiru."""
import json
from unittest.mock import patch

import requests

from odoo import fields
from odoo.exceptions import AccessError, UserError
from odoo.tests import TransactionCase, new_test_user, tagged

from odoo.addons.petapantau.models.ai_lampiran import kartu, per_bulan

POST = 'odoo.addons.petapantau.models.ai_analisis.requests.post'
KUNCI = 'kunci-uji-tidak-asli'
MODES = ('umum', 'kriminal', 'bencana', 'lalin', 'patroli', 'lokasi')
RAHASIA = 'ZZRAHASIA'


class _Respons:
    status_code = 200

    def __init__(self, hasil):
        self._hasil = hasil

    def raise_for_status(self):
        pass

    def json(self):
        return {'candidates': [{'content': {'parts': [{'text': json.dumps(self._hasil)}]}}]}


JAWABAN = {
    'judul': 'Judul uji', 'status': 'baik', 'alasan_status': 'a', 'ringkasan': '<img src=x onerror=1>',
    'temuan': [{'judul': 't', 'detail': 'd', 'tingkat': 'aneh'}, 'bukan objek'],
    'rekomendasi': [{'aksi': 'x', 'alasan': 'y', 'prioritas': 'tinggi'}],
}


@tagged('post_install', '-at_install', 'petapantau')
class TestAiAnalisis(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.Ai = cls.env['petapantau.ai_analisis']
        cls.icp = cls.env['ir.config_parameter'].sudo()
        cls.icp.set_param('petapantau.gemini_api_key', KUNCI)
        cls.icp.set_param('petapantau.gemini_model', 'gemini-uji')
        cls.icp.set_param('petapantau.ai_sertakan_konflik', False)
        cls.polres = cls.env.ref('petapantau.polresta_yogyakarta')
        cls.polsek = cls.env['petapantau.polsek'].search(
            [('polres_id', '=', cls.polres.id), ('name', 'ilike', 'Gondokusuman')], limit=1)
        cls.desa = cls.env['petapantau.desa'].search(
            [('kecamatan_id.polsek_id', '=', cls.polsek.id)], order='code', limit=1)

        def user(login, group, **values):
            return new_test_user(cls.env, login=login, groups='base.group_user,petapantau.%s' % group, **values)

        cls.admin = user('uji.ai.admin', 'group_admin')
        cls.intel = user('uji.ai.intel', 'group_subdit_intel')
        cls.viewer = user('uji.ai.viewer', 'group_viewer')
        cls.polsek_user = user('uji.ai.polsek', 'group_polsek', polres_id=cls.polres.id, polsek_id=cls.polsek.id)
        cls.orang_luar = new_test_user(cls.env, login='uji.ai.luar', groups='base.group_user')

    def jalankan(self, user, mode='kriminal', **konteks):
        with patch(POST, return_value=_Respons(JAWABAN)) as post:
            hasil = self.Ai.with_user(user).analisis(dict(konteks, mode=mode))
        return hasil, post

    def test_pratinjau_semua_peta_tanpa_jaringan(self):
        for user in (self.admin, self.viewer, self.polsek_user):
            for mode in MODES:
                with patch(POST) as post:
                    hasil = self.Ai.with_user(user).pratinjau({'mode': mode})
                self.assertTrue(json.loads(hasil['data']), (user.login, mode))
                post.assert_not_called()

    def test_angka_sama_dengan_hak_akses_pengguna(self):
        for user in (self.admin, self.polsek_user):
            for tahun in ('', '2026'):
                data = json.loads(self.Ai.with_user(user).pratinjau(
                    {'mode': 'kriminal', 'filters': {'tahun': tahun}})['data'])
                domain = [('tahun', '=', tahun)] if tahun else []
                self.assertEqual(data['total_kasus'],
                                 self.env['petapantau.kriminalitas'].with_user(user).search_count(domain))

    def test_teks_bebas_tidak_ikut_dikirim(self):
        """Sisipkan penanda di semua kolom teks isian, lalu pastikan tidak muncul di data kiriman."""
        modules = ['petapantau.kriminalitas', 'petapantau.bencana', 'petapantau.lalu_lintas',
                   'petapantau.patroli', 'petapantau.lokasi_penting', 'petapantau.lokasi_patroli',
                   'petapantau.personel_patroli']
        for model in modules:
            Model = self.env[model]
            kolom = [n for n, f in Model._fields.items()
                     if f.type in ('char', 'text', 'html') and f.store and not f.related and not f.compute
                     and n not in ('code', 'foto_filename') and not n.startswith(('message_', 'activity_'))]
            for index, record in enumerate(Model.search([], limit=40)):
                record.write({n: '%s-%s-%s-%d' % (RAHASIA, model, n, index) for n in kolom})
        self.env.flush_all()
        for mode in MODES:
            data = self.Ai.with_user(self.admin).pratinjau({'mode': mode})['data']
            self.assertNotIn(RAHASIA, data, mode)
            for terlarang in ('"latitude"', '"longitude"', 'no_lp', 'geometry'):
                self.assertNotIn(terlarang, data, mode)

    def test_konflik_mati_secara_bawaan(self):
        self.env['petapantau.potensi_konflik'].with_user(self.intel).create({
            'name': RAHASIA + ' judul', 'uraian': RAHASIA + ' uraian', 'pemicu': RAHASIA,
            'sumber_informasi': RAHASIA, 'area_geojson': self.desa.geometry,
            'kategori_id': self.env.ref('petapantau.kategori_konflik_ekonomi').id,
        })
        with self.assertRaises(UserError):
            self.jalankan(self.intel, 'konflik')
        self.icp.set_param('petapantau.ai_sertakan_konflik', True)
        hasil, post = self.jalankan(self.intel, 'konflik')
        self.assertIn('id', hasil)
        terkirim = json.dumps(post.call_args.kwargs['json'])
        self.assertNotIn(RAHASIA, terkirim)
        for terlarang in ('coordinates', 'KFL', 'geometry'):
            self.assertNotIn(terlarang, terkirim)
        with self.assertRaises(AccessError):
            self.Ai.with_user(self.viewer).pratinjau({'mode': 'konflik'})

    def test_kunci_lewat_header_dan_jawaban_dirapikan(self):
        hasil, post = self.jalankan(self.admin)
        args, kwargs = post.call_args
        self.assertNotIn(KUNCI, args[0])
        self.assertNotIn(KUNCI, json.dumps(kwargs['json']))
        self.assertEqual(kwargs['headers'], {'x-goog-api-key': KUNCI})
        self.assertIn('gemini-uji:generateContent', args[0])
        record = self.Ai.browse(hasil['id'])
        rapi = json.loads(record.hasil_json)
        self.assertEqual([t['tingkat'] for t in rapi['temuan']], ['netral'])
        self.assertEqual(record.user_id, self.admin)
        info = self.Ai.with_user(self.admin).get_panel_info()
        self.assertNotIn(KUNCI, json.dumps(info))
        self.assertNotIn(KUNCI, json.dumps(self.Ai.with_user(self.admin).riwayat()))

    def test_error_tidak_membocorkan_kunci(self):
        reply = requests.Response()
        reply.status_code = 403
        reply._content = ('kunci %s ditolak' % KUNCI).encode()
        error = requests.exceptions.HTTPError(response=reply)
        with patch(POST, side_effect=error), self.assertLogs(
                'odoo.addons.petapantau.models.ai_analisis', 'WARNING') as log:
            hasil = self.Ai.with_user(self.admin).analisis({'mode': 'kriminal'})
        self.assertIn('403', hasil['error'])
        self.assertNotIn(KUNCI, hasil['error'] + ' '.join(log.output))
        self.assertFalse(self.Ai.search([('user_id', '=', self.admin.id)]))

    def test_tanpa_kunci_tidak_mengirim(self):
        self.icp.set_param('petapantau.gemini_api_key', False)
        hasil, post = self.jalankan(self.admin)
        self.assertIn('error', hasil)
        post.assert_not_called()

    def test_riwayat_hanya_milik_sendiri_dan_hanya_baca(self):
        milik_viewer = self.Ai.browse(self.jalankan(self.viewer)[0]['id'])
        milik_polsek = self.Ai.browse(self.jalankan(self.polsek_user)[0]['id'])
        dua = (milik_viewer | milik_polsek).ids
        self.env.invalidate_all()
        for user, wajib in [(self.viewer, milik_viewer), (self.polsek_user, milik_polsek)]:
            self.assertEqual(self.Ai.with_user(user).search([('id', 'in', dua)]), wajib)
            self.assertEqual({r['id'] for r in self.Ai.with_user(user).riwayat()} & set(dua), set(wajib.ids))
            with self.assertRaises(AccessError):
                wajib.with_user(user).write({'judul': 'x'})
            with self.assertRaises(AccessError):
                wajib.with_user(user).unlink()
            with self.assertRaises(AccessError):
                self.Ai.with_user(user).create({'judul': 'x', 'mode': 'umum', 'hasil_json': '{}',
                                                'data_json': '{}', 'user_id': user.id})
        self.assertEqual(len(self.Ai.with_user(self.admin).search([('id', 'in', dua)])), 2)
        with self.assertRaises(AccessError):
            self.Ai.with_user(self.orang_luar).analisis({'mode': 'umum'})

    def _html_laporan(self, user, record):
        html, _jenis = self.env['ir.actions.report'].with_user(user)._render_qweb_html(
            'petapantau.report_ai_analisis', record.ids)
        return html.decode() if isinstance(html, bytes) else str(html)

    def test_laporan_pdf_isi_dan_escape(self):
        record = self.Ai.browse(self.jalankan(self.viewer)[0]['id'])
        self.env.invalidate_all()
        html = self._html_laporan(self.viewer, record)
        for teks in ('Judul uji', 'Peta Kriminalitas', 'Rekomendasi', 'dibuat dengan bantuan AI'):
            self.assertIn(teks, html)
        # jawaban AI berisi tag HTML harus tampil sebagai teks, bukan menjadi elemen
        self.assertIn('&lt;img src=x onerror=1&gt;', html)
        self.assertNotIn('<img src=x', html)
        nama = record.with_user(self.viewer).nama_berkas()
        self.assertTrue(nama.startswith('Analisis AI - Peta Kriminalitas - '), nama)
        self.assertNotIn('/', nama)

    def test_lampiran_setiap_peta_dari_data_tersimpan(self):
        """Data nyata tiap peta harus menghasilkan lampiran, dan angkanya sama dengan data tersimpan."""
        for mode in MODES:
            record = self.Ai.browse(self.jalankan(self.admin, mode)[0]['id'])
            blok = record.data_laporan()['lampiran']
            data = json.loads(record.data_json)
            self.assertTrue(blok, mode)
            self.assertIn('Lampiran: Data yang Dianalisis', self._html_laporan(self.admin, record), mode)
            if mode == 'kriminal':
                self.assertEqual(blok[0]['isi'][0]['nilai'], str(data['total_kasus']))
                kategori = next(b for b in blok if b['judul'] == 'Kategori')
                self.assertEqual([(i['label'], i['nilai']) for i in kategori['isi']],
                                 [(r['nama'], r['jumlah']) for r in data['per_kategori']])
                self.assertEqual(max(i['persen'] for i in kategori['isi']), 100)

    def test_lampiran_bulan_kosong_tetap_digambar(self):
        blok = per_bulan('Tren', [{'bulan': '2025-11', 'jumlah': 2}, {'bulan': '2026-02', 'jumlah': 4}])
        self.assertEqual([(i['label'], i['nilai']) for i in blok['isi']],
                         [('Nov 25', 2), ('Des 25', 0), ('Jan 26', 0), ('Feb 26', 4)])
        self.assertEqual([i['tinggi'] for i in blok['isi']], [35, 0, 0, 70])
        panjang = per_bulan('Tren', [{'bulan': '2020-01', 'jumlah': 1}, {'bulan': '2026-01', 'jumlah': 1}])
        self.assertEqual(len(panjang['isi']), 24)
        self.assertIsNone(per_bulan('Tren', [{'bulan': 'abc'}]))

    def test_lampiran_kotak_angka_tiga_per_baris(self):
        blok = kartu('Angka', [('a', 1), ('b', 2), ('c', None), ('d', 4), ('e', 'teks panjang')])
        self.assertEqual([[k and k['label'] for k in baris] for baris in blok['grup']],
                         [['a', 'b', 'd'], ['e', None, None]])
        self.assertIsNone(kartu('Angka', [('a', None)]))

    def test_lampiran_escape_dan_data_rusak(self):
        record = self.Ai.browse(self.jalankan(self.admin)[0]['id'])
        record.sudo().data_json = json.dumps({
            'total_kasus': 3, 'per_kategori': [{'nama': '<img src=y onerror=2>', 'jumlah': 3}]})
        html = self._html_laporan(self.admin, record)
        self.assertIn('&lt;img src=y onerror=2&gt;', html)
        self.assertNotIn('<img src=y', html)
        # bentuk data yang tidak dikenal tidak boleh menggagalkan PDF
        for rusak in ('[1, 2]', 'bukan json', json.dumps({'per_kategori': 'x', 'per_bulan': [{'bulan': 'abc'}]})):
            record.sudo().data_json = rusak
            self.assertIn('Judul uji', self._html_laporan(self.admin, record), rusak)

    def test_laporan_pdf_milik_orang_lain_ditolak(self):
        record = self.Ai.browse(self.jalankan(self.viewer)[0]['id'])
        for user in (self.polsek_user, self.orang_luar):
            self.env.invalidate_all()
            with self.assertRaises(Exception) as konteks:
                self._html_laporan(user, record)
            sebab = konteks.exception
            self.assertTrue(isinstance(sebab, AccessError) or 'AccessError' in repr(sebab) + str(sebab.__cause__)
                            or 'access' in str(sebab).lower(), repr(sebab))
        self.env.invalidate_all()
        self.assertIn('Judul uji', self._html_laporan(self.admin, record))

    def test_batas_per_jam(self):
        self.Ai.create([{'judul': 'x', 'mode': 'umum', 'hasil_json': '{}', 'data_json': '{}',
                         'user_id': self.viewer.id, 'create_date': fields.Datetime.now()} for _i in range(20)])
        hasil, post = self.jalankan(self.viewer)
        self.assertIn('Batas', hasil['error'])
        post.assert_not_called()

    def test_filter_ngawur_diabaikan(self):
        self.Ai.with_user(self.admin).pratinjau({'mode': "x'; --", 'kabupaten_id': 'abc', 'filters': {
            'tahun': 'abcd', 'date_from': 'kemarin', 'polres_id': '1 OR 1', 'jenis_lp': 'zz'}})
