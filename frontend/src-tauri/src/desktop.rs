//! The Linux desktop owns a profile and a bound socket before launching Python.

use std::fs::{self, File, OpenOptions, TryLockError};
use std::io;
use std::net::TcpListener;
use std::os::fd::{AsRawFd, FromRawFd, RawFd};
use std::os::unix::fs::{DirBuilderExt, MetadataExt, OpenOptionsExt};
use std::os::unix::process::CommandExt;
use std::path::Path;
use std::process::{Child, Command, Stdio};
use std::thread;
use std::time::{Duration, Instant};

const ADDRESS: (&str, u16) = ("127.0.0.1", 8731);
pub const SUPERVISOR: &str = "--internal-panel-supervisor";
const GRACE: Duration = Duration::from_secs(140);
const CLEANUP: Duration = Duration::from_secs(5);
const TICK: Duration = Duration::from_millis(50);

fn lock_profile(directory: &Path) -> Result<File, &'static str> {
    let failed = "PROFILE_LOCK_UNAVAILABLE";
    fs::DirBuilder::new().recursive(true).mode(0o700).create(directory).map_err(|_| failed)?;
    let directory_info = directory.metadata().map_err(|_| failed)?;
    let uid = unsafe { libc::geteuid() };
    if directory_info.uid() != uid || directory_info.mode() & 0o022 != 0 {
        return Err(failed);
    }
    let file = OpenOptions::new()
        .write(true)
        .create(true)
        .mode(0o600)
        .custom_flags(libc::O_NOFOLLOW | libc::O_NONBLOCK)
        .open(directory.join("desktop.lock"))
        .map_err(|_| failed)?;
    let metadata = file.metadata().map_err(|_| failed)?;
    if !metadata.is_file() || metadata.uid() != uid
        || metadata.mode() & 0o077 != 0 || metadata.nlink() != 1
    {
        return Err(failed);
    }
    match file.try_lock() {
        Ok(()) => Ok(file),
        Err(TryLockError::WouldBlock) => Err("PROFILE_ALREADY_OPEN"),
        Err(TryLockError::Error(_)) => Err(failed),
    }
}

fn inherit(fd: RawFd) -> io::Result<()> {
    let flags = unsafe { libc::fcntl(fd, libc::F_GETFD) };
    if flags == -1 || unsafe { libc::fcntl(fd, libc::F_SETFD, flags & !libc::FD_CLOEXEC) } == -1 {
        return Err(io::Error::last_os_error());
    }
    Ok(())
}

fn inherited_fd(value: Option<std::ffi::OsString>) -> io::Result<RawFd> {
    value.and_then(|value| value.to_str()?.parse().ok())
        .filter(|&fd| fd > 2 && unsafe { libc::fcntl(fd, libc::F_SETFD, libc::FD_CLOEXEC) } != -1)
        .ok_or_else(|| io::Error::from(io::ErrorKind::InvalidInput))
}

pub struct Launch {
    supervisor: Child,
    // The browser's endpoint stays reserved even if the backend exits first.
    _listener: TcpListener,
    _profile: File,
    pub proof: String,
    pub credential: String,
}

impl Launch {
    pub fn start(directory: &Path) -> Result<Self, &'static str> {
        let profile = lock_profile(directory)?;
        let listener = TcpListener::bind(ADDRESS).map_err(|error| {
            if error.kind() == io::ErrorKind::AddrInUse { "BACKEND_PORT_COLLISION" }
            else { "BACKEND_START_FAILED" }
        })?;
        let failure = "BACKEND_START_FAILED";
        let executable = std::env::current_exe().map_err(|_| failure)?;
        if !executable.with_file_name("panel-backend").is_file() {
            return Err(failure);
        }
        let credential = super::launch_credential().map_err(|_| failure)?;
        let proof = super::launch_credential().map_err(|_| failure)?;
        let (socket_fd, lock_fd) = (listener.as_raw_fd(), profile.as_raw_fd());
        let mut command = Command::new(executable);
        command.arg(SUPERVISOR).arg(directory).arg(socket_fd.to_string()).arg(lock_fd.to_string())
            .env("PANEL_LOCAL_MODE", "desktop")
            .env("PANEL_LOCAL_LAUNCH_SECRET", &credential).env("PANEL_DESKTOP_PROOF", &proof)
            .stdin(Stdio::piped()).stdout(Stdio::null());
        // Only the exec child changes descriptor flags. Other applications and
        // their sockets are never inspected or signalled on collision.
        unsafe { command.pre_exec(move || {
            if libc::setsid() == -1 { return Err(io::Error::last_os_error()); }
            inherit(socket_fd)?;
            inherit(lock_fd)
        }); }
        let supervisor = command.spawn().map_err(|_| failure)?;
        eprintln!("PanelFlow lifecycle: supervisor started pid={}", supervisor.id());
        Ok(Self { supervisor, _listener: listener, _profile: profile, proof, credential })
    }

    pub fn running(&mut self) -> bool {
        matches!(self.supervisor.try_wait(), Ok(None))
    }

    pub fn shutdown(mut self) {
        drop(self.supervisor.stdin.take());
        let deadline = Instant::now() + GRACE + CLEANUP + Duration::from_secs(2);
        while Instant::now() < deadline {
            match self.supervisor.try_wait() {
                Ok(Some(status)) => {
                    eprintln!("PanelFlow lifecycle: supervisor exited {status}");
                    return;
                }
                Err(_) => break,
                Ok(None) => thread::sleep(TICK),
            }
        }
        // It still holds the lock and socket if cleanup has not finished.
        eprintln!("PanelFlow lifecycle: supervisor still owns the profile after shutdown deadline");
    }
}

fn parent_closed() -> bool {
    let mut stdin = libc::pollfd { fd: libc::STDIN_FILENO, events: 0, revents: 0 };
    let result = unsafe { libc::poll(&mut stdin, 1, TICK.as_millis() as i32) };
    result > 0 && stdin.revents & (libc::POLLHUP | libc::POLLERR | libc::POLLNVAL) != 0
}

fn supervise_backend(backend: &mut Child, grace: Duration, mut observe_parent: impl FnMut() -> bool)
    -> io::Result<bool>
{
    let mut deadline = None;
    loop {
        if let Some(status) = backend.try_wait()? {
            eprintln!("PanelFlow lifecycle: backend exited pid={} {status}", backend.id());
            return Ok(status.success());
        }
        let closed = observe_parent();
        if let Some(deadline) = deadline {
            if Instant::now() >= deadline {
                eprintln!("PanelFlow lifecycle: backend shutdown deadline pid={}", backend.id());
                // This child has not been reaped, so its PID cannot be reused.
                backend.kill()?;
                return Ok(false);
            }
            thread::sleep(TICK);
        } else if closed {
            drop(backend.stdin.take());
            eprintln!("PanelFlow lifecycle: backend draining pid={}", backend.id());
            deadline = Some(Instant::now() + grace);
        }
    }
}

fn reap_adopted_children(backend: Option<u32>) {
    // Linux reparents all descendants (including setsid() workers) to this
    // subreaper when their immediate parent dies. Signal only our immediate
    // children, and keep them unreaped between enumeration and signalling.
    let pid = std::process::id();
    if let Ok(children) = fs::read_to_string(format!("/proc/self/task/{pid}/children")) {
        for pid in children.split_whitespace().filter_map(|pid| pid.parse::<libc::pid_t>().ok()) {
            if pid <= 0 || backend == Some(pid as u32) { continue; }
            let mut status = 0;
            match unsafe { libc::waitpid(pid, &mut status, libc::WNOHANG) } {
                0 if unsafe { libc::kill(pid, libc::SIGKILL) } == 0 => {
                    eprintln!("PanelFlow lifecycle: stopped owned child pid={pid}");
                }
                pid if pid > 0 => log_reaped(pid, status),
                _ => (),
            }
        }
    }
}

fn log_reaped(pid: libc::pid_t, status: libc::c_int) {
    use std::os::unix::process::ExitStatusExt;
    eprintln!("PanelFlow lifecycle: reaped owned child pid={pid} {}",
        std::process::ExitStatus::from_raw(status));
}

fn reap_residual_tree() -> bool {
    loop {
        let mut status = 0;
        match unsafe { libc::waitpid(-1, &mut status, libc::WNOHANG) } {
            pid if pid > 0 => log_reaped(pid, status),
            -1 => return io::Error::last_os_error().raw_os_error() == Some(libc::ECHILD),
            _ => {
                reap_adopted_children(None);
                return false;
            }
        }
    }
}

pub fn supervise() -> io::Result<i32> {
    let mut args = std::env::args_os().skip(2);
    let directory = std::path::PathBuf::from(args.next().ok_or(io::ErrorKind::InvalidInput)?);
    let socket_fd = inherited_fd(args.next())?;
    let lock_fd = inherited_fd(args.next())?;
    if socket_fd == lock_fd { return Err(io::ErrorKind::InvalidInput.into()); }
    // Both descriptors are owned by this process and close only after the
    // backend has exited, even when the desktop itself is gone.
    let _profile = unsafe { File::from_raw_fd(lock_fd) };
    let _listener = unsafe { TcpListener::from_raw_fd(socket_fd) };
    if unsafe { libc::prctl(libc::PR_SET_CHILD_SUBREAPER, 1, 0, 0, 0) } == -1 {
        return Err(io::Error::last_os_error());
    }
    let suffix = super::launch_credential().map_err(io::Error::other)?;
    let scratch = directory.join(format!(".desktop-scratch-{suffix}"));
    fs::DirBuilder::new().mode(0o700).create(&scratch)?;
    let mut command = Command::new(std::env::current_exe()?.with_file_name("panel-backend"));
    command.arg("--data-dir").arg(&directory)
        .args(["--profile-required", "--exit-on-stdin-close", "--listener-fd", &socket_fd.to_string()])
        .env("TMPDIR", &scratch).stdin(Stdio::piped());
    unsafe { command.pre_exec(move || inherit(socket_fd)); }
    let result = command.spawn().and_then(|mut backend| {
        let backend_pid = backend.id();
        eprintln!("PanelFlow lifecycle: backend started pid={backend_pid}");
        supervise_backend(&mut backend, GRACE, || {
            // A worker can die while the API is still serving other projects.
            reap_adopted_children(Some(backend_pid));
            parent_closed()
        })
    });
    let deadline = Instant::now() + CLEANUP;
    let mut delayed = false;
    while !reap_residual_tree() {
        if !delayed && Instant::now() >= deadline {
            eprintln!("PanelFlow lifecycle: retained the profile while waiting for owned descendants");
            delayed = true;
        }
        thread::sleep(TICK);
    }
    if fs::remove_dir_all(scratch).is_err() {
        eprintln!("PanelFlow lifecycle: owned scratch cleanup failed");
    }
    eprintln!("PanelFlow lifecycle: owned process tree exited; releasing supervisor ownership");
    Ok(if result? { 0 } else { 1 })
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn profile_locks_are_per_directory_and_release_without_unlink() {
        let first = std::env::temp_dir().join(format!("panel-lock-{}", super::super::launch_credential().unwrap()));
        let second = first.join("other");
        let lock = lock_profile(&first).unwrap();
        assert_eq!(lock_profile(&first).unwrap_err(), "PROFILE_ALREADY_OPEN");
        assert!(lock_profile(&second).is_ok());
        drop(lock);
        assert!(lock_profile(&first).is_ok());
        fs::remove_dir_all(first).unwrap();
    }

    #[test]
    fn supervisor_bounds_a_nonresponsive_child_without_signalling_another_process() {
        let mut backend = Command::new("sleep").arg("30").stdin(Stdio::piped()).spawn().unwrap();
        let mut unrelated = Command::new("sleep").arg("30").spawn().unwrap();
        assert!(!supervise_backend(&mut backend, Duration::from_millis(20), || true).unwrap());
        use std::os::unix::process::ExitStatusExt;
        assert_eq!(backend.wait().unwrap().signal(), Some(libc::SIGKILL));
        assert!(unrelated.try_wait().unwrap().is_none());
        unrelated.kill().unwrap();
        unrelated.wait().unwrap();
    }
}
