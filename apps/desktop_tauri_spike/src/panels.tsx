import { useEffect, useState } from "react";
import {
  api,
  asError,
  type Dataset,
  type Graph,
  type GraphType,
  type HostError,
  type Run,
} from "./api";

const GRAPH_NAMES: Record<GraphType, string> = {
  strip: "Individual values",
  box: "Box plot",
  mean_ci: "Mean with confidence interval",
};

export function ErrorText({ error }: { error: HostError }) {
  return (
    <p className="error" role="alert">
      <strong>{error.message}</strong>
      {error.user_action ? ` ${error.user_action}` : ""}
    </p>
  );
}

export function RunPanel({ run }: { run: Run }) {
  return (
    <section className="page">
      <h2>{run.name}</h2>
      <p>
        Revision {run.revision} · <strong>{run.status.replaceAll("_", " ")}</strong> · scientific
        review: <strong>{run.review_status.replaceAll("_", " ")}</strong> (a completed run is not a
        reviewed result) · {run.engine}
      </p>
      {run.message && <p className="error">{run.message}</p>}
      {run.warnings.map((warning) => (
        <p key={warning}>Warning from R: {warning}</p>
      ))}
      {run.tables.map((table) => (
        <div key={table.title}>
          <h3>{table.title}</h3>
          <table>
            <thead>
              <tr>
                {table.headers.map((header) => (
                  <th key={header}>{header}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {table.rows.map((row, r) => (
                <tr key={r}>
                  {row.map((text, c) => (
                    <td key={c}>{text}</td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ))}
    </section>
  );
}

/** What to draw: a stored result, or two columns of a dataset. */
export type GraphSource = { run: Run } | { dataset: Dataset };

export function GraphPanel({ source }: { source: GraphSource }) {
  const fromRun = "run" in source;
  const types: GraphType[] = fromRun ? ["strip", "box", "mean_ci"] : ["strip", "box"];
  const columns = fromRun ? [] : source.dataset.columns;
  const values = columns.filter((c) => c.type === "int64" || c.type === "float64");
  const pick = (role: string) => columns.find((c) => c.role === role)?.column_id;
  const [type, setType] = useState<GraphType>(fromRun ? "mean_ci" : "strip");
  const [x, setX] = useState(
    pick("group") ?? columns.find((c) => c.type === "string")?.column_id ?? "",
  );
  const [y, setY] = useState(pick("outcome") ?? values[0]?.column_id ?? "");
  const [graph, setGraph] = useState<Graph | null>(null);
  const [url, setUrl] = useState<string | null>(null);
  const [error, setError] = useState<HostError | null>(null);
  const [busy, setBusy] = useState(false);
  const key = fromRun
    ? `${source.run.analysis_id}/${source.run.revision}`
    : source.dataset.dataset_version_id;

  useEffect(() => {
    let current = true;
    let made: string | null = null;
    setBusy(true);
    setError(null);
    const draw = async () => {
      const answer =
        "run" in source
          ? await api.graphFromRun(source.run.analysis_id, source.run.revision, type)
          : await api.graphFromData(source.dataset.dataset_version_id, x, y, type);
      const bytes = answer.image && current ? await api.image(answer.image) : null;
      if (!current) return;
      made = bytes && URL.createObjectURL(new Blob([bytes], { type: "image/png" }));
      setGraph(answer);
      setUrl(made);
    };
    draw()
      .catch((problem) => current && setError(asError(problem)))
      .finally(() => current && setBusy(false));
    return () => {
      current = false;
      if (made) URL.revokeObjectURL(made);
    };
    // `key` stands for `source`
  }, [key, type, x, y]);

  return (
    <section className="page">
      <div className="toolbar">
        <label>
          Graph{" "}
          <select value={type} onChange={(e) => setType(e.target.value as GraphType)}>
            {types.map((t) => (
              <option value={t} key={t}>
                {GRAPH_NAMES[t]}
              </option>
            ))}
          </select>
        </label>
        {!fromRun && (
          <>
            <label>
              Groups{" "}
              <select value={x} onChange={(e) => setX(e.target.value)}>
                {columns.map((c) => (
                  <option value={c.column_id} key={c.column_id}>
                    {c.name}
                  </option>
                ))}
              </select>
            </label>
            <label>
              Values{" "}
              <select value={y} onChange={(e) => setY(e.target.value)}>
                {values.map((c) => (
                  <option value={c.column_id} key={c.column_id}>
                    {c.name}
                  </option>
                ))}
              </select>
            </label>
          </>
        )}
        <span role="status">{busy ? "Drawing…" : ""}</span>
      </div>
      {error && <ErrorText error={error} />}
      {graph?.issues.map((issue) => (
        <p className="error" key={issue.message}>
          {issue.message} {issue.user_action}
        </p>
      ))}
      {url && (
        <img
          className="graph"
          src={url}
          srcSet={`${url} ${devicePixelRatio}x`}
          alt={graph?.legend || "Graph preview"}
        />
      )}
      {graph && <p className="legend">{graph.legend}</p>}
    </section>
  );
}
