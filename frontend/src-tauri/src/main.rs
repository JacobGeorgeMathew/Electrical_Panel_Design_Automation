// Prevents additional console window on Windows in release, DO NOT REMOVE!!
#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

fn main() {
    #[cfg(target_os = "linux")]
    if std::env::args_os().nth(1).is_some_and(|arg| arg == app_lib::SUPERVISOR) {
        let code = app_lib::supervise().unwrap_or_else(|_| {
            eprintln!("PanelFlow lifecycle: supervisor failed");
            1
        });
        std::process::exit(code);
    }
    #[cfg(target_os = "linux")]
    if std::env::args_os().nth(1).is_some_and(|arg| arg == "db" || arg == "cad") {
        use std::os::unix::process::CommandExt;
        if let Ok(executable) = std::env::current_exe() {
            let sidecar = executable.with_file_name("panel-backend");
            let _ = std::process::Command::new(sidecar)
                .args(std::env::args_os().skip(1))
                .exec();
        }
        eprintln!("Could not start the packaged management command. Use the release AppImage.");
        std::process::exit(1);
    }
    app_lib::run();
}
