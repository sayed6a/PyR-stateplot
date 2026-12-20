//! Commands for `scripts/benchmark_p7_shells.py`. Compiled only with the `benchmark` feature
//! and allowed only by `tauri.benchmark.conf.json`; the ordinary application has neither.

use std::io::Write;
use std::time::{SystemTime, UNIX_EPOCH};

use serde_json::{Value, json};
use tauri::AppHandle;

/// Which scenario `src/bench.ts` should run.
#[tauri::command]
pub fn bench_scenario() -> Option<String> {
    std::env::var("PYR_BENCH_SCENARIO").ok()
}

/// Report a measurement as one line of JSON on standard output.
#[tauri::command]
pub fn bench_mark(name: String, value: Value) {
    let now = SystemTime::now().duration_since(UNIX_EPOCH).map_or(0.0, |d| d.as_secs_f64());
    let mut out = std::io::stdout().lock();
    let _ = writeln!(out, "{}", json!({"mark": name, "value": value, "time": now}));
    let _ = out.flush();
}

#[tauri::command]
pub fn bench_exit(app: AppHandle) {
    app.exit(0);
}

/// Save a picture of the window's own content (not the screen) to PYR_BENCH_SNAPSHOTS.
#[cfg(target_os = "macos")]
#[tauri::command]
pub fn bench_snapshot(window: tauri::WebviewWindow, name: String) {
    use block2::RcBlock;
    use objc2::runtime::AnyObject;
    use objc2::{class, msg_send};

    let Some(folder) = std::env::var_os("PYR_BENCH_SNAPSHOTS") else { return };
    if !name.bytes().all(|c| c.is_ascii_alphanumeric() || c == b'_') {
        return;
    }
    let path = std::path::PathBuf::from(folder).join(format!("{name}.png"));
    let _ = window.with_webview(move |webview| {
        let view: *mut AnyObject = webview.inner().cast();
        let done = RcBlock::new(move |image: *mut AnyObject, _error: *mut AnyObject| {
            if image.is_null() {
                return;
            }
            // SAFETY: documented AppKit calls on objects that are alive in this block.
            unsafe {
                let tiff: *mut AnyObject = msg_send![image, TIFFRepresentation];
                let picture: *mut AnyObject =
                    msg_send![class!(NSBitmapImageRep), imageRepWithData: tiff];
                let options: *mut AnyObject = msg_send![class!(NSDictionary), dictionary];
                let png: *mut AnyObject =
                    msg_send![picture, representationUsingType: 4usize, properties: options];
                let bytes: *const std::ffi::c_void = msg_send![png, bytes];
                let length: usize = msg_send![png, length];
                if !bytes.is_null() {
                    let data = std::slice::from_raw_parts(bytes.cast::<u8>(), length);
                    let _ = std::fs::write(&path, data);
                }
            }
        });
        let whole: *mut AnyObject = std::ptr::null_mut();
        // SAFETY: `view` is the live WKWebView, and this closure runs on the main thread.
        unsafe {
            let _: () =
                msg_send![view, takeSnapshotWithConfiguration: whole, completionHandler: &*done];
        }
    });
}

#[cfg(not(target_os = "macos"))]
#[tauri::command]
pub fn bench_snapshot(_name: String) {}
