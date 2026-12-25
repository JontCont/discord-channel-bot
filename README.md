# 🤖 Discord Channel Bot

**繁體中文** · [English](README.en.md)

一個功能豐富的 Discord 機器人，使用 [discord.py](https://github.com/Rapptz/discord.py) 建立，採用 Cogs 模組化架構。支援自動語音頻道、私人包廂、湯技角色系統、活躍值等級系統、Web 後台管理的 RSS / Atom 訂閱推播等實用功能，讓你的伺服器管理更輕鬆！

> **Python 3.10+** · **discord.py ≥ 2.7.1** · **React/Vite 設定後台** · **Nx + pnpm** · **支援 Docker 部署**

---

## ✨ 功能總覽

### 🎯 基本指令

使用前綴指令（預設 `!`）快速互動，例如查看延遲與機器人資訊。

### ⚡ Slash 指令

支援 Discord 原生 Slash 指令，包括查詢使用者資訊等。

### 📢 公告 Embed

透過 `/announce` 指令發送格式化的嵌入式公告訊息（需要管理訊息權限）。

### 🔊 自動語音頻道系統

- **公開語音房** — 加入「➕ 建立語音頻道」觸發頻道，自動建立專屬語音房，所有人離開後自動刪除。
- **私人包廂** — 加入「➕ 開設私人包廂」觸發頻道，自動建立上鎖的私人語音房。機器人會私訊密碼給房主，其他人需要在 `#🔑｜輸入密碼` 頻道輸入密碼才能進入。
- **房主管理指令** — 改名、設人數上限、邀請或踢出成員。

### 📝 自我介紹

- 管理員執行 `/setup-introduction`，在「一般」分類建立 `#📝｜自我介紹` 與說明卡、表單按鈕；可透過 `category` 參數選擇既有分類。
- 成員按「填寫／更新自我介紹」，填寫稱呼、興趣／常玩遊戲，以及選填的同好與出沒時間。
- 介紹會公開發布；同一伺服器每位成員只維護一篇，再次提交更新原文。原文已被刪除時才重建。
- 訊息位置保存在 `SETTINGS_DB_PATH` 的 SQLite 資料庫；Bot 重啟後按鈕與更新功能仍有效。重跑設定指令會更新既有說明卡。
- 說明卡會自動置頂，Bot 啟動時也會補上既有說明卡的置頂；留言多時可從頻道「置頂訊息」找到表單按鈕。
- 自願填寫，不綁定湯技或語音房資格，也不受動態語音房建立／刪除開關影響。
- Bot 需具備檢視頻道、讀取訊息歷史、傳送訊息、嵌入連結及釘選訊息權限；建立入口時還需要管理頻道權限。

### 🎯 社群入口與開房

- **共用入口** — 將一般分類中的入口命名為 `🎯｜社群入口`，並將 Web 後台的面板頻道設為相同名稱（`SKILL_PANEL_CHANNEL` 提供預設值）。Bot 啟動後會維護湯技選擇與開房兩張置頂面板；更新面板不會刪除其他訊息。
- **不限湯技** — 所有伺服器成員都可在自己看得到且能發文的文字頻道操作，不必加入遊戲湯技。原本的 `@Bot 開房`、`/party create`、`/party list` 皆保留。
- **分類下拉選擇** — 排除「一般」（`INTRODUCTION_CATEGORY`）與伺服器設定的私人包廂分類；只列成員可檢視、Bot 可檢視且有管理頻道權限的 Discord 分類，送出時重新檢查。後台的揪團類別只作為可用時的預選值。新房明確開放所有成員檢視、連線與發言，人數上限仍有效，不改動分類本身、既有房間或私人包廂的權限。
- **固定面板** — 管理員可用 `/party setup` 更新置頂開房面板與通知頻道。
- **五欄表單** — 僅包含「建立分類（下拉）／房名／人數／備註／通知身分（下拉多選）」。通知身分僅列已加入的湯技，可不選；沒有可通知湯技時提供不標記選項。Discord 下拉選單最多 25 個選項，分類與湯技最多顯示前 25 個。
- **表單內多選通知身分** — 建立時重新確認房主仍擁有所選湯技身分；不會在建房後再要求選一次通知身分。使用 discord.py 2.7.1+，以確保 Modal Label／Select 正確傳送選填狀態。
- **建立即通知** — 表單送出建房成功後，Bot 立即在通知頻道公告，不需再按「分享房間」；未選通知身分時仍會公告，只是不標記身分組。通知失敗（找不到頻道或權限不足）不影響建房，私人回覆會提示原因。
- **通知位置** — Bot 在社群入口同一分類建立預設的 `📣｜揪團通知`（可由 `PARTY_NOTIFICATION_CHANNEL` 改名）。送出前檢查 Bot 的檢視、發文與嵌入連結權限；只標記表單中選取且目前仍擁有的湯技，不允許任意角色、`@everyone`、`@here` 或使用者標記。
- **開關維持有效** — 本機停用動態語音房建立時仍可開啟表單，但送出不會建房或發通知。
- **即時房間列表** — 從下拉選單挑選揪團後，成員先加入任一語音頻道，再按下「進入揪團」，Bot 才會移入目標房間。
- **既有權限保護** — 房間列表與確認加入仍會檢查實際檢視及連線權限；管理員另行限制的房間不會被 Bot 強制移入。
- **自然語句入口** — 提及 Bot 並輸入 `create server`、`建立房間` 或 `建立揪團`，即可取得建立按鈕。
- **自動清理** — 揪團房沒人後自動刪除，並透過持久化 registry 在 Bot 重啟後繼續追蹤。

### 🏷️ 湯技角色系統

一鍵建立「湯技」技能角色，自動生成對應的分類、文字頻道和語音觸發器。成員可自由加入/離開；管理員可查看湯技角色名稱與邀請碼、發送互動面板，並可視需求重新產生邀請碼。

湯技面板會說明這是興趣分組：加入即可取得身分組與對應頻道存取權，可同時加入多個；再次點擊按鈕則離開並收起專屬頻道。

Web 後台可編輯「技能面板」的標題、主要說明與邀請碼頁尾，以及「房間大廳面板文案」
的標題、說明、建立／查看房間的操作說明與按鈕文字。支援 Discord Markdown，
頁尾留空可隱藏；未自訂時沿用原有文案。湯技名稱、成員數與湯技按鈕仍由實際角色動態產生。

儲存後會立即更新已設定的社群入口面板，不需重啟；改標題也會編輯原訊息，不重複發文。
若尚未建立社群入口，先以 `/party setup`／`/skill panel` 完成面板設定。
Discord 更新失敗時，後台會明確提示「設定已儲存但面板尚未完全更新」，可再次儲存重試。
欄位與面板總長度受 Discord 限制；湯技動態列表也計入說明與總長度，過長時需縮短文案。

### 🎮 活躍值等級系統

透過聊天、語音掛機、每日簽到賺取經驗值，自動升級並獲得稱號角色。

- **經驗值來源** — 💬 文字聊天（15~25 XP）、🎙️ 語音掛機（10 XP/5 分鐘）、📅 每日簽到（50 XP）
- **連續簽到加成** — 連續 7 天 ×1.5、連續 30 天 ×2.0
- **10 個里程碑稱號** — 從 🌱 新手湯友（LV1）到 🏆 湯神（LV50）
- **升級公告** — 自動在 `#等級公告` 頻道發送升級通知
- **等級卡 & 排行榜** — `/rank` 查看個人等級、`/leaderboard` 查看 TOP 10

### 📰 RSS / Atom 訂閱推播（Web 後台管理）

透過 React Web 設定後台集中管理各伺服器的 RSS 2.0 與 Atom 訂閱推播規則，無需設定環境變數或使用 Discord 指令：

- **多規則管理與啟停開關** — 每個伺服器可獨立新增、編輯、刪除多條推播規則，並可即時切換單條規則或整個模組（`rss_feeds_enabled`）的啟停。
- **彈性排程** — 支援「每日定時（`HH:MM`，台北時間 Asia/Taipei）」與「固定間隔（15~1440 分鐘）」兩種排程模式，由背景排程器每分鐘檢查並自動去重推播。
- **自訂 Embed 樣式** — 可指定目標文字頻道、單次最多推播則數（1~10）、自訂 Embed 標題（留空退回規則名稱）與側邊色碼，並自動清理摘要 HTML 與擷取文章縮圖。
- **測試預覽與手動立即推播** — 提供「測試抓取預覽」（不發文、不寫入去重紀錄）與「立即推播」（可勾選 `force` 強制忽略去重）操作。

---

## 🚀 快速開始

### 本機啟動

```powershell
pnpm install
Copy-Item .env.example .env

# Bot 與 OAuth/Settings API（port 8000）
uv run --with-requirements apps/bot/requirements.txt python apps/bot/bot.py

# 另一個終端啟動 Web（port 5173）
pnpm nx run web:dev
```

只想調整 Web 畫面、不想登入或啟動 Bot 時，可用 Mock 模式（資料存在記憶體，重新整理即重置；首頁 `/` 為功能介紹頁，點擊右上角或主視覺按鈕即可進入 Mock 設定後台）：

```powershell
pnpm run web:mock   # http://localhost:5173 ，開啟功能介紹首頁與 Mock 伺服器設定後台
```

本機開發時，將 `DISCORD_REDIRECT_URI` 設為 `http://localhost:5173/api/auth/callback`；若連到共用 Discord 伺服器，建議設定 `DYNAMIC_VOICE_CREATE_ENABLED=false` 及 `DYNAMIC_VOICE_DELETE_ENABLED=false`，避免誤建或誤刪動態語音房。

```powershell
# 驗證
pnpm nx run bot:test
pnpm nx run bot:compile
pnpm nx run web:typecheck
pnpm nx run web:build
```

### Docker 指令（pnpm / Nx）

Compose 檔位於 [`docker/`](docker/)，以下指令以專案根目錄為基準執行：

```powershell
pnpm run docker:dev        # 本機從 source code 建置並啟動（docker/docker-compose.local.yml）
pnpm run docker:dev:down   # 停止並移除
pnpm run docker:dev:logs   # 追蹤日誌

pnpm run docker:prod       # 使用 docker/docker-compose.yml 啟動
pnpm run docker:prod:down
pnpm run docker:prod:logs
```

### 變更紀錄（CHANGELOG）

每個非 merge commit 都應更新 [`CHANGELOG.md`](CHANGELOG.md) 最上方的最新紀錄（標題格式 `## YYYY-MM-DD - NN`，下一行寫摘要，並依 `### feature`、`### bug`、`### chore`、`### docs`、`### refactor`、`### test` 分類）。詳細規範請參考 [`AGENTS.md`](AGENTS.md)。

```powershell
python .github/scripts/changes.py latest
python -m unittest discover -s .github/scripts -p test_changes.py
```

---

## 📁 專案結構

```
discord-channel-bot/
├── .github/
│   ├── workflows/            # CI/CD workflows
│   ├── scripts/              # 變更紀錄驗證（changes.py）與測試
│   └── skills/               # 專案開發輔助 Skills
├── apps/
│   ├── bot/                  # Discord Bot 與 FastAPI 後端（Clean Layered Architecture）
│   │   ├── bot.py            # Composition Root 與程式入口
│   │   ├── config.py         # 環境變數與多語系預設設定
│   │   ├── api/              # FastAPI OAuth 與 Settings API 路由
│   │   ├── cogs/             # Discord 表現層（prefix/ 與 slash/ 指令）
│   │   ├── core/             # DI 容器（container）、常數、列舉、日誌與錯誤處理
│   │   ├── models/           # 領域資料模型（如 GuildSettings）
│   │   ├── repository/       # SQLite 資料存取層（DAL）
│   │   ├── service/          # 業務邏輯服務層
│   │   ├── tests/            # Bot/API 單元測試
│   │   ├── requirements.txt  # Python dependencies
│   │   └── Dockerfile
│   └── web/                  # React/Vite 功能介紹首頁與設定後台（支援模組化管理與 Mock 模式）
├── docs/
│   └── web-homepage.md       # Web 首頁架構、CSS 動畫與多語系導覽文件
├── docker/
│   ├── docker-compose.yml        # Image 部署用 Compose 設定
│   ├── docker-compose.local.yml  # 本機從 source code 建置
│   └── docker-compose.base.yml   # 共用基礎設定
├── data/                     # 資料目錄（SQLite 資料庫）
├── logs/                     # Bot runtime logs
├── AGENTS.md                 # 協作與更新紀錄規範
├── CHANGELOG.md              # 變更紀錄
├── nx.json                   # Nx workspace 設定
├── package.json              # pnpm/Nx root package
├── pnpm-workspace.yaml
└── .env.example
```

---

## ⚙️ 環境變數

複製 [`.env.example`](.env.example) 為 `.env` 後依需求調整（切勿將真實 Token 或 Secret 提交至版本控制）：

| 變數名稱 | 必填 | 預設值 | 說明 |
|---|---|---|---|
| `DISCORD_TOKEN` | ✅ | — | Discord Bot Token |
| `DISCORD_CLIENT_ID` | Web 必填 | — | Discord OAuth Client ID |
| `DISCORD_CLIENT_SECRET` | Web 必填 | — | Discord OAuth Client Secret |
| `DISCORD_REDIRECT_URI` | Web 必填 | — | Discord OAuth Callback URL |
| `WEB_BASE_URL` | — | `/` | OAuth 完成後導回的 Web URL |
| `SESSION_COOKIE_SECURE` | — | `false` | HTTPS 環境請設為 `true` |
| `SETTINGS_DB_PATH` | — | `data/settings.db` | 伺服器動態設定 SQLite 路徑 |
| `API_HOST` | — | `0.0.0.0` | Settings API 監聽位址 |
| `API_PORT` | — | `8000` | Settings API 監聽埠號 |
| `BOT_PREFIX` | — | `!` | 前綴指令符號 |
| `LOG_LEVEL` | — | `INFO` | 日誌等級（`DEBUG` / `INFO` / `WARNING` / `ERROR`） |
| `BOT_LANGUAGE` | — | `zh-TW` | 預設語系（`zh-TW` / `en-US`） |
| `GUILD_ID` | — | — | 開發用伺服器 ID（設定後 Slash 指令會即時同步至該伺服器） |
| `DYNAMIC_VOICE_CREATE_ENABLED` | — | `true` | 是否允許建立動態語音房（`true` / `false`） |
| `DYNAMIC_VOICE_DELETE_ENABLED` | — | `true` | 是否允許刪除動態語音房（`true` / `false`） |
| `LEVELING_DB_PATH` | — | `data/leveling.db` | 等級系統 SQLite 路徑 |

> 其他頻道名稱、人數上限與經驗值參數皆有語系預設值，亦可透過 Web 設定後台動態調整；完整變數列表請見 [`.env.example`](.env.example)。

---

## 📋 指令一覽

### 說明與基本指令（slash/help.py, prefix/general.py）

| 指令 | 權限需求 | 說明 |
|---|---|---|
| `/help [類別]` | — | 顯示機器人各項功能與指令使用手冊（支援互動下拉選單切換） |
| `!help [類別]` | — | 顯示文字版指令說明 |
| `!ping` | — | 查看機器人延遲 |
| `!info` | — | 顯示機器人資訊 |

### Slash 指令（slash/slash_commands.py）

| 指令 | 權限需求 | 說明 |
|---|---|---|
| `/userinfo [使用者]` | — | 查看指定成員或自己的詳細帳號與伺服器資訊 |

### Embed 訊息（slash/embeds.py）

| 指令 | 權限需求 | 說明 |
|---|---|---|
| `/announce <標題> <內容>` | 管理訊息 | 在當前頻道發送格式化的嵌入式 (Embed) 公告訊息 |

### 自動語音頻道（slash/auto_voice.py）

| 指令 | 權限需求 | 說明 |
|---|---|---|
| `/voice-name <名稱>` | 房主 | 重新命名你目前所擁有的動態語音頻道 |
| `/voice-limit <人數>` | 房主 | 設定你的動態語音頻道人數上限（0 為無限制，最大 99） |
| `/voice-kick <使用者>` | 房主 | 將指定成員踢出你的動態語音頻道 |
| `/setup-voice` | 管理頻道 | 在伺服器各分類下批次建立自動語音觸發頻道 |

### 私人包廂（slash/private_room.py）

| 指令 | 權限需求 | 說明 |
|---|---|---|
| `/voice-invite <使用者>` | 房主 | 邀請指定成員進入你目前所屬的私人語音包廂（免輸密碼） |
| `/setup-private` | 管理頻道 | 建立私人包廂分類、密碼驗證頻道與包廂觸發語音頻道 |
| `/fix-private-perms` | 管理頻道 | 修復所有現有私人包廂的權限（確保房主管理權與隔離設定） |

### 遊戲揪團（slash/party.py）

| 指令 | 權限需求 | 說明 |
|---|---|---|
| `/party setup` | 管理頻道 | 建立或更新置頂開房面板，並在共用入口同分類補建分享通知頻道 |
| `/party create` | — | 開啟五欄開房表單，可選分類與多選通知身分 |
| `/party list` | — | 查看進行中的揪團並選擇加入 |
| `@Bot create server` | — | 以提及方式取得建立揪團按鈕 |

### 湯技角色系統（slash/skill_commands.py）

| 指令 | 權限需求 | 說明 |
|---|---|---|
| `/skill create <名稱> [emoji]` | 管理角色 | 建立新湯技（包含專屬身分組、分類、論壇討論區、文字聊天、語音頻道、生成邀請碼私訊建立者並更新面板） |
| `/skill delete <名稱>` | 管理角色 | 刪除指定湯技（包含身分組、分類、所有相關頻道與邀請碼） |
| `/skill join <邀請碼>` | — | 輸入邀請碼加入指定湯技身分組與專屬頻道 |
| `/skill leave <名稱>` | — | 離開指定湯技身分組並移除專屬頻道存取權 |
| `/skill info <名稱> [regenerate]` | 管理角色 | 查看湯技詳細資訊（邀請碼、身分組、分類）並可選擇重新產生邀請碼 |
| `/skill regen <名稱>` | 管理角色 | 為指定湯技重新產生新的邀請碼（舊碼作廢） |
| `/skill list` | — | 列出伺服器中所有的湯技身分組與目前成員人數 |
| `/skill setup` | 管理角色 | 檢查既有湯技並自動補齊缺失的頻道（論壇/聊天/語音觸發）與同步身分組權限 |
| `/skill panel` | 管理角色 | 在當前頻道發送湯技互動選單面板（可點擊按鈕直接加入或離開湯技） |

### 活躍值等級系統（slash/leveling.py）

| 指令 | 權限需求 | 說明 |
|---|---|---|
| `/daily` | — | 每日簽到領取活躍值 XP（累積連續天數享倍率加成） |
| `/rank [使用者]` | — | 查看個人或指定成員的等級、稱號、排名與升級進度 |
| `/leaderboard` | — | 查看伺服器活躍值排行榜 TOP 10 |
| `/level-preview` | 管理角色 | 預覽升級公告、等級卡與排行榜的顯示效果 |
| `/level-init` | 管理角色 | 為伺服器所有現有成員初始化等級資料並分配 LV1 身分組 |

> 💡 **提示：** 機器人會在 `#湯技` 頻道自動維護互動面板，每次啟動及湯技變更時自動刷新。

---

## 🎮 等級系統詳細說明

### 經驗值來源

| 方式 | XP | 條件 |
|---|---|---|
| 💬 文字聊天 | 15~25（隨機） | 60 秒冷卻，避免洗訊息 |
| 🎙️ 語音掛機 | 10 / 每 5 分鐘 | 頻道需 ≥2 人（不含 Bot） |
| 📅 每日簽到 | 50（基礎） | 連續 7 天 ×1.5、連續 30 天 ×2.0 |

### 等級里程碑

| 等級 | 稱號 | 累積 XP | 約需天數 |
|---|---|---|---|
| LV1 | 🌱 新手湯友 | 0 | — |
| LV5 | 🍵 泡湯常客 | 726 | ~1 天 |
| LV10 | ♨️ 溫泉達人 | 3,158 | ~5 天 |
| LV15 | 🔥 熱湯勇者 | 7,505 | ~13 天 |
| LV20 | 💎 湯中豪傑 | 13,925 | ~24 天 |
| LV25 | ⚡ 傳說湯師 | 22,538 | ~39 天 |
| LV30 | 🌟 湯界名人 | 33,443 | ~58 天 |
| LV35 | 👑 湯池霸主 | 46,725 | ~81 天 |
| LV40 | 🐉 神湯使者 | 62,457 | ~109 天 |
| LV50 | 🏆 湯神 | 101,526 | ~178 天 |

> 經驗曲線公式：`40 × LV^1.2`，以每日活躍 ~570 XP 估算。

---

## 🔧 管理員設定指南

第一次設定機器人？請依照以下步驟操作：

### 步驟一：邀請機器人

1. 前往 [Discord Developer Portal](https://discord.com/developers/applications) 建立應用程式。
2. 在 **Bot** 頁面啟用以下 Privileged Gateway Intents：
   - ✅ **Message Content Intent**
   - ✅ **Server Members Intent**
3. 使用 OAuth2 URL Generator 產生邀請連結，勾選所需權限（見下方權限需求）。
4. 將機器人邀請到你的伺服器。

### 步驟二：設定自動語音頻道

```
/setup-voice
```

執行此指令後，機器人會在伺服器的**所有分類**下建立「➕ 建立語音頻道」觸發頻道。成員加入觸發頻道後，機器人會自動建立專屬語音房。

### 步驟三：設定私人包廂

```
/setup-private
```

執行此指令後，機器人會建立：
- 🔒 **私人包廂**分類
- 📝 **➕ 開設私人包廂**觸發語音頻道
- 🔑 **#🔑｜輸入密碼**文字頻道

成員加入觸發頻道後，機器人會自動建立上鎖的私人語音房並私訊密碼給房主。

### 步驟四：建立湯技

```
/skill create 程式設計 💻
```

機器人會自動建立：
- 🏷️ 對應的 Discord 角色
- 📂 專屬分類
- 💬 文字頻道
- 🔊 語音觸發頻道
- 🔐 一組湯技邀請碼（會私訊建立者，供管理員發放）

### 步驟五：發送湯技面板

```
/skill panel
```

在適當的頻道中執行此指令，機器人會發送一個帶有按鈕的互動面板。
加入湯技採邀請碼機制，成員請使用 `/skill join <邀請碼>`；按鈕面板可快速離開既有湯技。管理員如需更換邀請碼，可使用 `/skill regen <名稱>`。

### 步驟六：初始化等級系統

```
/level-init
```

如果伺服器已有成員，執行此指令可為所有現有成員初始化等級資料並分配 LV1 身分組。已有等級角色的成員會自動跳過。

### 步驟七：預覽等級系統

```
/level-preview
```

預覽升級公告、等級卡、排行榜的顯示效果，確認一切正常後即可開始使用。等級系統會自動運作，無需額外設定。

---

## 🤖 Bot 權限需求

### Gateway Intents

| Intent | 用途 |
|---|---|
| Message Content | 讀取前綴指令內容、處理密碼輸入 |
| Server Members | 追蹤成員加入/離開、湯技成員計數 |

### 伺服器權限

| 權限 | 用途 |
|---|---|
| Manage Channels | 建立/刪除語音頻道、湯技分類與頻道 |
| Manage Roles | 建立/刪除湯技角色、等級角色、指派角色給成員 |
| Manage Messages | 管理公告訊息、清理密碼訊息 |
| Connect | 連接語音頻道 |
| Move Members | 將成員移動到自動建立的語音房 |

---

## 📝 授權條款

本專案採用 [MIT License](LICENSE) 授權。
