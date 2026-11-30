"""Membuat demo/08_pembinaan.xml: sekolah/kampus dan kegiatan pembinaan contoh.

Nama lembaga nyata agar mudah dipahami; posisinya PERKIRAAN dan seluruh kegiatan pembinaannya REKAAN.
Desa, kecamatan, dan Polsek diturunkan dari posisi titik terhadap batas wilayah.

Jalankan dari folder `server`:
    ../python/python.exe odoo-bin shell -c odoo.conf -d petapantau --no-http < odoo/addons/petapantau/tools/generate_pendidikan_demo.py

Semua record memakai awalan external ID `demo_didik_` (satu-satunya penanda).
"""
import json
import os

from odoo.modules.module import get_module_path
from shapely.geometry import Point, shape

SEKOLAH, KAMPUS = 'demo_kat_lokasi_sekolah', 'demo_kat_lokasi_kampus'

# (kunci, nama, kategori, lintang, bujur)
LOKASI = [
    ('uin', 'UIN Sunan Kalijaga', KAMPUS, -7.7845, 110.3940),
    ('sadhar', 'Universitas Sanata Dharma', KAMPUS, -7.7765, 110.3895),
    ('umy', 'Universitas Muhammadiyah Yogyakarta', KAMPUS, -7.8110, 110.3210),
    ('upn', 'UPN Veteran Yogyakarta', KAMPUS, -7.7620, 110.4095),
    ('sman1yk', 'SMA Negeri 1 Yogyakarta', SEKOLAH, -7.7990, 110.3565),
    ('sman3yk', 'SMA Negeri 3 Yogyakarta', SEKOLAH, -7.7868, 110.3725),
    ('smpn5yk', 'SMP Negeri 5 Yogyakarta', SEKOLAH, -7.7855, 110.3742),
    ('smkn2depok', 'SMK Negeri 2 Depok', SEKOLAH, -7.7580, 110.3955),
    ('sman1bantul', 'SMA Negeri 1 Bantul', SEKOLAH, -7.8890, 110.3300),
    ('sman1wates', 'SMA Negeri 1 Wates', SEKOLAH, -7.8590, 110.1585),
    ('sman1wonosari', 'SMA Negeri 1 Wonosari', SEKOLAH, -7.9655, 110.6010),
]
# Lokasi yang sudah ada di data demo dasar
LOKASI_LAMA = {'ugm': 'demo_lokasi_08', 'uny': 'demo_lokasi_09'}

# (lokasi, hari lalu, topik, tingkat pelaksana, jumlah peserta)
KEGIATAN = [
    ('ugm', 40, 'digital', 'POLDA', 220),
    ('uny', 110, 'narkoba', 'POLDA', 180),
    ('sman1yk', 25, 'klitih', 'POLSEK', 310),
    ('sman1yk', 205, 'narkoba', 'POLRES', 290),
    ('sman3yk', 70, 'lalin', 'POLRES', 260),
    ('smkn2depok', 55, 'klitih', 'POLSEK', 340),
    ('sman1bantul', 15, 'lalin', 'POLSEK', 240),
    ('smpn5yk', 230, 'perundungan', 'POLSEK', 200),
    ('uin', 300, 'digital', 'POLDA', 150),
    ('sman1wonosari', 260, 'narkoba', 'POLRES', 275),
]


def main(env):
    def xmlid(record):
        return record.get_external_id()[record.id].split('.', 1)[1]

    desa_list = [(d, shape(json.loads(d.geometry)))
                 for d in env['petapantau.desa'].search([('geometry', '!=', False)])]

    def desa_di(lat, lng):
        titik = Point(lng, lat)
        for desa, bidang in desa_list:
            if bidang.contains(titik):
                return desa
        raise ValueError('Titik di luar wilayah: %s %s' % (lat, lng))

    lines = [
        "<?xml version='1.0' encoding='utf-8'?>",
        '<!--',
        '    Contoh Pembinaan Pendidikan: posisi sekolah/kampus perkiraan, kegiatannya rekaan.',
        '    Dibuat oleh tools/generate_pendidikan_demo.py (jangan diedit manual).',
        '    Penanda: external ID berawalan demo_didik_.',
        '-->',
        '<odoo>',
        '    <data noupdate="1">',
    ]
    wilayah = {}
    for kunci, nama, kategori, lat, lng in LOKASI:
        desa = desa_di(lat, lng)
        kecamatan = desa.kecamatan_id
        wilayah[kunci] = ('demo_didik_lokasi_%s' % kunci, kecamatan)
        lines += [
            '        <record id="demo_didik_lokasi_%s" model="petapantau.lokasi_penting">' % kunci,
            '            <field name="kategori_id" ref="%s"/>' % kategori,
            '            <field name="nama_lokasi">%s</field>' % nama,
            '            <field name="kabupaten_id" ref="%s"/>' % xmlid(kecamatan.kabupaten_id),
            '            <field name="kecamatan_id" ref="%s"/>' % xmlid(kecamatan),
            '            <field name="desa_id" ref="%s"/>' % xmlid(desa),
            '            <field name="latitude">%s</field>' % lat,
            '            <field name="longitude">%s</field>' % lng,
            '        </record>',
        ]
        print('HASIL lokasi %-38s %s, %s' % (nama, kecamatan.name, kecamatan.kabupaten_id.name))
    for kunci, ref in LOKASI_LAMA.items():
        wilayah[kunci] = (ref, env.ref('petapantau.%s' % ref).sudo().kecamatan_id)

    for nomor, (kunci, hari, topik, level, peserta) in enumerate(KEGIATAN, 1):
        lokasi_ref, kecamatan = wilayah[kunci]
        lines += [
            '        <record id="demo_didik_kegiatan_%02d" model="petapantau.kegiatan_pembinaan">' % nomor,
            '            <field name="lokasi_id" ref="%s"/>' % lokasi_ref,
            '            <field name="tanggal" eval="(DateTime.today() - relativedelta(days=%d))'
            '.strftime(\'%%Y-%%m-%%d\')"/>' % hari,
            '            <field name="topik_id" ref="topik_pembinaan_%s"/>' % topik,
            '            <field name="level_pj">%s</field>' % level,
        ]
        if level != 'POLDA':
            lines.append('            <field name="pj_polres_id" ref="%s"/>' % xmlid(kecamatan.kabupaten_id.polres_id))
        if level == 'POLSEK':
            lines.append('            <field name="pj_polsek_id" ref="%s"/>' % xmlid(kecamatan.polsek_id))
        lines += ['            <field name="jumlah_peserta">%d</field>' % peserta, '        </record>']

    lines += ['    </data>', '</odoo>', '']
    path = os.path.join(get_module_path('petapantau'), 'demo', '08_pembinaan.xml')
    with open(path, 'w', encoding='utf-8', newline='\n') as handle:
        handle.write('\n'.join(lines))
    print('HASIL ditulis', path)


main(env)
