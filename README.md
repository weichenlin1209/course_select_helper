# 修課紀錄與畢業條件審計輔助（本機自用）

這是叫 AI 寫給我自己用的「個人修課紀錄管理與畢業條件審計（NCHU 應數系數據科學與計算組 113 學年度入學適用，113.05 版）」。因為是自己用所以只綁定 `127.0.0.1:8000`。

## 技術棧
不用看，反正你只要 `docker compose up -d --build` 就架好了。

- 後端：Python + FastAPI（`uv`/pip 皆可；非同步 SQLAlchemy + `asyncpg`）
- 資料庫：PostgreSQL 17（Docker `postgres:17-alpine`，JSONB 存規則樹/彈性欄位）
- 前端：TypeScript + Vite + React（`pnpm`），建置後由 FastAPI 靜態託管（單一服務、同源）
- 審計引擎：純 Python 模組（`backend/app/audit/`），無 DB/HTTP 副作用，可 `pytest` 單測；介面保留未來 Max-Flow / ILP（`networkx`/`pulp`）替換空間
- 部署：Docker Compose（`db` + `app`）

## 專案結構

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

## Quick Start
首先你得有個 [docker](https://docs.docker.com/)。

1. 建立本機 `.env`：
   ```bash
   cp .env.example .env
   # 編輯 .env，將 POSTGRES_PASSWORD / DATABASE_URL 中的 change_me 改成自己的密碼
   ```
2. 第一次啟動：
   ```bash
   docker compose up -d --build
   ```
3. 開啟：http://127.0.0.1:8000  
   - 健康檢查：`curl http://127.0.0.1:8000/api/health`
   - API 文件（FastAPI）：http://127.0.0.1:8000/docs
4. 之後啟動
```bash
docker compose up -d
```

停止：
```bash
docker compose down        # 保留資料 volume
# docker compose down -v   # 連資料一起刪（危險：會清空個人成績）
```

## 備份與還原（個人資料）

### A. 透過 UI / API（建議日常使用）
- 匯出 JSON：`GET /api/export?format=json`（含 courses/gates/settings + active ruleset 快照）
- 匯出 CSV：`GET /api/export?format=csv`（課程表）
- 匯入：`POST /api/import`（JSON）或 `POST /api/import/csv`（`{"csv":"..."}`）；採 upsert，不清空既有資料。

請把匯出檔存到 `private/` 或 `backups/`。

### B. 資料庫層級（完整備份）
```bash
# 備份（在 repo 根目錄；檔名放 private/ 避免誤提交）
mkdir -p private
docker compose exec -T db pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" > private/course_helper_$(date +%F).dump.sql

# 還原（會覆寫目標 DB 內容，先確認）
cat private/your_backup.dump.sql | docker compose exec -T db psql -U "$POSTGRES_USER" -d "$POSTGRES_DB"
```
> `*.dump` / `*.sql` 已被 `.gitignore` 忽略（migrations 內的 SQL 例外）。仍請勿手動 `git add -f`。

## 還沒寫完的功能
### 課程時間爬蟲

`cportal.nchu.edu.tw/cofsys/plsql/crseqry_home2_now` 會導向 NCHU CAS SSO 登入，無法直接匿名爬取。腳本改用同源公開端點 `onepiece.nchu.edu.tw/cofsys/plsql/crseqry_all2`（欄位 `v_crseno` = 選課號碼、`p_year` = 學年期，`113-1` → `1131`），僅請求公開課程資料、不帶任何登入憑證或個人成績。

```bash
# 單筆 / 多筆（113-1 的 1200 微積分(一)；0909-1 會自動回退查 0909）
python3 scripts/fetch_class_time.py --year 113-1 --code 1200 --code 0312 --code 0909-1

# 批次：從個人 CSV（需含 course_code、semester 欄位）輸出到 gitignored 的 private/
mkdir -p private
python3 scripts/fetch_class_time.py --input private/grades.csv --format csv --output private/class_times.csv
```

輸出含原始上課時間碼（如 `156,356`）、解碼後星期節次與時段、教室、教師、開課單位、備註與課程大綱連結。請勿把 `private/` 內個人資料 commit。

### 課表

上方「排課」分頁：左側 Sidebar 列出 `PLANNED`（Kanban 顯示 Todo）課程，右側為週課表（節次 1–9、A–D，含時段標籤）。

- 「爬取上課時間」對所有 `PLANNED` 且具課號的課程，向公開端點逐一爬取並快取至 `courses.timetable_info`（含 `slots`、教室、教師、大綱連結）；點選單張卡片若尚無快取也會自動只爬該門。
- 點選 Sidebar 卡片 → 依爬取的上課時間自動放入課表；拖曳卡片到格子 → 手動放入該節次。點區塊 × 或卡片「移除」可從課表移除。
- 課表配置**不改變課程狀態**：放入／移除都不會自動切換 `status`，狀態完全由 Kanban 手動控管。已放入的課程仍保留在 Sidebar 以便檢視/移除。
- 配置以 `(semester, course_id)` 存於 `schedule_entries`（Alembic `0002_schedule`），與學分審計解耦；時間重疊標紅警示但仍允許放入。
- API：`GET /api/timetable`、`POST /api/timetable/sync`、`PUT /api/timetable/placements`、`DELETE /api/timetable/placements[/{course_id}]`。

## 規則維護

- 113 版規則：`seeds/rules_113.json`（公開）。修改後重啟 app 會「只對新檔」匯入；已匯入的同 `source_file` 不會被覆寫（避免覆蓋你在 UI/API 的調整）。
- 新學年度：新增 `seeds/rules_114.json`（依相同 schema）→ 重啟 → 在「規則與備份」頁啟用。
- [詳細設定]()
