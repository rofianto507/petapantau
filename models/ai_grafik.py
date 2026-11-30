"""Grafik SVG untuk lampiran PDF (donat, batang tegak, batang berkelompok, garis).

Dibuat di server tanpa JavaScript karena wkhtmltopdf tidak andal merender grafik JavaScript. Hasilnya
data URI untuk <img>, sehingga isinya tidak pernah diperlakukan sebagai HTML. Semua teks tetap
di-escape agar SVG-nya sah. Fungsi murni, tanpa akses database.
"""
import base64
import math
import re
from xml.sax.saxutils import escape

FONT = 'Arial, Helvetica, sans-serif'
TEKS, REDUP, GARIS, EMAS = '#1D1A15', '#6B6256', '#E3DDD0', '#8A6410'
# Palet kategori, dipakai bila labelnya tidak punya warna status
PALET = ('#8A6410', '#1565C0', '#F26A00', '#2E7D32', '#6A1B9A', '#D4A537', '#78909C', '#B00020')
LEBAR = 680              # lebar bidang isi halaman A4
_TIDAK_SAH = re.compile('[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff]')


def _t(x, y, teks, ukuran=10, warna=TEKS, rata='start', tebal=False):
    # word-spacing: wkhtmltopdf merapatkan (bahkan menghilangkan) spasi antarkata pada teks SVG
    return ('<text x="%.1f" y="%.1f" font-family="%s" font-size="%s" fill="%s" text-anchor="%s" '
            'word-spacing="1.8"%s>%s</text>') % (
        x, y, FONT, ukuran, warna, rata, ' font-weight="bold"' if tebal else '',
        escape(_TIDAK_SAH.sub('', str(teks))))


def _kotak(x, y, lebar, tinggi, warna):
    return '<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" fill="%s"/>' % (x, y, lebar, tinggi, warna)


def _garis(x1, y1, x2, y2, warna=GARIS, tebal=1):
    return '<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="%s" stroke-width="%s"/>' % (
        x1, y1, x2, y2, warna, tebal)


def _gambar(lebar, tinggi, isi):
    svg = '<svg xmlns="http://www.w3.org/2000/svg" width="%d" height="%d" viewBox="0 0 %d %d">%s</svg>' % (
        lebar, tinggi, lebar, tinggi, ''.join(isi))
    return 'data:image/svg+xml;base64,' + base64.b64encode(svg.encode('utf-8')).decode('ascii')


def potong(teks, panjang):
    teks = str(teks)
    return teks if len(teks) <= panjang else teks[:panjang - 1].rstrip() + '…'


def bungkus(teks, panjang, baris=2):
    """Pecah label menjadi paling banyak `baris` baris untuk sumbu mendatar."""
    hasil = ['']
    for kata in str(teks).split():
        calon = (hasil[-1] + ' ' + kata).strip()
        if len(calon) <= panjang or not hasil[-1]:
            hasil[-1] = calon
        else:
            hasil.append(kata)
    if len(hasil) > baris:
        hasil = hasil[:baris - 1] + [' '.join(hasil[baris - 1:])]
    return [potong(b, panjang) for b in hasil]


def skala(tertinggi, bagian=4):
    """Batas atas sumbu yang bulat dan jarak antar garis bantu (selalu bilangan bulat)."""
    kasar = max(tertinggi, 1) / bagian
    pangkat = 10 ** math.floor(math.log10(kasar)) if kasar >= 1 else 1
    langkah = next(f * pangkat for f in (1, 2, 2.5, 5, 10) if f * pangkat >= kasar and float(f * pangkat).is_integer())
    return int(langkah * math.ceil(max(tertinggi, 1) / langkah)), int(langkah)


def _sumbu(isi, x0, x1, y0, y1, atas, langkah):
    for nilai in range(0, atas + 1, langkah):
        y = y1 - (y1 - y0) * nilai / atas
        isi.append(_garis(x0, y, x1, y))
        isi.append(_t(x0 - 6, y + 3, nilai, 9, REDUP, 'end'))


# ── Donat ────────────────────────────────────────────────────────────────────
def donat(potongan, lebar=332, tinggi=150):
    """potongan: [(label, nilai, warna)] bernilai positif. Jumlah di tengah, legenda di kanan."""
    total = sum(n for _l, n, _w in potongan)
    cx, cy, luar, dalam = 70, tinggi / 2, 62, 38
    isi, awal = [], -math.pi / 2

    def titik(radius, sudut):
        return cx + radius * math.cos(sudut), cy + radius * math.sin(sudut)

    for _label, nilai, warna in potongan:
        sudut = 2 * math.pi * nilai / total
        # busur 360 derajat tidak bisa digambar sekaligus, jadi hanya itu yang dibagi dua
        # (potongan lain digambar utuh agar tidak tampak garis sambungan)
        bagian = 2 if len(potongan) == 1 else 1
        for ke in range(bagian):
            a = awal + ke * sudut / bagian
            b = a + sudut / bagian
            besar = 1 if sudut / bagian > math.pi else 0
            isi.append('<path d="M%.2f %.2f A%d %d 0 %d 1 %.2f %.2f L%.2f %.2f A%d %d 0 %d 0 %.2f %.2f Z" '
                       'fill="%s"/>' % (*titik(luar, a), luar, luar, besar, *titik(luar, b), *titik(dalam, b),
                                        dalam, dalam, besar, *titik(dalam, a), warna))
        awal += sudut
    if len(potongan) > 1:    # celah putih antar potongan
        sudut = -math.pi / 2
        for _label, nilai, _warna in potongan:
            isi.append(_garis(*titik(dalam - 0.5, sudut), *titik(luar + 0.5, sudut), '#FFFFFF', 1.5))
            sudut += 2 * math.pi * nilai / total
    isi.append(_t(cx, cy + 3, total, 17, TEKS, 'middle', True))
    isi.append(_t(cx, cy + 16, 'total', 9, REDUP, 'middle'))

    jarak = min(20, (tinggi - 10) / len(potongan))
    y = cy - jarak * len(potongan) / 2 + jarak / 2
    for label, nilai, warna in potongan:
        isi.append(_kotak(148, y - 5, 9, 9, warna))
        isi.append(_t(162, y + 3, potong(label, 21), 10))
        isi.append(_t(lebar - 2, y + 3, '%s (%d%%)' % (nilai, round(nilai * 100 / total)), 9.5, REDUP, 'end'))
        y += jarak
    return _gambar(lebar, tinggi, isi)


# ── Batang tegak (satu atau beberapa seri) ───────────────────────────────────
def batang_tegak(kategori, seri, warna_satuan=None, lebar=LEBAR):
    """kategori: [label]; seri: [(nama, warna, [nilai])]. Satu seri boleh berwarna per kategori."""
    berlegenda = len(seri) > 1
    x0, x1, y0 = 34, lebar - 6, 28 if berlegenda else 16
    y1 = y0 + 118
    tinggi = y1 + 34
    atas, langkah = skala(max((n for _nm, _w, nilai in seri for n in nilai), default=0))
    isi = []
    _sumbu(isi, x0, x1, y0, y1, atas, langkah)

    slot = (x1 - x0) / len(kategori)
    tebal = min(slot * 0.72 / len(seri), 46)
    for i, label in enumerate(kategori):
        tengah = x0 + slot * i + slot / 2
        kiri = tengah - tebal * len(seri) / 2
        for j, (_nama, warna, nilai) in enumerate(seri):
            n = nilai[i]
            h = (y1 - y0) * n / atas
            warna_batang = warna_satuan[i] if warna_satuan else warna
            if n:
                isi.append(_kotak(kiri + tebal * j + 1, y1 - h, max(tebal - 2, 1), h, warna_batang))
            isi.append(_t(kiri + tebal * j + tebal / 2, y1 - h - 4, n, 9, TEKS, 'middle', not berlegenda))
        for k, baris in enumerate(bungkus(label, max(int(slot / 5.4), 5))):
            isi.append(_t(tengah, y1 + 13 + k * 11, baris, 9.5, REDUP, 'middle'))
    isi.append(_garis(x0, y1, x1, y1, '#BDB5A8'))
    if berlegenda:
        x = x0
        for nama, warna, _nilai in seri:
            isi.append(_kotak(x, 4, 9, 9, warna))
            isi.append(_t(x + 13, 12, nama, 10))
            x += 28 + len(nama) * 5.8
    return _gambar(lebar, tinggi, isi)


# ── Garis (tren waktu) ───────────────────────────────────────────────────────
def garis(label, nilai, lebar=LEBAR):
    x0, x1, y0, y1 = 34, lebar - 14, 18, 128
    atas, langkah = skala(max(nilai))
    isi = []
    _sumbu(isi, x0, x1, y0, y1, atas, langkah)
    jarak = (x1 - x0 - 24) / max(len(nilai) - 1, 1)
    titik = [(x0 + 12 + jarak * i, y1 - (y1 - y0) * n / atas) for i, n in enumerate(nilai)]
    jalur = ' L'.join('%.1f %.1f' % p for p in titik)
    isi.append('<path d="M%.1f %d L%s L%.1f %d Z" fill="%s" fill-opacity="0.13"/>' % (
        titik[0][0], y1, jalur, titik[-1][0], y1, EMAS))
    isi.append('<path d="M%s" fill="none" stroke="%s" stroke-width="2.2" stroke-linejoin="round"/>' % (jalur, EMAS))
    selang = 2 if len(nilai) > 14 else 1    # label bulan diselang bila terlalu rapat
    for i, ((x, y), n) in enumerate(zip(titik, nilai)):
        isi.append('<circle cx="%.1f" cy="%.1f" r="3.2" fill="#FFFFFF" stroke="%s" stroke-width="2"/>' % (x, y, EMAS))
        isi.append(_t(x, y - 8, n, 9, TEKS, 'middle', True))
        if (len(nilai) - 1 - i) % selang == 0:
            isi.append(_t(x, y1 + 14, label[i], 9.5, REDUP, 'middle'))
    isi.append(_garis(x0, y1, x1, y1, '#BDB5A8'))
    return _gambar(lebar, y1 + 22, isi)
