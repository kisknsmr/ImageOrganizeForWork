# PhotoSortX（v3.0）

AI を併用できる画像整理・管理用デスクトップアプリです。Tauri + React 製の UI と、
既存資産を再利用した FastAPI バックエンド（`src/`）で構成されます。フォルダ同期、解析、
重複・ピンボケ・類似の整理、手動仕分け、スマート整理（イベントグルーピング）などをまとめて扱えます。

## 主な機能

| 区分 | 内容 |
|------|------|
| メイン | フォルダ同期（Scan）、詳細解析（Analyze）、取込前処理 |
| クリーンアップ | 重複（MD5）、ピンボケ（くっきり度 1〜100）、類似（pHash + AI の特徴で同じ場面かを確認）、極小ファイル削除、空フォルダ削除（左のメニュー「空フォルダを削除」） |
| 整理 | フォルダ別に整理（フォルダを選んで、残す・捨てる・移す）、手動仕分け、スマート整理（イベントグルーピング）、削除済み一覧 |
| AI 自動分類 | もう分けたフォルダを見本にした行き先の提案（正しい見込みつき）、テーマ別、見た目・撮影日時・場所の近い写真のまとまり、よく行く場所への名前付け。地名はアプリの中の一覧で調べ、写真の位置は外へ送らない |
| 鍵付きフォルダ | 見せたくない写真を暗号化（鍵が無いと読めない形に変換）してしまい、パスワードで開く。10 分さわらないと自動で閉じる |

> ⚠️ 鍵付きフォルダは、パスワードと「予備の鍵」の両方をなくすと、作者でも開けません。
> しまう前の写真は、復元ソフトで読み戻せる場合があります。

## 対応フォーマット

対応拡張子は**固定リストではなく、起動時にこの環境の Pillow が実際に開ける形式だけ**を
採用します（宣言だけして開けない形式があると、取り込み後の解析で必ず失敗するため）。
実際のリストはアプリの Settings 画面、または `GET /api/settings` で確認できます。

| 区分 | 形式 |
|------|------|
| 画像（標準） | JPEG (`.jpg .jpeg .jpe .jfif`)、PNG (`.png .apng`)、WebP、TIFF、BMP/DIB、GIF、JPEG 2000 (`.jp2 .j2k .jpf .jpx`)、PSD、TGA、PCX、PPM 系、SGI、QOI |
| 画像（要プラグイン） | HEIC/HEIF (`.heic .heif .hif`) — `pillow-heif` が必要。AVIF (`.avif .avifs`) — Pillow 12 以降で標準対応 |
| 動画 | `.mp4 .mov .m4v .avi .mkv .wmv .webm .mpg .mpeg .ts .m2t .mts .m2ts .3gp .3g2 .vob .asf .flv`（OpenCV の FFMPEG バックエンド） |

意図的に対象外にしているもの: ベクタ/文書（`.eps .ps .wmf .emf`）、科学データ
（`.fits .grib .hdf`）、アイコン/テクスチャ（`.ico .icns .dds`）。写真整理の対象ではなく、
ライブラリを汚すためです。

> **RAW（`.cr2 .nef .arw .dng` など）は未対応です。** Pillow では復号できず、
> `rawpy`（LibRaw）等のデコーダ追加が必要になります。

> `.ts` は TypeScript のソースと拡張子が衝突しますが、本アプリはメディア整理が
> 目的のため MPEG-TS（録画ファイル）として扱います。

候補の定義と判定は `src/image_formats.py` にまとまっています。

## 要件

- **Python 3.10 以上**（`pyproject.toml` の `requires-python` に準拠）
- Windows を主対象にしています
- Rust ツールチェイン（`rustup`）と Node.js（デスクトップアプリのビルド・起動に必要）
- AI（スマート整理の内容ベース分類）は現状 API サーバー側では未対応です（後述）

## セットアップ

```bash
git clone <repository-url>
cd ImageOrganizeForWork

# 1. Python 側（リポジトリ直下）
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt

# 2. フロントエンド
cd app
npm install
```

### AI（任意・将来対応）

`requirements.txt` には含めていません（コアのみ軽量化）。`torch` / `transformers` を
使う機能（CLIP ベースの内容分類）は現状 API サーバー経由では呼び出せません
（[AI_SETUP_GUIDE.md](AI_SETUP_GUIDE.md) 参照、`src/services/organize_service.py` の
`capabilities()` で `content` / `hybrid` は常に `False` を返します）。

## デスクトップアプリ（Tauri + React 版）

`app/` にある UI です。FastAPI（`src/api_server.py`）経由で SQLite（`photos.db`）を扱います。

### 構成

```
PhotoSortX.exe (Tauri)
  └─ 起動時に .venv の python で uvicorn を子プロセス起動（127.0.0.1:8765）
       └─ アプリ終了時に自動で停止
```

`:8765` で既にサーバーが応答している場合は**二重起動せず、それを使います**。

### 日常の起動

インストール済みなら、スタートメニューの **PhotoSortX** から起動します。
バックエンドの起動・停止は不要です（アプリが面倒を見ます）。

開発中は次で起動します。

```bash
cd app
npm run tauri dev
```

### ビルド（インストーラ作成）

```bash
cd app
npm run tauri build
```

`app/src-tauri/target/release/bundle/` に `.msi` / `.exe` が出力されます。

> **リポジトリの場所は固定してください。** 実行ファイルは Python バックエンドを
> 同梱していません。リポジトリ直下の `.venv` と `src/` を参照して動きます。
> リポジトリを移動した場合は、環境変数 `PHOTOSORTX_ROOT` に新しいパスを設定するか、
> 再ビルドしてください。

### バックエンドを更新したとき

`src/` の Python を変更したら、**残っている uvicorn を止めてから**アプリを起動し直して
ください。生きているサーバーがあるとアプリはそれを再利用するため、古いコードが
そのまま使われ続けます。

```bash
# 8765 を掴んでいるプロセスを確認して停止
netstat -ano | findstr 8765
taskkill /PID <PID> /F
```

### トラブルシューティング（Tauri 版）

| 現象 | 確認 |
|------|------|
| 起動画面が「バックエンドが応答しません」のまま | `.venv` の有無、`requirements.txt` の導入、ポート 8765 の競合 |
| 変更したはずの API 挙動が古い | 上記「バックエンドを更新したとき」。古い uvicorn が生き残っている |
| フォルダ一覧に無関係なフォルダが出る | 現在の `root_path` 配下だけが対象。Home で対象フォルダを選び直して Scan |

## ログ

`src/config.py` の `LOG_LEVEL`（既定は `DEBUG`）と `LOG_FILE`（既定 `debug.log`）で制御します。ローテーション付きファイル出力とコンソール出力を使い分けます。本番利用時は `INFO` などへの変更を推奨します。

## 設定・データ

- 設定の定数・既定値: `src/config.py` の `AppConfig`（インスタンス `config`）
- 版番号: `src/config.py` の `APP_VERSION`。画面の左上と設定画面に出ます。
  上げるときは `pyproject.toml` と `app/` の中の番号も同じにします（ずれると試験が失敗します）
- SQLite: 既定でカレントディレクトリの `photos.db`（`config.DB_NAME`）

## プロジェクト構成（抜粋）

```
ImageOrganizeForWork/
├── pyproject.toml          # メタデータ・任意依存 ai・ビルド設定
├── requirements.txt        # コア依存のみ
├── app/                     # Tauri + React 製デスクトップアプリ
│   ├── src-tauri/           # Rust シェル（Python バックエンドの起動・停止）
│   └── src/
│       ├── App.css          # 見た目の目次（styles/ を番号順に読み込むだけ）
│       ├── styles/          # 見た目の設定（01〜21。CSS は順番で効くので番号順を崩さない）
│       ├── pages/           # 画面。大きい画面は「本体 + 係（use〜.ts）+ 部品」のフォルダを持つ
│       ├── components/      # 共通の部品
│       ├── hooks/           # 共通の係（表示モード・ドラッグなど）
│       ├── api/client.ts    # API 窓口の呼び出し
│       ├── types/           # 画面とサーバーの間のデータの形（機能ごとのファイル）
│       └── utils/           # 小さな共通処理（Tauri 判定・フォルダ選択・日時表示）
├── src/
│   ├── api_server.py        # FastAPI の入口（Tauri はこの名前で起動する）
│   ├── api/                 # API 窓口（routes/ に機能ごと、state.py に共有の DB とジョブ係）
│   ├── database/            # SQLite の操作（機能ごとの部品を manager.py で1つに合体）
│   ├── services/            # スキャン・解析・AI・人物・クロス分類などの処理
│   ├── data/                # 地名の一覧（写真の位置から市区町村の名前を引く）
│   ├── config.py
│   ├── event_grouper.py     # イベントベースのグルーピング（Qt 非依存）
│   ├── image_formats.py
│   └── utils.py
├── tools/                   # 地名の一覧を作り直す道具（ふだんは使わない）
├── tests/                   # unittest（python tests/run_tests.py）
└── docs/refactoring/        # ファイル分割の設計書・手順書
```

### どこに何があるか（機能 → 担当ファイル）

直したい機能の担当ファイルを、すぐ見つけるための表です。

| 機能 | 画面（`app/src/`） | API 窓口（`src/api/routes/`） | 処理（`src/services/`） | DB（`src/database/`） |
|---|---|---|---|---|
| 取込・スキャン・解析 | `pages/HomePage.tsx`・`components/ImportPanel.tsx` | `library.py` | `scan_analyze_service/` | `file_registry.py`（登録）・`cleanup.py`（解析結果）・`settings.py`（サムネイル） |
| 取込前の振り分け | `pages/PreprocessPage.tsx` | `preprocess.py` | `preprocess_service.py` | — |
| フォルダ別に整理 | `pages/OrganizePage.tsx`・`pages/organize/` | `browse.py`（一覧）・`files.py`（判定） | — | `file_queries.py`・`triage.py` |
| ゴミ箱・ファイルの移動 | `pages/TrashPage.tsx` | `files.py`・`folders.py` | — | `file_ops.py` |
| 重複・ピンボケ・極小・類似 | `pages/DuplicatesPage.tsx` ほか | `cleanup.py` | `duplicate_service.py` | `cleanup.py` |
| AI 自動カテゴリー | `pages/AiOrganizePage.tsx`・`pages/ai-organize/` | `ai.py` | `ai_category_service/` | `embeddings.py`・`categories.py`・`move_history.py`・`exif_geo.py`（名前を付けた場所） |
| 日時イベントまとめ | `pages/ai-organize/TimeGroupsTab.tsx` | `organize.py` | `organize_service.py`・`move_service.py`（移動と記録） | `move_history.py` |
| まとめて移す | `pages/BulkMovePage.tsx`・`pages/bulk-move/` | `bulk_move.py` | `bulk_move_service.py`・`move_service.py`（移動と記録） | `move_history.py` |
| 鍵付きフォルダ | `pages/VaultPage.tsx`・`pages/vault/` | `vault.py` | `vault_service/`（暗号・置き場所・出し入れ） | `vault.py`（縮小画像などの消去） |
| 空フォルダを削除 | `pages/EmptyFoldersPage.tsx` | `preprocess.py` | `preprocess_service.py` | — |
| クロス分類 | `components/CrossEventPanel.tsx`・`components/cross-event/` | `cross_events.py` | `cross_event_service/` | `exif_geo.py` |
| 人物（顔） | `pages/PeoplePage.tsx`・`pages/people/` | `people.py` | `face_service/` | `faces.py`・`people.py`・`people_merges.py` |
| 設定 | `pages/SettingsPage.tsx` | `folders.py` | — | `settings.py` |
| ジョブの進捗・中止 | `components/JobProgressDock.tsx`・`components/JobControls.tsx` | `jobs.py` | — | — |

> 補足: 大きいファイルを機能ごとに分けた経緯と約束ごとは、`docs/refactoring/` の設計書にあります。

## テスト

```bash
python tests/run_tests.py
```

（`pytest` 未導入でも上記で全テストを実行できます。）

## トラブルシューティング（要約）

| 現象 | 確認 |
|------|------|
| スマート整理で内容ベース分類が選べない | 現状 API サーバー経由では未対応（[AI_SETUP_GUIDE.md](AI_SETUP_GUIDE.md) 参照）。時間ベースのグルーピングのみ利用可能 |
| 遅い | `LOW_LOAD_MODE`、DB の整理、不要データの削減 |

## ライセンス・履歴

- ライセンス: [LICENSE](LICENSE)（MIT）
- 更新履歴: [CHANGELOG.md](CHANGELOG.md)

## 謝辞

Tauri、React、FastAPI、OpenCV、Pillow、scikit-learn エコシステムを利用しています。

鍵付きフォルダの暗号化は、公開されている [age](https://age-encryption.org/) 形式です（部品は [pyrage](https://github.com/woodruffw/pyrage)、MIT）。

地名の一覧（`src/data/area_names.npz`）は、[GeoNames](https://www.geonames.org/) のデータ（[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)）を、市区町村の名前と位置だけに絞って加工したものです。
