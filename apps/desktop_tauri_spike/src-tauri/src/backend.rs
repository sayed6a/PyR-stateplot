//! The Python backend as a managed child process.
//!
//! The process is started with an argument list and a short list of environment variables,
//! never through a shell. It stops by itself when its standard input closes, so it cannot
//! outlive this program. Nothing restarts it automatically: a crash is shown to the user.

use std::collections::HashMap;
use std::ffi::OsString;
use std::io::{BufRead, BufReader, Read, Write};
use std::path::PathBuf;
use std::process::{Child, ChildStdin, Command, Stdio};
use std::sync::atomic::{AtomicU64, Ordering};
use std::sync::{Arc, Condvar, Mutex, MutexGuard, mpsc};
use std::thread;
use std::time::{Duration, Instant};

use serde::Serialize;
use serde_json::{Value, json};

use crate::protocol::{self, HostError, MAX_RESPONSE_BYTES, Message, Outcome};

pub const STOP_TIMEOUT: Duration = Duration::from_secs(8);

#[derive(Clone, Debug)]
pub struct Launch {
    pub program: PathBuf,
    pub args: Vec<OsString>,
    pub env: Vec<(OsString, OsString)>,
    pub ready_timeout: Duration,
}

/// The environment variables the backend may see.
pub const PASSED_THROUGH: [&str; 9] = [
    "HOME",
    "PATH",
    "TMPDIR",
    "LANG",
    "LC_ALL",
    "LC_CTYPE",
    "R_LIBS_USER",
    "PYR_STATEPLOT_RSCRIPT",
    "PYR_STATEPLOT_DATA_DIR",
];

pub fn bounded_environment() -> Vec<(OsString, OsString)> {
    PASSED_THROUGH
        .iter()
        .filter_map(|name| Some((OsString::from(name), std::env::var_os(name)?)))
        .collect()
}

#[derive(Clone, Debug, PartialEq, Serialize)]
#[serde(tag = "state", rename_all = "snake_case")]
pub enum Status {
    Stopped,
    Starting,
    Ready,
    Failed { reason: String },
}

#[derive(Clone, Debug, PartialEq)]
pub enum Event {
    Status(Status),
    Progress { request_id: String, label: String, fraction: Option<f64> },
}

type Listener = Arc<dyn Fn(Event) + Send + Sync>;

struct Inner {
    /// Counts starts, so that threads of an earlier process cannot affect a later one.
    generation: u64,
    status: Status,
    child: Option<Child>,
    stdin: Option<Arc<Mutex<ChildStdin>>>,
    pending: HashMap<String, mpsc::Sender<Outcome>>,
}

struct Shared {
    inner: Mutex<Inner>,
    changed: Condvar,
    listener: Listener,
}

pub struct Backend {
    launch: Launch,
    shared: Arc<Shared>,
    next_id: AtomicU64,
}

fn stopped() -> HostError {
    HostError {
        code: "backend_stopped".into(),
        message: "The analysis engine stopped".into(),
        user_action: Some("Restart it and try again.".into()),
    }
}

impl Shared {
    fn lock(&self) -> MutexGuard<'_, Inner> {
        self.inner.lock().unwrap_or_else(|poisoned| poisoned.into_inner())
    }

    /// Take the process away, fail every waiting request and tell the window.
    fn end(&self, generation: u64, status: Status) {
        let child = {
            let mut inner = self.lock();
            if inner.generation != generation || inner.child.is_none() {
                return;
            }
            inner.stdin = None;
            inner.pending.clear(); // dropping a sender wakes its waiting request
            inner.status = status.clone();
            self.changed.notify_all();
            inner.child.take()
        };
        (self.listener)(Event::Status(status));
        if let Some(mut child) = child {
            let _ = child.kill();
            let _ = child.wait();
        }
    }

    fn read_messages(&self, generation: u64, output: impl Read) {
        let mut reader = BufReader::new(output);
        loop {
            let mut line = Vec::new();
            let limit = MAX_RESPONSE_BYTES as u64 + 1;
            let read = reader.by_ref().take(limit).read_until(b'\n', &mut line);
            let problem = match read {
                Ok(0) | Err(_) => "it ended unexpectedly".to_string(),
                Ok(_) if line.len() > MAX_RESPONSE_BYTES => "its message was too large".into(),
                Ok(_) => match protocol::decode(&line) {
                    Ok(message) => {
                        self.handle(generation, message);
                        continue;
                    }
                    Err(what) => format!("it sent {what}"),
                },
            };
            self.end(generation, Status::Failed { reason: problem });
            return;
        }
    }

    fn handle(&self, generation: u64, message: Message) {
        match message {
            Message::Ready => {
                let mut inner = self.lock();
                if inner.generation != generation || inner.status != Status::Starting {
                    return;
                }
                inner.status = Status::Ready;
                self.changed.notify_all();
                drop(inner);
                (self.listener)(Event::Status(Status::Ready));
            }
            Message::Progress { request_id, label, fraction } => {
                (self.listener)(Event::Progress { request_id, label, fraction });
            }
            Message::Response { request_id: Some(id), outcome } => {
                // An unknown ID is the late answer to a request that timed out.
                let waiting = self.lock().pending.remove(&id);
                if let Some(sender) = waiting {
                    let _ = sender.send(outcome);
                }
            }
            Message::Response { request_id: None, outcome } => {
                eprintln!("backend refused a message: {outcome:?}");
            }
        }
    }
}

impl Backend {
    pub fn new(launch: Launch, listener: impl Fn(Event) + Send + Sync + 'static) -> Self {
        let inner = Inner {
            generation: 0,
            status: Status::Stopped,
            child: None,
            stdin: None,
            pending: HashMap::new(),
        };
        Self {
            launch,
            shared: Arc::new(Shared {
                inner: Mutex::new(inner),
                changed: Condvar::new(),
                listener: Arc::new(listener),
            }),
            next_id: AtomicU64::new(1),
        }
    }

    pub fn status(&self) -> Status {
        self.shared.lock().status.clone()
    }

    /// Start the process unless it is running.
    pub fn start(&self) -> Result<(), HostError> {
        let mut inner = self.shared.lock();
        if inner.child.is_some() {
            return Ok(());
        }
        let spawned = Command::new(&self.launch.program)
            .args(&self.launch.args)
            .env_clear()
            .envs(self.launch.env.iter().cloned())
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .stderr(Stdio::piped())
            .spawn();
        let mut child = match spawned {
            Ok(child) => child,
            Err(error) => {
                let status = Status::Failed { reason: format!("it could not start: {error}") };
                inner.status = status.clone();
                drop(inner);
                (self.shared.listener)(Event::Status(status));
                return Err(stopped());
            }
        };
        inner.generation += 1;
        inner.status = Status::Starting;
        let generation = inner.generation;
        let (output, errors) = (child.stdout.take(), child.stderr.take());
        inner.stdin = child.stdin.take().map(|stdin| Arc::new(Mutex::new(stdin)));
        inner.child = Some(child);
        drop(inner);
        (self.shared.listener)(Event::Status(Status::Starting));
        if let Some(output) = output {
            let shared = Arc::clone(&self.shared);
            thread::spawn(move || shared.read_messages(generation, output));
        }
        if let Some(errors) = errors {
            thread::spawn(move || {
                // The backend's log. Always read, or a full pipe would stop the backend.
                let mut errors = BufReader::new(errors);
                let _ = std::io::copy(&mut errors, &mut std::io::stderr());
            });
        }
        Ok(())
    }

    /// Ask the process to end, and end it if it does not.
    pub fn stop(&self) {
        let child = {
            let mut inner = self.shared.lock();
            inner.generation += 1;
            inner.status = Status::Stopped;
            inner.stdin = None; // closes its standard input
            inner.pending.clear();
            self.shared.changed.notify_all();
            inner.child.take()
        };
        if let Some(mut child) = child {
            let deadline = Instant::now() + STOP_TIMEOUT;
            while Instant::now() < deadline {
                if matches!(child.try_wait(), Ok(Some(_))) {
                    return;
                }
                thread::sleep(Duration::from_millis(20));
            }
            let _ = child.kill();
            let _ = child.wait();
        }
    }

    pub fn restart(&self) -> Result<(), HostError> {
        self.stop();
        self.start()
    }

    pub fn new_request_id(&self) -> String {
        format!("h{}", self.next_id.fetch_add(1, Ordering::Relaxed))
    }

    pub fn request(&self, operation: &str, params: Value, timeout: Duration) -> Outcome {
        self.request_as(&self.new_request_id(), operation, params, timeout)
    }

    /// Send a request and wait for its answer. Do not call on the window's thread.
    pub fn request_as(
        &self,
        id: &str,
        operation: &str,
        params: Value,
        timeout: Duration,
    ) -> Outcome {
        let line = protocol::encode_request(id, operation, &params)?;
        let deadline = Instant::now() + self.launch.ready_timeout;
        let mut inner = self.shared.lock();
        while inner.status == Status::Starting {
            let left = deadline.saturating_duration_since(Instant::now());
            if left.is_zero() {
                let generation = inner.generation;
                drop(inner);
                let reason = "it did not start in time".to_string();
                self.shared.end(generation, Status::Failed { reason });
                return Err(stopped());
            }
            inner = match self.shared.changed.wait_timeout(inner, left) {
                Ok((guard, _)) => guard,
                Err(poisoned) => poisoned.into_inner().0,
            };
        }
        let (Status::Ready, Some(stdin)) = (&inner.status, inner.stdin.clone()) else {
            return Err(stopped());
        };
        let (sender, answer) = mpsc::channel();
        inner.pending.insert(id.to_string(), sender);
        drop(inner);
        if self.write(&stdin, &line).is_err() {
            self.shared.lock().pending.remove(id);
            return Err(stopped());
        }
        drop(stdin); // or the backend would not see its input close
        match answer.recv_timeout(timeout) {
            Ok(outcome) => outcome,
            Err(mpsc::RecvTimeoutError::Disconnected) => Err(stopped()),
            Err(mpsc::RecvTimeoutError::Timeout) => {
                self.shared.lock().pending.remove(id);
                self.cancel(id);
                Err(HostError::new("timeout", "The analysis engine did not answer in time"))
            }
        }
    }

    /// Ask for a request to be cancelled. Its own answer still follows.
    pub fn cancel(&self, target: &str) {
        let id = self.new_request_id();
        let params = json!({"target_request_id": target});
        let stdin = self.shared.lock().stdin.clone();
        if let (Some(stdin), Ok(line)) =
            (stdin, protocol::encode_request(&id, "cancel", &params))
        {
            let _ = self.write(&stdin, &line);
        }
    }

    fn write(&self, stdin: &Mutex<ChildStdin>, line: &[u8]) -> std::io::Result<()> {
        let mut stdin = stdin.lock().unwrap_or_else(|poisoned| poisoned.into_inner());
        stdin.write_all(line)?;
        stdin.flush()
    }
}

impl Drop for Backend {
    fn drop(&mut self) {
        self.stop();
    }
}

#[cfg(all(test, unix))]
mod tests {
    use super::*;

    /// A stand-in backend: /bin/sh scripts that read and write protocol lines.
    const READY: &str = r#"echo '{"protocol_version":"1.0","type":"ready"}'; "#;
    const REPLY: &str = r#"id=${line#*\"request_id\":\"}; id=${id%%\"*}; echo "{\"protocol_version\":\"1.0\",\"type\":\"response\",\"request_id\":\"$id\",\"ok\":true,\"result\":{}}"; "#;
    const WAIT: Duration = Duration::from_secs(10);

    struct Fixture {
        backend: Arc<Backend>,
        events: Arc<Mutex<Vec<Event>>>,
    }

    fn fixture(script: &str) -> Fixture {
        let launch = Launch {
            program: "/bin/sh".into(),
            args: vec!["-c".into(), script.into()],
            env: vec![("PATH".into(), "/usr/bin:/bin".into())],
            ready_timeout: Duration::from_millis(1500),
        };
        let events = Arc::new(Mutex::new(Vec::new()));
        let seen = Arc::clone(&events);
        let backend = Backend::new(launch, move |event| seen.lock().unwrap().push(event));
        Fixture { backend: Arc::new(backend), events }
    }

    impl Fixture {
        fn ask(&self) -> Outcome {
            self.backend.request("dataset.list", json!({}), WAIT)
        }

        fn failure(&self) -> String {
            let deadline = Instant::now() + WAIT;
            while Instant::now() < deadline {
                if let Status::Failed { reason } = self.backend.status() {
                    return reason;
                }
                thread::sleep(Duration::from_millis(5));
            }
            panic!("status is {:?}", self.backend.status());
        }
    }

    fn echo() -> String {
        format!("{READY} while read -r line; do {REPLY} done")
    }

    #[test]
    fn it_starts_answers_and_stops() {
        let f = fixture(&echo());
        assert_eq!(f.backend.status(), Status::Stopped);
        assert_eq!(f.ask().unwrap_err().code, "backend_stopped");
        f.backend.start().unwrap();
        assert_eq!(f.ask(), Ok(json!({})));
        f.backend.start().unwrap(); // already running: nothing happens
        assert_eq!(f.backend.status(), Status::Ready);
        let began = Instant::now();
        f.backend.stop();
        assert!(began.elapsed() < Duration::from_secs(2), "closing its input ends it");
        assert_eq!(f.ask().unwrap_err().code, "backend_stopped");
        let events = f.events.lock().unwrap();
        assert_eq!(*events, [Event::Status(Status::Starting), Event::Status(Status::Ready)]);
    }

    #[test]
    fn a_second_ready_changes_nothing() {
        let f = fixture(&format!("{READY}{READY} while read -r line; do {REPLY} done"));
        f.backend.start().unwrap();
        assert_eq!(f.ask(), Ok(json!({}))); // answered after both lines were read
        let events = f.events.lock().unwrap();
        assert_eq!(*events, [Event::Status(Status::Starting), Event::Status(Status::Ready)]);
    }

    #[test]
    fn a_crash_fails_waiting_requests_and_a_restart_works() {
        // Crashes on its first request only: the marker file is the first run's memory.
        let marker = std::env::temp_dir().join(format!("pyr-crash-{}", std::process::id()));
        let _ = std::fs::remove_file(&marker);
        let script = format!(
            "{READY} while read -r line; do if [ ! -e '{m}' ]; then : > '{m}'; exit 3; fi; {REPLY} done",
            m = marker.display()
        );
        let f = fixture(&script);
        f.backend.start().unwrap();
        assert_eq!(f.ask().unwrap_err().code, "backend_stopped");
        assert!(f.failure().contains("ended unexpectedly"));
        f.backend.restart().unwrap();
        assert_eq!(f.ask(), Ok(json!({})));
        assert_eq!(f.backend.status(), Status::Ready);
        std::fs::remove_file(marker).unwrap();
    }

    #[test]
    fn a_message_outside_the_protocol_stops_it() {
        for bad in [
            "echo hello",
            r#"echo '{"protocol_version":"9.9","type":"ready"}'"#,
            r#"echo '{"protocol_version":"1.0","type":"other"}'"#,
        ] {
            let f = fixture(&format!("{READY} {bad}; sleep 30"));
            f.backend.start().unwrap();
            assert!(f.failure().contains("it sent"), "{bad}");
            assert!(f.backend.shared.lock().child.is_none());
        }
    }

    #[test]
    fn an_endless_message_stops_it_without_filling_memory() {
        let f = fixture(&format!("{READY} exec /usr/bin/yes x | /usr/bin/tr -d '\\n'"));
        f.backend.start().unwrap();
        assert!(f.failure().contains("too large"));
    }

    #[test]
    fn it_must_become_ready_in_time() {
        let f = fixture("sleep 30");
        f.backend.start().unwrap();
        assert_eq!(f.ask().unwrap_err().code, "backend_stopped");
        assert!(f.failure().contains("in time"));
    }

    #[test]
    fn a_program_that_is_not_there_is_reported() {
        let f = fixture("");
        let mut launch = f.backend.launch.clone();
        launch.program = "/nowhere/python".into();
        let backend = Backend::new(launch, |_| {});
        assert!(backend.start().is_err());
        assert!(matches!(backend.status(), Status::Failed { .. }));
    }

    #[test]
    fn a_slow_answer_times_out_is_cancelled_and_is_then_ignored() {
        // Answers the first request only after it has read the cancel message.
        let script = format!(
            "{READY} read -r line; read -r cancel; case \"$cancel\" in *cancel*) {REPLY} ;; esac; while read -r line; do {REPLY} done"
        );
        let f = fixture(&script);
        f.backend.start().unwrap();
        let slow = f.backend.request("dataset.list", json!({}), Duration::from_millis(200));
        assert_eq!(slow.unwrap_err().code, "timeout");
        assert_eq!(f.ask(), Ok(json!({})));
        assert!(f.backend.shared.lock().pending.is_empty());
    }

    #[test]
    fn answers_reach_the_request_they_belong_to() {
        // Reads two requests and answers them in the opposite order, each with its own ID.
        let reply = REPLY.replace(r#"\"result\":{}"#, r#"\"result\":{\"id\":\"$id\"}"#);
        let script = format!(
            "{READY} read -r first; read -r second; line=$second; {reply} line=$first; {reply} sleep 5"
        );
        let f = fixture(&script);
        f.backend.start().unwrap();
        let other = Arc::clone(&f.backend);
        let a = thread::spawn(move || other.request_as("a", "dataset.list", json!({}), WAIT));
        let b = f.backend.request_as("b", "dataset.list", json!({}), WAIT);
        assert_eq!(a.join().unwrap(), Ok(json!({"id": "a"})));
        assert_eq!(b, Ok(json!({"id": "b"})));
        assert!(f.backend.shared.lock().pending.is_empty());
    }

    #[test]
    fn it_sees_only_the_listed_environment() {
        let script = format!(
            "{READY} read -r line; id=h1; n=$(/usr/bin/env | /usr/bin/grep -c -E '^(CARGO|USER|SHELL)'); echo \"{{\\\"protocol_version\\\":\\\"1.0\\\",\\\"type\\\":\\\"response\\\",\\\"request_id\\\":\\\"h1\\\",\\\"ok\\\":true,\\\"result\\\":{{\\\"n\\\":$n}}}}\"; sleep 5"
        );
        let f = fixture(&script);
        f.backend.start().unwrap();
        assert_eq!(f.ask(), Ok(json!({"n": 0})));
    }

    /// The real Python backend, when this checkout has its environment.
    #[test]
    fn the_real_backend_answers() {
        let python = PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../../../.venv/bin/python");
        if !python.exists() {
            eprintln!("NOT RUN: no Python environment at {}", python.display());
            return;
        }
        let folder = std::env::temp_dir();
        let launch = Launch {
            program: python,
            args: ["-I", "-m", "pyr_stateplot.interfaces.jsonl", "--preview-dir"]
                .iter()
                .map(OsString::from)
                .chain([folder.into_os_string()])
                .collect(),
            env: bounded_environment(),
            ready_timeout: Duration::from_secs(60),
        };
        let backend = Backend::new(launch, |_| {});
        backend.start().unwrap();
        let info = backend.request("backend.info", json!({}), Duration::from_secs(60)).unwrap();
        assert_eq!(info["protocol_version"], "1.0");
        let error = backend.request("dataset.list", json!({}), WAIT).unwrap_err();
        assert_eq!(error.code, "project_closed");
        let error = backend
            .request("dataset.rows", json!({"dataset_version_id": "x", "start": 0, "count": 1}), WAIT)
            .unwrap_err();
        assert_eq!(error.code, "invalid_params");
    }
}
