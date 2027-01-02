<!-- translated-from: QUICKSTART.en.md sha256:785c8eed7bc0 -->
# ThinkOS - 빠른 시작

*[English](../../../QUICKSTART.en.md) · [Tiếng Việt](../../../QUICKSTART.md) · [简体中文](../zh/QUICKSTART.md) · [Español](../es/QUICKSTART.md) · [日本語](../ja/QUICKSTART.md) · [हिन्दी](../hi/QUICKSTART.md) · [Português](../pt-BR/QUICKSTART.md) · **한국어** · [Русский](../ru/QUICKSTART.md) · [Deutsch](../de/QUICKSTART.md) · [Français](../fr/QUICKSTART.md) · [Bahasa Indonesia](../id/QUICKSTART.md) · [Türkçe](../tr/QUICKSTART.md)*

> 이 문서는 영어 빠른 시작 안내를 자동 번역한 것입니다.

몇 분이면 ThinkOS를 실행할 수 있습니다. 전체 안내서: [docs/en/](../../../docs/en/README.md).

## 개인 컴퓨터 (Windows, macOS)

Windows와 macOS용 ThinkOS 단일 파일 설치 프로그램은 아직 나오지 않았습니다. 그때까지는 다음과 같이 설치하세요.

- **Windows 10/11:** 아래 **방법 3** 을 따르거나 소스 폴더에서 `install.ps1` 을 실행합니다. 스크립트가 컴퓨터에 없는 것(Git, Python, Node, AI 두뇌)을 확인해 그것만 설치합니다.
- **macOS, Linux:** 소스 폴더에서 `install.sh` 를 실행합니다.

그런 다음 Chrome이나 Edge에서 http://localhost:7787 을 열고 **Open as app** 을 누르면 ThinkOS가 별도 창으로 열립니다.

ThinkOS가 무엇을 어디로 보내는지: [Privacy policy](../../../PRIVACY.md) (영어).

## 방법 1 - Hostinger VPS (Docker Manager, 원클릭)

1. hPanel → VPS → **Docker Manager** → **Compose** → **Compose from URL**.
2. 다음 URL을 붙여 넣습니다.
   ```
   https://raw.githubusercontent.com/thinkingschool-vn/ThinkOS/main/docker-compose.hostinger.yml
   ```
3. (선택, HTTPS + 도메인을 쓰려면) **Environment** 상자에 다음을 설정합니다.
   ```
   DOMAIN_NAME=javis.<vps-hostname>.hstgr.cloud
   ```
   (호스트 이름은 hPanel → VPS에서 확인할 수 있습니다. 예: `javis.srv1782015.hstgr.cloud`.)
4. **Deploy** 를 누릅니다. 1-3분 기다린 뒤 **Open** 버튼(또는 `https://<DOMAIN_NAME>`)으로 앱을 엽니다.
5. 처음 실행하면 관리자 계정을 만들라는 화면이 나옵니다. 그다음 컨테이너 터미널에서 Claude Code에 한 번 로그인합니다: `claude auth login --claudeai`.

업데이트하려면 앱에서 **⬆ Update now** 를 누르거나(Updates 페이지) Docker Manager에서 **Redeploy** 를 누릅니다. VPS가 최신 소스로 이미지를 다시 빌드합니다. Brain 데이터는 볼륨에 그대로 남습니다.

## 방법 2 - 아무 컴퓨터나 VPS에서 Docker로

```
docker compose -f docker-compose.yml up -d
```
http://localhost:7787 을 엽니다. Caddy를 통해 HTTPS를 쓰려면 `-f docker-compose.https.yml` 을 추가합니다.

## 방법 3 - 직접 실행 (Windows, Docker 없이)

1. Python 3.12 + Node 22를 설치합니다.
2. 프로젝트 폴더에서 `setup.bat` 을 한 번 실행합니다. .venv를 만들고, 의존성을 설치하고, CLI 엔진 두 가지(Claude Code, Codex)도 대신 설치해 줍니다.
3. `start-javis.bat` 으로 백그라운드에서 실행합니다(멈추려면 `stop-javis.bat`).
4. http://localhost:7787 을 엽니다.

## 실행한 다음에는

- **엔진/모델 선택**: **Models** 페이지(Claude Code, ChatGPT/Codex, Antigravity CLI, OpenRouter, OpenAI, Google Gemini, Anthropic API, Groq, Ollama).
- 보고서가 실제 수치로 만들어지도록 **연결 설정**(POS, 광고, 캘린더, Zalo...): **Connections** 페이지. [docs/09](../../../docs/en/09-connections-and-business-data.md) 참고.
- 데이터를 잃지 않도록 **Brain을 GitHub에 백업**: **Self-learning** 페이지. [docs/18](../../../docs/en/18-github-backup.md) 참고.
- **토큰 사용량 확인**: **Usage** 페이지. [docs/23](../../../docs/en/23-usage-and-cost.md) 참고.

## 전체 문서

[docs/en/README.md](../../../docs/en/README.md) 를 참고하세요. 기능별 안내서가 있습니다(채팅/음성, 지식 그래프, Skill, Agent, Workflow, 반복 작업, Kanban, 자기 학습, 연결, Telegram, Zalo, Plugin, 보안, 백업...). 같은 안내서의 베트남어판: [docs/README.md](../../../docs/README.md).

## 자주 겪는 문제

- **Hostinger에서 앱 내 업데이트 버튼이 동작하지 않음**: 함께 제공되는 `javis-watchtower` 컨테이너가 필요합니다. 스택에 "Partially running" 이 보이면 그 컨테이너의 로그를 확인하세요. 고칠 수 없으면 Docker Manager의 **Redeploy** 로 업데이트합니다.
- **ChatGPT/Codex가 "model not supported" 라고 함**: Models 페이지에서 유효한 Codex 모델을 고르세요(예: `gpt-5.5`). `gpt-5-mini` 나 `gpt-4o` 는 쓰지 마세요. 이들은 API 모델이라 Codex 계정으로는 실행할 수 없습니다.
- 더 보기: [docs/17 - 문제 해결](../../../docs/en/17-troubleshooting.md).
