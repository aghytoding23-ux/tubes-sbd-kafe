const $ = (s, el = document) => el.querySelector(s);
const isi = $("#isi"), dialog = $("#dialog");
let sesi = JSON.parse(sessionStorage.getItem("sesi") || "null");

const rupiah = n => "Rp" + Number(n).toLocaleString("id-ID");
const waktu = s => s.replace("T", " ").slice(0, 16);
const aman = s => String(s ?? "-").replace(/[&<>"']/g, c => `&#${c.charCodeAt(0)};`);   // cegah XSS
const opsi = (daftar, awal) => (awal ? `<option value="">${awal}</option>` : "") + daftar.map(o => `<option>${o}</option>`).join("");
const STATUS = ["Selesai", "Diproses", "Pending", "Dibatalkan"], TIPE = ["Dine-in", "Takeaway", "Delivery"];
const KATEGORI = ["Kopi", "Non-Kopi", "Teh", "Makanan Berat", "Snack", "Dessert"], BAYAR = ["QRIS", "Tunai", "E-Wallet", "Kartu Debit"];

function pesan(teks, gagal) {
  const p = $("#pesan");
  p.textContent = teks; p.className = gagal ? "gagal" : ""; p.hidden = false;
  clearTimeout(pesan.t); pesan.t = setTimeout(() => p.hidden = true, 4000);
}

async function api(jalur, metode = "GET", badan) {
  const r = await fetch("/api" + jalur, {
    method: metode, body: badan && JSON.stringify(badan),
    headers: { "Content-Type": "application/json", ...(sesi && { Authorization: "Bearer " + sesi.token }) },
  });
  const d = await r.json();
  if (!r.ok) {
    if (r.status === 401 && sesi) keluar();
    throw new Error(typeof d.detail === "string" ? d.detail : "Isian belum benar: " + d.detail.map(e => e.loc.at(-1)).join(", "));
  }
  return d;
}
const coba = f => async (...a) => { try { await f(...a); } catch (e) { pesan(e.message, true); } };

function keluar() { sesi = null; sessionStorage.removeItem("sesi"); location.hash = ""; tampil(); }
$("#keluar").onclick = keluar;

const HALAMAN = {
  transaksi: ["Transaksi", ["admin", "kasir", "manajer"], halTransaksi],
  pesan: ["Pesanan baru", ["admin", "kasir"], halPesan],
  menu: ["Menu", ["admin", "kasir", "manajer"], halMenu],
  pelanggan: ["Pelanggan", ["admin", "kasir"], halPelanggan],
  laporan: ["Laporan", ["admin", "manajer"], halLaporan],
  audit: ["Audit", ["admin"], halAudit],
};

function tampil() {
  $("#kepala").hidden = !sesi;
  if (!sesi) return halLogin();
  const boleh = Object.entries(HALAMAN).filter(([, h]) => h[1].includes(sesi.role));
  const kini = boleh.some(([k]) => k === location.hash.slice(1)) ? location.hash.slice(1) : boleh[0][0];
  $("#nav").innerHTML = boleh.map(([k, h]) => `<a href="#${k}" class="${k === kini ? "aktif" : ""}">${h[0]}</a>`).join("");
  $("#siapa").textContent = `${sesi.nama} (${sesi.role})`;
  coba(HALAMAN[kini][2])();
}
addEventListener("hashchange", tampil);

function halLogin() {
  isi.innerHTML = `<div class="login"><h1>Masuk ke Kafe App</h1><form>
    <label>Username<input name="username" required autocomplete="username"></label>
    <label>Sandi<input name="sandi" type="password" required autocomplete="current-password"></label>
    <button>Masuk</button></form></div>`;
  $("form").onsubmit = coba(async e => {
    e.preventDefault();
    sesi = await api("/login", "POST", Object.fromEntries(new FormData(e.target)));
    sessionStorage.setItem("sesi", JSON.stringify(sesi));
    tampil();
  });
}

function tabel(kolom, data) {
  if (!data.length) return `<div class="tabel"><p class="kosong">Tidak ada data yang cocok.</p></div>`;
  return `<div class="tabel"><table><thead><tr>${kolom.map(k => `<th class="${k[2] || ""}">${k[0]}</th>`).join("")}</tr></thead>
    <tbody>${data.map(r => `<tr>${kolom.map(k => `<td class="${k[2] || ""}">${k[1](r)}</td>`).join("")}</tr>`).join("")}</tbody></table></div>`;
}

// Daftar berhalaman: form filter + tabel + tombol halaman
function daftar(jalur, kolom, pasangAksi) {
  const form = $("form.baris"), wadah = $("#daftar");
  const muat = coba(async (page = 1) => {
    const p = new URLSearchParams([...new FormData(form)].filter(([, v]) => v));
    p.set("page", page);
    const d = await api(`${jalur}?${p}`);
    wadah.innerHTML = tabel(kolom, d.data) + `<div class="halaman"><button class="polos" ${page < 2 ? "disabled" : ""}>Sebelumnya</button>
      Halaman ${page}<button class="polos" ${d.ada_berikutnya ? "" : "disabled"}>Berikutnya</button></div>`;
    const [a, b] = wadah.querySelectorAll(".halaman button");
    a.onclick = () => muat(page - 1); b.onclick = () => muat(page + 1);
    pasangAksi?.(wadah, d.data, () => muat(page));
  });
  form.onsubmit = e => { e.preventDefault(); muat(); };
  return muat();
}

function halTransaksi() {
  isi.innerHTML = `<h1>Transaksi</h1><form class="baris">
    <label>Kode atau nama pelanggan<input name="q" maxlength="50"></label>
    <label>Status<select name="status">${opsi(STATUS, "Semua")}</select></label>
    <label>Tipe<select name="tipe">${opsi(TIPE, "Semua")}</select></label>
    <label>Dari<input type="date" name="dari"></label><label>Sampai<input type="date" name="sampai"></label>
    <button>Cari</button></form><div id="daftar"></div>`;
  const ubah = sesi.role !== "manajer";
  return daftar("/transaksi", [
    ["No.", r => r.id_transaksi], ["Waktu", r => waktu(r.tanggal)], ["Pelanggan", r => `${aman(r.nama)} (${r.kode_pelanggan})`],
    ["Kota", r => aman(r.kota)], ["Tipe", r => r.tipe_order], ["Bayar", r => r.metode_bayar], ["Status", r => r.status],
    ["Total", r => rupiah(r.total_harga), "angka"],
    ["", r => `<div class="aksi"><button class="polos" data-id="${r.id_transaksi}">Rincian</button></div>`],
  ], (w, data, ulang) => w.querySelectorAll("[data-id]").forEach(b => b.onclick = coba(async () => {
    const t = data.find(r => r.id_transaksi == b.dataset.id), d = await api("/transaksi/" + t.id_transaksi);
    dialog.innerHTML = `<h1>Transaksi ${t.id_transaksi}</h1>` + tabel([["Menu", r => aman(r.nama_menu)], ["Jml", r => r.jumlah, "angka"],
      ["Subtotal", r => rupiah(r.subtotal), "angka"]], d.data) + `<form><br>${ubah ? `<label>Status<select name="status">${opsi(STATUS)}</select></label>
      <button>Simpan status</button>` : ""}<button type="button" class="polos">Tutup</button></form>`;
    if (ubah) $("select", dialog).value = t.status;
    $("button.polos", dialog).onclick = () => dialog.close();
    $("form", dialog).onsubmit = coba(async e => {
      e.preventDefault();
      await api(`/transaksi/${t.id_transaksi}/status`, "PATCH", { status: $("select", dialog).value });
      dialog.close(); pesan("Status diperbarui"); ulang();
    });
    dialog.showModal();
  })));
}

function halPesan() {
  const item = new Map();
  isi.innerHTML = `<h1>Pesanan baru</h1><div class="dua"><section><form class="baris">
      <label>Cari menu<input name="q" maxlength="50"></label><label>Kategori<select name="kategori">${opsi(KATEGORI, "Semua")}</select></label>
      <button>Cari</button></form><div id="daftar"></div></section>
    <section><h2 style="margin-top:0">Isi pesanan</h2><div id="keranjang"></div><form id="bayar" class="login" style="margin:16px 0 0;max-width:none;padding:20px"></form></section></div>`;
  const gambar = () => {
    $("#keranjang").innerHTML = tabel([["Menu", r => aman(r.nama_menu)], ["Jml", r => r.jumlah, "angka"], ["Subtotal", r => rupiah(r.jumlah * r.harga), "angka"]], [...item.values()])
      + `<p>Total <strong>${rupiah([...item.values()].reduce((a, r) => a + r.jumlah * r.harga, 0))}</strong></p>`;
  };
  $("#bayar").innerHTML = `<label>Kode pelanggan<input name="kode_pelanggan" required pattern="\\d{10}" title="10 angka"></label>
    <label>Pembayaran<select name="metode_bayar">${opsi(BAYAR)}</select></label><label>Tipe<select name="tipe_order">${opsi(TIPE)}</select></label><button>Simpan pesanan</button>`;
  $("#bayar").style.cssText += "display:flex;flex-direction:column;gap:12px";
  gambar();
  let muatUlang;
  $("#bayar").onsubmit = coba(async e => {
    e.preventDefault();
    if (!item.size) return pesan("Pilih menu dulu", true);
    const d = await api("/checkout", "POST", { ...Object.fromEntries(new FormData(e.target)), item: [...item.values()].map(r => ({ id_menu: r.id_menu, jumlah: r.jumlah })) });
    pesan(`Pesanan ${d.id_transaksi} tersimpan, total ${rupiah(d.total_harga)}`);
    item.clear(); gambar(); muatUlang();
  });
  return daftar("/menu", [["Menu", r => aman(r.nama_menu)], ["Harga", r => rupiah(r.harga), "angka"], ["Stok", r => r.stok, "angka"],
    ["", r => `<div class="aksi"><button class="polos" data-id="${r.id_menu}" ${r.stok ? "" : "disabled"}>Tambah</button></div>`]],
  (w, data, ulang) => {
    muatUlang = ulang;
    w.querySelectorAll("[data-id]").forEach(b => b.onclick = () => {
      const m = data.find(r => r.id_menu == b.dataset.id);
      item.set(m.id_menu, { ...m, jumlah: (item.get(m.id_menu)?.jumlah || 0) + 1 }); gambar();
    });
  });
}

// Form tambah/ubah untuk menu dan pelanggan
function formulir(judul, medan, awal, simpan) {
  dialog.innerHTML = `<h1>${judul}</h1><form>${medan.map(([n, l, t]) => `<label>${l}${Array.isArray(t)
    ? `<select name="${n}">${opsi(t)}</select>` : `<input name="${n}" type="${t}" required>`}</label>`).join("")}
    <button>Simpan</button><button type="button" class="polos">Batal</button></form>`;
  for (const [n] of medan) if (awal?.[n] != null) $(`[name=${n}]`, dialog).value = awal[n];
  $("button.polos", dialog).onclick = () => dialog.close();
  $("form", dialog).onsubmit = coba(async e => {
    e.preventDefault(); await simpan(Object.fromEntries(new FormData(e.target))); dialog.close(); pesan("Data tersimpan");
  });
  dialog.showModal();
}

function crud(jalur, kunci, nama, medan) {
  let ulang = () => {};
  const tambah = $("#tambah");
  if (tambah) tambah.onclick = () => formulir(`Tambah ${nama}`, medan, null, async d => { await api(jalur, "POST", d); ulang(); });
  return (w, data, muat) => {
    ulang = muat;
    w.querySelectorAll("[data-ubah]").forEach(b => b.onclick = () => {
      const r = data.find(x => x[kunci] == b.dataset.ubah);
      formulir(`Ubah ${nama}`, medan, r, async d => { await api(`${jalur}/${r[kunci]}`, "PUT", d); ulang(); });
    });
    w.querySelectorAll("[data-hapus]").forEach(b => b.onclick = coba(async () => {
      if (!confirm(`Hapus ${nama} ini?`)) return;
      await api(`${jalur}/${b.dataset.hapus}`, "DELETE"); pesan("Data dihapus"); ulang();
    }));
  };
}
const aksi = k => ["", r => `<div class="aksi"><button class="polos" data-ubah="${r[k]}">Ubah</button><button class="hapus" data-hapus="${r[k]}">Hapus</button></div>`];

function halMenu() {
  const admin = sesi.role === "admin";
  isi.innerHTML = `<h1>Menu</h1><form class="baris"><label>Nama menu<input name="q" maxlength="50"></label>
    <label>Kategori<select name="kategori">${opsi(KATEGORI, "Semua")}</select></label><button>Cari</button>
    ${admin ? `<button type="button" class="polos" id="tambah">Tambah menu</button>` : ""}</form><div id="daftar"></div>`;
  return daftar("/menu", [["ID", r => r.id_menu], ["Nama", r => aman(r.nama_menu)], ["Kategori", r => r.kategori], ["Harga", r => rupiah(r.harga), "angka"],
    ["Stok", r => r.stok, "angka"], ...(admin ? [aksi("id_menu")] : [])],
  crud("/menu", "id_menu", "menu", [["nama_menu", "Nama menu", "text"], ["kategori", "Kategori", KATEGORI], ["harga", "Harga", "number"], ["stok", "Stok", "number"]]));
}

function halPelanggan() {
  const admin = sesi.role === "admin";
  isi.innerHTML = `<h1>Pelanggan</h1><form class="baris"><label>Kode atau nama<input name="q" maxlength="50"></label><button>Cari</button>
    <button type="button" class="polos" id="tambah">Tambah pelanggan</button></form><div id="daftar"></div>`;
  return daftar("/pelanggan", [["Kode", r => r.kode_pelanggan], ["Nama", r => aman(r.nama)], ["Kota", r => aman(r.kota)], ["No. HP", r => r.no_hp],
    ...(admin ? [["Lahir", r => r.tgl_lahir], ["Email", r => aman(r.email)], aksi("kode_pelanggan")] : [])],
  crud("/pelanggan", "kode_pelanggan", "pelanggan", [["nama", "Nama", "text"], ["kota", "Kota", "text"], ["tgl_lahir", "Tanggal lahir", "date"],
    ["email", "Email", "email"], ["no_hp", "No. HP", "text"]]));
}

async function halLaporan() {
  isi.innerHTML = `<h1>Laporan penjualan</h1><form class="baris"><label>Tahun<select name="tahun">${opsi(["2026", "2025"])}</select></label><button>Tampilkan</button></form>
    <div class="dua"><section><h2>Omzet per bulan (transaksi selesai)</h2><div id="bulanan"></div></section><section><h2>10 menu terlaris, Desember</h2><div id="top"></div></section></div>`;
  const muat = coba(async () => {
    const th = $("select").value;
    const [b, t] = await Promise.all([api("/laporan/bulanan?tahun=" + th), api(`/laporan/menu-terlaris?dari=${th}-12-01&sampai=${th}-12-31`)]);
    const maks = Math.max(...b.data.map(r => +r.omzet));
    $("#bulanan").innerHTML = tabel([["Bulan", r => r.bulan], ["Transaksi", r => r.jumlah_transaksi.toLocaleString("id-ID"), "angka"], ["Omzet", r => rupiah(r.omzet), "angka"],
      ["", r => `<div style="width:140px"><div class="batang" style="width:${r.omzet / maks * 100}%"></div></div>`]], b.data);
    $("#top").innerHTML = tabel([["Menu", r => aman(r.nama_menu)], ["Terjual", r => Number(r.terjual).toLocaleString("id-ID"), "angka"]], t.data);
  });
  $("form").onsubmit = e => { e.preventDefault(); muat(); };
  return muat();
}

function halAudit() {
  isi.innerHTML = `<h1>Audit perubahan data</h1><form class="baris"></form><div id="daftar"></div>`;
  return daftar("/audit", [["Waktu", r => r.waktu.replace("T", " ")], ["Pengguna", r => aman(r.username)], ["Akun DB", r => aman(r.akun_db)],
    ["Aksi", r => r.aksi], ["Tabel", r => r.nama_tabel], ["Baris", r => r.id_baris], ["Perubahan", r => aman(r.detail)]]);
}

tampil();
