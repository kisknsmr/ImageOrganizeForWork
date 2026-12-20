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

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    let child = spawn_backend();

    tauri::Builder::default()
        .plugin(tauri_plugin_shell::init())
        .plugin(tauri_plugin_dialog::init())
        .manage(BackendProcess(Mutex::new(child)))
        .build(tauri::generate_context!())
        .expect("error while running tauri application")
        .run(|app_handle, event| {
            if let tauri::RunEvent::Exit = event {
                if let Some(state) = app_handle.try_state::<BackendProcess>() {
                    if let Ok(mut guard) = state.0.lock() {
                        if let Some(child) = guard.take() {
                            kill_backend(child);
                        }
                    }
                }
            }
        });
}
