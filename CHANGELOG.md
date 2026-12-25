# Changes

每個非 merge commit 都必須更新最上方的最新紀錄；舊紀錄依時間由新到舊保留。
每筆紀錄使用 `## 日期 - NN`，標題下一行寫 description；同一天從 `00` 遞增，隔天重新從 `00`
開始，最新紀錄放最上方。編號跟隨更新紀錄，重跑 CI 不新增編號。
再依 `feature`、`bug`、`chore`、`docs`、
`refactor`、`test` 分類。分類使用 `### 分類`，只保留有內容的分類。

## 2026-12-25 - 08

修補前端與工作區依賴套件安全漏洞，清除全部 41 個 Dependabot 警報

### chore

- 升級根目錄 `package.json` 的 `nx`（`23.1.3` → `24.2.1`），移除舊版傳遞依賴 `axios` 與 `follow-redirects`，並將 `smol-toml`、`brace-expansion`、`semver`、`undici` 更新至修補版本；同時新增 `pnpm.overrides`（`dompurify >=3.5.0`、`minimatch >=11.0.10`）修補剩餘傳遞依賴漏洞。
- 升級 `apps/web/package.json` 的 `vite`（`^8.2.2` → `^8.4.6`）、`zod`（`^4.5.4` → `^4.6.7`）與 `@tanstack/react-router`（`^1.170.32` → `^1.172.1`），連帶將 `source-map-js` 與 `seroval` 更新至修補版本並重建 `pnpm-lock.yaml`，經 `pnpm audit`、`typecheck` 與 `nx run web:build` 驗證無已知漏洞且建置通過。

## 2026-12-25 - 07

修正 Web API 以 `isinstance` 檢查 `discord.py` 動態載入的 Cog 及併發未快取 `/users/@me/guilds` 觸發 429 導致 502 Bad Gateway 的問題

### bug

- 更新 `apps/bot/api/app.py`、`apps/bot/service/skill_service.py` 與 `apps/bot/cogs/slash/skill_commands.py`：將 `SkillService.auto_skill_role_color` 移至服務層，移除 `apps/bot/api/app.py` 頂層對 `cogs.*` 模組的匯入，並將 `create_skill`、`delete_skill`、`update_settings` 與 `get_rss_scheduler` 對 Cog 的 `isinstance(..., SkillCommands / PartyCommands / RssScheduler)` 檢查改為 duck-typing（`callable(getattr(cog, ...))`），避免 `discord.py` `load_extension` 重新載入模組後產生不同類別物件而誤判 Cog 未就緒並回傳 502。
- 更新 `apps/bot/api/app.py`（`current_guilds`、`require_session`、`logout`）：新增 per-session `asyncio.Lock` 單飛去重與 60 秒 TTL 快取，避免前端同時載入設定頁面（`/api/guilds`、`/settings`、`/channels`、`/skills`、`/rss-feeds`）重複呼叫 Discord `/users/@me/guilds` 觸發 429 限流風暴；當 TTL 過期遇到 429 時若有舊快取則安全降級回傳、無快取且 `Retry-After <= 3.0` 秒時自動重試一次，並於登出或過期時清理快取與鎖。

### test

- 更新 `apps/bot/tests/test_api.py`：新增 `LoadedExtensionApiIntegrationTests` 驗證真實 `bot.load_extension` 後 `PUT /api/guilds/{id}/settings` 與 `POST /api/guilds/{id}/rss-feeds/{id}/trigger` 運作正常，並新增 `test_concurrent_requests_single_flight_and_ttl_cache_with_429_stale_fallback` 驗證 5 路併發單飛去重、TTL 過期 429 降級、登出清快取與 `Retry-After` 重試。

## 2026-12-25 - 06

修正 Nginx 靜態快取 Bot 上游 IP 導致重啟 Bot 容器後 `/api/` 出現 502 Bad Gateway 的問題

### bug

- 更新 `apps/web/nginx.conf`：加入 Docker 內建 DNS `resolver 127.0.0.11 valid=10s ipv6=off;`，並將 `location /api/` 改為變數式 `set $bot_upstream http://bot:8000; proxy_pass $bot_upstream;`，使 Nginx 每 10 秒動態解析 `bot` 容器 IP，避免在 `bot` 容器重建或重啟後持續代理到舊 IP 而觸發 502 錯誤。

## 2026-12-25 - 05

新增獨立的「開房間入口頻道」Web 下拉設定、湯技面板頻道下拉選單與移除 `/party` 斜線指令（統一由 UI 按鈕操作）

### feature

- 擴充 `GuildSettings`（`apps/bot/models/guild_settings.py`、`apps/bot/service/guild_settings_service.py`）：新增選填欄位 `party_panel_channel`（預設空字串沿用 `skill_panel_channel`），並於 `apps/bot/service/panel_service.py` 新增 `resolve_text_channel` 支援以頻道 ID 或頻道名稱解析文字頻道。
- 更新 `apps/bot/cogs/slash/party.py`：移除 `/party setup`、`/party create` 與 `/party list` 斜線指令（改為一般 `commands.Cog`），統一透過持久化的「🏠 房間大廳」按鈕與表單操作；支援 `party_panel_channel`（含未分組頻道直接發送／更新面板）。
- 更新 `apps/bot/cogs/slash/skill_commands.py`、`apps/bot/cogs/slash/help.py` 與 `apps/bot/api/app.py`：支援以頻道 ID／名稱解析 `skill_panel_channel` 與 `party_panel_channel`，並在透過 Web 修改 `party_panel_channel` 時自動刪除舊頻道的「🏠 房間大廳」面板再於新頻道刷新。
- 更新 Web 管理控制台（`apps/web/src/api.ts`、`apps/web/src/settings-form.ts`、`apps/web/src/mock-api.ts`、`apps/web/src/ui/SettingsPage.tsx`、`apps/web/src/ui/HomePage.tsx`、`apps/web/src/i18n.ts`）：新增「開房間入口頻道」下拉選單、將湯技面板頻道改為頻道下拉選單，並移除過時的 `/party` 指令說明。

### test

- 新增與更新 `apps/bot/tests/test_guild_settings.py`、`apps/bot/tests/test_party.py`、`apps/bot/tests/test_api.py` 與 `apps/bot/tests/test_skill_panel_refresh.py`，驗證 `party_panel_channel` / `skill_panel_channel` 以 ID 與名稱解析、fallback 行為、切換頻道時自動刪除舊面板、以及 `PartyCommands` 不再註冊斜線指令。

## 2026-12-25 - 04

新增「🎯 選擇你的湯技」面板自動防抖刷新機制，涵蓋 Discord 分類／身分組／面板刪除事件、`/skill setup` 與設定 API 解耦觸發

### feature

- 更新 `apps/bot/service/panel_service.py`：抽出 `find_panel_message` 並支援依 `message_id` 追蹤面板訊息，供 `upsert_panel` 與空面板狀態共用。
- 更新 `apps/bot/service/skill_service.py` 與 `apps/bot/cogs/slash/skill_commands.py`：
  - 新增 per-guild 防抖刷新排程 `_schedule_panel_refresh(guild, delay=2.0)`、`cog_unload()` 取消待執行任務，以及 `_panel_message_ids` 追蹤最新面板訊息 ID。
  - 監聽 `on_guild_channel_create` / `delete` / `update`（相關湯技分類與面板頻道）與 `on_guild_role_create` / `delete` / `update`（湯技身分組異動），以及 `on_raw_message_delete`（面板訊息被刪除時自動清除追蹤 ID 並排程補發）。
  - `/skill setup` 完成後呼叫 `_refresh_panel`；當直接加入清單為空或停用湯技系統且已有面板訊息時，改為優雅更新既有面板並清空按鈕而非殘留舊按鈕。
- 更新 `apps/bot/api/app.py`（`PUT /api/guilds/{guild_id}/settings`）：納入 `skill_prefix` 與 `skills_enabled` 作為湯技面板刷新條件，並將 `skill_cog` 與 `party_cog` 的刷新檢查解耦，避免其中一方未載入或未異動時互相影響。

### test

- 新增 `apps/bot/tests/test_skill_panel_refresh.py`，驗證防抖排程與 `cog_unload` 取消、分類／身分組異動與 `on_raw_message_delete` 事件觸發、空清單既有面板更新與 `/skill setup` 刷新。
- 更新 `apps/bot/tests/test_api.py`，驗證 `skill_prefix` 與 `skills_enabled` 變更可獨立於 `party_cog` 刷新湯技面板。

## 2026-12-25 - 03

新增可自訂 RSS Embed 排版模式與 Discord 風格即時預覽，並統一摘要截斷與台北時間格式

### feature

- 擴充 `RssFeedRule`（`apps/bot/models/rss_feed.py`、`apps/bot/repository/rss_feed_db.py`、`apps/bot/service/rss_feed.py`）新增 `embed_layout`（`cards` / `compact_list` / `headline`）、`embed_image_mode`（`thumbnail` / `banner` / `none`）、`embed_summary_length`（`0..500`）與 `embed_show_footer` 四項設定，並於 `RssFeedDB.init()` 透過 `PRAGMA table_info` 自動相容升級舊版 SQLite 資料表。
- 更新 `apps/bot/service/rss_feed.py`：`parse_feed` 保留最多 500 字元乾淨摘要（供 Web 即時裁切預覽）並將 RFC 2822 / ISO 8601 時間統一轉為台北時區 `YYYY/MM/DD HH:MM`。
- 更新 `apps/bot/cogs/rss_scheduler.py` 的 `build_embeds`，完整支援 `cards`（每篇一卡）、`compact_list`（精簡清單）與 `headline`（頭條＋清單）三種版型、三種圖片模式、動態摘要長度與頁尾開關，並遵守 Discord 10 張與 6000 字元總量上限。
- 更新 Web 設定介面（`apps/web/src/api.ts`、`apps/web/src/mock-api.ts`、`apps/web/src/ui/RssFeedsManager.tsx`、`apps/web/src/styles.css`、`apps/web/src/i18n.ts`），加入 Embed 排版／圖片／摘要長度／頁尾控制項與 Discord 風格即時所見即所得（WYSIWYG）預覽卡片。

### test

- 更新 `apps/bot/tests/test_rss_feed.py`，補齊舊版 SQLite schema 自動遷移、四項自訂欄位驗證與 API CRUD、三種版型／三種圖片模式／摘要隱藏與頁尾開關、台北時區格式及 10 張 / 6000 字元上限測試。

## 2026-12-25 - 02

修正 ServiceContainer 初始化與關閉時呼叫不存在的 SkillInviteRepository.init/close 方法導致 Bot 啟動崩潰的問題

### bug

- 移除 `apps/bot/core/container.py` 中 `ServiceContainer.init()` 與 `ServiceContainer.close()` 對 `SkillInviteRepository.init()` / `close()` 的無效非同步呼叫（該 JSON Repository 已於 `__init__` 同步載入且無連線需關閉），解決容器啟動時拋出 `AttributeError` 並反覆崩潰重啟的問題。

### test

- 新增 `apps/bot/tests/test_container.py` 驗證 `ServiceContainer.create()`、`init()` 與 `close()` 完整生命週期。

## 2026-12-25 - 01

修正 Web 驗證版面在使用者資料尚未就緒時讀取 global_name 造成崩潰的問題

### bug

- 修正 `apps/web/src/ui/AuthenticatedLayout.tsx` 僅檢查 `me.isLoading` 並強制斷言 `me.data!` 的問題，改為以 `me.isPending || !me.data` 防呆，避免在暫停／尚未就緒狀態讀取 `user.global_name` 拋出 TypeError。
- 將 401 未授權跳轉 `/login` 的 `navigate` 呼叫移入 `useEffect`，避免在 render 期間執行副作用。

## 2026-12-25 - 00

整合 Web 後台管理的多來源 RSS / Atom 新聞訂閱推播功能至 Bot 與設定控制台

### feature

- 新增多來源 RSS 2.0 / Atom 推播領域模型、SQLite 持久化層（`apps/bot/models/rss_feed.py`、`apps/bot/repository/rss_feed_db.py`，支援 `rss_feed_rules` 與 `ON DELETE CASCADE` 去重表 `rss_posted_items`）與服務層（`apps/bot/service/rss_feed.py`，包含 HTML 清理、圖片／縮圖擷取、台北時區 UTC+8 fallback、排程到期判斷與規則驗證），並註冊至 `ServiceContainer`。
- 新增 FastAPI Router（`apps/bot/api/routers/rss_feeds.py`），提供 per-guild 多規則 CRUD、`POST /preview` 測試抓取預覽與 `POST /{rule_id}/trigger` 手動立即推播（支援 `force` 忽略去重），並於 `GuildSettings` 新增 `rss_feeds_enabled` 全域開關。
- 新增無 Slash 指令的背景排程 Cog（`apps/bot/cogs/rss_scheduler.py`），每分鐘檢查到期規則並以自訂 Embed 標題、色碼與縮圖發送至目標頻道（支援 `get_channel` 與 `fetch_channel` fallback）；移除舊有硬編碼 iThome 設定與 `/ithome-news` 指令。
- 新增 Web 設定後台 RSS / Atom 管理介面（`apps/web/src/ui/RssFeedsManager.tsx`），整合至 `SettingsPage.tsx` Dashboard 與側邊欄，支援規則 CRUD、測試預覽面板、手動觸發、Mock 模式（`apps/web/src/mock-api.ts`）與繁中／英／日三語系（`apps/web/src/i18n.ts`）。

### test

- 新增 `apps/bot/tests/test_rss_feed.py`：涵蓋 RSS 2.0 / Atom 解析、HTML 清理與圖片擷取、時區 fallback、`RssFeedDB` CRUD 與 cascade 去重、`daily`/`interval` 排程到期判斷、`RssScheduler` Embed 與頻道 fallback，以及 FastAPI router 端點測試。

### docs

- 更新 `README.md`、`README.en.md` 與 `.env.example`，移除舊有 `ITHOME_NEWS_*` 環境變數與 `/ithome-news` 說明，補上 Web 後台管理的 RSS / Atom 訂閱推播功能介紹。

## 2026-11-19 - 01

新增現代化產品功能介紹首頁、CSS 動態視覺動畫與首頁架構文件

### feature

- 新增 Web 產品功能介紹首頁（`apps/web/src/ui/HomePage.tsx`），將 `/` 路由設為首頁入口，包含置頂毛玻璃導覽列、Hero 主視覺、擬真 Discord 互動面板預覽視窗、六大模組 Bento 卡片牆、三步驟導入流程與互動式 Slash 指令瀏覽器。
- 在 `apps/web/src/styles.css` 新增多組硬體加速 CSS Keyframe 動畫（背景光暈球漂浮、預覽視窗與提示卡錯位懸浮、漸層標題流動、狀態脈衝波紋、語音聲波跳動與卡片依序進場），並支援 `prefers-reduced-motion` 無障礙減敏設定。
- 在 `apps/web/src/i18n.ts` 完整擴充繁體中文（`zh-Hant`）、英文（`en`）與日文（`ja`）三語系首頁介紹文案，並串接各頁面品牌標誌返回首頁。

### docs

- 新增 `docs/web-homepage.md` 首頁架構、CSS 動畫與多語系導覽文件，並同步更新 `README.md` 與 `README.en.md` 的專案結構與 Mock 模式說明。

## 2026-11-19 - 00

精簡中英文 README，移除內部部署環境細節並更新專案分層架構說明

### docs

- 移除 `README.md` 與 `README.en.md` 中的內部部署架構、私有映像檔路徑與自動化流程細節，避免暴露環境配置資訊。
- 更新 `README.md` 與 `README.en.md` 的專案目錄結構，對齊 `apps/bot` 的 Clean Layered Architecture（`api/`、`cogs/`、`core/`、`models/`、`repository/`、`service/`）。

## 2026-11-14 - 04

修正 Force Push 後變更紀錄驗證因舊 Base SHA 不存在而失敗的問題

### bug

- 修正 `.github/scripts/changes.py` 在分支進行 `git push --force`（如 rebase / squash 歷史）後，因 `github.event.before` 指向已被取代的舊 commit SHA 導致 `git rev-list` 報錯 `Invalid revision range` 的問題；當 `base` commit 不存在於儲存庫時，自動退回驗證 `HEAD` 最新一筆非 merge commit。

### test

- 新增 `.github/scripts/test_changes.py` 針對 `base` SHA 不存在時的退回驗證測試。

## 2026-11-14 - 03

修復 GitHub Actions 語法檢查路徑與優化驗證邏輯認知複雜度

### bug

- 修正 .github/workflows/build-image.yml 在 Check API Python Syntax 步驟中因 cogs/repository/*.py 與 cogs/service/*.py 路徑不存在導致的 CI/CD 建置失敗，改為統一使用 python -m compileall -q . 遞迴編譯 apps/bot 內所有模組。

### refactor

- 重構 apps/bot/service/guild_settings_service.py 的 _validate 方法，依領域拆分為 6 個單一職責驗證函式，將認知複雜度（Cognitive Complexity）由 22 驟降至 0；同步抽離 _parse_single_level_role 將 _validate_level_roles 複雜度由 19 降至 6，滿足 SonarLint 15 以下之靜態品質標準。
- 同步更新 nx.json 中的 pythonSources 輸入監聽路徑，納入 api、core、models、repository 與 service 等新建分層目錄。

## 2026-11-14 - 02

重構後端為 Clean Layered Architecture，解耦資料存取、業務服務、API 表現層與配置邊界

### refactor

- 重構 apps/bot 為標準分層架構（Clean Architecture），將資料存取（DAL）升格為 apps/bot/repository/，業務領域邏輯抽離為 apps/bot/service/，FastAPI 路由模組化為 apps/bot/api/，落實單一職責原則。
- 實作 ServiceContainer（apps/bot/core/container.py），統一組裝與管理 Repository 與 Service 單例生命週期，消除各模組各自初始化資料庫與服務的重複邏輯。
- 解耦配置與執行代碼：建立 apps/bot/core/enums.py（以 PEP 435 StrEnum 定義 FeatureModule 與 VoiceRoomType）、apps/bot/core/constants/limits.py（PEP 591 Final 邊界常數）與 apps/bot/models/guild_settings.py（PEP 557 原生不可變資料模型），徹底將設定字典與面板文字從業務方法中分離。
- 將 apps/bot/bot.py 瘦身為乾淨的 Composition Root，接入集中化日誌（core.logging）與全域錯誤防禦管線（core.error_handler）。
- 徹底清理 apps/bot/cogs 目錄，全面移除 cogs/api/、cogs/repository/ 與 cogs/service/ 舊有殘留，使 cogs 僅專注於 Discord 表現層控制器（cogs/prefix/ 與 cogs/slash/）。

### docs

- 建立 specs/clean-architecture-refactor.md，依據 SDD（Spec-Driven Development）流程依序記錄純模型抽離、資料存取升格、業務服務瘦身、DI 容器裝配、API 模組化與全面驗證之任務順序與驗收狀態。

## 2026-11-14 - 01

新增 Web Mock 環境、模組化後台介面與湯技／揪團通知管理功能

### feature

- 各大功能模組（自動語音、私人包廂、湯技系統、社群揪團、等級經驗值）新增 Enable Switch 功能開關（`auto_voice_enabled`、`private_rooms_enabled`、`skills_enabled`、`party_enabled`、`leveling_enabled`），Dashboard 卡片牆可直接以 Switch 一鍵開關，左側選單目錄自動動態顯示開啟之模組（未開啟則自動隱藏），各模組內頁亦提供開關與停用提示，Bot 端同步攔截已停用功能的觸發、經驗值發放與開房互動。
- Web 設定後台改為「左側模組導覽列（方案 A）＋ 模組總覽 Dashboard 卡片牆（方案 B）」雙模式架構，將設定拆分為「語音與私人包廂」、「湯技角色系統」、「社群與揪團面板」、「活躍值與等級」與「Slash 指令說明」，並支援各模組即時設定摘要與未儲存／驗證錯誤狀態提示。
- 等級身分組（`level_roles`）改用 VS Code 核心的 Monaco Editor（`@monaco-editor/react`），內建 JSON Schema 型別提示、格式化、深淺色主題同步，並提供「視覺化表格」與色票選色器雙向同步轉換十進位色碼。
- 湯技角色系統新增管理員專用「建立新湯技與已建立清單（`SkillsManager`）」介面（串接 `GET/POST/DELETE /api/guilds/{guild_id}/skills` 與 `POST .../regenerate-code`），支援直接建立湯技、檢視已建立湯技與成員數、複製與重設 `/skill join` 專屬邀請碼、一鍵切換面板直接加入，並移除無作用的「語音房預設類別」欄位。
- 社群與揪團面板（房間大廳）後台新增 `party_notification_channel` 下拉選單（透過 `GET /api/guilds/{guild_id}/channels` 載入伺服器文字頻道，支援儲存 Channel ID 或既有頻道名稱）：建房表單送出時若有選擇「通知身分」即直接發送通知至該頻道，若未選擇任何通知身分則不發送通知訊息。
- 新增 Web Mock 模式 `pnpm run web:mock`（Nx target `web:dev-mock`）：以記憶體假資料略過登入，直接進入伺服器設定編輯畫面；正式建置不含 Mock 程式碼。

## 2026-11-14 - 00

變更紀錄改用 CHANGELOG.md

### chore

- 將 `changes.md` 改名為 `CHANGELOG.md`，並合併舊版 Keep a Changelog 紀錄於檔案底部。
- 更新驗證腳本、測試、CI 流程、update-changes skill、AGENTS.md 與 README 改為使用 `CHANGELOG.md`。
- Discord 通知不支援標題語法，改將最新紀錄的 `##` 標題轉為粗體、`###` 分類轉為【分類】後再送出。
- 新增 `pnpm run docker:dev` / `docker:prod`（含 `:down`、`:logs`）操作 `docker/` 內的 Compose 檔，並以專案根目錄為基準解析路徑；Web 的 ignore 規則移至 `apps/web/Dockerfile.dockerignore`；同時在 Nx `bot` 專案加入 `docker-*` targets，讓 Nx Console 可直接點選執行。
- 更新紀錄標題改為 `## YYYY-MM-DD - NN`，說明文字另起一行；驗證腳本、測試、skill、AGENTS.md 與 README 同步調整，既有紀錄全部轉為新格式。

### docs

- README 更新為繁體中文（`README.md`）與英文（`README.en.md`）兩個版本，補上 `docker/` 目錄、docker 指令與專案結構說明。

## 2026-11-12 - 02

部署 Webhook 逾時不再判定失敗

### bug

- n8n 在 NAS 重啟完成前不回應時，部署步驟會因 curl 讀取逾時（exit 28）而失敗；已連線但未回應現在視為已送達，連線失敗仍會報錯。

## 2026-11-12 - 01

建房表單送出後直接通知

### feature

- 建立房間表單送出成功後，Bot 立即在揪團通知頻道公告並標記所選湯技，不再需要另按「分享房間」。
- 未選通知身分時仍會公告，只是不標記身分組。

### chore

- 移除分享按鈕與指定分享頻道選單；通知頻道缺失、Bot 權限不足或發送失敗時不影響建房，並在私人回覆提示原因。

### docs

- 更新房間大廳預設說明、表單提示、README 與環境變數範例。

### test

- 驗證建房後即時通知、身分標記限制，以及通知失敗時仍保留房間。

## 2026-11-12 - 00

簡化部署 Webhook 觸發流程不等待回應

### chore

- 移除部署工作流程對 Webhook 回傳內容的檢查與逾時等待，改為成功送出請求即完成。
- 部署執行失敗由 n8n 直接透過 Discord 通知，避免 Actions 因 NAS 重啟耗時逾時。

### docs

- 更新 README 部署說明，註記 Webhook 為非同步觸發與通知機制。

## 2026-11-11 - 03

網站可編輯 Discord 社群面板文案

### feature

- 後台新增房間大廳與湯技面板的標題、說明、操作說明、按鈕文字及邀請碼頁尾設定。
- 儲存後立即套用至既有社群面板，保留原本預設文案與即時湯技成員資訊。

### bug

- 面板改以固定按鈕 ID 辨識，避免自訂標題後重複發送或覆寫另一張面板。

### test

- 驗證文案持久化、Discord 長度限制、重新命名後重用訊息，以及 API 更新失敗後重試。

## 2026-11-11 - 02

修正更新紀錄格式與測試不同步

### bug

- 統一更新紀錄、測試資料與錯誤提示為「日期 - NN - 摘要」，移除測試中過時的 Build 前綴。
- 修正 CI 單元測試誤將合法每日編號紀錄判定為格式錯誤的問題。

### test

- 分類及編號的反向測試明確檢查拒絕原因，避免因標題格式錯誤而假通過。

### docs

- 同步專案規範、README 與 update-changes Skill 的標題格式。

## 2026-11-11 - 01

分開呈現 API 與 Web 建置部署節點

### chore

- 將 Actions matrix 群組改成 API Build → API Deploy 與 Web Build → Web Deploy 兩條分支。
- 將 Python CI 收進 API Build，沿用既有 Bot/API image，Web 不等待 API 建置或部署。
- 分別以共用 workflow 維護建置與部署，四個節點在主 workflow 明確連線。
- 通知匯整兩條分支的結果，未受影響的 skipped 分支不會被誤判為失敗。
- 通知會反映個別建置與部署結果，只列出成功推送的映像，不會把未建置的映像誤列為成功。
- 更新紀錄加入每日從 00 開始的流水號，CI 檢查日期排序與編號連續性。

### docs

- 說明 Actions 分支圖與共用 workflow，維持原有的 Secret 設定方式。

## 2026-11-11 - 00

CI/CD 部署與更新紀錄

### feature

- 新增映像推送成功後的部署 webhook，使用 Secret 保存網址，並驗證回應的狀態、專案及映像版本。

### chore

- 依 Bot 與 Web 的變更路徑選擇建置目標，純文件變更不建置映像。
- 將可共用的 pipeline 參數集中在全域 env，保留 matrix 與步驟輸出的必要作用域。
- CI 強制檢查每個新進的非 merge commit 是否更新 changes.md 最新紀錄及分類格式。
- Discord 通知直接讀取 changes.md 最上方的最新紀錄，保留分類標記。

### docs

- 新增 update-changes 專案 Skill，協助提交前撰寫紀錄與定位漏寫的 commit。

### test

- 新增最新紀錄、分類格式及逐 commit 檢查的測試。

---

## 2026-04-12 - 00

v1.1.0 活躍值等級系統與私人包廂重構

### feature

- 🎮 **活躍值等級系統** — 透過聊天、語音掛機、每日簽到賺取經驗值，自動升級並獲得稱號角色
  - `/daily` 每日簽到（連續簽到加成）
  - `/rank` 查看個人等級與進度
  - `/leaderboard` 活躍值排行榜 TOP 10
  - `/level-preview` 預覽升級公告與等級卡
  - `/level-init` 為現有成員初始化等級資料
- 🔧 **動態等級角色設定** — 支援透過 `LEVEL_ROLES` 環境變數自訂等級里程碑

### refactor

- 🔒 **私人包廂系統重構** — 新增密碼保護機制與自動語音頻道增強功能
- 🧹 移除未使用的 `hello` 和 `say` Slash 指令

## 2026-04-08 - 01

v1.0.2 自動語音頻道、私人包廂與湯技角色

### feature

- 🔊 **自動語音頻道系統** — 加入觸發頻道自動建立專屬語音房，離開後自動刪除
- 🔒 **私人包廂系統** — 上鎖語音房搭配密碼機制，支援房主管理指令
- 🏷️ **湯技角色系統** — 一鍵建立技能角色，自動生成分類、頻道與互動面板
- 📢 **公告 Embed** — `/announce` 發送格式化嵌入式公告
- 📝 密碼頻道規則 Embed 與使用說明

### bug

- 🐛 修正湯技角色名稱比對邏輯，支援前綴變體
- 🐛 修正密碼頻道主題顯示

### docs

- 📖 重寫 README 完整功能文件

### chore

- 🐳 改用 Docker Hub 映像部署

## 2026-04-08 - 00

v1.0.0 Discord 機器人核心架構

### feature

- 🤖 Discord 機器人核心架構，採用 Cogs 模組化設計
- ⚙️ 環境變數設定系統（`config.py`）
- 🎯 基本前綴指令：`!ping`、`!info`
- ⚡ Slash 指令支援：`/userinfo`
- 🐳 Docker 與 Docker Compose 部署支援
- 📝 `.env.example` 環境變數範例
