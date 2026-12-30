# 修課紀錄與畢業條件審計輔助（本機自用）

本專案用於個人修課紀錄管理與畢業條件審計（NCHU 應數系數據科學與計算組 113 學年度入學適用，113.05 版）。  
設計目標：**本機執行、資料隔離、可審計**。此環境/用途不做上線部署；預設只綁定 `127.0.0.1`。

## 重要：個資/成績隔離（請先讀）

- **會進 git（公開/可版控）**：程式碼、`seeds/rules_113.json`（公開規則）、`Dockerfile`/`docker-compose.yml`、`.env.example`、本 README。
- **絕不進 git（個人資料）**：`.env`（密碼/連線字串）、PostgreSQL 實際資料（Docker named volume `pgdata` 或本機 `./pgdata/`）、`private/`、`backups/`、`grade/`、`*.dump`、`*.sql`（個人匯出）、`*.sqlite*`。
- `.gitignore` 已預設忽略上述路徑；**推送前仍必須自檢**（見下方「推送前自檢」）。
- 個人修課紀錄只存在本機 DB（或你手動匯出的 `private/` 檔）。規則檔是公開系統設定，不含個人成績。

## 技術棧

- 後端：Python + FastAPI（`uv`/pip 皆可；非同步 SQLAlchemy + `asyncpg`）
- 資料庫：PostgreSQL 17（Docker `postgres:17-alpine`，JSONB 存規則樹/彈性欄位）
- 前端：TypeScript + Vite + React（`pnpm`），建置後由 FastAPI 靜態託管（單一服務、同源）
- 審計引擎：純 Python 模組（`backend/app/audit/`），無 DB/HTTP 副作用，可 `pytest` 單測；介面保留未來 Max-Flow / ILP（`networkx`/`pulp`）替換空間
- 部署：Docker Compose（`db` + `app`）

## 專案結構（重點）

```text
.
├── docker-compose.yml        # db+app；db healthcheck；app depends_on service_healthy
├── Dockerfile                # build frontend -> serve by FastAPI
├── .env.example              # 範本（可 commit）
├── .gitignore
├── seeds/
│   └── rules_113.json        # 公開畢業規則（idempotent seed）
├── backend/
│   ├── app/
│   │   ├── audit/            # 純函式審計引擎（engine.py/types.py）
│   │   ├── api/              # courses/rulesets/audit/gates/backup
│   │   ├── models.py         # SQLAlchemy models
│   │   ├── seed.py           # 冪等匯入 seeds/rules_*.json
│   │   └── main.py
│   ├── migrations/           # Alembic
│   └── tests/                # pytest（純引擎 + API，SQLite in-memory）
└── frontend/                 # Vite + React + TS
```

## 啟動（Docker，本機）

> 前置：Docker / Docker Compose。此 compose 只綁 `127.0.0.1`，不對區網開放。

1. 建立本機 `.env`（**不要 commit**）：
   ```bash
   cp .env.example .env
   # 編輯 .env，將 POSTGRES_PASSWORD / DATABASE_URL 中的 change_me 改成自己的密碼
   ```
2. 啟動：
   ```bash
   docker compose up -d --build
   ```
3. 開啟：http://127.0.0.1:8000  
   - 健康檢查：`curl http://127.0.0.1:8000/api/health`
   - API 文件（FastAPI）：http://127.0.0.1:8000/docs

啟動時 `app` 會：`alembic upgrade head` → 冪等匯入 `seeds/rules_*.json`（已存在不覆寫）→ 啟動 uvicorn。  
`db` 使用 named volume `pgdata`（不在 repo 內）；只有 `service_healthy` 後 app 才啟動。

停止：
```bash
docker compose down        # 保留資料 volume
# docker compose down -v   # 連資料一起刪（危險：會清空個人成績）
```

## 本機開發（不經 Docker）

後端（需本機有可連的 Postgres，或自行調整 `DATABASE_URL`）：
```bash
cd backend
uv venv && uv pip install -e '.[dev]'   # 或 python -m venv + pip
export DATABASE_URL='postgresql+asyncpg://course:change_me@127.0.0.1:5432/course_helper'
alembic upgrade head
python -m app.seed
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

前端（開發模式，代理 `/api` 到 8000）：
```bash
cd frontend
pnpm install
pnpm dev
```

## 測試（審計引擎 + API）

```bash
cd backend
# 使用專案既有 .venv 或自行建立後：
.venv/bin/python -m pytest -q
```

測試涵蓋：資訊素養黑名單、國防/數統第 2 門作廢、通識與體育超修上限溢位、必選修 3 學分拆分（Split Allocation）、重修去重、總學分門檻與 Boolean Gates，以及 API/備份匯入匯出行為。  
審計引擎為純函式模組（`app/audit` 不 import FastAPI/SQLAlchemy）。

## 備份與還原（個人資料）

### A. 透過 UI / API（建議日常使用）
- 匯出 JSON：`GET /api/export?format=json`（含 courses/gates/settings + active ruleset 快照）
- 匯出 CSV：`GET /api/export?format=csv`（課程表）
- 匯入：`POST /api/import`（JSON）或 `POST /api/import/csv`（`{"csv":"..."}`）；採 upsert，不清空既有資料。

請把匯出檔存到 `private/` 或 `backups/`（已 gitignore）。

### B. 資料庫層級（完整備份）
```bash
# 備份（在 repo 根目錄；檔名放 private/ 避免誤提交）
mkdir -p private
docker compose exec -T db pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" > private/course_helper_$(date +%F).dump.sql

# 還原（會覆寫目標 DB 內容，先確認）
cat private/your_backup.dump.sql | docker compose exec -T db psql -U "$POSTGRES_USER" -d "$POSTGRES_DB"
```
> `*.dump` / `*.sql` 已被 `.gitignore` 忽略（migrations 內的 SQL 例外）。仍請勿手動 `git add -f`。

## 推送前自檢（防止個資外洩）

```bash
git status --short
# 不應看到：.env / pgdata/ / private/ / backups/ / grade/ / *.dump / *.db / *.sqlite

git ls-files | grep -E '(^|/)\.env$|pgdata|private/|backups/|grade/|\.dump$|\.sqlite' && echo "!! 有風險檔案被追蹤" || echo "OK: 無敏感追蹤檔"

git check-ignore -v .env .env.example private pgdata backups grade || true
```

若曾誤追蹤個資檔（尚未推送）：
```bash
git rm --cached <檔案>   # 從索引移除，但保留本機檔案
```
若已推送到遠端：需立即撤銷洩漏檔並**輪換密碼**，並視情況清理 git history（`git filter-repo` 等）；僅 `git rm` 不會移除歷史紀錄。

## 規則維護

- 113 版規則：`seeds/rules_113.json`（公開）。修改後重啟 app 會「只對新檔」匯入；已匯入的同 `source_file` 不會被覆寫（避免覆蓋你在 UI/API 的調整）。
- 新學年度：新增 `seeds/rules_114.json`（依相同 schema）→ 重啟 → 在「規則與備份」頁啟用。

## 功能對照（規格）

- 審計流程：重修去重 → 黑名單/上限硬過濾 → 指定必修 exact match → priority 分配 + 溢位結轉 + **學分拆分（Split Allocation）** → 缺口分析 + `allocation_log`。
- What-If：模擬候選課（不落庫），回傳缺口變化/槓桿/浪費/擋修警告；可選 include `IN_PROGRESS/PLANNED`。
- UI：五類看板（必修/選修/必選修/通識課/體育）+ 已通過學分總覽表 + What-If + 規則/備份。
- Boolean Gates：英文能力檢定、0 學分專題（可由課程或手動切換滿足）。
