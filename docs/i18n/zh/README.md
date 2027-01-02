<!-- translated-from: README.en.md sha256:b02f3c543ca2 -->
# ThinkOS

**运行在你自己的电脑或服务器上的 AI 团队。** [Thinking School](https://thinkingschool.vn) 出品。

<!-- flags:start -->
<p align="center">
<b>🌐 提供 13 种语言</b><br><br>
<a href="../../../README.en.md"><img src="../../assets/flags/gb.svg" width="30" alt="English" title="English"></a>
<a href="../vi/README.md"><img src="../../assets/flags/vn.svg" width="30" alt="Tiếng Việt" title="Tiếng Việt"></a>
<img src="../../assets/flags/cn.svg" width="30" alt="简体中文" title="简体中文">
<a href="../es/README.md"><img src="../../assets/flags/es.svg" width="30" alt="Español" title="Español"></a>
<a href="../ja/README.md"><img src="../../assets/flags/jp.svg" width="30" alt="日本語" title="日本語"></a>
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

[🇬🇧 English](../../../README.en.md) · [🇻🇳 Tiếng Việt](../vi/README.md) · 🇨🇳 **简体中文** · [🇪🇸 Español](../es/README.md) · [🇯🇵 日本語](../ja/README.md) · [🇮🇳 हिन्दी](../hi/README.md) · [🇧🇷 Português](../pt-BR/README.md) · [🇰🇷 한국어](../ko/README.md) · [🇷🇺 Русский](../ru/README.md) · [🇩🇪 Deutsch](../de/README.md) · [🇫🇷 Français](../fr/README.md) · [🇮🇩 Bahasa Indonesia](../id/README.md) · [🇹🇷 Türkçe](../tr/README.md) · [🌍 Help translate](../../../CONTRIBUTING.md#translations)

> 本文是英文 README 的自动翻译版本。

ThinkOS 是一个不绑定任何厂商的智能体 AI 助手。模型由你选择（Claude、ChatGPT、Gemini、Grok、Ollama 以及其他 API），记忆、技能和工具始终归你所有。更换模型后，积累的一切依然保留。

## 能做什么

- **聊天与语音**：支持网页、Telegram、Zalo 及其他渠道。
- **第二大脑**：笔记、记忆和 wiki 都是你自己文件夹里的 markdown 文件，可用 Obsidian 打开。
- **后台工作**：任务、提醒、循环、多步骤工作流和 AI 同事团队。
- **真实数据**（日历、邮件、销售、广告）：通过 MCP 接入，分三级权限。

## 安装

需要 Git。脚本会安装缺少的 Python、Node 和 CLI。

| 系统 | 命令 |
|---|---|
| Windows | `git clone https://github.com/thinkingschool-vn/ThinkOS.git; cd ThinkOS; powershell -ExecutionPolicy Bypass -File install.ps1` |
| macOS, Linux | `git clone https://github.com/thinkingschool-vn/ThinkOS.git && cd ThinkOS && ./install.sh` |
| Docker | `docker compose -f docker-compose.build.yml up -d --build` (在源码文件夹中运行) |

打开 http://localhost:7787，创建账号，然后在 **Models** 页面连接模型。如果在 ThinkOS 运行时又安装了其他 CLI，请重启 ThinkOS。

在 Windows 上，以后双击 `ThinkOS.bat` 即可打开；`javis-autostart.bat` 可让它随电脑启动。

其他安装方式：[QUICKSTART.md](QUICKSTART.md)

## 文档

[各页面指南](../../../docs/en/README.md) · [架构](../../../ARCHITECTURE.md) · [安全](../../../SECURITY.md) · [隐私](../../../PRIVACY.md)

命令、环境变量和工具的名称（`javis`、`JAVIS_*`、`javis_*`）为保持兼容而沿用。

## 来源与许可

ThinkOS 基于 Nguyễn Minh Quý 的 [Javis OS](https://git.javisos.com/javis-os) 开发，以 MIT 许可证发布。参见 [LICENSE](../../../LICENSE), [NOTICE](../../../NOTICE)。
