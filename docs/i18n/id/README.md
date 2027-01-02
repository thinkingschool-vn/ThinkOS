<!-- translated-from: README.en.md sha256:b02f3c543ca2 -->
# ThinkOS

**Tim AI yang berjalan di komputer atau server Anda sendiri.** Produk dari [Thinking School](https://thinkingschool.vn).

<!-- flags:start -->
<p align="center">
<b>🌐 Tersedia dalam 13 bahasa</b><br><br>
<a href="../../../README.en.md"><img src="../../assets/flags/gb.svg" width="30" alt="English" title="English"></a>
<a href="../vi/README.md"><img src="../../assets/flags/vn.svg" width="30" alt="Tiếng Việt" title="Tiếng Việt"></a>
<a href="../zh/README.md"><img src="../../assets/flags/cn.svg" width="30" alt="简体中文" title="简体中文"></a>
<a href="../es/README.md"><img src="../../assets/flags/es.svg" width="30" alt="Español" title="Español"></a>
<a href="../ja/README.md"><img src="../../assets/flags/jp.svg" width="30" alt="日本語" title="日本語"></a>
<a href="../hi/README.md"><img src="../../assets/flags/in.svg" width="30" alt="हिन्दी" title="हिन्दी"></a>
<a href="../pt-BR/README.md"><img src="../../assets/flags/br.svg" width="30" alt="Português" title="Português"></a>
<a href="../ko/README.md"><img src="../../assets/flags/kr.svg" width="30" alt="한국어" title="한국어"></a>
<a href="../ru/README.md"><img src="../../assets/flags/ru.svg" width="30" alt="Русский" title="Русский"></a>
<a href="../de/README.md"><img src="../../assets/flags/de.svg" width="30" alt="Deutsch" title="Deutsch"></a>
<a href="../fr/README.md"><img src="../../assets/flags/fr.svg" width="30" alt="Français" title="Français"></a>
<img src="../../assets/flags/id.svg" width="30" alt="Bahasa Indonesia" title="Bahasa Indonesia">
<a href="../tr/README.md"><img src="../../assets/flags/tr.svg" width="30" alt="Türkçe" title="Türkçe"></a>
</p>
<!-- flags:end -->

[🇬🇧 English](../../../README.en.md) · [🇻🇳 Tiếng Việt](../vi/README.md) · [🇨🇳 简体中文](../zh/README.md) · [🇪🇸 Español](../es/README.md) · [🇯🇵 日本語](../ja/README.md) · [🇮🇳 हिन्दी](../hi/README.md) · [🇧🇷 Português](../pt-BR/README.md) · [🇰🇷 한국어](../ko/README.md) · [🇷🇺 Русский](../ru/README.md) · [🇩🇪 Deutsch](../de/README.md) · [🇫🇷 Français](../fr/README.md) · 🇮🇩 **Bahasa Indonesia** · [🇹🇷 Türkçe](../tr/README.md) · [🌍 Help translate](../../../CONTRIBUTING.md#translations)

> Ini adalah terjemahan otomatis dari README bahasa Inggris.

ThinkOS adalah asisten AI agentik yang tidak terikat pada satu vendor. Anda memilih modelnya (Claude, ChatGPT, Gemini, Grok, Ollama, dan API lain); memori, skill, dan alat tetap milik Anda. Ganti modelnya, dan semua yang sudah terkumpul tetap ada.

## Apa yang bisa dilakukan

- **Chat dan suara** di web, Telegram, Zalo, dan kanal lain.
- **Otak kedua:** catatan, memori, dan wiki adalah file markdown di folder Anda sendiri, bisa dibaca di Obsidian.
- **Pekerjaan latar belakang:** tugas, pengingat, loop, alur kerja multi-langkah, dan tim rekan kerja AI.
- **Data nyata** (kalender, email, penjualan, iklan) melalui MCP, dengan tiga tingkat izin.

## Instalasi

Anda memerlukan Git. Skrip memasang Python, Node, dan CLI yang belum ada.

| Mesin | Perintah |
|---|---|
| Windows | `git clone https://github.com/thinkingschool-vn/ThinkOS.git; cd ThinkOS; powershell -ExecutionPolicy Bypass -File install.ps1` |
| macOS, Linux | `git clone https://github.com/thinkingschool-vn/ThinkOS.git && cd ThinkOS && ./install.sh` |
| Docker | `docker compose -f docker-compose.build.yml up -d --build` (di folder kode sumber) |

Buka http://localhost:7787, buat akun Anda, lalu hubungkan model di halaman **Models**. Jika Anda memasang CLI lain saat ThinkOS berjalan, mulai ulang ThinkOS.

Di Windows, klik dua kali `ThinkOS.bat` untuk membukanya nanti; `javis-autostart.bat` menjalankannya bersama komputer.

Cara instalasi lain: [QUICKSTART.md](QUICKSTART.md)

## Dokumentasi

[Panduan setiap halaman](../../../docs/en/README.md) · [Arsitektur](../../../ARCHITECTURE.md) · [Keamanan](../../../SECURITY.md) · [Privasi](../../../PRIVACY.md)

Nama perintah, variabel lingkungan, dan alat (`javis`, `JAVIS_*`, `javis_*`) dipertahankan demi kompatibilitas.

## Asal dan lisensi

ThinkOS dikembangkan dari [Javis OS](https://git.javisos.com/javis-os) karya Nguyễn Minh Quý, yang dirilis dengan lisensi MIT. Lihat [LICENSE](../../../LICENSE), [NOTICE](../../../NOTICE).
