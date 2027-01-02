<!-- translated-from: README.en.md sha256:b02f3c543ca2 -->
# ThinkOS

**내 컴퓨터나 서버에서 돌아가는 AI 팀.** [Thinking School](https://thinkingschool.vn)의 제품입니다.

<!-- flags:start -->
<p align="center">
<b>🌐 13개 언어로 제공</b><br><br>
<a href="../../../README.en.md"><img src="../../assets/flags/gb.svg" width="30" alt="English" title="English"></a>
<a href="../vi/README.md"><img src="../../assets/flags/vn.svg" width="30" alt="Tiếng Việt" title="Tiếng Việt"></a>
<a href="../zh/README.md"><img src="../../assets/flags/cn.svg" width="30" alt="简体中文" title="简体中文"></a>
<a href="../es/README.md"><img src="../../assets/flags/es.svg" width="30" alt="Español" title="Español"></a>
<a href="../ja/README.md"><img src="../../assets/flags/jp.svg" width="30" alt="日本語" title="日本語"></a>
<a href="../hi/README.md"><img src="../../assets/flags/in.svg" width="30" alt="हिन्दी" title="हिन्दी"></a>
<a href="../pt-BR/README.md"><img src="../../assets/flags/br.svg" width="30" alt="Português" title="Português"></a>
<img src="../../assets/flags/kr.svg" width="30" alt="한국어" title="한국어">
<a href="../ru/README.md"><img src="../../assets/flags/ru.svg" width="30" alt="Русский" title="Русский"></a>
<a href="../de/README.md"><img src="../../assets/flags/de.svg" width="30" alt="Deutsch" title="Deutsch"></a>
<a href="../fr/README.md"><img src="../../assets/flags/fr.svg" width="30" alt="Français" title="Français"></a>
<a href="../id/README.md"><img src="../../assets/flags/id.svg" width="30" alt="Bahasa Indonesia" title="Bahasa Indonesia"></a>
<a href="../tr/README.md"><img src="../../assets/flags/tr.svg" width="30" alt="Türkçe" title="Türkçe"></a>
</p>
<!-- flags:end -->

[🇬🇧 English](../../../README.en.md) · [🇻🇳 Tiếng Việt](../vi/README.md) · [🇨🇳 简体中文](../zh/README.md) · [🇪🇸 Español](../es/README.md) · [🇯🇵 日本語](../ja/README.md) · [🇮🇳 हिन्दी](../hi/README.md) · [🇧🇷 Português](../pt-BR/README.md) · 🇰🇷 **한국어** · [🇷🇺 Русский](../ru/README.md) · [🇩🇪 Deutsch](../de/README.md) · [🇫🇷 Français](../fr/README.md) · [🇮🇩 Bahasa Indonesia](../id/README.md) · [🇹🇷 Türkçe](../tr/README.md) · [🌍 Help translate](../../../CONTRIBUTING.md#translations)

> 이 문서는 영어 README를 자동 번역한 것입니다.

ThinkOS는 특정 업체에 묶이지 않는 에이전트형 AI 비서입니다. 모델은 직접 고르고(Claude, ChatGPT, Gemini, Grok, Ollama 및 기타 API), 기억과 스킬, 도구는 내 쪽에 남습니다. 모델을 바꿔도 그동안 쌓은 것은 그대로입니다.

## 할 수 있는 일

- **채팅과 음성**: 웹, Telegram, Zalo 및 기타 채널에서 사용합니다.
- **세컨드 브레인**: 노트, 기억, 위키는 내 폴더에 있는 markdown 파일이며 Obsidian에서 읽을 수 있습니다.
- **백그라운드 작업**: 할 일, 알림, 루프, 여러 단계의 워크플로, AI 동료 팀.
- **실제 데이터**(캘린더, 이메일, 매출, 광고): MCP로 연결하며 권한은 세 단계입니다.

## 설치

Git이 필요합니다. 없는 Python, Node, CLI는 스크립트가 설치합니다.

| 환경 | 명령 |
|---|---|
| Windows | `git clone https://github.com/thinkingschool-vn/ThinkOS.git; cd ThinkOS; powershell -ExecutionPolicy Bypass -File install.ps1` |
| macOS, Linux | `git clone https://github.com/thinkingschool-vn/ThinkOS.git && cd ThinkOS && ./install.sh` |
| Docker | `docker compose -f docker-compose.build.yml up -d --build` (소스 폴더에서 실행) |

http://localhost:7787 을 열어 계정을 만들고 **Models** 페이지에서 모델을 연결합니다. ThinkOS가 실행 중일 때 다른 CLI를 설치했다면 ThinkOS를 다시 시작하세요.

Windows에서는 나중에 `ThinkOS.bat` 을 더블클릭해 엽니다. `javis-autostart.bat` 은 컴퓨터를 켤 때 함께 시작하게 합니다.

다른 설치 방법: [QUICKSTART.md](QUICKSTART.md)

## 문서

[페이지별 안내서](../../../docs/en/README.md) · [아키텍처](../../../ARCHITECTURE.md) · [보안](../../../SECURITY.md) · [개인정보](../../../PRIVACY.md)

명령, 환경 변수, 도구 이름(`javis`, `JAVIS_*`, `javis_*`)은 호환성을 위해 그대로 둡니다.

## 출처와 라이선스

ThinkOS는 Nguyễn Minh Quý가 만든 [Javis OS](https://git.javisos.com/javis-os)(MIT 라이선스)를 바탕으로 개발되었습니다. 참고: [LICENSE](../../../LICENSE), [NOTICE](../../../NOTICE).
