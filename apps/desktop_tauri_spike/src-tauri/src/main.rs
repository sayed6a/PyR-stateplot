//! P7 comparison spike: a thin Tauri shell over the PyR stateplot Python core (ADR-014).

#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

mod backend;
#[cfg(feature = "benchmark")]
mod benchmark;
mod commands;
mod preview;
mod protocol;

use std::ffi::OsString;
use std::path::PathBuf;
use std::sync::{Arc, Mutex, OnceLock};
use std::time::Duration;

use serde_json::json;
use tauri::{AppHandle, Emitter, Manager, RunEvent};

use backend::{Backend, Event, Launch};
use commands::AppState;
use preview::PreviewFolder;

/// Development mode runs the checkout's own Python. A packaged application would carry its
/// own (see the README); that is not part of this spike.
fn development_python() -> PathBuf {
    PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../../../.venv/bin/python")
}

/// `--project FOLDER` opens a project at start-up.
fn project_argument() -> Option<PathBuf> {
    let mut args = std::env::args_os().skip(1);
    while let Some(arg) = args.next() {
        if arg == "--project" {
            return args.next().map(PathBuf::from).filter(|path| path.is_absolute());
        }
    }
    None
}

fn forward(app: &AppHandle, event: Event) {
    let sent = match event {
        Event::Status(status) => app.emit_to("main", "backend-status", status),
        Event::Progress { request_id: _, label, fraction } => {
            app.emit_to("main", "backend-progress", json!({"label": label, "fraction": fraction}))
        }
    };
    if let Err(error) = sent {
        eprintln!("the window could not be told: {error}");
    }
}

fn main() {
    let preview = match PreviewFolder::create() {
        Ok(folder) => folder,
        Err(error) => {
            eprintln!("no temporary folder could be made: {error}");
            std::process::exit(1);
        }
    };
    let args = ["-I", "-m", "pyr_stateplot.interfaces.jsonl", "--preview-dir"]
        .iter()
        .map(OsString::from)
        .chain([preview.path().as_os_str().to_owned()])
        .collect();
    let launch = Launch {
        program: development_python(),
        args,
        env: backend::bounded_environment(),
        ready_timeout: Duration::from_secs(60),
    };
    let app_handle: Arc<OnceLock<AppHandle>> = Arc::default();
    let listener_handle = Arc::clone(&app_handle);
    let backend = Arc::new(Backend::new(launch, move |event| {
        if let Some(app) = listener_handle.get() {
            forward(app, event);
        }
    }));
    let _ = backend.start(); // a failure is shown in the window

    let builder = tauri::Builder::default()
        .plugin(tauri_plugin_dialog::init())
        .manage(AppState {
            backend: Arc::clone(&backend),
            preview,
            project: Mutex::new(project_argument()),
            analysis: Mutex::new(None),
        })
        .setup(move |app| {
            let _ = app_handle.set(app.handle().clone());
            Ok(())
        });

    macro_rules! with_commands {
        ($($extra:path),*) => {
            builder.invoke_handler(tauri::generate_handler![
                commands::backend_status,
                commands::backend_info,
                commands::restart_backend,
                commands::choose_project,
                commands::reopen_project,
                commands::close_project,
                commands::list_datasets,
                commands::read_rows,
                commands::list_experiments,
                commands::run_analysis,
                commands::stop_analysis,
                commands::list_analyses,
                commands::get_analysis,
                commands::graph_from_analysis,
                commands::graph_from_dataset,
                commands::preview_image,
                $($extra),*
            ])
        };
    }
    #[cfg(not(feature = "benchmark"))]
    let builder = with_commands!();
    #[cfg(feature = "benchmark")]
    let builder = with_commands!(
        benchmark::bench_scenario,
        benchmark::bench_mark,
        benchmark::bench_snapshot,
        benchmark::bench_exit
    );

    let app = match builder.build(tauri::generate_context!()) {
        Ok(app) => app,
        Err(error) => {
            eprintln!("the window could not be made: {error}");
            std::process::exit(1);
        }
    };
    app.run(move |app, event| {
        if let RunEvent::Exit = event {
            let state = app.state::<AppState>();
            state.backend.stop();
            let _ = std::fs::remove_dir_all(state.preview.path()); // exit skips destructors
        }
    });
}
