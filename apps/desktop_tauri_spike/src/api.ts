// The only calls the window makes. Each one is a named command of the Rust host.
import { invoke } from "@tauri-apps/api/core";
import { listen } from "@tauri-apps/api/event";
import type { Row } from "./grid";

export interface HostError {
  code: string;
  message: string;
  user_action: string | null;
}

export interface Project {
  project_id: string;
  name: string;
  path: string;
}

export interface Column {
  column_id: string;
  name: string;
  type: string;
  role: string | null;
  unit: string | null;
}

export interface Dataset {
  dataset_version_id: string;
  name: string;
  version: number;
  row_count: number;
  sha256: string;
  source_name: string | null;
  columns: Column[];
}

export interface Experiment {
  experiment_id: string;
  name: string;
  unit_type: string;
  units: number;
  factors: { name: string; levels: string[]; reference_level: string | null }[];
  mappings: { dataset_version_id: string; validation: string | null }[];
}

export interface RunSummary {
  analysis_id: string;
  revision: number;
  name: string;
  created_at: string;
  status: string;
  message: string | null;
  review_status: string;
  has_result: boolean;
}

export interface Run extends RunSummary {
  engine: string;
  warnings: string[];
  tables: { title: string; headers: string[]; rows: string[][] }[];
}

export interface Graph {
  image: string | null;
  legend: string;
  notes: string[];
  issues: { severity: string; message: string; user_action: string | null }[];
}

export type GraphType = "strip" | "box" | "mean_ci";
export type Status =
  | { state: "stopped" | "starting" | "ready" }
  | { state: "failed"; reason: string };
export interface Progress {
  label: string;
  fraction: number | null;
}

export function asError(error: unknown): HostError {
  if (typeof error === "object" && error !== null && "code" in error && "message" in error) {
    return error as HostError;
  }
  return { code: "internal_error", message: String(error), user_action: null };
}

/** Sharp on high-density screens, like the Qt preview. */
const previewDpi = () => Math.round(144 * Math.min(4, Math.max(1, devicePixelRatio)));

export const api = {
  status: () => invoke<Status>("backend_status"),
  info: () => invoke<{ app_version: string; r_ready: boolean; r_message: string }>("backend_info"),
  restart: () => invoke<void>("restart_backend"),
  choose: () => invoke<Project | null>("choose_project"),
  reopen: () => invoke<Project | null>("reopen_project"),
  close: () => invoke<void>("close_project"),
  datasets: () => invoke<{ datasets: Dataset[] }>("list_datasets").then((r) => r.datasets),
  rows: (datasetVersionId: string, start: number, count: number) =>
    invoke<{ rows: Row[] }>("read_rows", { datasetVersionId, start, count }).then((r) => r.rows),
  experiments: () =>
    invoke<{ experiments: Experiment[] }>("list_experiments").then((r) => r.experiments),
  run: (experimentId: string, datasetVersionId: string, varianceModel: string) =>
    invoke<{ run: Run }>("run_analysis", { experimentId, datasetVersionId, varianceModel }).then(
      (r) => r.run,
    ),
  stop: () => invoke<void>("stop_analysis"),
  runs: () => invoke<{ runs: RunSummary[] }>("list_analyses").then((r) => r.runs),
  getRun: (analysisId: string, revision: number) =>
    invoke<{ run: Run }>("get_analysis", { analysisId, revision }).then((r) => r.run),
  graphFromRun: (analysisId: string, revision: number, graphType: GraphType) =>
    invoke<Graph>("graph_from_analysis", { analysisId, revision, graphType, dpi: previewDpi() }),
  graphFromData: (
    datasetVersionId: string,
    xColumnId: string,
    yColumnId: string,
    graphType: GraphType,
  ) =>
    invoke<Graph>("graph_from_dataset", {
      datasetVersionId,
      xColumnId,
      yColumnId,
      graphType,
      dpi: previewDpi(),
    }),
  image: (name: string) => invoke<ArrayBuffer>("preview_image", { name }),
  onStatus: (handler: (status: Status) => void) =>
    listen<Status>("backend-status", (event) => handler(event.payload)),
  onProgress: (handler: (progress: Progress) => void) =>
    listen<Progress>("backend-progress", (event) => handler(event.payload)),
};
