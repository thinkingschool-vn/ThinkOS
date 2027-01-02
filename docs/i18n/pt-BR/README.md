<!-- translated-from: README.en.md sha256:b02f3c543ca2 -->
# ThinkOS

**Uma equipe de IA que roda no seu próprio computador ou servidor.** Um produto da [Thinking School](https://thinkingschool.vn).

<!-- flags:start -->
<p align="center">
<b>🌐 Disponível em 13 idiomas</b><br><br>
<a href="../../../README.en.md"><img src="../../assets/flags/gb.svg" width="30" alt="English" title="English"></a>
<a href="../vi/README.md"><img src="../../assets/flags/vn.svg" width="30" alt="Tiếng Việt" title="Tiếng Việt"></a>
<a href="../zh/README.md"><img src="../../assets/flags/cn.svg" width="30" alt="简体中文" title="简体中文"></a>
<a href="../es/README.md"><img src="../../assets/flags/es.svg" width="30" alt="Español" title="Español"></a>
<a href="../ja/README.md"><img src="../../assets/flags/jp.svg" width="30" alt="日本語" title="日本語"></a>
<a href="../hi/README.md"><img src="../../assets/flags/in.svg" width="30" alt="हिन्दी" title="हिन्दी"></a>
<img src="../../assets/flags/br.svg" width="30" alt="Português" title="Português">
<a href="../ko/README.md"><img src="../../assets/flags/kr.svg" width="30" alt="한국어" title="한국어"></a>
<a href="../ru/README.md"><img src="../../assets/flags/ru.svg" width="30" alt="Русский" title="Русский"></a>
<a href="../de/README.md"><img src="../../assets/flags/de.svg" width="30" alt="Deutsch" title="Deutsch"></a>
<a href="../fr/README.md"><img src="../../assets/flags/fr.svg" width="30" alt="Français" title="Français"></a>
<a href="../id/README.md"><img src="../../assets/flags/id.svg" width="30" alt="Bahasa Indonesia" title="Bahasa Indonesia"></a>
<a href="../tr/README.md"><img src="../../assets/flags/tr.svg" width="30" alt="Türkçe" title="Türkçe"></a>
</p>
<!-- flags:end -->

[🇬🇧 English](../../../README.en.md) · [🇻🇳 Tiếng Việt](../vi/README.md) · [🇨🇳 简体中文](../zh/README.md) · [🇪🇸 Español](../es/README.md) · [🇯🇵 日本語](../ja/README.md) · [🇮🇳 हिन्दी](../hi/README.md) · 🇧🇷 **Português** · [🇰🇷 한국어](../ko/README.md) · [🇷🇺 Русский](../ru/README.md) · [🇩🇪 Deutsch](../de/README.md) · [🇫🇷 Français](../fr/README.md) · [🇮🇩 Bahasa Indonesia](../id/README.md) · [🇹🇷 Türkçe](../tr/README.md) · [🌍 Help translate](../../../CONTRIBUTING.md#translations)

> Esta é uma tradução automática do README em inglês.

O ThinkOS é um assistente de IA agêntica que não depende de um único fornecedor. Você escolhe o modelo (Claude, ChatGPT, Gemini, Grok, Ollama e outras APIs); a memória, as skills e as ferramentas ficam com você. Troque de modelo e tudo o que foi acumulado continua lá.

## O que ele faz

- **Chat e voz** na web, no Telegram, no Zalo e em outros canais.
- **Um segundo cérebro:** notas, memória e wiki são arquivos markdown na sua própria pasta, legíveis no Obsidian.
- **Trabalho em segundo plano:** tarefas, lembretes, loops, fluxos de várias etapas e equipes de colegas de IA.
- **Dados reais** (agenda, e-mail, vendas, anúncios) por meio do MCP, com três níveis de permissão.

## Instalação

Você precisa do Git. O script instala o Python, o Node e as CLIs que faltarem.

| Máquina | Comando |
|---|---|
| Windows | `git clone https://github.com/thinkingschool-vn/ThinkOS.git; cd ThinkOS; powershell -ExecutionPolicy Bypass -File install.ps1` |
| macOS, Linux | `git clone https://github.com/thinkingschool-vn/ThinkOS.git && cd ThinkOS && ./install.sh` |
| Docker | `docker compose -f docker-compose.build.yml up -d --build` (na pasta do código-fonte) |

Abra http://localhost:7787, crie sua conta e conecte um modelo na página **Models**. Se instalar outra CLI com o ThinkOS em execução, reinicie o ThinkOS.

No Windows, dê dois cliques em `ThinkOS.bat` para abrir depois; `javis-autostart.bat` inicia o ThinkOS junto com o computador.

Outras formas de instalar: [QUICKSTART.md](QUICKSTART.md)

## Documentação

[Guias de cada página](../../../docs/en/README.md) · [Arquitetura](../../../ARCHITECTURE.md) · [Segurança](../../../SECURITY.md) · [Privacidade](../../../PRIVACY.md)

Os nomes de comandos, variáveis de ambiente e ferramentas (`javis`, `JAVIS_*`, `javis_*`) foram mantidos por compatibilidade.

## Origem e licença

O ThinkOS é desenvolvido a partir do [Javis OS](https://git.javisos.com/javis-os), de Nguyễn Minh Quý, lançado sob a licença MIT. Consulte [LICENSE](../../../LICENSE), [NOTICE](../../../NOTICE).
