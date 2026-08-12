(() => {
  const statusEl = document.getElementById("status");
  const reportsEl = document.getElementById("reports");
  const benchmarkEl = document.getElementById("benchmark-result");
  const benchmarkButton = document.getElementById("run-benchmark");

  function escapeHtml(value) {
    return String(value ?? "").replace(/[&<>"']/g, (char) => ({
      "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#039;",
    }[char]));
  }

  async function requestJson(path, options = {}) {
    const headers = {
      "X-CSRF-Token": window.CONSOLE_CSRF_TOKEN || "",
      ...(options.headers || {}),
    };
    if (options.body && !headers["Content-Type"]) {
      headers["Content-Type"] = "application/json";
    }
    const response = await fetch(path, {
      credentials: "same-origin",
      cache: "no-store",
      ...options,
      headers,
    });
    const payload = await response.json();
    if (!response.ok || payload.status === "error") {
      throw new Error(payload.error || `请求失败 (${response.status})`);
    }
    return payload;
  }

  async function loadStatus() {
    try {
      const data = await requestJson("/api/status");
      const rows = [
        ["版本", data.version || "未知"],
        ["监听地址", `${data.host || "127.0.0.1"}:${data.port || ""}`],
        ["工作区", data.workspace || "未配置"],
        ["运行模式", data.mode || "lite"],
        ["遥测", data.telemetry || "disabled"],
      ];
      statusEl.innerHTML = rows.map(([label, value]) => `<div><dt>${escapeHtml(label)}</dt><dd>${escapeHtml(value)}</dd></div>`).join("");
    } catch (error) {
      statusEl.innerHTML = `<div><dt>状态读取失败</dt><dd>${escapeHtml(error.message || error)}</dd></div>`;
    }
  }

  async function loadReports() {
    try {
      const data = await requestJson("/api/reports");
      const reports = Array.isArray(data.reports) ? data.reports : [];
      if (!reports.length) {
        reportsEl.innerHTML = '<p class="empty">尚无诊断报告。先用命令行运行 diagnose，或导入已有报告目录。</p>';
        return;
      }
      reportsEl.innerHTML = reports.map((report) => {
        const title = report.title || report.id || "未命名报告";
        const summary = report.summary || report.created_at || "本地报告";
        return `<article class="report-row"><strong>${escapeHtml(title)}</strong><span>${escapeHtml(summary)}</span></article>`;
      }).join("");
    } catch (error) {
      reportsEl.innerHTML = `<p class="empty">报告读取失败：${escapeHtml(error.message || error)}</p>`;
    }
  }

  async function runBenchmark() {
    benchmarkButton.disabled = true;
    benchmarkEl.textContent = "正在运行离线基准...";
    try {
      const data = await requestJson("/api/lite/benchmark/run", {
        method: "POST",
        body: JSON.stringify({ suite: "lite-core" }),
      });
      const manifest = data.manifest || {};
      const state = manifest.status === "pass" ? "通过" : "未通过";
      benchmarkEl.textContent = `基准${state}：${manifest.total_cases || 0} 项；报告目录：${data.report_dir || "已生成"}`;
      await loadReports();
    } catch (error) {
      benchmarkEl.textContent = `基准运行失败：${error.message || error}`;
    } finally {
      benchmarkButton.disabled = false;
    }
  }

  document.getElementById("refresh-status")?.addEventListener("click", loadStatus);
  document.getElementById("refresh-reports")?.addEventListener("click", loadReports);
  benchmarkButton?.addEventListener("click", runBenchmark);

  void loadStatus();
  void loadReports();
})();
