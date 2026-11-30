"""Membuat demo/07_pariwisata.xml: destinasi, agenda, dan lembar kesiapan REKAAN.

Nama destinasi nyata agar mudah dipahami, tetapi area, agenda, dan isian kesiapannya rekaan.
Area adalah perkiraan kasar, bukan batas kawasan resmi. Data kejadian tidak dibuat di sini.

Jalankan dari folder `server`:
    ../python/python.exe odoo-bin shell -c odoo.conf -d petapantau --no-http < odoo/addons/petapantau/tools/generate_wisata_demo.py
"""
import json
import os

from odoo.modules.module import get_module_path

# (xmlid, nama, jenis, polres, radius, area [[bujur, lintang], ...] atau None, titik (lintang, bujur),
#  xmlid Lokasi Penting atau None, waktu ramai)
DESTINASI = [
    ('malioboro', 'Kawasan Malioboro', 'belanja', 'polresta_yogyakarta', 300,
     [[110.3646, -7.7895], [110.3668, -7.7896], [110.3668, -7.7950], [110.3662, -7.8010],
      [110.3640, -7.8008], [110.3645, -7.7950]], None, None,
     'Akhir pekan dan libur panjang, sore hingga malam'),
    ('parangtritis', 'Pantai Parangtritis', 'pantai', 'polres_bantul', 500,
     [[110.3150, -8.0180], [110.3230, -8.0195], [110.3330, -8.0235], [110.3325, -8.0262],
      [110.3225, -8.0228], [110.3148, -8.0210]], None, 'demo_lokasi_13',
     'Akhir pekan, libur panjang, sore hari'),
    ('kaliurang', 'Kawasan Kaliurang', 'pegunungan', 'polresta_sleman', 700,
     [[110.4220, -7.5960], [110.4320, -7.5965], [110.4325, -7.6060], [110.4230, -7.6065]], None, None,
     'Akhir pekan dan libur sekolah'),
    ('prambanan', 'Kawasan Prambanan (sisi DIY)', 'budaya', 'polresta_sleman', 400,
     None, (-7.7525, 110.4885), None, 'Libur panjang dan malam pertunjukan'),
    ('baron', 'Pantai Baron', 'pantai', 'polres_gunungkidul', 600,
     None, (-8.1280, 110.5485), None, 'Libur panjang, pagi hingga sore'),
]

# (xmlid, nama, jenis, mulai (hari dari hari ini), lama, {destinasi: daftar status enam butir})
S, P, B, T = 'SELESAI', 'PROSES', 'BELUM', 'TIDAK_PERLU'
AGENDA = [
    ('libur_dekat', '[DEMO] Libur panjang mendatang', 'LIBUR', 12, 3, {
        'malioboro': [S, S, S, S, S, S],
        'parangtritis': [S, S, P, B, B, B],
        'kaliurang': [B, B, B, B, B, B],
        'prambanan': [S, P, T, B, B, S],
    }),
    ('nataru', '[DEMO] Pengamanan Natal dan Tahun Baru', 'NATARU', 24, 12, {
        'malioboro': [P, B, B, B, B, B],
        'parangtritis': [B, B, B, B, B, B],
        'baron': [B, B, B, B, B, B],
        'prambanan': [B, B, B, B, B, B],
    }),
    ('lewat', '[DEMO] Libur panjang sebelumnya', 'LIBUR', -50, 3, {
        'malioboro': [S, S, S, S, S, S],
        'parangtritis': [S, S, S, S, T, S],
    }),
]
BUTIR = ['personel', 'pos', 'lalin', 'koordinasi', 'evakuasi', 'darurat']
PERSONEL = {'malioboro': 45, 'parangtritis': 30, 'prambanan': 20}


def _date(offset):
    return 'eval="(DateTime.today() + relativedelta(days=%d)).strftime(\'%%Y-%%m-%%d\')"' % offset


def main(env):
    template = {key: env.ref('petapantau.template_kesiapan_%s' % key) for key in BUTIR}
    lines = [
        "<?xml version='1.0' encoding='utf-8'?>",
        '<!--',
        '    DATA DEMO PARIWISATA - area, agenda, dan isian kesiapan seluruhnya rekaan.',
        '    Dibuat oleh tools/generate_wisata_demo.py (jangan diedit manual).',
        '    Penanda: external ID berawalan demo_wisata_ (dipakai dashboard untuk tanda DATA DEMO).',
        '-->',
        '<odoo>',
        '    <data noupdate="1">',
    ]
    Dest = env['petapantau.destinasi_wisata']
    for key, nama, jenis, polres, radius, area, titik, lokasi, ramai in DESTINASI:
        geojson = json.dumps({'type': 'Polygon', 'coordinates': [area + [area[0]]]},
                             separators=(',', ':')) if area else ''
        lat, lng = titik or (0, 0)
        if lokasi:
            record = env.ref('petapantau.%s' % lokasi)
            point = (record.latitude, record.longitude)
        else:
            point = (lat, lng)
        rows, _luas, luar = Dest._detect_lokasi(geojson, point[0], point[1])
        wilkum = {r['polres_id'] for r in rows}
        assert env.ref('petapantau.%s' % polres).id in wilkum, (nama, rows)
        print('HASIL %-30s %s | di luar DIY %.0f%%' % (nama, ', '.join(sorted(
            {'%s (%s)' % (r['nama_kecamatan'], r['nama_kabupaten']) for r in rows})), luar))

        lines.append('        <record id="demo_wisata_%s" model="petapantau.destinasi_wisata">' % key)
        lines.append('            <field name="name">%s</field>' % nama)
        lines.append('            <field name="jenis_id" ref="jenis_destinasi_%s"/>' % jenis)
        lines.append('            <field name="level_pj">POLRES</field>')
        lines.append('            <field name="pj_polres_id" ref="%s"/>' % polres)
        lines.append('            <field name="radius_m">%d</field>' % radius)
        if lokasi:
            lines.append('            <field name="lokasi_utama_id" ref="%s"/>' % lokasi)
        if titik:
            lines.append('            <field name="latitude">%s</field>' % lat)
            lines.append('            <field name="longitude">%s</field>' % lng)
        if geojson:
            lines.append('            <field name="area_geojson">%s</field>' % geojson)
        lines.append('            <field name="waktu_ramai">%s</field>' % ramai)
        lines.append('            <field name="pos_pengamanan">Data demo - pos rekaan.</field>')
        lines.append('            <field name="keterangan">Data demo - area perkiraan, bukan batas resmi.</field>')
        lines.append('        </record>')

    for key, nama, jenis, mulai, lama, lembar in AGENDA:
        lines.append('        <record id="demo_wisata_agenda_%s" model="petapantau.agenda_wisata">' % key)
        lines.append('            <field name="name">%s</field>' % nama)
        lines.append('            <field name="jenis">%s</field>' % jenis)
        lines.append('            <field name="tanggal_mulai" %s/>' % _date(mulai))
        lines.append('            <field name="tanggal_selesai" %s/>' % _date(mulai + lama))
        lines.append('            <field name="keterangan">Data demo - agenda rekaan.</field>')
        lines.append('        </record>')
        for destinasi, statuses in lembar.items():
            sheet = 'demo_wisata_lembar_%s_%s' % (key, destinasi)
            lines.append('        <record id="%s" model="petapantau.kesiapan_wisata">' % sheet)
            lines.append('            <field name="agenda_id" ref="demo_wisata_agenda_%s"/>' % key)
            lines.append('            <field name="destinasi_id" ref="demo_wisata_%s"/>' % destinasi)
            lines.append('        </record>')
            for butir, status in zip(BUTIR, statuses):
                t = template[butir]
                lines.append('        <record id="%s_%s" model="petapantau.kesiapan_item">' % (sheet, butir))
                lines.append('            <field name="kesiapan_id" ref="%s"/>' % sheet)
                lines.append('            <field name="sequence">%d</field>' % t.sequence)
                lines.append('            <field name="name">%s</field>' % t.name)
                lines.append('            <field name="panduan">%s</field>' % (t.panduan or ''))
                if t.minta_jumlah:
                    lines.append('            <field name="minta_jumlah" eval="True"/>')
                    if status in (S, P):
                        lines.append('            <field name="jumlah">%d</field>' % PERSONEL.get(destinasi, 15))
                lines.append('            <field name="status">%s</field>' % status)
                if status != B:
                    catatan = 'Data demo - tidak diperlukan pada lokasi ini.' if status == T else 'Data demo.'
                    lines.append('            <field name="catatan">%s</field>' % catatan)
                lines.append('        </record>')
    lines += ['    </data>', '</odoo>', '']
    path = os.path.join(get_module_path('petapantau'), 'demo', '07_pariwisata.xml')
    with open(path, 'w', encoding='utf-8', newline='\n') as handle:
        handle.write('\n'.join(lines))
    print('HASIL ditulis ke', path)


main(env)
