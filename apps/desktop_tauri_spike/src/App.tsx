import { useCallback, useEffect, useState } from "react";
import {
  api,
  asError,
  type Dataset,
  type Experiment,
  type HostError,
  type Progress,
  type Project,
  type Run,
  type RunSummary,
  type Status,
} from "./api";
import { DataGrid } from "./DataGrid";
import { ErrorText, GraphPanel, RunPanel, type GraphSource } from "./panels";

type Tab = "data" | "analysis" | "graph";

export function App() {
  const [status, setStatus] = useState<Status>({ state: "starting" });
  const [environment, setEnvironment] = useState("Checking R…");
  const [project, setProject] = useState<Project | null>(null);
  const [datasets, setDatasets] = useState<Dataset[]>([]);
  const [experiments, setExperiments] = useState<Experiment[]>([]);
  const [runs, setRuns] = useState<RunSummary[]>([]);
  const [dataset, setDataset] = useState<Dataset | null>(null);
  const [run, setRun] = useState<Run | null>(null);
  const [source, setSource] = useState<GraphSource | null>(null);
  const [tab, setTab] = useState<Tab>("data");
  const [model, setModel] = useState("welch");
  const [running, setRunning] = useState(false);
  const [progress, setProgress] = useState<Progress | null>(null);
  const [error, setError] = useState<HostError | null>(null);

  const attempt = useCallback(async (work: () => Promise<void>) => {
    setError(null);
    try {
      await work();
    } catch (problem) {
      setError(asError(problem));
    }
  }, []);

  const show = useCallback(async (opened: Project | null) => {
    if (!opened) return;
    const [foundData, foundExperiments, foundRuns] = await Promise.all([
      api.datasets(),
      api.experiments(),
      api.runs(),
    ]);
    setProject(opened);
    setDatasets(foundData);
    setExperiments(foundExperiments);
    setRuns(foundRuns);
    setDataset(foundData[0] ?? null);
    setRun(null);
    setSource(null);
    setTab("data");
  }, []);

  const checkEnvironment = useCallback(() => {
    setEnvironment("Checking R…");
    api.info().then(
      (info) => setEnvironment(info.r_message),
      (problem) => setEnvironment(asError(problem).message),
    );
  }, []);

  useEffect(() => {
    const stops = [api.onStatus(setStatus), api.onProgress(setProgress)];
    // Listening starts late, so also ask for the state as it is now.
    void api.status().then(setStatus);
    void attempt(async () => show(await api.reopen()));
    checkEnvironment();
    return () => stops.forEach((stop) => void stop.then((call) => call()));
  }, [attempt, show, checkEnvironment]);

  const restart = () =>
    attempt(async () => {
      await api.restart();
      checkEnvironment(); // an answer lost in the crash would otherwise stay on the screen
      await show(await api.reopen());
    });

  const startRun = (experiment: Experiment, datasetVersionId: string) =>
    attempt(async () => {
      setRunning(true);
      setProgress({ label: "Starting", fraction: 0 });
      try {
        const done = await api.run(experiment.experiment_id, datasetVersionId, model);
        setRun(done);
        setTab("analysis");
        setRuns(await api.runs());
      } finally {
        setRunning(false);
      }
    });

  const openRun = (chosen: RunSummary) =>
    attempt(async () => {
      setRun(await api.getRun(chosen.analysis_id, chosen.revision));
      setTab("analysis");
    });

  const openGraph = (from: GraphSource) => {
    setSource(from);
    setTab("graph");
  };

  const failed = status.state === "failed" || status.state === "stopped";
  return (
    <div className="app">
      <aside>
        <button
          className="primary"
          id="open-project"
          disabled={running || failed}
          onClick={() => attempt(async () => show(await api.choose()))}
        >
          Open Project…
        </button>
        {project && (
          <>
            <h1 id="project-name">{project.name}</h1>
            <p className="path">{project.path}</p>
            <h2>Datasets</h2>
            <ul>
              {datasets.map((d) => (
                <li key={d.dataset_version_id}>
                  <button
                    className={d === dataset && tab === "data" ? "item chosen" : "item"}
                    onClick={() => {
                      setDataset(d);
                      setTab("data");
                    }}
                  >
                    {d.name}
                    <small>
                      {d.row_count.toLocaleString()} rows × {d.columns.length} columns
                    </small>
                  </button>
                </li>
              ))}
            </ul>
            <h2>Experiments</h2>
            {experiments.length > 0 && (
              <label className="choice">
                Test{" "}
                <select
                  id="model"
                  value={model}
                  disabled={running}
                  onChange={(e) => setModel(e.target.value)}
                >
                  <option value="welch">Welch’s F, Games–Howell</option>
                  <option value="equal">Classical F, Tukey HSD</option>
                </select>
              </label>
            )}
            <ul>
              {experiments.map((experiment) => (
                <li key={experiment.experiment_id}>
                  <span className="item">
                    {experiment.name}
                    <small>
                      {experiment.units} units ({experiment.unit_type});{" "}
                      {experiment.factors.map((f) => f.levels.join(", ")).join("; ")}
                    </small>
                  </span>
                  {experiment.mappings.map((m) => (
                    <button
                      className="run"
                      key={m.dataset_version_id}
                      disabled={running || m.validation === null || m.validation === "invalid"}
                      title={`Design check: ${m.validation ?? "not validated"}`}
                      onClick={() => startRun(experiment, m.dataset_version_id)}
                    >
                      Run One-way ANOVA
                    </button>
                  ))}
                </li>
              ))}
            </ul>
            {running && (
              <p role="status">
                {progress?.label}… <button onClick={() => attempt(api.stop)}>Stop</button>
              </p>
            )}
            <h2>Analyses</h2>
            <ul>
              {runs.map((r) => (
                <li key={`${r.analysis_id}/${r.revision}`}>
                  <button
                    className={
                      run?.analysis_id === r.analysis_id && run.revision === r.revision
                        ? "item chosen"
                        : "item"
                    }
                    onClick={() => openRun(r)}
                  >
                    {r.name}
                    <small>
                      revision {r.revision} · {r.status.replaceAll("_", " ")}
                    </small>
                  </button>
                </li>
              ))}
            </ul>
          </>
        )}
      </aside>
      <main>
        {failed && (
          <p className="error" role="alert">
            <strong>The analysis engine stopped</strong>
            {status.state === "failed" ? `: ${status.reason}. ` : ". "}
            <button onClick={restart}>Restart</button>
          </p>
        )}
        {error && !failed && <ErrorText error={error} />}
        {project && (
          <nav role="tablist">
            <button role="tab" aria-selected={tab === "data"} onClick={() => setTab("data")}>
              Data
            </button>
            <button
              role="tab"
              aria-selected={tab === "analysis"}
              disabled={!run}
              onClick={() => setTab("analysis")}
            >
              Analysis
            </button>
            <button
              role="tab"
              aria-selected={tab === "graph"}
              disabled={!source}
              onClick={() => setTab("graph")}
            >
              Graph
            </button>
            <span className="spacer" />
            {tab === "data" && dataset && (
              <button id="graph-data" onClick={() => openGraph({ dataset })}>
                Graph These Data
              </button>
            )}
            {tab === "analysis" && run?.has_result && (
              <button id="graph-run" onClick={() => openGraph({ run })}>
                Graph This Result
              </button>
            )}
          </nav>
        )}
        {!project && !failed && <p className="hint">Open a project to begin.</p>}
        {project && tab === "data" && dataset && <DataGrid dataset={dataset} onError={setError} />}
        {tab === "analysis" && run && <RunPanel run={run} />}
        {tab === "graph" && source && (
          <GraphPanel
            source={source}
            key={"run" in source ? source.run.analysis_id : source.dataset.dataset_version_id}
          />
        )}
        <footer>
          {status.state === "ready" ? environment : status.state === "starting" ? "Starting…" : ""}
        </footer>
      </main>
    </div>
  );
}
