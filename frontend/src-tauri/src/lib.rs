use tauri::Manager;

#[cfg(target_os = "linux")]
mod desktop;
#[cfg(target_os = "linux")]
pub use desktop::{supervise, SUPERVISOR};

#[cfg(target_os = "linux")]
#[derive(Default)]
struct Desktop(std::sync::Mutex<Option<desktop::Launch>>);

fn launch_credential() -> Result<String, &'static str> {
    let mut bytes = [0u8; 32];
    getrandom::fill(&mut bytes).map_err(|_| "Local session initialization failed.")?;
    Ok(bytes.iter().map(|byte| format!("{byte:02x}")).collect())
}

fn trusted_window(label: &str, url: &tauri::Url, development: bool) -> bool {
    if label != "main" || !url.username().is_empty() || url.password().is_some() {
        return false;
    }
    let origin = url.origin().ascii_serialization();
    matches!(origin.as_str(), "http://tauri.localhost" | "https://tauri.localhost")
        || (url.scheme() == "tauri" && url.host_str() == Some("localhost") && url.port().is_none())
        || (development
            && matches!(origin.as_str(), "http://localhost:3000" | "http://127.0.0.1:3000"))
}

#[tauri::command]
fn local_session(window: tauri::WebviewWindow) -> Result<Option<String>, &'static str> {
    let url = window.url().map_err(|_| "Local session is unavailable.")?;
    if !trusted_window(window.label(), &url, cfg!(debug_assertions)) {
        return Err("Local session is unavailable.");
    }
    #[cfg(target_os = "linux")]
    if !cfg!(debug_assertions) {
        let state = window.state::<Desktop>();
        let mut launch = state.0.lock().map_err(|_| "BACKEND_EXITED")?;
        let launch = launch.as_mut().ok_or("BACKEND_START_FAILED")?;
        return launch.running().then(|| Some(launch.credential.clone())).ok_or("BACKEND_EXITED");
    }
    Ok(None)
}

#[tauri::command]
fn desktop_launch(window: tauri::WebviewWindow) -> Result<Option<String>, &'static str> {
    let url = window.url().map_err(|_| "BACKEND_START_FAILED")?;
    if !trusted_window(window.label(), &url, cfg!(debug_assertions)) {
        return Err("BACKEND_START_FAILED");
    }
    #[cfg(target_os = "linux")]
    if !cfg!(debug_assertions) {
        let state = window.state::<Desktop>();
        let mut slot = state.0.lock().map_err(|_| "BACKEND_START_FAILED")?;
        if let Some(launch) = slot.as_mut() {
            return launch.running().then(|| Some(launch.proof.clone())).ok_or("BACKEND_EXITED");
        }
        let directory = window.path().app_data_dir().map_err(|_| "PROFILE_LOCK_UNAVAILABLE")?;
        match desktop::Launch::start(&directory) {
            Ok(launch) => {
                let proof = launch.proof.clone();
                *slot = Some(launch);
                return Ok(Some(proof));
            }
            Err(error) => {
                eprintln!("PanelFlow lifecycle: launch rejected code={error}");
                return Err(error);
            }
        }
    }
    Ok(None)
}

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    tauri::Builder::default()
        .plugin(tauri_plugin_shell::init())
        .invoke_handler(tauri::generate_handler![desktop_launch, local_session])
        .setup(|app| {
            #[cfg(target_os = "linux")]
            app.manage(Desktop::default());
            Ok(())
        })
        .build(tauri::generate_context!())
        .expect("error while building tauri application")
        .run(|app, event| {
            #[cfg(target_os = "linux")]
            if let tauri::RunEvent::Exit = event
                && let Some(launch) = app.state::<Desktop>().0.lock().unwrap().take()
            {
                launch.shutdown();
            }
        });
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn credentials_are_fresh_and_window_origin_is_exact() {
        let first = launch_credential().unwrap();
        assert_eq!(first.len(), 64);
        assert_ne!(first, launch_credential().unwrap());
        for origin in ["tauri://localhost/", "http://tauri.localhost/", "https://tauri.localhost/"] {
            assert!(trusted_window("main", &tauri::Url::parse(origin).unwrap(), false));
            assert!(!trusted_window("other", &tauri::Url::parse(origin).unwrap(), false));
        }
        for origin in ["https://evil.example/", "http://tauri.localhost.evil/", "http://localhost:3000/"] {
            assert!(!trusted_window("main", &tauri::Url::parse(origin).unwrap(), false));
        }
        assert!(trusted_window("main", &tauri::Url::parse("http://localhost:3000/").unwrap(), true));
    }
}
