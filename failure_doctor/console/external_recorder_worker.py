from __future__ import annotations

import argparse
import json
import time
from datetime import datetime
from pathlib import Path
from typing import Any


CAPTURE_SCRIPT = r"""
(() => {
  if (window.__rpaExternalRecorderInstalled) return;
  window.__rpaExternalRecorderInstalled = true;
  window.__rpaExternalRecorderLastPointer = window.__rpaExternalRecorderLastPointer || { key: "", ts: 0 };
  window.__rpaExternalRecorderInputTimers = window.__rpaExternalRecorderInputTimers || new WeakMap();
  window.__rpaExternalRecorderLastUrl = window.__rpaExternalRecorderLastUrl || location.href;

  function cssEscape(value) {
    if (window.CSS && window.CSS.escape) return window.CSS.escape(value);
    return String(value || "").replace(/[^a-zA-Z0-9_-]/g, "\\$&");
  }

  function selectorFor(el) {
    if (!el || !el.tagName) return "";
    const tag = el.tagName.toLowerCase();
    if (el.id) return `#${cssEscape(el.id)}`;
    const dataKeys = ["data-testid", "data-test", "data-qa", "name", "aria-label", "placeholder", "title"];
    for (const key of dataKeys) {
      const val = el.getAttribute && el.getAttribute(key);
      if (val) return `${tag}[${key}="${String(val).replace(/"/g, '\\"')}"]`;
    }
    const text = (el.innerText || el.textContent || "").trim().replace(/\s+/g, " ");
    if (text && text.length <= 60 && ["button", "a", "span", "div", "label", "li", "td"].includes(tag)) {
      return `text=${text}`;
    }
    const cls = Array.from(el.classList || []).slice(0, 2).map(cssEscape).join(".");
    if (cls) return `${tag}.${cls}`;
    return tag;
  }

  function closestActionable(target) {
    if (!target || !target.closest) return target;
    return target.closest("button,a,input,textarea,select,[role='button'],[contenteditable='true'],label,[data-testid],[data-test],[data-qa],[aria-label],summary,li,td,div,span") || target;
  }

  function eventPoint(event, el) {
    if (typeof event.clientX === "number" && typeof event.clientY === "number") {
      return { x: Math.round(event.clientX), y: Math.round(event.clientY) };
    }
    if (el && el.getBoundingClientRect) {
      const rect = el.getBoundingClientRect();
      return { x: Math.round(rect.left + rect.width / 2), y: Math.round(rect.top + rect.height / 2) };
    }
    return { x: 0, y: 0 };
  }

  function emit(payload) {
    payload.url = location.href;
    payload.title = document.title || "";
    payload.ts = new Date().toISOString();
    if (window.rpaRecordEvent) {
      window.rpaRecordEvent(payload).catch(() => {});
    }
  }

  function emitNavigationIfChanged(source) {
    if (window.__rpaExternalRecorderLastUrl === location.href) return;
    window.__rpaExternalRecorderLastUrl = location.href;
    emit({
      type: "open",
      target: location.href,
      val: "",
      note: `页面跳转：${source || "navigation"}`
    });
  }

  function emitClickLike(event, phase) {
    const el = closestActionable(event.target);
    if (!el || !el.tagName) return;
    if (el.tagName === "HTML" || el.tagName === "BODY") return;
    const target = selectorFor(el);
    const point = eventPoint(event, el);
    const key = `${target}|${point.x}|${point.y}`;
    const now = Date.now();
    if (phase === "click" && window.__rpaExternalRecorderLastPointer.key === key && now - window.__rpaExternalRecorderLastPointer.ts < 700) {
      return;
    }
    if (phase === "pointerdown" || phase === "mousedown") {
      window.__rpaExternalRecorderLastPointer = { key, ts: now };
    }
    emit({
      type: "click",
      target,
      val: "",
      note: `点击 ${target || el.tagName}`,
      x: point.x,
      y: point.y,
      capture_phase: phase
    });
  }

  document.addEventListener("pointerdown", (event) => emitClickLike(event, "pointerdown"), true);
  document.addEventListener("mousedown", (event) => {
    if (window.PointerEvent) return;
    emitClickLike(event, "mousedown");
  }, true);
  document.addEventListener("click", (event) => emitClickLike(event, "click"), true);

  function emitInput(el, reason) {
    if (!el || !["INPUT", "TEXTAREA", "SELECT"].includes(el.tagName)) return;
    const inputType = (el.getAttribute("type") || "").toLowerCase();
    const rawValue = inputType === "password" ? "" : (el.value || "");
    emit({
      type: "input",
      target: selectorFor(el),
      val: rawValue,
      note: inputType === "password" ? "输入密码字段（已脱敏）" : `输入 ${selectorFor(el)}`,
      capture_phase: reason || "input"
    });
  }

  function inputHandler(event) {
    emitInput(event.target, event.type);
  }

  function debouncedInputHandler(event) {
    const el = event.target;
    if (!el || !["INPUT", "TEXTAREA", "SELECT"].includes(el.tagName)) return;
    const oldTimer = window.__rpaExternalRecorderInputTimers.get(el);
    if (oldTimer) clearTimeout(oldTimer);
    const timer = setTimeout(() => emitInput(el, "input_debounced"), 450);
    window.__rpaExternalRecorderInputTimers.set(el, timer);
  }

  document.addEventListener("input", debouncedInputHandler, true);
  document.addEventListener("change", inputHandler, true);
  document.addEventListener("blur", inputHandler, true);

  document.addEventListener("keydown", (event) => {
    if (!["Enter", "Escape", "Tab"].includes(event.key)) return;
    const el = closestActionable(event.target);
    emit({
      type: "hotkey",
      target: selectorFor(el),
      val: event.key,
      note: `按键 ${event.key}`
    });
  }, true);

  let scrollTimer = 0;
  window.addEventListener("scroll", () => {
    if (scrollTimer) clearTimeout(scrollTimer);
    scrollTimer = setTimeout(() => {
      emit({
        type: "scroll",
        target: "window",
        val: `${Math.round(window.scrollX || 0)},${Math.round(window.scrollY || 0)}`,
        note: `滚动到 ${Math.round(window.scrollX || 0)},${Math.round(window.scrollY || 0)}`
      });
    }, 500);
  }, true);

  ["pushState", "replaceState"].forEach((name) => {
    const original = history[name];
    if (!original || original.__rpaWrapped) return;
    const wrapped = function(...args) {
      const result = original.apply(this, args);
      setTimeout(() => emitNavigationIfChanged(name), 0);
      return result;
    };
    wrapped.__rpaWrapped = true;
    history[name] = wrapped;
  });
  window.addEventListener("popstate", () => setTimeout(() => emitNavigationIfChanged("popstate"), 0), true);
  window.addEventListener("hashchange", () => setTimeout(() => emitNavigationIfChanged("hashchange"), 0), true);
})();
"""


def write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)


def append_event(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(payload, ensure_ascii=False) + "\n")


def external_browser_launch_options(video_dir: str) -> dict[str, Any]:
    """Use the real browser window so Windows DPI scaling cannot crop the page."""
    return {
        "headless": False,
        "no_viewport": True,
        "record_video_dir": video_dir,
        "record_video_size": {"width": 1600, "height": 1000},
        "args": [
            "--start-maximized",
            "--window-size=1600,1000",
        ],
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--session-dir", required=True)
    parser.add_argument("--url", required=True)
    parser.add_argument("--profile-dir", default="")
    parser.add_argument("--storage-state", default="")
    parser.add_argument("--account-id", default="")
    args = parser.parse_args()

    session_dir = Path(args.session_dir).resolve()
    events_path = session_dir / "events.jsonl"
    state_path = session_dir / "state.json"
    stop_path = session_dir / "stop"
    profile_dir = Path(args.profile_dir).resolve() if args.profile_dir else session_dir / "profile"
    storage_state = Path(args.storage_state).resolve() if args.storage_state else None
    latest_screenshot = session_dir / "latest_screenshot.png"
    video_dir = session_dir / "videos"
    video_dir.mkdir(parents=True, exist_ok=True)

    def video_files() -> list[str]:
        return [str(path) for path in sorted(video_dir.glob("*.webm"))]

    def write_state(status: str, *, url: str = "", title: str = "", error: str = "") -> None:
        payload: dict[str, Any] = {
            "status": status,
            "url": url,
            "title": title,
            "event_count": event_count,
            "screenshot_path": str(latest_screenshot) if latest_screenshot.exists() else "",
            "screenshot_updated_at": datetime.fromtimestamp(latest_screenshot.stat().st_mtime).isoformat(timespec="seconds") if latest_screenshot.exists() else "",
            "video_dir": str(video_dir),
            "video_files": video_files(),
            "account_id": args.account_id,
            "session_saved": bool(storage_state and storage_state.exists()),
            "updated_at": datetime.now().isoformat(timespec="seconds"),
        }
        if error:
            payload["error"] = error
        write_json(state_path, payload)

    write_json(state_path, {
        "status": "starting",
        "url": args.url,
        "title": "",
        "event_count": 0,
        "account_id": args.account_id,
        "session_saved": False,
        "updated_at": datetime.now().isoformat(timespec="seconds"),
    })

    event_count = 0
    context = None
    try:
        from playwright.sync_api import sync_playwright

        with sync_playwright() as p:
            launch_errors: list[str] = []
            context = None
            for channel in ("chrome", "msedge", None):
                try:
                    kwargs = external_browser_launch_options(str(video_dir))
                    if channel:
                        kwargs["channel"] = channel
                    context = p.chromium.launch_persistent_context(str(profile_dir), **kwargs)
                    break
                except Exception as launch_exc:
                    launch_errors.append(f"{channel or 'bundled-chromium'}: {launch_exc}")
            if context is None:
                raise RuntimeError("无法启动外部受控浏览器；请安装 Chrome/Edge 或执行 playwright install。\n" + "\n".join(launch_errors))

            def on_record_event(source: Any, payload: dict[str, Any]) -> None:
                nonlocal event_count
                event_count += 1
                payload["seq"] = event_count
                append_event(events_path, payload)
                write_state("recording", url=payload.get("url", ""), title=payload.get("title", ""))

            context.expose_binding("rpaRecordEvent", on_record_event)
            context.add_init_script(CAPTURE_SCRIPT)

            def install_recorder(active_page: Any) -> None:
                try:
                    active_page.evaluate(CAPTURE_SCRIPT)
                except Exception:
                    pass

            def install_page_hooks(active_page: Any) -> None:
                install_recorder(active_page)
                try:
                    active_page.on("framenavigated", lambda _frame: install_recorder(active_page))
                except Exception:
                    pass

            try:
                context.on("page", install_page_hooks)
            except Exception:
                pass
            page = context.pages[0] if context.pages else context.new_page()
            install_page_hooks(page)
            page.goto(args.url, wait_until="domcontentloaded", timeout=60000)
            install_recorder(page)
            write_state("recording", url=page.url, title=page.title())
            while not stop_path.exists():
                try:
                    active = context.pages[-1] if context.pages else page
                    active.screenshot(path=str(latest_screenshot), full_page=False)
                    write_state("recording", url=active.url, title=active.title())
                except Exception:
                    pass
                time.sleep(1)
            final_url = ""
            final_title = ""
            try:
                active = context.pages[-1] if context.pages else page
                final_url = active.url
                final_title = active.title()
                active.screenshot(path=str(latest_screenshot), full_page=False)
            except Exception:
                pass
            if storage_state:
                storage_state.parent.mkdir(parents=True, exist_ok=True)
                context.storage_state(path=str(storage_state))
            context.close()
            write_state("stopped", url=final_url, title=final_title)
        return 0
    except Exception as exc:
        write_state("failed", url=args.url, title="", error=str(exc))
        try:
            if context:
                context.close()
        except Exception:
            pass
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
