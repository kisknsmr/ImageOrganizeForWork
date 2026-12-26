use std::net::TcpStream;
use std::path::PathBuf;
use std::process::{Child, Command};
use std::sync::Mutex;
use std::time::Duration;

#[cfg(windows)]
use std::os::windows::process::CommandExt;

use tauri::Manager;

/// 起動した FastAPI(uvicorn) 子プロセスを保持し、アプリ終了時に落とすための状態。
struct BackendProcess(Mutex<Option<Child>>);

const DEFAULT_BACKEND_PORT: &str = "18765";

/// 終了の合図から、この時間たってもアプリが終われないときは強制的に終える。
/// 普段の終了は一瞬で終わるので、この見張りが働くのは固まったときだけ。
const EXIT_WATCHDOG: Duration = Duration::from_secs(5);

fn backend_port() -> String {
    std::env::var("PHOTOSORTX_API_PORT")
        .ok()
        .map(|v| v.trim().to_string())
        .filter(|v| !v.is_empty())
        .unwrap_or_else(|| DEFAULT_BACKEND_PORT.to_string())
}

/// すでにバックエンドポートでサーバが動いているか（手動起動 or 前回の残り）を確認する。
fn backend_already_running(port: &str) -> bool {
    let addr = format!("127.0.0.1:{port}");
    match addr.parse() {
        Ok(addr) => TcpStream::connect_timeout(&addr, Duration::from_millis(300)).is_ok(),
        Err(_) => false,
    }
}

/// そのディレクトリが PhotoSortX のリポジトリルートに見えるか。
fn looks_like_repo(path: &PathBuf) -> bool {
    path.join("src").join("api_server.py").exists()
}

/// リポジトリルートを決める。
///
/// 1. 環境変数 PHOTOSORTX_ROOT（リポジトリを移動した場合の逃げ道）
/// 2. 実行ファイルの位置から上へ辿る（配布レイアウト向け）
/// 3. コンパイル時の app/src-tauri から 2 つ上（開発時の既定）
fn repo_root() -> PathBuf {
    if let Ok(from_env) = std::env::var("PHOTOSORTX_ROOT") {
        let candidate = PathBuf::from(from_env);
        if looks_like_repo(&candidate) {
            return candidate;
        }
        eprintln!(
            "[backend] PHOTOSORTX_ROOT が指す場所に src/api_server.py がありません: {}",
            candidate.display()
        );
    }

    if let Ok(exe) = std::env::current_exe() {
        let mut dir = exe.parent().map(|p| p.to_path_buf());
        while let Some(candidate) = dir {
            if looks_like_repo(&candidate) {
                return candidate;
            }
            dir = candidate.parent().map(|p| p.to_path_buf());
        }
    }

    PathBuf::from(env!("CARGO_MANIFEST_DIR"))
        .parent() // app
        .and_then(|p| p.parent()) // repo root
        .map(|p| p.to_path_buf())
        .unwrap_or_else(|| PathBuf::from("."))
}

/// リポジトリの .venv を使って uvicorn を子プロセスとして起動する。
/// 既に起動済み、または venv が見つからない場合は None を返す（手動起動にフォールバック）。
fn spawn_backend() -> Option<Child> {
    let port = backend_port();
    if backend_already_running(&port) {
        eprintln!("[backend] 127.0.0.1:{port} は既に応答しています。二重起動を回避します。");
        return None;
    }

    let root = repo_root();
    #[cfg(windows)]
    let python = root.join(".venv").join("Scripts").join("python.exe");
    #[cfg(not(windows))]
    let python = root.join(".venv").join("bin").join("python");

    if !python.exists() {
        eprintln!(
            "[backend] venv python が見つかりません: {}\n\
             手動で `uvicorn src.api_server:app --port {port}` を起動してください。",
            python.display()
        );
        return None;
    }

    let mut cmd = Command::new(&python);
    cmd.current_dir(&root).args([
        "-m",
        "uvicorn",
        "src.api_server:app",
        "--host",
        "127.0.0.1",
        "--port",
        &port,
    ]);
    // Windows のリリースビルドでコンソール窓が開かないようにする（CREATE_NO_WINDOW）。
    #[cfg(windows)]
    cmd.creation_flags(0x0800_0000);

    match cmd.spawn() {
        Ok(child) => {
            eprintln!("[backend] uvicorn を起動しました (pid {})", child.id());
            Some(child)
        }
        Err(e) => {
            eprintln!("[backend] uvicorn の起動に失敗しました: {e}");
            None
        }
    }
}

/// 画面（WebView2）が前にディスクへ残した、写真の控えを消す。
///
/// 今の版は写真を控えさせない（Cache-Control: no-store）。ただ、前の版が残した分があると、
/// 鍵付きフォルダへしまった写真が、そこから見えてしまう。画面を作る前に消す（設定は別の場所なので消えない）。
#[cfg(windows)]
fn clear_web_cache(identifier: &str) {
    if let Ok(local) = std::env::var("LOCALAPPDATA") {
        let profile = PathBuf::from(local).join(identifier).join("EBWebView").join("Default");
        let _ = std::fs::remove_dir_all(profile.join("Cache"));
    }
}

fn kill_backend(mut child: Child) {
    #[cfg(windows)]
    {
        // .venv\Scripts\python.exe はランチャー経由で子 python.exe を生成するため、
        // ツリーごと確実に停止してポート残留を防ぐ。
        let pid = child.id().to_string();
        let _ = Command::new("taskkill")
            .args(["/PID", &pid, "/T", "/F"])
            .creation_flags(0x0800_0000)
            .status();
    }
    let _ = child.kill();
    let _ = child.wait();
    eprintln!("[backend] uvicorn を停止しました。");
}

/// 裏側（uvicorn）を止める。2 回目以降の呼び出しは何もしない。
fn stop_backend(app_handle: &tauri::AppHandle) {
    if let Some(state) = app_handle.try_state::<BackendProcess>() {
        if let Ok(mut guard) = state.0.lock() {
            if let Some(child) = guard.take() {
                kill_backend(child);
            }
        }
    }
}

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    let context = tauri::generate_context!();
    // もう 1 つ開いているときは、使用中の控えに触らない
    #[cfg(windows)]
    if !backend_already_running(&backend_port()) {
        clear_web_cache(&context.config().identifier);
    }
    let child = spawn_backend();

    tauri::Builder::default()
        .plugin(tauri_plugin_shell::init())
        .plugin(tauri_plugin_dialog::init())
        .manage(BackendProcess(Mutex::new(child)))
        .build(context)
        .expect("error while running tauri application")
        .run(|app_handle, event| {
            match event {
                // 終了の合図の時点で裏側を止め、終わり切れない場合の見張りを付ける。
                // Exit まで待たない理由: 外から全部の窓へ閉じる合図（WM_CLOSE）が届くと
                // （例: /F なしの taskkill）、tao の見えない内部窓が先に壊れ、
                // Exit が来ないままアプリと裏側が残り続けるため。
                // ※ prevent_exit で終了を取り消す使い方を始めたら、この見張りを見直すこと。
                tauri::RunEvent::ExitRequested { .. } => {
                    stop_backend(app_handle);
                    std::thread::spawn(|| {
                        std::thread::sleep(EXIT_WATCHDOG);
                        eprintln!("[app] 終了処理が進まないため、強制的に終了します。");
                        std::process::exit(0);
                    });
                }
                // 念のため（ExitRequested を通らない終わり方に備える）
                tauri::RunEvent::Exit => stop_backend(app_handle),
                _ => {}
            }
        });
}
