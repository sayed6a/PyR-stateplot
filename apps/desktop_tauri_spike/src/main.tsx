import { createRoot } from "react-dom/client";
import { App } from "./App";
import "./styles.css";

const root = document.getElementById("root");
if (root) createRoot(root).render(<App />);

// Measurements for scripts/benchmark_p7_shells.py; left out of ordinary builds.
if (import.meta.env.MODE === "benchmark") void import("./bench").then((bench) => bench.start());
