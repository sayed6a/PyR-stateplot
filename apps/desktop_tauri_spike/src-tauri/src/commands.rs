//! The commands the window may call. Each one checks its arguments and sends one fixed
//! operation; there is no general "send anything" command. The window never supplies a
//! path: folders come from the system's own dialog or the command line.

use std::path::PathBuf;
use std::sync::{Arc, Mutex, MutexGuard};
use std::time::Duration;

use serde_json::{Value, json};
use tauri::ipc::Response;
use tauri::{AppHandle, State};
use tauri_plugin_dialog::DialogExt;

use crate::backend::{Backend, Status};
use crate::preview::PreviewFolder;
use crate::protocol::{HostError, MAX_ROWS, Outcome, check_record_id};

const ORDINARY: Duration = Duration::from_secs(60);
const LONG: Duration = Duration::from_secs(600);

pub struct AppState {
    pub backend: Arc<Backend>,
    pub preview: PreviewFolder,
    /// The project to open again after a restart.
    pub project: Mutex<Option<PathBuf>>,
    /// The request ID of the running analysis.
    pub analysis: Mutex<Option<String>>,
}

type Shared<'a> = State<'a, AppState>;

fn lock<T>(mutex: &Mutex<T>) -> MutexGuard<'_, T> {
    mutex.lock().unwrap_or_else(|poisoned| poisoned.into_inner())
}

/// Run something that waits, away from the window's thread.
async fn waiting<T: Send + 'static>(
    work: impl FnOnce() -> Result<T, HostError> + Send + 'static,
) -> Result<T, HostError> {
    match tauri::async_runtime::spawn_blocking(work).await {
        Ok(result) => result,
        Err(_) => Err(HostError::new("internal_error", "Something unexpected went wrong")),
    }
}

async fn ask(state: &AppState, operation: &'static str, params: Value, limit: Duration) -> Outcome {
    let backend = Arc::clone(&state.backend);
    waiting(move || backend.request(operation, params, limit)).await
}

async fn open_folder(state: &AppState, folder: PathBuf) -> Outcome {
    let path = folder
        .to_str()
        .ok_or_else(|| HostError::invalid("The folder's name cannot be used"))?
        .to_string();
    let opened = ask(state, "project.open", json!({ "path": path }), ORDINARY).await?;
    *lock(&state.project) = Some(folder);
    Ok(opened)
}

#[tauri::command]
pub fn backend_status(state: Shared<'_>) -> Status {
    state.backend.status()
}

#[tauri::command]
pub async fn backend_info(state: Shared<'_>) -> Outcome {
    ask(&state, "backend.info", json!({}), ORDINARY).await
}

#[tauri::command]
pub async fn restart_backend(state: Shared<'_>) -> Result<(), HostError> {
    let backend = Arc::clone(&state.backend);
    waiting(move || backend.restart()).await
}

/// Let the user choose a project folder. Nothing is returned when they cancel.
#[tauri::command]
pub async fn choose_project(
    app: AppHandle,
    state: Shared<'_>,
) -> Result<Option<Value>, HostError> {
    let chosen = waiting(move || {
        Ok(app.dialog().file().set_title("Open project folder").blocking_pick_folder())
    })
    .await?;
    let Some(folder) = chosen.and_then(|chosen| chosen.into_path().ok()) else {
        return Ok(None);
    };
    open_folder(&state, folder).await.map(Some)
}

/// Open the project named on the command line, or the one open before a restart.
#[tauri::command]
pub async fn reopen_project(state: Shared<'_>) -> Result<Option<Value>, HostError> {
    let folder = lock(&state.project).clone();
    match folder {
        Some(folder) => open_folder(&state, folder).await.map(Some),
        None => Ok(None),
    }
}

#[tauri::command]
pub async fn close_project(state: Shared<'_>) -> Result<(), HostError> {
    ask(&state, "project.close", json!({}), ORDINARY).await?;
    *lock(&state.project) = None;
    Ok(())
}

#[tauri::command]
pub async fn list_datasets(state: Shared<'_>) -> Outcome {
    ask(&state, "dataset.list", json!({}), ORDINARY).await
}

#[tauri::command]
pub async fn read_rows(
    state: Shared<'_>,
    dataset_version_id: String,
    start: u64,
    count: u32,
) -> Outcome {
    check_record_id(&dataset_version_id)?;
    if count == 0 || count > MAX_ROWS {
        return Err(HostError::invalid("Too many rows"));
    }
    let params =
        json!({"dataset_version_id": dataset_version_id, "start": start, "count": count});
    ask(&state, "dataset.rows", params, ORDINARY).await
}

#[tauri::command]
pub async fn list_experiments(state: Shared<'_>) -> Outcome {
    ask(&state, "experiment.list", json!({}), ORDINARY).await
}

#[tauri::command]
pub async fn run_analysis(
    state: Shared<'_>,
    experiment_id: String,
    dataset_version_id: String,
    variance_model: String,
) -> Outcome {
    check_record_id(&experiment_id)?;
    check_record_id(&dataset_version_id)?;
    if !["welch", "equal"].contains(&variance_model.as_str()) {
        return Err(HostError::invalid("Unknown test"));
    }
    let backend = Arc::clone(&state.backend);
    let id = backend.new_request_id();
    {
        let mut running = lock(&state.analysis);
        if running.is_some() {
            return Err(HostError::new("busy", "An analysis is already running"));
        }
        *running = Some(id.clone());
    }
    let params = json!({
        "experiment_id": experiment_id,
        "dataset_version_id": dataset_version_id,
        "variance_model": variance_model,
    });
    let outcome =
        waiting(move || backend.request_as(&id, "analysis.run", params, LONG)).await;
    *lock(&state.analysis) = None;
    outcome
}

#[tauri::command]
pub async fn stop_analysis(state: Shared<'_>) -> Result<(), HostError> {
    let running = lock(&state.analysis).clone();
    let backend = Arc::clone(&state.backend);
    waiting(move || {
        if let Some(id) = running {
            backend.cancel(&id);
        }
        Ok(())
    })
    .await
}

#[tauri::command]
pub async fn list_analyses(state: Shared<'_>) -> Outcome {
    ask(&state, "analysis.list", json!({}), ORDINARY).await
}

#[tauri::command]
pub async fn get_analysis(state: Shared<'_>, analysis_id: String, revision: u32) -> Outcome {
    check_record_id(&analysis_id)?;
    let params = json!({"analysis_id": analysis_id, "revision": revision});
    ask(&state, "analysis.get", params, ORDINARY).await
}

fn check_graph(graph_type: &str, dpi: u32) -> Result<(), HostError> {
    if ["strip", "box", "mean_ci"].contains(&graph_type) && (72..=600).contains(&dpi) {
        Ok(())
    } else {
        Err(HostError::invalid("Unknown kind of graph"))
    }
}

#[tauri::command]
pub async fn graph_from_analysis(
    state: Shared<'_>,
    analysis_id: String,
    revision: u32,
    graph_type: String,
    dpi: u32,
) -> Outcome {
    check_record_id(&analysis_id)?;
    check_graph(&graph_type, dpi)?;
    let params =
        json!({"analysis_id": analysis_id, "revision": revision, "graph_type": graph_type, "dpi": dpi});
    ask(&state, "graph.from_analysis", params, LONG).await
}

#[tauri::command]
pub async fn graph_from_dataset(
    state: Shared<'_>,
    dataset_version_id: String,
    x_column_id: String,
    y_column_id: String,
    graph_type: String,
    dpi: u32,
) -> Outcome {
    for id in [&dataset_version_id, &x_column_id, &y_column_id] {
        check_record_id(id)?;
    }
    check_graph(&graph_type, dpi)?;
    let params = json!({
        "dataset_version_id": dataset_version_id,
        "x_column_id": x_column_id,
        "y_column_id": y_column_id,
        "graph_type": graph_type,
        "dpi": dpi,
    });
    ask(&state, "graph.from_dataset", params, LONG).await
}

#[tauri::command]
pub fn preview_image(state: Shared<'_>, name: String) -> Result<Response, HostError> {
    state.preview.take(&name).map(Response::new)
}
