<!-- translated-from: QUICKSTART.en.md sha256:785c8eed7bc0 -->
# ThinkOS - Hızlı başlangıç

*[English](../../../QUICKSTART.en.md) · [Tiếng Việt](../../../QUICKSTART.md) · [简体中文](../zh/QUICKSTART.md) · [Español](../es/QUICKSTART.md) · [日本語](../ja/QUICKSTART.md) · [हिन्दी](../hi/QUICKSTART.md) · [Português](../pt-BR/QUICKSTART.md) · [한국어](../ko/QUICKSTART.md) · [Русский](../ru/QUICKSTART.md) · [Deutsch](../de/QUICKSTART.md) · [Français](../fr/QUICKSTART.md) · [Bahasa Indonesia](../id/QUICKSTART.md) · **Türkçe***

ThinkOS'u birkaç dakikada çalıştırın. Ayrıntılı kılavuzlar: [docs/en/](../../../docs/en/README.md).

## Kişisel bilgisayar (Windows, macOS)

Windows ve macOS için tek dosyalık ThinkOS kurucuları henüz yayımlanmadı. O zamana kadar:

- **Windows 10/11:** aşağıdaki **Seçenek 3** adımlarını izleyin veya kaynak kod klasöründe `install.ps1` dosyasını çalıştırın. Betik, bilgisayarda neyin eksik olduğunu (Git, Python, Node, yapay zeka beyinleri) denetler ve yalnızca onu kurar.
- **macOS, Linux:** kaynak kod klasöründe `install.sh` dosyasını çalıştırın.

Ardından Chrome veya Edge'de http://localhost:7787 adresini açın ve ThinkOS'un kendi penceresinde açılması için **Open as app** düğmesine basın.

ThinkOS neyi nereye gönderir: [Privacy policy](../../../PRIVACY.md) (İngilizce).

## Seçenek 1 - Hostinger VPS (Docker Manager, tek tıkla)

1. hPanel → VPS → **Docker Manager** → **Compose** → **Compose from URL**.
2. Bu URL'yi yapıştırın:
   ```
   https://raw.githubusercontent.com/thinkingschool-vn/ThinkOS/main/docker-compose.hostinger.yml
   ```
3. (İsteğe bağlı, HTTPS ve bir alan adı için) **Environment** kutusuna şunu yazın:
   ```
   DOMAIN_NAME=javis.<vps-hostname>.hstgr.cloud
   ```
   (Ana makine adını hPanel → VPS altında bulun, ör. `javis.srv1782015.hstgr.cloud`.)
4. **Deploy**. 1-3 dakika bekleyin. Uygulamayı **Open** düğmesiyle (veya `https://<DOMAIN_NAME>`) açın.
5. İlk çalıştırmada ekran bir yönetici hesabı oluşturmanızı ister. Ardından container terminalinde Claude Code'a bir kez giriş yapın: `claude auth login --claudeai`.

**Ubuntu 26** üzerinde veya Hostinger'ın Traefik'i olmayan sade bir işletim sistemindeki VPS: aynı bağlantıyı yapıştırın, `DOMAIN_NAME` boş kalabilir: **Open** sizi `https://javis.srvXXXX.hstgr.cloud` veya `https://srvXXXX.hstgr.cloud` adresine götürür (0.302.0'dan beri). **Ayarlar → Alan adı** bağlantının çalışıp çalışmadığını söyler. Birlikte gelen `javis-gateway` container'ı, 80/443 portları boşken `DOMAIN_NAME` için HTTPS sertifikası alır (0.300.0'dan beri); güvenlik duvarında 80 ve 443 portlarını açın.

Güncellemek için: uygulamada **⬆ Update now** düğmesine (Updates sayfası) veya Docker Manager'da **Redeploy** düğmesine basın; VPS imajı en yeni kaynak koddan yeniden oluşturur. Brain verileri birimde kalır.

## Seçenek 2 - Herhangi bir makinede veya VPS'te Docker

```
docker compose -f docker-compose.yml up -d
```
http://localhost:7787 adresini açın. Caddy üzerinden HTTPS için `-f docker-compose.https.yml` ekleyin.

## Seçenek 3 - Doğrudan çalıştırma (Windows, Docker olmadan)

1. Python 3.12 ve Node 22 kurun.
2. Proje klasöründe `setup.bat`'ı bir kez çalıştırın: .venv oluşturur, bağımlılıkları kurar ve iki CLI motorunu (Claude Code, Codex) sizin için kurar.
3. Arka planda çalıştırmak için `start-javis.bat` (durdurmak için `stop-javis.bat`).
4. http://localhost:7787 adresini açın.

## Çalıştıktan sonra

- **Bir motor/model seçin**: **Modeller** sayfası (Claude Code, ChatGPT/Codex, Antigravity CLI, OpenRouter, OpenAI, Google Gemini, Anthropic API, Groq, DeepSeek, Ollama).
- **Bağlantıları kurun** (POS, reklamlar, takvim, Zalo...) ki raporlar gerçek rakamlarla çalışsın: **Bağlantılar** sayfası, bkz. [docs/09](../../../docs/en/09-connections-and-business-data.md).
- **Veri kaybetmemek için beyni GitHub'a yedekleyin**: **Kendi kendine öğrenme** sayfası, bkz. [docs/18](../../../docs/en/18-github-backup.md).
- **Token harcamasını izleyin**: **Kullanım** sayfası, bkz. [docs/23](../../../docs/en/23-usage-and-cost.md).

## Tam belgeler

Bkz. [docs/en/README.md](../../../docs/en/README.md): her özellik için bir kılavuz (sohbet/ses, bilgi grafiği, beceriler, ajanlar, iş akışları, yinelenen işler, Kanban, kendi kendine öğrenme, bağlantılar, Telegram, Zalo, eklentiler, güvenlik, yedekleme...). Aynı kılavuzların Vietnamca hali: [docs/README.md](../../../docs/README.md).

## Sık karşılaşılan sorunlar

- **Uygulama içi güncelleme düğmesi Hostinger'da çalışmıyor**: birlikte gelen `javis-watchtower` container'ına ihtiyaç duyar (0.55.56'dan beri dahil). Yığın "Partially running" gösteriyorsa o container'ın günlüğünü açın; düzeltilemiyorsa Docker Manager'da **Redeploy** ile güncelleyin.
- **ChatGPT/Codex "model not supported" diyor**: Modeller sayfasında geçerli bir Codex modeli seçin (ör. `gpt-5.5`). `gpt-5-mini` veya `gpt-4o` kullanmayın: bunlar API modelleridir ve bir Codex hesabı onları çalıştıramaz.
- Daha fazlası: [docs/17 - Sorun giderme](../../../docs/en/17-troubleshooting.md).
