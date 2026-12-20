"""
FastAPI の窓口まわり。

- state.py       … 全窓口で共有する DB とジョブ係
- job_manager.py … 時間のかかる処理（ジョブ）の進捗・一時停止・中止
- schemas.py     … 画面から届くデータの形
- media.py       … プレビュー・サムネイル・寸法の取得
- routes/        … 機能ごとの窓口（登録は src/api_server.py）
"""
