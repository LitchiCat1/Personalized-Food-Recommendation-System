# NutriLens 伺服器架設教學（Windows + SQLite + Tailscale）

本教學說明如何在任意一台 Windows 10 / 11 電腦上，從零架設 NutriLens 伺服器，並透過 **Tailscale Funnel** 提供外部 HTTPS 連線。所有資料庫與服務路徑皆為**自適應設計**，不需修改程式碼即可在不同電腦上運作。

---

## 一、前置環境安裝

請先在電腦上安裝以下軟體（皆使用預設選項即可）：

| 軟體 | 建議版本 | 用途 | 下載位置 |
| --- | --- | --- | --- |
| **Python** | 3.11 以上 | 執行後端 Flask / Waitress API 與 SQLite | https://www.python.org/downloads/（安裝時務必勾選 **Add python.exe to PATH**） |
| **Node.js** | 20 LTS 以上 | 建置前端 Expo Web 靜態檔 | https://nodejs.org/ |
| **Git** | 最新版 | 下載與更新專案原始碼 | https://git-scm.com/download/win |
| **Tailscale** | 最新版 | 提供免開防火牆／免設定路由器的外部 HTTPS 網址 | https://tailscale.com/download/windows |

安裝完成後，開啟 **PowerShell** 或 **命令提示字元（CMD）** 確認工具皆可正常呼叫：

```powershell
python --version
node -v
npm -v
git --version
tailscale version
```

---

## 二、取得專案與安裝相依套件

### 1. 下載專案

```powershell
git clone -b v1.0.6 https://github.com/LitchiCat1/Personalized-Food-Recommendation-System.git
cd Personalized-Food-Recommendation-System
```

> 若你已直接解壓縮本資料夾，請將終端機切換到包含 `start-server.bat` 的根目錄。

### 2. 建立後端 Python 虛擬環境並安裝套件

```powershell
cd Personalized-Food-Recommendation-System-v1.0.5\backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

### 3. 安裝前端套件並建置網頁靜態檔

後端會直接提供 `frontend/dist` 裡的網頁，因此首次架設（或更新前端程式碼後）需先建置一次：

```powershell
cd ..\frontend
npm install
npm run build:local
```

建置完成後，會產生 `frontend/dist` 資料夾。

---

## 三、設定環境變數（`.env.local`）

### 1. 後端設定：`backend/.env.local`

複製範例檔並編輯：

```powershell
cd ..\backend
copy .env.local.example .env.local
notepad .env.local
```

建議至少確認以下欄位：

```ini
# SQLite 資料庫路徑（自適應目前 Windows 使用者家目錄，請勿放在 OneDrive 同步資料夾內）
DATABASE_PATH=%USERPROFILE%/NutriLensData/nutrilens.db

# 登入驗證設定
AUTH_REQUIRED=true
# 允許外部網址直接建立帳號（若想改用邀請碼，請設 OPEN_SIGNUP=false 並填寫 SIGNUP_CODE）
OPEN_SIGNUP=true
SIGNUP_CODE=

# 外部 AI 與查詢服務金鑰（依需求填入）
AI_BASE_URL=
AI_MODEL=
AI_API_KEYS=
GOOGLE_PLACES_API_KEY=
USDA_FDC_API_KEY=
TAVILY_API_KEY=
```

> **注意**：`.env.local` 含有金鑰，已被 `.gitignore` 排除，請勿上傳至 GitHub。

### 2. 前端設定：`frontend/.env.local`（選用）

```powershell
cd ..\frontend
copy .env.local.example .env.local
```

若使用同源部署（由後端 port `5000` 直接提供網頁，也是 `npm run build:local` 的預設模式），維持預設即可；修改 `frontend/.env.local` 後需重新執行 `npm run build:local`。

---

## 四、設定 Tailscale Funnel（對外 HTTPS 連線）

1. 開啟電腦右下角的 **Tailscale** 並登入你的帳號。
2. 前往 Tailscale 管理後台（https://login.tailscale.com/admin/dns）：
   - 啟用 **MagicDNS**
   - 啟用 **HTTPS Certificates**
   - 確認 Access Controls（ACL）已允許你的裝置使用 **Funnel**（Tailscale 預設新帳號多已啟用，若未啟用會於指令執行時提供一鍵啟用連結）。
3. 測試開啟 Funnel（將本機 `5000` 埠對外公開為 HTTPS）：

```powershell
tailscale funnel --bg 5000
tailscale funnel status
```

成功後會顯示類似以下的公開網址（每台電腦各自擁有專屬網域）：

```text
https://<你的裝置名稱>.<你的tailnet>.ts.net/
|-- / proxy http://127.0.0.1:5000
```

---

## 五、啟動與停止伺服器

回到專案根目錄（含 `start-server.bat` 的資料夾）：

### 1. 一鍵啟動

雙擊 **`start-server.bat`**，或在終端機執行：

```powershell
.\start-server.bat
```

`start-server.bat` 會自動完成以下動作（全部皆為自適應路徑）：
1. 自動偵測同目錄下的 `Personalized-Food-Recommendation-System-v1.0.5\backend\scripts\run_in_background.py`。
2. 若本機已建立 `NutriLens Backend` Windows 排程工作，透過排程啟動；否則自動尋找 `backend\.venv\Scripts\pythonw.exe`（或系統 Python）於背景啟動。
3. SQLite 預設使用 `backend/.env.local` 內的 `DATABASE_PATH`（若未設定則自動使用 `%USERPROFILE%\NutriLensData\nutrilens.db`）。
4. 若電腦已安裝並登入 Tailscale，自動執行 `tailscale funnel --bg 5000` 並顯示你的公開 HTTPS 網址。

### 2. 驗證伺服器是否正常運作

```powershell
curl.exe http://127.0.0.1:5000/health
```

看到 `{"status":"ok", ...}` 即代表後端啟動成功。接著用瀏覽器或手機開啟 `tailscale funnel status` 顯示的 `https://...ts.net/` 網址即可使用。

### 3. 一鍵停止

雙擊 **`stop-server.bat`**，或在終端機執行：

```powershell
.\stop-server.bat
```

會停止後端行程與 Tailscale Funnel，**SQLite 資料庫檔案會完整保留**。

---

## 六、（選用）設定 Windows 開機自動啟動排程

若希望電腦開機就自動在背景執行後端，可以建立名為 `NutriLens Backend` 的排程工作（將 `<專案路徑>` 換成你的實際路徑）：

```powershell
$pythonw = "<專案路徑>\Personalized-Food-Recommendation-System-v1.0.5\backend\.venv\Scripts\pythonw.exe"
$script  = "<專案路徑>\Personalized-Food-Recommendation-System-v1.0.5\backend\scripts\run_in_background.py"

schtasks /Create /TN "NutriLens Backend" /TR "`"$pythonw`" `"$script`"" /SC ONLOGON /RL LIMITED /F
```

建立完成後，`start-server.bat` 與 `stop-server.bat` 會自動改用此排程工作管理後端。

---

## 七、日常維運與常用指令

### 1. 查看後端執行日誌
日誌會自動寫在資料庫同層的 `logs\backend.log`：

```powershell
Get-Content "$env:USERPROFILE\NutriLensData\logs\backend.log" -Tail 50 -Wait
```

### 2. 手動備份 SQLite 資料庫
後端運作時預設每 24 小時自動備份至 `%USERPROFILE%\NutriLensData\backups\`；如需手動備份：

```powershell
cd Personalized-Food-Recommendation-System-v1.0.5\backend
.\.venv\Scripts\python.exe scripts\backup_db.py
```

### 3. 重設使用者密碼
本地端不寄送重設密碼信件，由架設伺服器的電腦直接重設：

```powershell
cd Personalized-Food-Recommendation-System-v1.0.5\backend
.\.venv\Scripts\python.exe scripts\reset_password.py "使用者暱稱"
```

### 4. 更新程式碼後重新建置

```powershell
git pull
cd Personalized-Food-Recommendation-System-v1.0.5\frontend
npm install
npm run build:local
cd ..\..
.\stop-server.bat
.\start-server.bat
```

---

## 八、常見問題排查

- **`start-server.bat` 提示找不到 Python**：請確認已建立 `backend\.venv`，或將 Python 加入系統環境變數 `PATH`。
- **外部網址開啟後無法建立帳號**：請確認 `backend/.env.local` 已設定 `OPEN_SIGNUP=true`（或設定 `SIGNUP_CODE` 並提供邀請碼），修改後需重新執行 `stop-server.bat` 再執行 `start-server.bat`。
- **Tailscale Funnel 無法開啟**：請確認 Tailscale 已登入，並在 Tailscale 管理後台啟用 HTTPS 與 Funnel 權限。
- **資料庫錯誤 `DATABASE_URL`**：本版本僅支援 SQLite，請勿在系統環境變數或 `.env.local` 中設定 `DATABASE_URL`。
