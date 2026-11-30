/** @odoo-module **/

// Animasi perpindahan menu dashboard. Hanya dipicu klik menu: filter, drill-down, dan
// pemulihan posisi dashboard tidak memakainya. Wadah peta sengaja tidak dianimasikan
// karena transform mengacaukan perhitungan posisi Leaflet.

const DURASI_GESER = 280;
const LAMA_JENDELA_MASUK = 2500;   // grafik/KPI yang selesai dimuat dalam jendela ini ikut muncul bertahap

function kurangiGerak() {
    return window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
}

// Penanda sementara meluncur dari menu lama ke menu baru, lalu dibuang. Tidak ada posisi yang
// harus dijaga saat sidebar diminimalkan atau menu disembunyikan menurut peran.
function geserPenanda(nav, asal, tujuan) {
    const lama = nav.querySelector(".petapantau-nav-ghost");
    // Klik beruntun: lanjutkan dari posisi penanda yang sedang berjalan
    const awal = lama
        ? lama.getBoundingClientRect().top - nav.getBoundingClientRect().top
        : asal?.offsetTop;
    lama?.remove();
    nav.classList.remove("pp-nav-moving");
    if (awal === undefined || !tujuan.offsetHeight || !nav.animate) return;

    const penanda = document.createElement("div");
    penanda.className = "petapantau-nav-ghost";
    penanda.setAttribute("aria-hidden", "true");
    penanda.style.top = `${tujuan.offsetTop}px`;
    penanda.style.height = `${tujuan.offsetHeight}px`;
    nav.appendChild(penanda);
    nav.classList.add("pp-nav-moving");

    const gerak = penanda.animate(
        [{ transform: `translateY(${awal - tujuan.offsetTop}px)` }, { transform: "translateY(0)" }],
        { duration: DURASI_GESER, easing: "cubic-bezier(0.4, 0, 0.2, 1)" }
    );
    // Dibatalkan oleh klik berikutnya: penanda baru yang mengurus kelasnya
    gerak.onfinish = () => {
        penanda.remove();
        nav.classList.remove("pp-nav-moving");
    };
}

// Pantulan kecil ikon menu terpilih, seperti pin yang ditancapkan
function pantulkanIkon(item) {
    item.querySelector("i")?.animate?.(
        [
            { transform: "translateY(0)" },
            { transform: "translateY(-5px)", offset: 0.35 },
            { transform: "translateY(1px)", offset: 0.75 },
            { transform: "translateY(0)" },
        ],
        { duration: 320, delay: 140, easing: "ease-out" }
    );
}

export function stopContentEnter(ctx) {
    clearTimeout(ctx._enterTimer);
    ctx._enterContent?.classList.remove("pp-enter");
    ctx._enterContent = null;
}

// Judul, KPI, grafik, dan tabel muncul bertahap (aturannya di dashboard_nav_anim.css).
// Memakai kelas pada wadah supaya bagian yang baru tampil setelah datanya tiba ikut beranimasi.
function mulaiIsiMasuk(ctx, content) {
    stopContentEnter(ctx);
    void content.offsetWidth;   // klik beruntun: paksa animasi mulai dari awal
    content.classList.add("pp-enter");
    ctx._enterContent = content;
    // Setelah pengguna mulai bekerja di area isi, pembaruan berikutnya tidak lagi dianimasikan
    content.addEventListener("pointerdown", () => stopContentEnter(ctx), { once: true, capture: true });
    ctx._enterTimer = setTimeout(() => stopContentEnter(ctx), LAMA_JENDELA_MASUK);
}

// Dipanggil sebelum mode diganti, agar bagian yang ditampilkan saat itu juga ikut beranimasi
export function animateNavSwitch(ctx, fromItem, toItem) {
    if (kurangiGerak()) return;
    const nav = toItem.closest(".petapantau-nav");
    if (nav) geserPenanda(nav, fromItem, toItem);
    pantulkanIkon(toItem);
    const content = ctx.sidebarRef.el?.closest(".petapantau-dashboard")
        ?.querySelector(".petapantau-main-content");
    if (content) mulaiIsiMasuk(ctx, content);
}
