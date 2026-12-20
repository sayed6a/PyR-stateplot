import { useEffect, useLayoutEffect, useReducer, useRef, useState } from "react";
import { api, asError, type Dataset, type HostError } from "./api";
import { BLOCK_SIZE, BlockCache, ROW_HEIGHT, contentHeight, visibleWindow } from "./grid";

const NUMBERS = new Set(["int64", "float64"]);
const COLUMN_WIDTH = 140;
const NUMBER_WIDTH = 80;

export function DataGrid({ dataset, onError }: { dataset: Dataset; onError: (e: HostError) => void }) {
  const scroller = useRef<HTMLDivElement>(null);
  const [scrollTop, setScrollTop] = useState(0);
  const [height, setHeight] = useState(0);
  const [, redraw] = useReducer((n: number) => n + 1, 0);
  const [cache, setCache] = useState<BlockCache | null>(null);

  useEffect(() => {
    const id = dataset.dataset_version_id;
    let current = true;
    setCache(
      new BlockCache(
        (start) => api.rows(id, start, BLOCK_SIZE),
        () => current && redraw(),
        (error) => current && onError(asError(error)),
      ),
    );
    if (scroller.current) scroller.current.scrollTop = 0;
    setScrollTop(0);
    return () => {
      current = false;
    };
  }, [dataset.dataset_version_id, onError]);

  useLayoutEffect(() => {
    const element = scroller.current;
    if (!element) return;
    const observer = new ResizeObserver(() => setHeight(element.clientHeight));
    observer.observe(element);
    setHeight(element.clientHeight);
    return () => observer.disconnect();
  }, []);

  const total = dataset.row_count;
  const view = visibleWindow(scrollTop, Math.max(0, height - ROW_HEIGHT), total);
  useEffect(() => {
    if (cache && view.count > 0) cache.need(view.first, view.count);
  }, [cache, view.first, view.count]);

  const width = NUMBER_WIDTH + dataset.columns.length * COLUMN_WIDTH;
  const rows = [];
  for (let index = view.first; index < view.first + view.count; index++) {
    const values = cache?.row(index);
    rows.push(
      <div
        className={index % 2 ? "row odd" : "row"}
        role="row"
        aria-rowindex={index + 2}
        data-row={index}
        data-loaded={values !== undefined}
        key={index}
      >
        <div className="cell number" role="rowheader">
          {index + 1}
        </div>
        {dataset.columns.map((column, c) => {
          const value = values?.[c];
          const classes = ["cell"];
          if (NUMBERS.has(column.type)) classes.push("right");
          if (value === null) classes.push("missing");
          return (
            <div
              className={classes.join(" ")}
              role="gridcell"
              key={column.column_id}
              title={value === null ? "Missing value" : undefined}
            >
              {value === null ? "NA" : (value ?? "…")}
            </div>
          );
        })}
      </div>,
    );
  }

  return (
    <div
      className="grid"
      role="grid"
      aria-label={dataset.name}
      aria-rowcount={total + 1}
      aria-colcount={dataset.columns.length + 1}
      tabIndex={0}
      ref={scroller}
      onScroll={(event) => setScrollTop(event.currentTarget.scrollTop)}
    >
      <div className="header row" role="row" style={{ width }}>
        <div className="cell number" role="columnheader" />
        {dataset.columns.map((column) => (
          <div
            className={NUMBERS.has(column.type) ? "cell right" : "cell"}
            role="columnheader"
            title={`${column.name}: ${column.type}`}
            key={column.column_id}
          >
            {column.name}
            {column.unit ? ` (${column.unit})` : ""}
          </div>
        ))}
      </div>
      <div className="rows" style={{ height: contentHeight(total), width }}>
        <div className="shown" style={{ transform: `translateY(${view.top}px)` }}>
          {rows}
        </div>
      </div>
    </div>
  );
}
