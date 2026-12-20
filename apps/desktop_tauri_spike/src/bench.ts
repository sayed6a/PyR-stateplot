// Drives the real window and reports timings (benchmark builds only).
//
// Timings ending in "_ms" that say "laid out" stop when the new content is in the page and
// laid out. Those that say "frame" stop at the next display refresh, so they include up to
// one refresh of waiting.
import { invoke } from "@tauri-apps/api/core";
import { BLOCK_SIZE, ROW_HEIGHT } from "./grid";
import { api } from "./api";

const mark = (name: string, value: unknown = null) => invoke("bench_mark", { name, value });
const frame = () =>
  new Promise<void>((resolve) => requestAnimationFrame(() => setTimeout(resolve, 0)));
const pause = (ms: number) => new Promise<void>((resolve) => setTimeout(resolve, ms));
const find = <T extends Element>(selector: string) => document.querySelector<T>(selector);

/** Wait until `test` gives something, looking after every change of the page. */
function until<T>(test: () => T | null | undefined | false, what: string): Promise<T> {
  return new Promise((resolve, reject) => {
    const now = test();
    if (now) return resolve(now);
    const observer = new MutationObserver(() => {
      const found = test();
      if (!found) return;
      observer.disconnect();
      clearTimeout(timer);
      resolve(found);
    });
    observer.observe(document, {
      subtree: true,
      childList: true,
      attributes: true,
      characterData: true,
    });
    const timer = setTimeout(() => {
      observer.disconnect();
      reject(new Error(`timed out waiting for ${what}`));
    }, 60_000);
  });
}

async function snapshot(name: string) {
  await frame();
  await invoke("bench_snapshot", { name });
  await pause(400);
}

const button = (text: string) =>
  [...document.querySelectorAll("button")].find((b) => b.textContent?.startsWith(text));

async function startup() {
  await frame();
  await mark("window_interactive");
  await until(() => find("footer")?.textContent?.includes("R 4"), "R");
  await mark("environment_shown");
}

async function grid() {
  const began = performance.now();
  await until(() => find('[data-row="0"][data-loaded="true"]'), "the first rows");
  await frame();
  await mark("first_rows", performance.now() - began);
  const scroller = find<HTMLElement>(".grid")!;
  const total = Number(scroller.getAttribute("aria-rowcount")) - 1;
  let seed = 7;
  const random = () => (seed = (seed * 16807) % 2147483647) / 2147483647;
  const id = (await api.datasets())[0]!.dataset_version_id;

  const round: number[] = [];
  for (let i = 0; i < 200; i++) {
    const start = Math.floor(random() * (total - BLOCK_SIZE));
    const t = performance.now();
    await api.rows(id, start, BLOCK_SIZE);
    round.push(performance.now() - t);
  }
  await mark("rows_round_trip_ms", round);

  const laidOut: number[] = [];
  const framed: number[] = [];
  for (let i = 0; i < 200; i++) {
    const target = Math.floor(random() * (total - 100));
    await frame();
    const t = performance.now();
    scroller.scrollTop = target * ROW_HEIGHT;
    await until(() => find(`[data-row="${target}"][data-loaded="true"]`), `jump ${i} to ${target}`);
    void scroller.offsetHeight;
    laidOut.push(performance.now() - t);
    await frame();
    framed.push(performance.now() - t);
  }
  await mark("jump_laid_out_ms", laidOut);
  await mark("jump_frame_ms", framed);

  // Smooth scrolling: gaps between frames, and how often a row was still loading.
  scroller.scrollTop = 0;
  await pause(300);
  const gaps: number[] = [];
  let waiting = 0;
  let last = performance.now();
  for (let i = 0; i < 300; i++) {
    scroller.scrollTop += 5 * ROW_HEIGHT;
    await new Promise<void>((resolve) => requestAnimationFrame(() => resolve()));
    const now = performance.now();
    gaps.push(now - last);
    last = now;
    if (find('[data-loaded="false"]')) waiting += 1;
  }
  await mark("scroll_frame_gap_ms", gaps);
  await mark("scroll_frames_still_loading", waiting);
  await mark("rows_in_page", document.querySelectorAll("[data-row]").length);
  await snapshot("grid");

  const t = performance.now();
  find<HTMLButtonElement>("#graph-data")!.click();
  await shown();
  await mark("graph_ms", performance.now() - t);
  await snapshot("graph_large");
}

/** Wait for a picture that has been decoded. */
async function shown() {
  const image = await until(() => find<HTMLImageElement>("img.graph"), "a graph");
  await image.decode();
  await frame();
}

async function analysis() {
  await until(() => find(".run"), "the experiment");
  await frame();
  await mark("project_ready");
  const model = find<HTMLSelectElement>("#model")!;
  model.value = "equal";
  model.dispatchEvent(new Event("change", { bubbles: true }));
  await frame();

  for (let round = 0; round < 5; round++) {
    const before = document.querySelectorAll("aside li").length;
    const gaps: number[] = [];
    let going = true;
    let last = performance.now();
    const watch = () => {
      const now = performance.now();
      gaps.push(now - last);
      last = now;
      if (going) setTimeout(watch, 5);
    };
    const t = performance.now();
    find<HTMLButtonElement>(".run")!.click();
    watch();
    await until(() => document.querySelectorAll("aside li").length > before, "a result");
    await until(() => find("table"), "the result tables");
    await frame();
    going = false;
    await mark("analysis_ms", performance.now() - t);
    await mark("analysis_longest_pause_ms", Math.max(...gaps));
    await pause(50);
  }
  await mark("result", [...document.querySelectorAll("table")[0]!.querySelectorAll("td")].map((c) => c.textContent));
  await snapshot("analysis");
  const t = performance.now();
  find<HTMLButtonElement>("#graph-run")!.click();
  await shown();
  await mark("graph_ms", performance.now() - t);
  await snapshot("graph");
}

/** These addresses cannot answer anyway, so only a report from the policy itself counts. */
function blockedByPolicy(url: string): Promise<unknown> {
  return new Promise((resolve, reject) => {
    document.addEventListener(
      "securitypolicyviolation",
      (event) => reject(`the policy (${event.effectiveDirective})`),
      { once: true },
    );
    fetch(url).then(resolve, () => setTimeout(() => resolve("not by the policy"), 500));
  });
}

/** What the window must not be able to do. Every attempt has to fail. */
async function permissions() {
  const attempts: Record<string, () => Promise<unknown>> = {
    dialog: () => invoke("plugin:dialog|open", { options: {} }),
    message: () => invoke("plugin:dialog|message", { message: "x" }),
    file_system: () => invoke("plugin:fs|read_text_file", { path: "/etc/hosts" }),
    shell: () => invoke("plugin:shell|execute", { program: "ls" }),
    window: () => invoke("plugin:window|close", {}),
    emit: () => invoke("plugin:event|emit", { event: "backend-status", payload: null }),
    unknown_command: () => invoke("send_request", {}),
    path_as_id: () => api.rows("../../etc/passwd", 0, 1),
    too_many_rows: () => api.rows("0d5f1c84-f8cf-4123-aa98-6b5005ae152c", 0, 100_000),
    negative_start: () => api.rows("0d5f1c84-f8cf-4123-aa98-6b5005ae152c", -1, 1),
    picture_path: () => api.image("../../../../etc/hosts"),
    open_a_path: () => invoke("open_project", { path: "/" }),
    network: () => blockedByPolicy("https://example.invalid/"),
    local_network: () => blockedByPolicy("http://127.0.0.1:9/"),
    evaluate: async () => (0, eval)("1"),
  };
  const outcome: Record<string, string> = {};
  for (const [name, attempt] of Object.entries(attempts)) {
    try {
      await attempt();
      outcome[name] = "ALLOWED";
    } catch (error) {
      const text =
        error instanceof Error
          ? error.message
          : typeof error === "string"
            ? error
            : ((error as { message?: string }).message ?? JSON.stringify(error));
      outcome[name] = `refused: ${text.split("\n")[0]!.slice(0, 90)}`;
    }
  }
  await mark("permissions", outcome);
}

/** Wait for the script to kill the backend, then restart it and carry on. */
async function crash() {
  await until(() => find(".run"), "the experiment");
  await mark("ready_for_crash");
  const restart = await until(() => button("Restart"), "the restart button");
  await mark("crash_shown", find("[role=alert]")?.textContent);
  await snapshot("crash");
  const t = performance.now();
  restart.click();
  // The old rows stay on the screen, so ask the new backend until it has the project open.
  let dataset: string | undefined;
  while (!dataset && performance.now() - t < 60_000) {
    dataset = await api.datasets().then(
      (found) => found[0]?.dataset_version_id,
      () => undefined,
    );
    if (!dataset) await pause(10);
  }
  await api.rows(dataset!, 0, 1);
  await mark("restarted_ms", performance.now() - t);
  await mark("restarted_alert", find("[role=alert]")?.textContent ?? "none");
  await until(() => find("footer")?.textContent?.includes("R 4"), "the R check after the restart");
  await mark("restarted_footer", find("footer")?.textContent);
  await snapshot("restarted");
}

const scenarios: Record<string, () => Promise<void>> = {
  startup,
  grid,
  analysis,
  permissions,
  crash,
};

export async function start() {
  const name = await invoke<string | null>("bench_scenario");
  if (!name) return;
  // WebKit stops drawing a window that is covered, so such a run measures nothing.
  document.addEventListener("visibilitychange", () => void mark("visibility", document.visibilityState));
  await mark("viewport", [innerWidth, innerHeight, devicePixelRatio]);
  try {
    await scenarios[name]!();
    await mark("done");
  } catch (error) {
    const rows = [...document.querySelectorAll("[data-row]")];
    await mark(
      "failed",
      JSON.stringify({
        error: String(error),
        visible: document.visibilityState,
        focused: document.hasFocus(),
        alert: find("[role=alert]")?.textContent,
        footer: find("footer")?.textContent,
        scrollTop: find(".grid")?.scrollTop,
        firstRow: rows[0]?.getAttribute("data-row"),
        loaded: rows.filter((r) => r.getAttribute("data-loaded") === "true").length,
      }),
    );
  }
  await pause(name === "startup" ? 0 : 3000); // time for the script to read memory use
  await invoke("bench_exit");
}
