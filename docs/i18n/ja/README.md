<!-- translated-from: README.en.md sha256:b02f3c543ca2 -->
# ThinkOS

**自分のパソコンやサーバーで動く AI チーム。** [Thinking School](https://thinkingschool.vn) の製品です。

<!-- flags:start -->
<p align="center">
<b>🌐 13 言語で読めます</b><br><br>
<a href="../../../README.en.md"><img src="../../assets/flags/gb.svg" width="30" alt="English" title="English"></a>
<a href="../vi/README.md"><img src="../../assets/flags/vn.svg" width="30" alt="Tiếng Việt" title="Tiếng Việt"></a>
<a href="../zh/README.md"><img src="../../assets/flags/cn.svg" width="30" alt="简体中文" title="简体中文"></a>
<a href="../es/README.md"><img src="../../assets/flags/es.svg" width="30" alt="Español" title="Español"></a>
<img src="../../assets/flags/jp.svg" width="30" alt="日本語" title="日本語">
<a href="../hi/README.md"><img src="../../assets/flags/in.svg" width="30" alt="हिन्दी" title="हिन्दी"></a>
<a href="../pt-BR/README.md"><img src="../../assets/flags/br.svg" width="30" alt="Português" title="Português"></a>
<a href="../ko/README.md"><img src="../../assets/flags/kr.svg" width="30" alt="한국어" title="한국어"></a>
<a href="../ru/README.md"><img src="../../assets/flags/ru.svg" width="30" alt="Русский" title="Русский"></a>
<a href="../de/README.md"><img src="../../assets/flags/de.svg" width="30" alt="Deutsch" title="Deutsch"></a>
<a href="../fr/README.md"><img src="../../assets/flags/fr.svg" width="30" alt="Français" title="Français"></a>
<a href="../id/README.md"><img src="../../assets/flags/id.svg" width="30" alt="Bahasa Indonesia" title="Bahasa Indonesia"></a>
<a href="../tr/README.md"><img src="../../assets/flags/tr.svg" width="30" alt="Türkçe" title="Türkçe"></a>
</p>
<!-- flags:end -->

[🇬🇧 English](../../../README.en.md) · [🇻🇳 Tiếng Việt](../vi/README.md) · [🇨🇳 简体中文](../zh/README.md) · [🇪🇸 Español](../es/README.md) · 🇯🇵 **日本語** · [🇮🇳 हिन्दी](../hi/README.md) · [🇧🇷 Português](../pt-BR/README.md) · [🇰🇷 한국어](../ko/README.md) · [🇷🇺 Русский](../ru/README.md) · [🇩🇪 Deutsch](../de/README.md) · [🇫🇷 Français](../fr/README.md) · [🇮🇩 Bahasa Indonesia](../id/README.md) · [🇹🇷 Türkçe](../tr/README.md) · [🌍 Help translate](../../../CONTRIBUTING.md#translations)

> このページは英語版 README の自動翻訳です。

ThinkOS は特定のベンダーに縛られないエージェント型 AI アシスタントです。モデルは自分で選べ（Claude、ChatGPT、Gemini、Grok、Ollama、その他の API）、記憶、スキル、ツールは手元に残ります。モデルを替えても、積み上げたものはすべてそのままです。

## できること

- **チャットと音声**：Web、Telegram、Zalo などのチャネルで使えます。
- **セカンドブレイン**：ノート、記憶、wiki は自分のフォルダにある markdown ファイルで、Obsidian でも読めます。
- **バックグラウンド作業**：タスク、リマインダー、ループ、複数ステップのワークフロー、AI の同僚チーム。
- **実データ**（カレンダー、メール、売上、広告）：MCP 経由で、3 段階の権限で扱います。

## インストール

Git が必要です。足りない Python、Node、CLI はスクリプトがインストールします。

| 環境 | コマンド |
|---|---|
| Windows | `git clone https://github.com/thinkingschool-vn/ThinkOS.git; cd ThinkOS; powershell -ExecutionPolicy Bypass -File install.ps1` |
| macOS, Linux | `git clone https://github.com/thinkingschool-vn/ThinkOS.git && cd ThinkOS && ./install.sh` |
| Docker | `docker compose -f docker-compose.build.yml up -d --build` (ソースフォルダで実行) |

http://localhost:7787 を開き、アカウントを作成して **Models** ページでモデルを接続します。ThinkOS の起動中に別の CLI を入れた場合は、ThinkOS を再起動してください。

Windows では、次回から `ThinkOS.bat` をダブルクリックして開きます。`javis-autostart.bat` を使うとパソコンと一緒に起動します。

その他のインストール方法：[QUICKSTART.md](QUICKSTART.md)

## ドキュメント

[各ページのガイド](../../../docs/en/README.md) · [アーキテクチャ](../../../ARCHITECTURE.md) · [セキュリティ](../../../SECURITY.md) · [プライバシー](../../../PRIVACY.md)

コマンド、環境変数、ツールの名前（`javis`、`JAVIS_*`、`javis_*`）は互換性のためそのまま残しています。

## 由来とライセンス

ThinkOS は Nguyễn Minh Quý 氏の [Javis OS](https://git.javisos.com/javis-os)（MIT ライセンス）をもとに開発されています。参照： [LICENSE](../../../LICENSE), [NOTICE](../../../NOTICE)。
