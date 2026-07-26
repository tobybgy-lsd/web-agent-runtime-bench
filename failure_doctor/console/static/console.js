(async function () {
  const statusEl = document.getElementById("status");
  const reportsEl = document.getElementById("reports");

  const shellTitle = document.querySelector(".topbar h1");
  const shellSubtitle = document.querySelector(".topbar p");
  if (shellTitle) {
    const titleContainer = shellTitle.parentElement;
    shellTitle.textContent = "RPA 自动化恢复运维平台";
    if (shellSubtitle && titleContainer) {
      shellSubtitle.textContent = "Web Agent 评测、故障诊断、RPA 录制与受控恢复";
      titleContainer.appendChild(shellSubtitle);
    }
  }
  const shellLabels = {
    "rpa-cockpit": "诊断中心",
    "rpa-record": "RPA 录制中心",
    "rpa-ops": "RPA 运维中心",
    "rpa-tickets": "RPA 工单",
    "dashboard": "报告与证据",
    "settings": "设置",
  };
  Object.entries(shellLabels).forEach(([view, label]) => {
    const button = document.querySelector(`.sidebar button[data-view="${view}"]`);
    if (button) button.textContent = label;
  });

  // Tab switching logic
  const tabs = document.querySelectorAll(".sidebar button");
  const panels = document.querySelectorAll(".content > .panel");

  function openView(targetId) {
    const target = document.getElementById(targetId);
    if (!target) return;
    tabs.forEach((tab) => tab.classList.toggle("active-tab", tab.getAttribute("data-view") === targetId));
    panels.forEach((panel) => panel.classList.toggle("active-view", panel.id === targetId));
  }

  tabs.forEach((tab) => {
    tab.addEventListener("click", () => {
      openView(tab.getAttribute("data-view"));
    });
  });

  // Fetch status and reports for dashboard
  async function fetchJson(url) {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), 30000);
    try {
      const response = await fetch(url, { cache: "no-store", credentials: "same-origin", signal: controller.signal });
      return response.json();
    } finally {
      clearTimeout(timer);
    }
  }

  async function postJson(url, payload, options = {}) {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), options.timeoutMs || 30000);
    try {
      const response = await fetch(url, {
        method: "POST",
        credentials: "same-origin",
        headers: {
          "Content-Type": "application/json",
          "X-Console-Token": window.CONSOLE_TOKEN || "",
          "X-CSRF-Token": window.CONSOLE_CSRF_TOKEN || ""
        },
        body: JSON.stringify(payload || {}),
        signal: controller.signal,
      });
      const contentType = response.headers.get("content-type") || "";
      const data = contentType.includes("application/json") ? await response.json() : { status: "ok", text: await response.text() };
      if (!response.ok || data.status === "error") {
        throw new Error(data.error || `请求失败: ${response.status}`);
      }
      return data;
    } catch (err) {
      if (err && err.name === "AbortError") {
        throw new Error("请求超时：设备命令没有按时返回，请检查 ADB/Appium/手机授权。");
      }
      throw err;
    } finally {
      clearTimeout(timer);
    }
  }

  const liteOverview = document.getElementById("lite-overview");
  const liteBenchmarkResult = document.getElementById("lite-benchmark-result");
  const btnLiteBenchmark = document.getElementById("btn-lite-benchmark");
  const btnLiteRefresh = document.getElementById("btn-lite-refresh");

  document.querySelectorAll("[data-open-view]").forEach((button) => {
    button.addEventListener("click", () => openView(button.getAttribute("data-open-view")));
  });

  async function loadLiteOverview() {
    if (!liteOverview) return;
    try {
      const data = await fetchJson("/api/lite/overview");
      const latest = data.latest_benchmark;
      const latestText = latest
        ? `最近基准：${latest.status === "pass" ? "通过" : "未通过"} · ${latest.total_cases || 0} 项`
        : "尚未运行基准";
      liteOverview.innerHTML = `<span>诊断报告 <strong>${data.report_count || 0}</strong></span><span>基准记录 <strong>${data.benchmark_count || 0}</strong></span><span>${latestText}</span>`;
    } catch (error) {
      liteOverview.textContent = `状态读取失败：${error.message || error}`;
    }
  }

  if (btnLiteRefresh) btnLiteRefresh.addEventListener("click", loadLiteOverview);
  if (btnLiteBenchmark) {
    btnLiteBenchmark.addEventListener("click", async () => {
      btnLiteBenchmark.disabled = true;
      if (liteBenchmarkResult) {
        liteBenchmarkResult.hidden = false;
        liteBenchmarkResult.textContent = "正在运行 8 项离线故障分类…";
      }
      try {
        const data = await postJson("/api/lite/benchmark/run", { suite: "lite-core" }, { timeoutMs: 120000 });
        const manifest = data.manifest || {};
        if (liteBenchmarkResult) {
          liteBenchmarkResult.className = `lite-result ${manifest.status === "pass" ? "lite-result-ok" : "lite-result-fail"}`;
          liteBenchmarkResult.textContent = `基准${manifest.status === "pass" ? "通过" : "未通过"}：${manifest.total_cases || 0} 项，分类准确率 ${Math.round((manifest.classification_accuracy || 0) * 100)}%。报告：${data.report_dir}`;
        }
        await loadLiteOverview();
      } catch (error) {
        if (liteBenchmarkResult) {
          liteBenchmarkResult.className = "lite-result lite-result-fail";
          liteBenchmarkResult.textContent = `基准运行失败：${error.message || error}`;
        }
      } finally {
        btnLiteBenchmark.disabled = false;
      }
    });
  }

  const consoleMode = window.CONSOLE_MODE || "lite";
  if (consoleMode === "full") {
    const quickTab = document.querySelector('.sidebar button[data-view="quick-start"]');
    if (quickTab) quickTab.hidden = true;
    openView("rpa-cockpit");
  } else if (consoleMode === "diagnose") {
    tabs.forEach((tab) => { tab.hidden = tab.getAttribute("data-view") !== "rpa-cockpit"; });
    openView("rpa-cockpit");
  } else if (consoleMode === "bench") {
    tabs.forEach((tab) => { tab.hidden = tab.getAttribute("data-view") !== "quick-start"; });
    document.querySelectorAll("[data-lite-role]").forEach((item) => {
      item.hidden = item.getAttribute("data-lite-role") !== "bench";
    });
    openView("quick-start");
  } else {
    openView("quick-start");
  }
  loadLiteOverview();

  const confirmModal = document.getElementById("confirm-modal");
  const confirmModalTitle = document.getElementById("confirm-modal-title");
  const confirmModalMessage = document.getElementById("confirm-modal-message");
  const btnConfirmModalCancel = document.getElementById("btn-confirm-modal-cancel");
  const btnConfirmModalAccept = document.getElementById("btn-confirm-modal-accept");
  const inputModal = document.getElementById("input-modal");
  const inputModalTitle = document.getElementById("input-modal-title");
  const inputModalMessage = document.getElementById("input-modal-message");
  const inputModalFields = document.getElementById("input-modal-fields");
  const btnInputModalClose = document.getElementById("btn-input-modal-close");
  const btnInputModalCancel = document.getElementById("btn-input-modal-cancel");
  const btnInputModalAccept = document.getElementById("btn-input-modal-accept");
  const opsVersionModal = document.getElementById("ops-version-modal");
  const opsVersionModalTitle = document.getElementById("ops-version-modal-title");
  const opsVersionModalSubtitle = document.getElementById("ops-version-modal-subtitle");
  const opsVersionList = document.getElementById("ops-version-list");
  const btnOpsVersionClose = document.getElementById("btn-ops-version-close");
  const btnOpsVersionCreate = document.getElementById("btn-ops-version-create");
  const btnOpsVersionRestore = document.getElementById("btn-ops-version-restore");
  const opsRepairModal = document.getElementById("ops-repair-modal");
  const opsRepairModalTitle = document.getElementById("ops-repair-modal-title");
  const opsRepairModalSubtitle = document.getElementById("ops-repair-modal-subtitle");
  const opsRepairSummary = document.getElementById("ops-repair-summary");
  const opsRepairSteps = document.getElementById("ops-repair-steps");
  const btnOpsRepairClose = document.getElementById("btn-ops-repair-close");
  const btnOpsRepairRun = document.getElementById("btn-ops-repair-run");
  const btnOpsRepairLog = document.getElementById("btn-ops-repair-log");
  let resolveConfirmDialog = null;
  let resolveInputDialog = null;
  let activeVersionFlow = null;
  let activeRepairFlow = null;
  let activeRepairSteps = [];

  function closeConfirmDialog(accepted) {
    if (!confirmModal) return;
    confirmModal.style.display = "none";
    const resolve = resolveConfirmDialog;
    resolveConfirmDialog = null;
    if (resolve) resolve(Boolean(accepted));
  }

  function openConfirmDialog({ title = "确认操作", message = "此操作需要你的确认。", confirmText = "确认", tone = "danger" } = {}) {
    if (!confirmModal || !confirmModalTitle || !confirmModalMessage || !btnConfirmModalAccept) return Promise.resolve(false);
    confirmModalTitle.textContent = title;
    confirmModalMessage.textContent = message;
    btnConfirmModalAccept.textContent = confirmText;
    btnConfirmModalAccept.className = tone === "danger" ? "platform-modal-danger" : "platform-modal-primary";
    if (btnConfirmModalCancel) btnConfirmModalCancel.style.display = "";
    confirmModal.style.display = "flex";
    window.setTimeout(() => btnConfirmModalCancel && btnConfirmModalCancel.focus(), 0);
    return new Promise((resolve) => { resolveConfirmDialog = resolve; });
  }

  function openNoticeDialog({ title = "提示", message = "操作已完成。", confirmText = "知道了", tone = "info" } = {}) {
    if (!confirmModal || !confirmModalTitle || !confirmModalMessage || !btnConfirmModalAccept) return Promise.resolve(true);
    confirmModalTitle.textContent = title;
    confirmModalMessage.textContent = message;
    btnConfirmModalAccept.textContent = confirmText;
    btnConfirmModalAccept.className = tone === "danger" ? "platform-modal-danger" : "platform-modal-primary";
    if (btnConfirmModalCancel) btnConfirmModalCancel.style.display = "none";
    confirmModal.style.display = "flex";
    window.setTimeout(() => btnConfirmModalAccept && btnConfirmModalAccept.focus(), 0);
    return new Promise((resolve) => { resolveConfirmDialog = () => resolve(true); });
  }

  function closeInputDialog(value) {
    if (!inputModal) return;
    inputModal.style.display = "none";
    const resolve = resolveInputDialog;
    resolveInputDialog = null;
    if (resolve) resolve(value || null);
  }

  function openInputDialog({ title = "输入信息", message = "请填写必要信息。", fields = [], confirmText = "保存" } = {}) {
    if (!inputModal || !inputModalFields || !inputModalTitle || !inputModalMessage || !btnInputModalAccept) return Promise.resolve(null);
    inputModalTitle.textContent = title;
    inputModalMessage.textContent = message;
    btnInputModalAccept.textContent = confirmText;
    inputModalFields.innerHTML = fields.map((field) => `
      <div class="platform-input-field">
        <label for="input-modal-field-${escapeHtml(field.name)}">${escapeHtml(field.label || field.name)}</label>
        <input id="input-modal-field-${escapeHtml(field.name)}" data-input-name="${escapeHtml(field.name)}" type="${escapeHtml(field.type || "text")}" value="${escapeHtml(field.value || "")}" placeholder="${escapeHtml(field.placeholder || "")}">
      </div>
    `).join("");
    inputModal.style.display = "flex";
    window.setTimeout(() => {
      const first = inputModalFields.querySelector("input, textarea");
      if (first) first.focus();
    }, 0);
    return new Promise((resolve) => { resolveInputDialog = resolve; });
  }

  if (btnConfirmModalCancel) btnConfirmModalCancel.addEventListener("click", () => closeConfirmDialog(false));
  if (btnConfirmModalAccept) btnConfirmModalAccept.addEventListener("click", () => closeConfirmDialog(true));
  if (confirmModal) {
    confirmModal.addEventListener("click", (event) => {
      if (event.target === confirmModal) closeConfirmDialog(false);
    });
  }
  if (btnInputModalClose) btnInputModalClose.addEventListener("click", () => closeInputDialog(null));
  if (btnInputModalCancel) btnInputModalCancel.addEventListener("click", () => closeInputDialog(null));
  if (btnInputModalAccept) {
    btnInputModalAccept.addEventListener("click", () => {
      const values = {};
      if (inputModalFields) {
        inputModalFields.querySelectorAll("[data-input-name]").forEach((field) => {
          values[field.getAttribute("data-input-name")] = field.value;
        });
      }
      closeInputDialog(values);
    });
  }
  if (inputModal) {
    inputModal.addEventListener("click", (event) => {
      if (event.target === inputModal) closeInputDialog(null);
    });
  }
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && confirmModal && confirmModal.style.display !== "none") closeConfirmDialog(false);
    if (event.key === "Escape" && inputModal && inputModal.style.display !== "none") closeInputDialog(null);
    if (event.key === "Escape" && opsVersionModal && opsVersionModal.style.display !== "none") closeVersionManager();
    if (event.key === "Escape" && opsRepairModal && opsRepairModal.style.display !== "none") closeOpsRepairDialog();
  });

  // Unified Panoramic View elements
  const dashboardMainView = document.getElementById("dashboard-main-view");
  const panoramicViewContainer = document.getElementById("panoramic-view-container");
  const panoramicTitle = document.getElementById("panoramic-title");

  const explainDiagnosis = document.getElementById("explain-diagnosis");
  const jsonDiagnosis = document.getElementById("json-diagnosis");

  const explainEvidence = document.getElementById("explain-evidence");
  const jsonEvidence = document.getElementById("json-evidence");

  const explainSafety = document.getElementById("explain-safety");
  const jsonSafety = document.getElementById("json-safety");

  const explainPatch = document.getElementById("explain-patch");
  const jsonPatch = document.getElementById("json-patch");

  const btnClosePanoramic = document.getElementById("btn-close-panoramic");

  if (btnClosePanoramic) {
    btnClosePanoramic.addEventListener("click", () => {
      panoramicViewContainer.style.display = "none";
      dashboardMainView.style.display = "block";
    });
  }

  try {
    const status = await fetchJson("/api/status");
    if (statusEl) {
      statusEl.textContent = `${status.version} · ${status.host}:${status.port} · telemetry ${status.telemetry}`;
    }
    const reports = await fetchJson("/api/reports");
    if (reportsEl) {
      reportsEl.innerHTML = "";
      if (!reports.reports.length) {
        reportsEl.innerHTML = "<div class='report-card'><div class='report-card-title'>暂无诊断报告</div><p class='report-card-meta'>本地工作区尚未导入任何 RPA 故障诊断包。可在下方手动导入。</p></div>";
      } else {
        reports.reports.forEach((report) => {
          const card = document.createElement("div");
          card.className = "report-card";

          const cat = report.summary.user_facing_category || "自动化异常";
          const sub = report.summary.subtype || "未知子类";
          const conf = Math.round((report.summary.confidence || 0.8) * 100);

          card.innerHTML = `
            <div>
              <div class="report-card-title">${report.id}</div>
              <div class="report-card-meta">
                <strong>失败原因:</strong> ${cat}<br>
                <strong>问题类型:</strong> ${sub}<br>
                <strong>判断可信度:</strong> ${conf}%
              </div>
            </div>
          `;

          const btnGroup = document.createElement("div");
          btnGroup.style.display = "flex";
          btnGroup.style.gap = "10px";
          btnGroup.style.marginTop = "12px";

          const viewBtn = document.createElement("button");
          viewBtn.className = "btn-view-report";
          viewBtn.style.flex = "1";
          viewBtn.textContent = "🔎 查看诊断详情";

          viewBtn.addEventListener("click", async () => {
            const reportData = await fetchJson(`/api/report/${encodeURIComponent(report.id)}`);
            window.activeReportData = reportData;

            // Update Title
            panoramicTitle.textContent = `🔎 诊断报告全景预览: ${report.id}`;

            // 1. Diagnosis
            const diagSec = reportData.sections.diagnosis || { available: false };
            jsonDiagnosis.textContent = JSON.stringify(diagSec, null, 2);
            if (diagSec.available && diagSec.content) {
              const category = diagSec.content.user_facing_category || "定位/等待失败";
              const subtype = diagSec.content.subtype || "未标注";
              explainDiagnosis.innerHTML = `故障大白话：检测到 <b>${category}</b>，细分类型为 <b>${subtype}</b>。平台只给出恢复建议：重录关键步骤、补显式等待、保留证据，遇到登录或验证类阻断时暂停人工处理。`;
            } else {
              explainDiagnosis.innerHTML = "故障大白话：未找到详细诊断描述。建议下次运行开启截图、trace 和 page_state 证据。";
            }

            // 2. Evidence
            const evSec = reportData.sections.evidence || { available: false };
            jsonEvidence.textContent = JSON.stringify(evSec, null, 2);
            if (evSec.available) {
              explainEvidence.innerHTML = "现场证据链：<b>系统成功捕获了失败现场的控制台日志与变量快照</b>。在最后的执行步骤中，浏览器等待指定按钮出现超时（TimeoutError），说明按钮在网页上已经不存在，或者加载时间超过了预设的 30 秒。";
            } else {
              explainEvidence.innerHTML = "现场证据链：<b>当前报告没有附带运行期日志证据</b>。建议下次运行脚本时，开启 trace 日志收集以便生成完整的调试证据。";
            }

            // 3. Safety
            const safetySec = reportData.sections.safety || { available: false };
            jsonSafety.textContent = JSON.stringify(safetySec, null, 2);
            if (safetySec.available) {
              explainSafety.innerHTML = "安全合规审计：已读取本地安全检查结果。平台不会自动放行真实提交；发布、改价、扣款等动作仍需显式人工确认。";
            } else {
              explainSafety.innerHTML = "安全合规审计：当前报告没有安全检查文件，不能视为已放行。建议先 dry-run，再人工确认关键业务动作。";
            }

            // 4. Patch
            const patchSec = reportData.sections.repair_suggestions || { available: false };
            jsonPatch.textContent = JSON.stringify(patchSec, null, 2);
            if (patchSec.available) {
              explainPatch.innerHTML = "恢复提案：已生成定位器、显式等待、截图证据和人工接管建议。请先用一条测试数据试跑，再进入批量队列。";
            } else {
              explainPatch.innerHTML = "恢复提案：暂无可用修复建议。请补充失败日志、截图、trace 或重新录制关键步骤。";
            }

            // Toggle view
            dashboardMainView.style.display = "none";
            panoramicViewContainer.style.display = "block";
          });

          const deleteBtn = document.createElement("button");
          deleteBtn.style.background = "#ffffff";
          deleteBtn.style.color = "var(--accent-red)";
          deleteBtn.style.border = "1.5px solid rgba(239, 68, 68, 0.3)";
          deleteBtn.style.padding = "10px 14px";
          deleteBtn.style.borderRadius = "10px";
          deleteBtn.style.fontWeight = "700";
          deleteBtn.style.fontSize = "13.5px";
          deleteBtn.style.cursor = "pointer";
          deleteBtn.style.transition = "all 0.2s";
          deleteBtn.textContent = "🗑️ 删除";

          // Delete button hover effects
          deleteBtn.addEventListener("mouseover", () => {
            deleteBtn.style.background = "rgba(239, 68, 68, 0.05)";
            deleteBtn.style.borderColor = "var(--accent-red)";
          });
          deleteBtn.addEventListener("mouseout", () => {
            deleteBtn.style.background = "#ffffff";
            deleteBtn.style.borderColor = "rgba(239, 68, 68, 0.3)";
          });

          deleteBtn.addEventListener("click", async (e) => {
            e.stopPropagation();
            const accepted = await openConfirmDialog({
              title: "删除日志诊断报告？",
              message: `报告“${report.id}”会从列表移除，删除后无法恢复。`,
              confirmText: "删除报告",
            });
            if (!accepted) return;
            try {
              const token = window.CONSOLE_TOKEN || "";
              const res = await fetch(`/api/report/${encodeURIComponent(report.id)}/delete`, {
                method: "POST",
                credentials: "same-origin",
                headers: {
                  "X-Console-Token": token,
                  "X-CSRF-Token": window.CONSOLE_CSRF_TOKEN || ""
                }
              });
              const data = await res.json();
              if (data.status === "ok") {
                await openNoticeDialog({ title: "报告已删除", message: "日志诊断报告已成功删除。", tone: "success" });
                window.location.reload();
              } else {
                await openNoticeDialog({ title: "删除失败", message: data.error || "未知错误", tone: "danger" });
              }
            } catch (err) {
              await openNoticeDialog({ title: "删除异常", message: String(err.message || err), tone: "danger" });
            }
          });

          btnGroup.appendChild(viewBtn);
          btnGroup.appendChild(deleteBtn);
          card.appendChild(btnGroup);
          reportsEl.appendChild(card);
        });
      }
    }
  } catch (error) {
    if (statusEl) statusEl.textContent = `Console load failed: ${error}`;
  }

  // ==========================================
  // RPA Cockpit Core Interactive Logic
  // ==========================================
  // ==========================================
  // RPA Cockpit Core Interactive Logic
  // ==========================================
  const btnAnalyze = document.getElementById("btn-run-analysis");
  const urlInput = document.getElementById("target-url");
  const oldScriptInput = document.getElementById("shadowbot-input");
  const termLogs = document.getElementById("term-logs");
  const codeContent = document.getElementById("code-content");
  const copyBtn = document.getElementById("btn-copy-code");
  const codeTabs = document.querySelectorAll(".rpa-code-tab");

  async function copyTextToClipboard(text) {
    const value = String(text || "");
    if (!value) return;
    if (navigator.clipboard && window.isSecureContext) {
      await navigator.clipboard.writeText(value);
      return;
    }
    const textarea = document.createElement("textarea");
    textarea.value = value;
    textarea.setAttribute("readonly", "");
    textarea.style.position = "fixed";
    textarea.style.left = "-9999px";
    textarea.style.top = "0";
    document.body.appendChild(textarea);
    textarea.focus();
    textarea.select();
    document.execCommand("copy");
    textarea.remove();
  }

  const l1El = document.getElementById("status-l1");
  const l2El = document.getElementById("status-l2");
  const l3El = document.getElementById("status-l3");
  const l4El = document.getElementById("status-l4");
  const summaryDesc = document.getElementById("audit-summary-desc");

  let currentLang = "python-playwright";
  let analyzedCodeRecipe = "";

  // Material Upload and Diagnosis Only Logic
  let uploadedMaterials = [];

  const btnUploadMaterial = document.getElementById("btn-upload-material");
  const btnUploadFileInput = document.getElementById("btn-upload-file-input");
  const btnDiagnosisOnly = document.getElementById("btn-diagnosis-only");

  if (btnUploadMaterial && btnUploadFileInput) {
    btnUploadMaterial.addEventListener("click", () => {
      btnUploadFileInput.click();
    });

    btnUploadFileInput.addEventListener("change", async (e) => {
      const files = Array.from(e.target.files);
      if (files.length === 0) return;

      if (files.length > 20) {
        await openNoticeDialog({ title: "文件太多", message: "最多同时允许上传 20 个文件，本次上传已拦截。", tone: "info" });
        return;
      }

      const filePromises = files.map(file => {
        return new Promise((resolve) => {
          const reader = new FileReader();
          reader.onload = function(evt) {
            const dataUrl = evt.target.result || "";
            const base64 = dataUrl.split(",")[1] || "";
            const name = file.name;
            const lastDot = name.lastIndexOf(".");
            const ext = lastDot !== -1 ? name.substring(lastDot).toLowerCase() : "";
            resolve({
              name: name,
              ext: ext,
              contentBase64: base64,
              size: file.size
            });
          };
          reader.onerror = function() {
            resolve({
              name: file.name,
              ext: "",
              contentBase64: "",
              size: file.size
            });
          };
          reader.readAsDataURL(file);
        });
      });

      Promise.all(filePromises).then(async (payloadMaterials) => {
        const allowedExts = [
          ".log", ".txt", ".json", ".har", ".zip", ".py", ".js", ".ts",
          ".xlsx", ".csv", ".png", ".jpg", ".jpeg", ".trace"
        ];

        const filtered = payloadMaterials.filter(m => allowedExts.includes(m.ext));
        if (filtered.length === 0) {
          await openNoticeDialog({ title: "材料格式不支持", message: "未上传任何符合后缀限制的安全审计材料。支持类型: " + allowedExts.join(", "), tone: "info" });
          return;
        }

        try {
          termLogs.innerHTML = "";
          addLog("[Upload] 正在上传并触发服务端解析层...", "info");

          const result = await postJson("/api/materials/parse", { materials: filtered });
          if (result.status === "ok" && result.materials) {
            const newlyUploaded = [];

            result.materials.forEach(mat => {
              uploadedMaterials.push({
                name: mat.name,
                type: mat.type,
                ext: mat.ext,
                contentPreview: mat.contentPreview,
                source: "upload"
              });
              newlyUploaded.push(mat.name);

              if (mat.parser === "ocr" || mat.parser === "paddleocr" || mat.parser === "paddleocr-external") {
                addLog(`[Parse] ${mat.name} 已完成 OCR 识别，提取排错图文特征。`, "success");
              } else if (mat.parser === "zip") {
                addLog(`[Parse] ${mat.name} 压缩包已成功展开，并提取内部文本证据。`, "success");
              } else if (mat.parser === "xlsx") {
                addLog(`[Parse] ${mat.name} 电子表格解析成功，已读取 Sheet 表头信息。`, "success");
              } else if (mat.parser === "text") {
                if (mat.contentPreview.length >= 51200) {
                  addLog(`[Upload] ${mat.name} 过大，仅读取前 50KB 用于诊断。`, "warn");
                }
              }
            });

            addLog(`[Upload] 已成功导入 ${newlyUploaded.length} 个解析后材料。材料已进入待诊断区，尚未执行诊断。`, "success");
          }
        } catch (err) {
          addLog(`[Upload] 服务端解析层异常: ${err.message}`, "error");
        }
      });
    });
  }

  if (btnDiagnosisOnly) {
    btnDiagnosisOnly.addEventListener("click", () => {
      runDiagnosisOnly();
    });
  }

  window.runDiagnosisOnly = function() {
    const url = urlInput.value.trim();
    const oldScript = oldScriptInput.value.trim();

    termLogs.innerHTML = "";
    addLog(`[Diagnosis] 开始只诊断模式。`, "info");
    addLog(`[Diagnosis] 本次不会执行脚本、不会修改文件、不会应用修复。`, "info");
    addLog(`[Diagnosis] 输入来源：URL + 文本材料 + 上传材料。`, "info");

    let combinedText = (url + " " + oldScript).toLowerCase();
    uploadedMaterials.forEach(m => {
      combinedText += " " + m.name.toLowerCase() + " " + m.contentPreview.toLowerCase();
    });

    // 1. Level 1: Protocol layer
    const l1Keywords = ["403", "401", "502", "503", "dns", "ssl", "net::err", "timeout connecting", "connection refused"];
    let l1Status = "N/A";
    let l1Evidence = "";
    if (l1Keywords.some(k => combinedText.includes(k))) {
      l1Status = "FAIL";
      const hit = l1Keywords.find(k => combinedText.includes(k));
      l1Evidence = `- 命中异常关键字: "${hit}"\n- URL: ${url || "未提供"}`;
    } else if (url) {
      l1Status = "PASS";
      l1Evidence = `- URL: ${url}\n- 日志中未命中 net::ERR、403 Forbidden、502 Bad Gateway。`;
    } else {
      l1Evidence = `- 未提供目标网页或网络连接相关日志数据。`;
    }

    // 2. Level 2: Sandbox environment
    const l2Keywords = ["modulenotfounderror", "playwright install", "chromium not found", "python not found", "permission denied", "node not found"];
    let l2Status = "N/A";
    let l2Evidence = "";
    if (l2Keywords.some(k => combinedText.includes(k))) {
      l2Status = "FAIL";
      const hit = l2Keywords.find(k => combinedText.includes(k));
      l2Evidence = `- 命中环境异常关键字: "${hit}"`;
    } else if (combinedText.includes("playwright") || combinedText.includes("sync_api")) {
      const hasReq = combinedText.includes("requirements.txt") || combinedText.includes("pip") || combinedText.includes("package.json");
      if (!hasReq) {
        l2Status = "WARN";
        l2Evidence = `- old_script.py 中检测到 playwright.sync_api。\n- 上传材料未包含 requirements.txt / package.json / 环境截图。`;
      } else {
        l2Status = "PASS";
        l2Evidence = `- 脚本包含自动化依赖，并且检测到配套依赖配置文件。`;
      }
    } else if (url || oldScript) {
      l2Status = "PASS";
      l2Evidence = `- 环境审计通过，未检测到解释器或沙箱初始化报错。`;
    } else {
      l2Evidence = `- 未检测到运行沙箱或自动化脚本相关的材料。`;
    }

    // 3. Level 3: Human interaction / Selector
    const l3Keywords = ["timeouterror", "locator", "selector", "button", "click failed", "element not found", "login", "captcha", "验证码", "找不到按钮"];
    let l3Status = "N/A";
    let l3Evidence = "";
    if (l3Keywords.some(k => combinedText.includes(k))) {
      l3Status = "FAIL";
      const hit = l3Keywords.find(k => combinedText.includes(k));
      l3Evidence = `- 日志或脚本输入命中人机定位异常关键字: "${hit}"\n- 失败点集中在点击按钮或等待定位器阶段。`;
    } else if (url || oldScript) {
      l3Status = "PASS";
      l3Evidence = `- 未检测到人机交互或选择器定位超时异常。`;
    } else {
      l3Evidence = `- 未检测到人机元素动作事件日志。`;
    }

    // 4. Level 4: Mobile / Ops
    const l4Keywords = ["adb", "appium", "uiautomator2", "device", "runner", "worker", "queue", "task_id", "phone", "android"];
    let l4Status = "N/A";
    let l4Evidence = "";
    if (l4Keywords.some(k => combinedText.includes(k))) {
      const hit = l4Keywords.find(k => combinedText.includes(k));
      const isError = combinedText.includes("fail") || combinedText.includes("error") || combinedText.includes("disconnect") || combinedText.includes("offline");
      if (isError) {
        l4Status = "FAIL";
        l4Evidence = `- 命中移动端/调度特征且存在报错信息: "${hit}"`;
      } else {
        l4Status = "PASS";
        l4Evidence = `- 检测到移动端/调度运行特征: "${hit}"，运行状态良好。`;
      }
    } else {
      l4Status = "N/A";
      l4Evidence = `- 当前材料未发现移动端或调度运维证据（如 adb, appium, Runner, Worker 等）。`;
    }

    // Display Level 1
    setTimeout(() => {
      addLog(`[Level 1 · 协议层] ${l1Status}`, l1Status === "PASS" ? "success" : (l1Status === "FAIL" ? "error" : "warn"));
      addLog(`结论：${l1Status === "FAIL" ? "目标网页连接异常，可能是网络限制、证书失效或服务不可用。" : (l1Status === "PASS" ? "目标网页地址格式正常，未从材料中发现 403、502、DNS、SSL 等连接类错误。" : "未发现协议层报错。")}`, "info");
      addLog(`证据：\n${l1Evidence}`, "info");
      addLog(`影响：${l1Status === "FAIL" ? "任务无法发起首屏连接，故障级别高。" : "当前问题暂不优先判断为网络或协议层故障。"}`, "info");
      addLog(`建议：${l1Status === "FAIL" ? "检查网络配置、代理端口，或更新 TLS 合规包。" : "继续检查页面结构、登录态、选择器和运行环境。"}`, "info");
    }, 200);

    // Display Level 2
    setTimeout(() => {
      addLog(`[Level 2 · 环境沙箱] ${l2Status}`, l2Status === "PASS" ? "success" : (l2Status === "FAIL" ? "error" : "warn"));
      addLog(`结论：${l2Status === "FAIL" ? "自动化环境初始化异常，缺失必要的驱动或依赖库。" : (l2Status === "WARN" ? "材料中出现 Playwright 脚本，但未发现 requirements.txt 或浏览器安装信息。" : "本地执行沙箱与依赖检测环境无异常。")}`, "info");
      addLog(`证据：\n${l2Evidence}`, "info");
      addLog(`影响：${l2Status === "WARN" ? "新电脑或 Runner 上可能缺少依赖，导致脚本无法复现。" : (l2Status === "FAIL" ? "脚本无法在沙箱中成功拉起执行。" : "执行沙箱运行环境稳定，无副作用。")}`, "info");
      addLog(`建议：${l2Status === "WARN" ? "1. 检查 Python 版本。 2. 执行 playwright install。 3. 补充依赖清单到流程台账。" : (l2Status === "FAIL" ? "根据报错运行 pip install 安装所需依赖，或在设置中执行全面环境检查。" : "环境完好，无需手动调整。")}`, "info");
    }, 500);

    // Display Level 3
    setTimeout(() => {
      addLog(`[Level 3 · 人机行为] ${l3Status}`, l3Status === "PASS" ? "success" : (l3Status === "FAIL" ? "error" : "warn"));
      addLog(`结论：${l3Status === "FAIL" ? "高概率是选择器失效或页面结构变化导致的元素未加载超时。" : "人机交互行为链基本正常。"}`, "info");
      addLog(`证据：\n${l3Evidence}`, "info");
      addLog(`影响：${l3Status === "FAIL" ? "脚本无法继续执行，属于 RPA 高频故障。" : "当前无明显人机行为阻塞风险。"}`, "info");
      addLog(`建议：${l3Status === "FAIL" ? "1. 改用 role/text/placeholder 组合定位。\n2. 增加显式等待。\n3. 增加截图兜底或 OCR 辅助定位。\n4. 先生成受控恢复建议，再用测试账号或单条数据试跑。" : "保持现有定位器设计，持续观察。"}`, "info");
    }, 800);

    // Display Level 4
    setTimeout(() => {
      addLog(`[Level 4 · 移动/Ops] ${l4Status}`, l4Status === "PASS" ? "success" : (l4Status === "FAIL" ? "error" : "warn"));
      addLog(`结论：${l4Status === "FAIL" ? "手机连接丢失或调度队列分发异常。" : "当前材料未发现移动端或调度运维证据。"}`, "info");
      addLog(`证据：\n${l4Evidence}`, "info");
      addLog(`影响：${l4Status === "FAIL" ? "运维台账工作流无法正常下发调度到指定 Worker 机。" : "本次不判断为手机设备或运维调度问题。"}`, "info");
      addLog(`建议：${l4Status === "FAIL" ? "检查 adb 连线状态，或重启 8767 RPA Worker 脚本执行服务。" : "如果问题发生在手机或其他机器，请上传设备日志、Runner 日志或截图。"}`, "info");
    }, 1100);

    // Summary
    setTimeout(() => {
      let mainFailure = "选择器失效 / 页面结构变化";
      if (l1Status === "FAIL") mainFailure = "协议层网络/反爬拦截";
      else if (l2Status === "FAIL") mainFailure = "环境沙箱缺失依赖";
      else if (l4Status === "FAIL") mainFailure = "手机连接/调度服务异常";

      addLog(`[Diagnosis Summary]`, "success");
      addLog(`综合判断：本次问题最可能是「${mainFailure}」。`, "success");
      addLog(`严重程度：${l1Status === "FAIL" || l2Status === "FAIL" ? "高" : "中"}`, "success");
      addLog(`建议动作：先进入录制中心重新捕获关键按钮，或使用蓝色大按钮生成受控恢复建议。`, "success");
      addLog(`当前状态：本地预检完成，尚未执行真实运行。`, "success");

      // Update scorecard statuses
      l1El.textContent = l1Status;
      l1El.className = "scorecard-status " + (l1Status === "PASS" ? "status-pass" : (l1Status === "FAIL" ? "status-fail" : (l1Status === "WARN" ? "status-warn" : "")));

      l2El.textContent = l2Status;
      l2El.className = "scorecard-status " + (l2Status === "PASS" ? "status-pass" : (l2Status === "FAIL" ? "status-fail" : (l2Status === "WARN" ? "status-warn" : "")));

      l3El.textContent = l3Status;
      l3El.className = "scorecard-status " + (l3Status === "PASS" ? "status-pass" : (l3Status === "FAIL" ? "status-fail" : (l3Status === "WARN" ? "status-warn" : "")));

      l4El.textContent = l4Status;
      l4El.className = "scorecard-status " + (l4Status === "PASS" ? "status-pass" : (l4Status === "FAIL" ? "status-fail" : (l4Status === "WARN" ? "status-warn" : "")));

      // Audit Overview
      summaryDesc.innerHTML = `预检完成：高概率为${mainFailure}。当前仅生成建议，尚未执行真实运行。`;

      // Solution Center
      codeContent.textContent = `# 本地预检结果\n\n已识别潜在恢复方向，但尚未执行真实运行。\n\n建议方向：\n1. 替换失效 selector。\n2. 增加显式等待。\n3. 增加截图/OCR兜底。\n4. 检查登录态和权限。\n\n如需生成可试跑的恢复草稿，请点击上方蓝色按钮：\n「生成预检建议」`;
      document.getElementById("code-safeguard-bar").style.display = "none";
    }, 1400);
  }

  btnAnalyze.addEventListener("click", async () => {
    const url = urlInput.value.trim();
    const oldScript = oldScriptInput.value.trim();

    if (!url && !oldScript) {
      await openNoticeDialog({ title: "缺少材料", message: "请至少输入目标网页链接、旧脚本、报错日志或动作步骤。", tone: "info" });
      return;
    }

    const lower = oldScript.toLowerCase();
    const hasError = lower.includes("error") || lower.includes("failed") || lower.includes("timeout") || lower.includes("not found");
    termLogs.innerHTML = "";
    addLog("[System] 启动本地 RPA 恢复分析：只分析录制、步骤、证据和可续跑方案。", "info");
    if (url) addLog(`[Level 1] 目标地址已记录：${url}`, "success");
    setTimeout(() => addLog("[Level 2] 检查登录态、页面加载、弹窗遮挡和人工接管点。", "info"), 300);
    if (oldScript) {
      setTimeout(() => addLog(hasError ? "[Level 3] 发现失败日志，优先生成显式等待、备用定位和失败证据。" : "[Level 3] 已导入动作步骤，生成可回放的 Playwright / 影刀 / Appium 草稿。", hasError ? "warn" : "success"), 600);
    }
    setTimeout(() => addLog("[Level 4] 生成步骤契约：成功标准、产物路径、重试次数、可否续跑。", "success"), 900);

    setTimeout(() => {
      addLog("[System] 受控恢复建议已生成。遇到验证码、滑块、登录失效或风险提示时会暂停并保留证据，不做破解。", "success");
      l1El.textContent = url ? "PASS" : "N/A";
      l1El.className = url ? "scorecard-status status-pass" : "scorecard-status";
      l2El.textContent = "CHECK";
      l2El.className = "scorecard-status status-warn";
      l3El.textContent = hasError ? "FIX PLAN" : "READY";
      l3El.className = "scorecard-status status-pass";
      l4El.textContent = "MANUAL GATE";
      l4El.className = "scorecard-status status-warn";
      summaryDesc.innerHTML = [
        "<strong>受控恢复建议报告</strong>:",
        "1. 生成可回放脚本草稿，重点补齐等待、定位、截图和日志。",
        "2. 对登录、弹窗、验证码/滑块、权限不足等风险点设置人工接管。",
        "3. 保存动作必须有页面提示或配置的提交接口响应作为成功标准。"
      ].join("<br>");
      const safeguardBar = document.getElementById("code-safeguard-bar");
      if (safeguardBar) safeguardBar.style.display = "none";
      generateUnifiedRecipe(url, oldScript, hasError);
    }, 1300);
  });

  function addLog(msg, type) {
    const line = document.createElement("div");
    line.className = "terminal-line";
    if (type === "success") line.classList.add("terminal-success");
    if (type === "error") line.classList.add("terminal-error");
    if (type === "warn") line.classList.add("terminal-warn");
    line.textContent = msg;
    termLogs.appendChild(line);
    termLogs.scrollTop = termLogs.scrollHeight;
  }

  function generateUnifiedRecipe(targetUrl, oldScript, hasError) {
    const safeUrl = targetUrl || "https://example.com";
    solutions["python-playwright"] = buildPlaywrightRecoveryRecipe(safeUrl, hasError);
    solutions["shadowbot-js"] = buildYingdaoRecoveryRecipe(safeUrl, hasError);
    solutions["appium-mobile"] = buildAppiumRecoveryRecipe(hasError);
    updateCodeBlock();
  }

  function buildPlaywrightRecoveryRecipe(targetUrl, hasError) {
    return `from pathlib import Path
from playwright.sync_api import sync_playwright, TimeoutError as PlaywrightTimeoutError

TARGET_URL = ${JSON.stringify(targetUrl)}
EVIDENCE_DIR = Path("outputs/web_replay/latest")
EVIDENCE_DIR.mkdir(parents=True, exist_ok=True)

RISK_TEXTS = ["验证码", "滑块", "扫码登录", "重新登录", "安全验证", "稍后再试", "访问受限"]
AUTO_CLOSE_TEXTS = ["跳过", "关闭", "稍后", "我知道了", "Skip", "Not now", "Close"]

def save_evidence(page, name):
    page.screenshot(path=str(EVIDENCE_DIR / f"{name}.png"), full_page=True)
    (EVIDENCE_DIR / f"{name}.html").write_text(page.content(), encoding="utf-8")

def close_common_popups(page):
    page.keyboard.press("Escape")
    for text in AUTO_CLOSE_TEXTS:
        locator = page.get_by_text(text, exact=False)
        if locator.count():
            locator.first.click(timeout=1000)
            return True
    close_btn = page.locator("button[aria-label*='close'], button[aria-label*='关闭'], .close, .modal-close").first
    if close_btn.count():
        close_btn.click(timeout=1000)
        return True
    return False

def require_no_manual_gate(page):
    body = page.inner_text("body")
    hit = next((text for text in RISK_TEXTS if text in body), "")
    if hit:
        save_evidence(page, "manual_gate")
        raise RuntimeError(f"需要人工处理后续跑: {hit}")

def click_when_ready(page, selector_or_text, name):
    close_common_popups(page)
    require_no_manual_gate(page)
    target = page.locator(selector_or_text).first
    if selector_or_text.startswith("text="):
        target = page.get_by_text(selector_or_text[5:], exact=False).first
    target.wait_for(state="visible", timeout=15000)
    target.click()
    save_evidence(page, name)

with sync_playwright() as p:
    browser = p.chromium.launch(headless=False)
    context = browser.new_context(storage_state="outputs/auth/state.json" if Path("outputs/auth/state.json").exists() else None)
    page = context.new_page()
    try:
        page.goto(TARGET_URL, wait_until="domcontentloaded")
        close_common_popups(page)
        require_no_manual_gate(page)
        # TODO: 把录制到的步骤按顺序填到这里。
        # click_when_ready(page, "text=发布笔记", "step_001")
        save_evidence(page, "finished")
    except PlaywrightTimeoutError as exc:
        save_evidence(page, "timeout")
        raise RuntimeError("元素等待超时，请重新录制该步骤或补充备用定位") from exc
    finally:
        context.storage_state(path="outputs/auth/state.json")
        browser.close()
`;
  }

  function buildYingdaoRecoveryRecipe(targetUrl, hasError) {
    return `影刀步骤草稿

目标页面：${targetUrl || "未填写"}

1. 打开网页，并等待页面完成加载。
2. 如果出现“跳过 / 关闭 / 稍后 / 我知道了 / Skip / Not now / Close”，先关闭浮层。
3. 如果出现“扫码登录 / 验证码 / 滑块 / 安全验证”，暂停流程，截图留证，人工处理后从当前步骤续跑。
4. 每个点击步骤都设置成功标准：目标元素出现、页面 URL 变化、保存成功提示、或指定接口返回成功。
5. 每个保存/提交动作后输出截图、页面标题、当前 URL 和步骤日志。
${hasError ? "6. 旧脚本存在失败日志，建议先替换失败步骤的定位方式，再试跑一条数据。" : "6. 先用一条测试数据 dry-run，确认无误后再入队批量。"}
`;
  }

  function buildAppiumRecoveryRecipe(hasError) {
    return `from pathlib import Path
from appium import webdriver
from appium.options.common import AppiumOptions
from appium.webdriver.common.appiumby import AppiumBy

EVIDENCE_DIR = Path("outputs/android_replay/latest")
EVIDENCE_DIR.mkdir(parents=True, exist_ok=True)

def save_evidence(driver, name):
    driver.save_screenshot(str(EVIDENCE_DIR / f"{name}.png"))
    (EVIDENCE_DIR / f"{name}.xml").write_text(driver.page_source, encoding="utf-8")

def auto_handle_permission_popups(driver):
    texts = ["允许", "仅在使用中允许", "确定", "跳过", "稍后", "我知道了"]
    for text in texts:
        els = driver.find_elements(AppiumBy.ANDROID_UIAUTOMATOR, f'new UiSelector().textContains("{text}")')
        if els:
            els[0].click()
            return True
    return False

def safe_switch_to_webview(driver):
    for ctx in driver.contexts:
        if "WEBVIEW" in ctx:
            driver.switch_to.context(ctx)
            return True
    return False

options = AppiumOptions()
options.set_capability("platformName", "Android")
options.set_capability("automationName", "UiAutomator2")
options.set_capability("noReset", True)

driver = webdriver.Remote("http://127.0.0.1:4723", options=options)
try:
    auto_handle_permission_popups(driver)
    save_evidence(driver, "start")
    # TODO: 把真机录制到的 Appium 步骤填到这里。
    # 遇到登录、验证码、滑块、风险提示时：截图留证，人工处理，处理后继续当前步骤。
    safe_switch_to_webview(driver)
    save_evidence(driver, "finished")
finally:
    driver.quit()
`;
  }

  const solutions = {
    "python-playwright": "",
    "shadowbot-js": "",
    "appium-mobile": ""
  };

  function updateCodeBlock() {
    let raw = solutions[currentLang] || "";
    codeContent.textContent = raw;
  }

  codeTabs.forEach((tab) => {
    tab.addEventListener("click", () => {
      codeTabs.forEach((t) => t.classList.remove("active-code-tab"));
      tab.classList.add("active-code-tab");
      currentLang = tab.getAttribute("data-lang");
      updateCodeBlock();
    });
  });

  if (copyBtn) {
    copyBtn.addEventListener("click", async () => {
      await copyTextToClipboard(codeContent.textContent);
      copyBtn.textContent = "Copied!";
      setTimeout(() => { copyBtn.textContent = "Copy"; }, 1500);
    });
  }

  // Dashboard manual import form logic
  const btnSubmitImport = document.getElementById("btn-submit-import");
  const btnSelectFolderImport = document.getElementById("btn-select-folder-import");
  const msgEl = document.getElementById("import-msg");

  async function performImport(path) {
    if (!path) return;
    msgEl.style.color = "#d97706";
    msgEl.textContent = "⏳ 正在导入报告，请稍候...";

    try {
      const token = window.CONSOLE_TOKEN || "";
      const res = await fetch("/api/import-report", {
        method: "POST",
        credentials: "same-origin",
        headers: {
          "Content-Type": "application/json",
          "X-Console-Token": token,
          "X-CSRF-Token": window.CONSOLE_CSRF_TOKEN || ""
        },
        body: JSON.stringify({ path: path })
      });

      const data = await res.json();
      if (data.status === "ok") {
        msgEl.style.color = "#10b981";
        msgEl.textContent = `✅ 导入成功！报告ID: ${data.report_id}。正在刷新...`;
        setTimeout(() => {
          window.location.reload();
        }, 1200);
      } else {
        msgEl.style.color = "#ef4444";
        msgEl.textContent = `❌ 导入失败: ${data.error || "未知错误"}`;
      }
    } catch (err) {
      msgEl.style.color = "#ef4444";
      msgEl.textContent = `❌ 接口请求异常: ${err.message || err}`;
    }
  }

  if (btnSelectFolderImport) {
    btnSelectFolderImport.addEventListener("click", async () => {
      msgEl.style.color = "#0ea5e9";
      msgEl.textContent = "⏳ 正在打开本地窗口，请选择文件夹...";

      try {
        const token = window.CONSOLE_TOKEN || "";
        const res = await fetch("/api/select-folder", {
          method: "POST",
          credentials: "same-origin",
          headers: {
            "Content-Type": "application/json",
            "X-Console-Token": token,
            "X-CSRF-Token": window.CONSOLE_CSRF_TOKEN || ""
          },
          body: JSON.stringify({})
        });
        const data = await res.json();
        if (data.status === "ok" && data.path) {
          msgEl.style.color = "#10b981";
          msgEl.textContent = `📂 已选择路径: ${data.path}`;
          await performImport(data.path);
        } else if (data.status === "ok" && !data.path) {
          msgEl.style.color = "#cbd5e1";
          msgEl.textContent = "已取消选择文件夹。";
        } else {
          msgEl.style.color = "#ef4444";
          msgEl.textContent = `❌ 选择文件夹失败: ${data.error || "未知错误"}`;
        }
      } catch (err) {
        msgEl.style.color = "#ef4444";
        msgEl.textContent = `❌ 请求文件夹选择异常: ${err.message || err}`;
      }
    });
  }

  if (btnSubmitImport) {
    btnSubmitImport.addEventListener("click", async () => {
      const pathInput = document.getElementById("import-report-path");
      const path = pathInput.value.trim();

      if (!path) {
        msgEl.style.color = "#ef4444";
        msgEl.textContent = "⚠️ 请输入要导入的诊断报告文件夹路径！";
        return;
      }

      await performImport(path);
    });
  }

  // ==========================================
  // RPA Recording Center Logic (🎥 RPA 录制中心)
  // ==========================================
  let recordSteps = [];

  let templateDataBinding = {
    type: "feishu",
    connectionId: "",
    appToken: "",
    tableId: "",
    viewId: "",
    keyField: "商品ID",
    statusField: "状态",
    statusValue: "待发布",
    serverPath: "",
    waitMode: "element_visible",
    waitTimeoutMs: 15000,
    verifyMode: "auto",
    verifyTarget: "",
    verifyValue: ""
  };

  let sampleDataRow = {};

  const stepsContainer = document.getElementById("record-steps-list");
  const btnAddStep = document.getElementById("btn-record-add-step");
  const btnStartRecord = document.getElementById("btn-record-start");
  const btnStopRecord = document.getElementById("btn-record-stop");
  const btnRecordReplay = document.getElementById("btn-record-replay");
  const btnRecordReplayStop = document.getElementById("btn-record-replay-stop");
  const btnRecordGenerate = document.getElementById("btn-record-generate");
  const simpleRecordUrl = document.getElementById("simple-record-url");
  const btnSimpleStartRecording = document.getElementById("btn-simple-start-recording");
  const btnSimpleStopRecording = document.getElementById("btn-simple-stop-recording");
  const btnSimpleReopenBrowser = document.getElementById("btn-simple-reopen-browser");
  const btnSimpleShowAdvanced = document.getElementById("btn-simple-show-advanced");
  const btnSimpleOpenWorkbench = document.getElementById("btn-simple-open-workbench");
  const simpleRecordingStatus = document.getElementById("simple-recording-status");
  const simpleAccountStatus = document.getElementById("simple-account-status");
  const simpleAccountSelect = document.getElementById("simple-account-select");
  const simpleAccountLabel = document.getElementById("simple-account-label");
  const simpleAccountUsername = document.getElementById("simple-account-username");
  const simpleAccountPassword = document.getElementById("simple-account-password");
  const btnSimpleSaveAccount = document.getElementById("btn-simple-save-account");
  const simpleRiskStatus = document.getElementById("simple-risk-status");
  const btnSimpleRiskScan = document.getElementById("btn-simple-risk-scan");
  const simpleSopStatus = document.getElementById("simple-sop-status");
  const btnSimpleBuildSop = document.getElementById("btn-simple-build-sop");
  const advancedRecordingOptions = document.getElementById("advanced-recording-options");
  const recordingAdvancedWorkbench = document.getElementById("recording-advanced-workbench");
  const recordStatusIndicator = document.getElementById("record-status-indicator");
  const recordStatusText = document.getElementById("record-status-text");
  const recordCodeContent = document.getElementById("record-code-content");
  const btnCopyRecordCode = document.getElementById("btn-copy-record-code");
  const recordExportTabs = Array.from(document.querySelectorAll(".record-export-tab"));
  const btnRecordTestRun = document.getElementById("btn-record-testrun");
  const btnRecordAutoRepair = document.getElementById("btn-record-auto-repair");
  const recordApkMaterialInput = document.getElementById("record-apk-material-input");
  const recordApkMaterialFile = document.getElementById("record-apk-material-file");
  const btnRecordImportApkMaterial = document.getElementById("btn-record-import-apk-material");
  const btnRecordUploadApkMaterial = document.getElementById("btn-record-upload-apk-material");
  const recordTestRunBadge = document.getElementById("record-testrun-badge");
  const recordTestLogs = document.getElementById("record-testrun-logs");
  const btnSaveToOps = document.getElementById("btn-save-to-ops");
  const btnBindDatasource = document.getElementById("btn-bind-datasource");
  const dataBindingPanel = document.getElementById("data-binding-panel");
  const btnBindingClose = document.getElementById("btn-binding-close");
  const bindingTypeButtons = Array.from(document.querySelectorAll(".binding-type-btn"));
  const bindingFeishuFields = document.getElementById("binding-feishu-fields");
  const bindingExcelFields = document.getElementById("binding-excel-fields");
  const btnBindingSelectExcel = document.getElementById("btn-binding-select-excel");
  const bindingExcelFileInput = document.getElementById("binding-excel-file-input");
  const bindingExcelFileName = document.getElementById("binding-excel-file-name");
  const bindingFeishuConn = document.getElementById("binding-feishu-conn");
  const bindingAppToken = document.getElementById("binding-app-token");
  const bindingTableId = document.getElementById("binding-table-id");
  const bindingViewId = document.getElementById("binding-view-id");
  const bindingKeyField = document.getElementById("binding-key-field");
  const bindingStatusField = document.getElementById("binding-status-field");
  const bindingStatusValue = document.getElementById("binding-status-value");
  const bindingWebTemplate = document.getElementById("binding-web-template");
  const bindingTaskTemplate = document.getElementById("binding-task-template");
  const bindingTaskTemplateHint = document.getElementById("binding-task-template-hint");
  const btnBindingApplyTaskTemplate = document.getElementById("btn-binding-apply-task-template");
  const btnBindingPreviewFields = document.getElementById("btn-binding-preview-fields");
  const btnBindingSuggestVars = document.getElementById("btn-binding-suggest-vars");
  const btnBindingApplyVars = document.getElementById("btn-binding-apply-vars");
  const btnBindingRunBatch = document.getElementById("btn-binding-run-batch");
  const btnBindingWritebackTest = document.getElementById("btn-binding-writeback-test");
  const btnBindingExportFlow = document.getElementById("btn-binding-export-flow");
  const btnBindingExportResults = document.getElementById("btn-binding-export-results");
  const btnBindingSave = document.getElementById("btn-binding-save");
  const bindingTestRow = document.getElementById("binding-test-row");
  const bindingTestRowContent = document.getElementById("binding-test-row-content");
  const bindingFieldPreview = document.getElementById("binding-field-preview");
  const bindingVariableSuggestions = document.getElementById("binding-variable-suggestions");
  const bindingBatchResults = document.getElementById("binding-batch-results");
  const bindingBatchSummary = document.getElementById("binding-batch-summary");
  const bindingBatchResultsContent = document.getElementById("binding-batch-results-content");
  const bindingBatchSimpleStatus = document.getElementById("binding-batch-simple-status");
  const webPipelineStatus = document.getElementById("web-pipeline-status");
  const bindingWaitMode = document.getElementById("binding-wait-mode");
  const bindingWaitTimeout = document.getElementById("binding-wait-timeout");
  const bindingVerifyMode = document.getElementById("binding-verify-mode");
  const bindingVerifyTarget = document.getElementById("binding-verify-target");
  const bindingVerifyValue = document.getElementById("binding-verify-value");
  let selectedExcelFile = null;
  let dataSourceRows = [];
  let batchRunResults = [];
  let webWritebackStatus = "";
  let webTaskTemplates = [];

  const recordBrowserBox = document.getElementById("record-browser-box");
  const recordIframe = document.getElementById("record-iframe");
  const recordOverlay = document.getElementById("record-placeholder-overlay");
  const recordModeSwitch = document.getElementById("record-mode-switch");
  const recordExportTabsContainer = document.getElementById("record-export-tabs");
  const recordApkRepairPanel = document.getElementById("record-apk-repair-panel");
  const recordModeButtons = Array.from(document.querySelectorAll(".record-mode-btn"));
  const recordExternalCurrentUrl = document.getElementById("record-external-current-url");
  const recordExternalEventCount = document.getElementById("record-external-event-count");
  const recordExternalLastEvent = document.getElementById("record-external-last-event");
  const recordExternalVisualEvidence = document.getElementById("record-external-visual-evidence");
  const recordExternalScreenshot = document.getElementById("record-external-screenshot");
  const lastById = (id) => {
    const matches = Array.from(document.querySelectorAll(`[id="${id}"]`));
    return matches.length ? matches[matches.length - 1] : null;
  };
  const androidRecorderPanel = lastById("android-recorder-panel");
  const androidDeviceSelect = lastById("android-device-select");
  const androidDeviceScreen = lastById("android-device-screen");
  const androidScreenEmpty = lastById("android-screen-empty");
  const androidDeviceStatus = lastById("android-device-status");
  const androidUiautomatorSummary = lastById("android-uiautomator-summary");
  const androidScriptPreview = lastById("android-script-preview");
  const btnAndroidScan = lastById("btn-android-scan");
  const btnAndroidConnectMumu = lastById("btn-android-connect-mumu");
  const btnAndroidRefreshScreen = lastById("btn-android-refresh-screen");
  const btnAndroidDumpUi = lastById("btn-android-dump-ui");
  const btnAndroidLiveMirror = lastById("btn-android-live-mirror");
  const btnAndroidScreenRecord = lastById("btn-android-screen-record");
  const btnAndroidScreenRecordStop = lastById("btn-android-screen-record-stop");
  const btnAndroidOptimizeLocators = lastById("btn-android-optimize-locators");
  const btnAndroidReplayNext = lastById("btn-android-replay-next");
  const btnAndroidReplayContinuous = lastById("btn-android-replay-continuous");
  const btnAndroidReplayStop = lastById("btn-android-replay-stop");
  const androidReplaySpeed = lastById("android-replay-speed");
  const btnAndroidAppiumCheck = lastById("btn-android-appium-check");
  const btnAndroidAppiumDryRun = lastById("btn-android-appium-dry-run");
  const btnAndroidSwipeUp = lastById("btn-android-swipe-up");
  const btnAndroidLongPress = lastById("btn-android-long-press");
  const btnAndroidBack = lastById("btn-android-back");
  const btnAndroidClearSession = lastById("btn-android-clear-session");
  const androidDeviceLedger = lastById("android-device-ledger");
  const btnAndroidRefreshLedger = lastById("btn-android-refresh-ledger");
  const btnAndroidSaveResult = lastById("btn-android-save-result");
  const btnAndroidArchiveFailure = lastById("btn-android-archive-failure");
  const locatorEditStrategy = lastById("locatorEditStrategy");
  const locatorEditValue = lastById("locatorEditValue");
  const btnAndroidApplyLocator = lastById("btn-android-apply-locator");
  let isRecording = false;
  let recordMode = "external";
  let activeRecordExportTab = "playwright";
  let latestPlaywrightScript = "# 等待开始录制或导入数据后生成 Playwright 脚本...";
  let latestAdbScript = "# Android ADB 回放脚本会在这里生成";
  let latestAppiumScript = "# Android Appium Python 脚本会在这里生成";
  let latestYingdaoScript = "# 影刀步骤会在这里生成";
  let externalRecordingSessionId = "";
  let externalRecordingPollTimer = null;
  let androidTouchSessionId = "";
  let androidTouchLastSeq = 0;
  let androidTouchPollTimer = null;
  let androidScreenSize = { width: 1080, height: 1920 };
  let latestAndroidUiXml = "";
  let latestAndroidUiNodes = [];
  let androidReplayCursor = 0;
  let androidReplayRunning = false;
  let androidReplayStopRequested = false;
  let activeReplayStepIndex = null;
  let activeReplayStepStatus = "";
  let recordReplayRunning = false;
  let recordReplayStopRequested = false;
  let androidMirrorSessionId = "";
  let androidScreenRecordSessionId = "";

  function isFeishuConnectionVerified(connectionId) {
    if (!connectionId || !opsSettings || !Array.isArray(opsSettings.feishu_connections)) return false;
    const conn = opsSettings.feishu_connections.find((item) => item.id === connectionId);
    return Boolean(conn && /^检测通过/.test(String(conn.status || "")));
  }

  function getDatasourceBindingState() {
    const type = templateDataBinding.type || "feishu";
    const hasRows = dataSourceRows.length > 0;
    if (type === "excel") {
      if (templateDataBinding.serverPath || selectedExcelFile || hasRows) {
        return { connected: true, detail: "Excel/CSV 已导入" };
      }
      return { connected: false, detail: "未绑定" };
    }
    if (hasRows && (templateDataBinding.serverPath || templateDataBinding.connectionId || (templateDataBinding.appToken && templateDataBinding.tableId))) {
      return { connected: true, detail: "飞书已拉取数据" };
    }
    if (templateDataBinding.connectionId && isFeishuConnectionVerified(templateDataBinding.connectionId) && templateDataBinding.appToken && templateDataBinding.tableId) {
      return { connected: true, detail: "飞书已检测" };
    }
    if (templateDataBinding.connectionId || templateDataBinding.appToken || templateDataBinding.tableId) {
      return { connected: false, detail: "飞书未验证" };
    }
    return { connected: false, detail: "未绑定" };
  }

  function makeAndroidControlButton(id, label, style) {
    const existing = lastById(id);
    if (existing) return existing;
    if (!btnAndroidAppiumDryRun || !btnAndroidAppiumDryRun.parentElement) return null;
    const button = document.createElement("button");
    button.id = id;
    button.type = "button";
    button.textContent = label;
    button.setAttribute("style", style);
    btnAndroidAppiumDryRun.parentElement.insertBefore(button, btnAndroidAppiumDryRun.nextSibling);
    return button;
  }

  const btnAndroidAutoCalibrate = makeAndroidControlButton(
    "btn-android-auto-calibrate",
    "坐标校准",
    "background: #fff7ed; color: #c2410c; border: 1.5px solid #fed7aa; padding: 8px 12px; border-radius: 8px; font-weight: 700; cursor: pointer;"
  );
  const btnAndroidTouchListen = makeAndroidControlButton(
    "btn-android-touch-listen",
    "监听手机点击",
    "background: #0f766e; color: white; border: none; padding: 8px 12px; border-radius: 8px; font-weight: 700; cursor: pointer;"
  );
  const androidTouchListenStatus = (() => {
    const existing = lastById("android-touch-listen-status");
    if (existing) return existing;
    if (!btnAndroidAppiumDryRun || !btnAndroidAppiumDryRun.parentElement) return null;
    const node = document.createElement("div");
    node.id = "android-touch-listen-status";
    node.style.cssText = "font-size: 12.5px; color: #0f766e; background: #f0fdfa; border: 1px solid #99f6e4; border-radius: 8px; padding: 8px 10px; margin: 0 0 10px; display: none; width: 100%;";
    node.textContent = "手机点击监听未启动。";
    btnAndroidAppiumDryRun.parentElement.parentElement.insertBefore(node, btnAndroidAppiumDryRun.parentElement.nextSibling);
    return node;
  })();

  function escapeHtml(value) {
    return String(value ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  async function runWithButtonBusy(button, busyText, task) {
    if (!button) return task();
    const oldText = button.textContent;
    const oldDisabled = button.disabled;
    button.disabled = true;
    button.textContent = busyText;
    button.style.opacity = "0.72";
    try {
      return await task();
    } finally {
      button.disabled = oldDisabled;
      button.textContent = oldText;
      button.style.opacity = "";
    }
  }

  function showAndroidActionStatus(message, level = "info") {
    if (!androidTouchListenStatus) return;
    const styles = {
      ok: ["#065f46", "#ecfdf5", "#6ee7b7"],
      warn: ["#92400e", "#fffbeb", "#fcd34d"],
      error: ["#991b1b", "#fef2f2", "#fecaca"],
      info: ["#0f766e", "#f0fdfa", "#99f6e4"],
    };
    const [color, bg, border] = styles[level] || styles.info;
    androidTouchListenStatus.style.display = "block";
    androidTouchListenStatus.style.color = color;
    androidTouchListenStatus.style.background = bg;
    androidTouchListenStatus.style.borderColor = border;
    androidTouchListenStatus.textContent = message;
  }

  function getSampleFields() {
    return Object.keys(sampleDataRow).filter((key) => key !== "record_id");
  }

  function fieldOptionsHtml(selected) {
    const options = ['<option value="">不绑定字段</option>'];
    getSampleFields().forEach((field) => {
      options.push(`<option value="${escapeHtml(field)}" ${field === selected ? "selected" : ""}>${escapeHtml(field)}</option>`);
    });
    return options.join("");
  }

  function locatorStrategyForDisplay(step) {
    if (step && step.locatorDraftStrategy) return step.locatorDraftStrategy;
    const strategy = step && step.locator && step.locator.strategy;
    if (strategy === "id" || strategy === "accessibility_id" || strategy === "android_uiautomator_text" || strategy === "android_uiautomator_text_class") return strategy;
    return "";
  }

  function locatorStrategyOptionsHtml(selected) {
    const options = [
      ["", "使用原定位"],
      ["id", "控件 ID"],
      ["accessibility_id", "按钮描述"],
      ["android_uiautomator_text", "界面文字"],
      ["android_uiautomator_text_class", "文字 + 类型"],
    ];
    return options
      .map(([value, label]) => `<option value="${value}" ${value === selected ? "selected" : ""}>${label}</option>`)
      .join("");
  }

  function locatorValueForDisplay(step) {
    if (step && step.locatorDraftValue) return step.locatorDraftValue;
    const locator = step && step.locator;
    if (!locator || !locator.value) return "";
    const value = String(locator.value);
    if (locator.strategy === "android_uiautomator_text") {
      const match = value.match(/text\("([\s\S]*)"\)/);
      if (match) return match[1].replace(/\\"/g, '"');
    }
    if (locator.strategy === "android_uiautomator_text_class") {
      const textMatch = value.match(/text\("([\s\S]*?)"\)/);
      const classMatch = value.match(/className\("([\s\S]*?)"\)/);
      const text = textMatch ? textMatch[1].replace(/\\"/g, '"') : "";
      const cls = classMatch ? classMatch[1].replace(/\\"/g, '"') : "";
      return [text, cls].filter(Boolean).join(" + ");
    }
    return value;
  }

  function nodeField(node, frontendKey, backendKey) {
    if (!node) return "";
    return String(node[frontendKey] || node[backendKey] || "").trim();
  }

  function stepNodeValue(step, frontendKey, backendKey) {
    return nodeField(step && step.node, frontendKey, backendKey);
  }

  function isObfuscatedAndroidId(value) {
    return String(value || "").includes("resource_name_obfuscated");
  }

  function isWeakAndroidResourceId(value) {
    const text = String(value || "").trim();
    return !text || text === "android:id/content" || isObfuscatedAndroidId(text);
  }

  function isStableAndroidText(value) {
    const text = String(value || "").trim();
    if (!isUsefulHumanLocatorText(text)) return false;
    if (text.length > 16) return false;
    if (/[，。！？,.!?]/.test(text)) return false;
    return true;
  }

  function displayValueFromLocator(locator) {
    if (!locator || !locator.strategy) return "";
    return locatorValueForDisplay({ locator });
  }

  function suggestLocatorValueForStrategy(step, strategy) {
    const currentLocator = step && step.locator;
    if (!strategy) return displayValueFromLocator(currentLocator);
    if (currentLocator && currentLocator.strategy === strategy) {
      const currentValue = displayValueFromLocator(currentLocator);
      if (currentValue) return currentValue;
    }
    if (strategy === "id") {
      const id = stepNodeValue(step, "resource-id", "resource_id") || (currentLocator && currentLocator.strategy === "id" ? displayValueFromLocator(currentLocator) : "");
      return isWeakAndroidResourceId(id) ? "" : id;
    }
    if (strategy === "accessibility_id") {
      return stepNodeValue(step, "content-desc", "content_desc") || (currentLocator && currentLocator.strategy === "accessibility_id" ? displayValueFromLocator(currentLocator) : "");
    }
    if (strategy === "android_uiautomator_text") {
      const text = stepNodeValue(step, "text", "text");
      return isStableAndroidText(text) ? text : "";
    }
    if (strategy === "android_uiautomator_text_class") {
      const text = stepNodeValue(step, "text", "text");
      const className = stepNodeValue(step, "class", "class_name") || "android.widget.Button";
      return isStableAndroidText(text) ? `${text} + ${className}` : "";
    }
    return "";
  }

  function toAndroidLocatorValue(strategy, rawValue) {
    const value = String(rawValue || "").trim();
    if (!value) return "";
    if (strategy === "android_uiautomator_text" && !value.startsWith("new UiSelector()")) {
      return `new UiSelector().text(${JSON.stringify(value)})`;
    }
    if (strategy === "android_uiautomator_text_class" && !value.startsWith("new UiSelector()")) {
      const parts = value.split("+").map((item) => item.trim()).filter(Boolean);
      const text = parts[0] || value;
      const className = parts[1] || "android.widget.Button";
      return `new UiSelector().text(${JSON.stringify(text)}).className(${JSON.stringify(className)})`;
    }
    return value;
  }

  function setStepLocatorFromFields(step, strategy, rawValue) {
    if (!step) return;
    step.locatorDraftStrategy = strategy || "";
    step.locatorDraftValue = String(rawValue || "").trim();
    const value = toAndroidLocatorValue(strategy, rawValue);
    if (!strategy || !value) {
      if (!strategy) {
        step.locator = null;
        step.locatorDraftStrategy = "";
        step.locatorDraftValue = "";
      }
      return;
    }
    const appiumBy = strategy === "id"
      ? "AppiumBy.ID"
      : (strategy === "accessibility_id" ? "AppiumBy.ACCESSIBILITY_ID" : "AppiumBy.ANDROID_UIAUTOMATOR");
    step.locator = {
      strategy,
      value,
      appium_by: appiumBy,
      label: `${strategy}:${value}`,
      manual: true,
    };
    step.locatorDraftStrategy = "";
    step.locatorDraftValue = "";
  }

  function isUsefulHumanLocatorText(value) {
    const text = String(value || "").trim();
    if (!text) return false;
    if (text.includes("resource_name_obfuscated")) return false;
    if (/^[a-zA-Z_][\w.]*:id\//.test(text)) return false;
    if (/^com\.[\w.]+/.test(text)) return false;
    if (/^android\.[\w.]+/.test(text)) return false;
    if (/^\d+,\d+$/.test(text)) return false;
    return /[\u4e00-\u9fa5A-Za-z0-9]/.test(text);
  }

  function parseAndroidUiNodes(xml) {
    const nodes = [];
    const source = String(xml || "");
    const nodeMatches = source.match(/<node\b[^>]*>/g) || [];
    nodeMatches.forEach((raw) => {
      const attrs = {};
      raw.replace(/([\w:-]+)="([^"]*)"/g, (_, key, value) => {
        attrs[key] = value.replace(/&quot;/g, '"').replace(/&amp;/g, "&").replace(/&lt;/g, "<").replace(/&gt;/g, ">");
        return "";
      });
      const bounds = String(attrs.bounds || "").match(/\[(\d+),(\d+)\]\[(\d+),(\d+)\]/);
      if (bounds) {
        attrs.left = Number(bounds[1]);
        attrs.top = Number(bounds[2]);
        attrs.right = Number(bounds[3]);
        attrs.bottom = Number(bounds[4]);
        attrs.cx = Math.round((attrs.left + attrs.right) / 2);
        attrs.cy = Math.round((attrs.top + attrs.bottom) / 2);
      }
      nodes.push(attrs);
    });
    return nodes;
  }

  function nodeContainsPoint(node, x, y) {
    return Number.isFinite(node.left) && x >= node.left && x <= node.right && y >= node.top && y <= node.bottom;
  }

  function nodeDistanceToPoint(node, x, y) {
    if (!Number.isFinite(node.cx) || !Number.isFinite(node.cy)) return Number.MAX_SAFE_INTEGER;
    return Math.abs(node.cx - x) + Math.abs(node.cy - y);
  }

  function countNodeAttr(nodes, attr, value) {
    if (!value) return 0;
    return nodes.filter((node) => String(node[attr] || "") === String(value)).length;
  }

  function extractStepHumanText(step) {
    const note = String((step && step.note) || "");
    const candidates = [];
    const afterDash = note.split(" - ").slice(1).join(" - ");
    if (afterDash) candidates.push(afterDash.split("|")[0].trim());
    ["发布笔记", "下一步", "首页", "取消", "确定", "知道了", "登录", "保存", "完成"].forEach((word) => {
      if (note.includes(word)) candidates.push(word);
    });
    return candidates.find((item) => isUsefulHumanLocatorText(item)) || "";
  }

  function makeAndroidLocator(strategy, value, label) {
    if (!strategy || !value) return null;
    const appiumBy = strategy === "id"
      ? "AppiumBy.ID"
      : (strategy === "accessibility_id" ? "AppiumBy.ACCESSIBILITY_ID" : "AppiumBy.ANDROID_UIAUTOMATOR");
    return { strategy, value, appium_by: appiumBy, label: label || `${strategy}:${value}` };
  }

  function pickBetterAndroidLocator(step, nodes = latestAndroidUiNodes) {
    if (!step || !String(step.type || "").startsWith("android_")) return null;
    const [xRaw, yRaw] = String(step.target || "").split(",");
    const x = Number(xRaw);
    const y = Number(yRaw);
    const candidates = [];
    if (Number.isFinite(x) && Number.isFinite(y)) {
      candidates.push(...nodes.filter((node) => nodeContainsPoint(node, x, y)));
      candidates.push(...nodes.filter((node) => nodeDistanceToPoint(node, x, y) < 180).slice(0, 8));
    }
    if (step.node) candidates.unshift(step.node);
    const uniq = [];
    const seen = new Set();
    candidates.forEach((node) => {
      const key = `${node.bounds || ""}|${node.text || ""}|${node["content-desc"] || ""}|${node["resource-id"] || ""}|${node.class || ""}`;
      if (!seen.has(key)) {
        seen.add(key);
        uniq.push(node);
      }
    });
    const readableTextNode = uniq.find((node) => isStableAndroidText(node.text));
    const text = readableTextNode ? String(readableTextNode.text || "").trim() : "";
    if (isStableAndroidText(text)) {
      const exactTextCount = countNodeAttr(nodes, "text", text);
      const className = (readableTextNode && readableTextNode.class) || "android.widget.Button";
      if (exactTextCount === 1 || !exactTextCount) {
        return makeAndroidLocator("android_uiautomator_text", `new UiSelector().text(${JSON.stringify(text)})`, `文字：${text}`);
      }
      return makeAndroidLocator("android_uiautomator_text_class", `new UiSelector().text(${JSON.stringify(text)}).className(${JSON.stringify(className)})`, `文字+类型：${text} + ${className}`);
    }
    const descNode = uniq.find((node) => String(node["content-desc"] || "").trim());
    if (descNode) {
      const desc = String(descNode["content-desc"] || "").trim();
      return makeAndroidLocator("accessibility_id", desc, `按钮描述：${desc}`);
    }
    const stableIdNode = uniq.find((node) => {
      const id = String(node["resource-id"] || "").trim();
      return id && !isWeakAndroidResourceId(id) && countNodeAttr(nodes, "resource-id", id) === 1;
    });
    if (stableIdNode) {
      const id = String(stableIdNode["resource-id"] || "").trim();
      return makeAndroidLocator("id", id, `控件ID：${id}`);
    }
    return null;
  }

  function stepValueMeta(step) {
    const type = String(step && step.type || "");
    if (type === "input" || type === "android_text") return { disabled: false, placeholder: "输入内容..." };
    if (type === "upload") return { disabled: false, placeholder: "文件路径..." };
    if (type === "android_swipe" || type === "android_long_press") return { disabled: false, placeholder: "持续时间(ms)" };
    return { disabled: true, placeholder: "点击步骤无需填写" };
  }

  function resolveStepValue(value, row = sampleDataRow) {
    return String(value ?? "").replace(/\{\{\s*([^}]+?)\s*\}\}/g, (_, field) => {
      const key = String(field || "").trim();
      if (key === "now") return new Date().toISOString();
      if (key.startsWith("row.")) return row[key.slice(4)] ?? "";
      return row[key] ?? "";
    });
  }

  function applyStepFieldBinding(step, field) {
    step.dataField = field || "";
    if (step.dataField && (step.type === "input" || step.type === "upload" || step.type === "android_text")) {
      if (!step.original_value && step.val) step.original_value = step.val;
      step.val = `{{row.${step.dataField}}}`;
    }
  }

  function webRpaStepPayload() {
    const waitBefore = buildWaitBeforeConfig();
    return recordSteps
      .filter((step) => !String(step.type || "").startsWith("android_"))
      .map((step) => {
        const action = step.type || step.action || "click";
        const value = step.val || step.value || "";
        const payload = {
          ...step,
          value,
          action,
        };
        if (waitBefore && !payload.wait_before) {
          payload.wait_before = { ...waitBefore };
        }
        const verifyAfter = buildVerifyAfterConfig(payload);
        if (verifyAfter && !payload.verify_after) {
          payload.verify_after = verifyAfter;
        }
        return payload;
      });
  }

  function buildWaitBeforeConfig() {
    const mode = templateDataBinding.waitMode || "element_visible";
    if (mode === "none") return null;
    const timeout = Math.max(1000, Number(templateDataBinding.waitTimeoutMs || 15000));
    return {
      type: mode,
      timeout_ms: timeout,
      poll_interval_ms: 500
    };
  }

  function buildVerifyAfterConfig(step) {
    const mode = templateDataBinding.verifyMode || "auto";
    if (mode === "none") return null;
    const action = String(step.action || step.type || "");
    const target = (templateDataBinding.verifyTarget || "").trim() || step.target || "";
    const value = (templateDataBinding.verifyValue || "").trim() || step.value || step.val || "";
    if (mode === "auto") {
      if (action === "input" || action === "fill") {
        return { type: "field_value_equals", target, value };
      }
      if (action === "upload" || action === "upload_file") {
        return { type: "target_visible", target };
      }
      return null;
    }
    if (mode === "target_visible") return { type: "target_visible", target };
    if (mode === "value_contains") return { type: "value_contains", target: target || "body", value };
    if (mode === "field_value_equals") return { type: "field_value_equals", target, value };
    return null;
  }

  function selectedWebTemplateId() {
    return bindingWebTemplate ? (bindingWebTemplate.value || "web_form_fill") : "web_form_fill";
  }

  function selectedTaskTemplate() {
    const id = bindingTaskTemplate ? bindingTaskTemplate.value : "";
    return webTaskTemplates.find((item) => item.task_template_id === id) || null;
  }

  function renderWebTaskTemplates() {
    if (!bindingTaskTemplate) return;
    bindingTaskTemplate.innerHTML = "";
    if (!webTaskTemplates.length) {
      bindingTaskTemplate.innerHTML = '<option value="">暂无任务模板</option>';
      if (bindingTaskTemplateHint) bindingTaskTemplateHint.textContent = "任务模板包未加载";
      return;
    }
    webTaskTemplates.forEach((item) => {
      const option = document.createElement("option");
      option.value = item.task_template_id;
      option.textContent = `${item.name} (${item.template_id})`;
      bindingTaskTemplate.appendChild(option);
    });
    const current = selectedTaskTemplate();
    if (bindingTaskTemplateHint && current) {
      bindingTaskTemplateHint.textContent = current.ui_hint || current.description || "";
    }
  }

  async function loadWebTaskTemplates() {
    if (!bindingTaskTemplate) return [];
    const result = await fetchJson("/api/web-rpa/task-templates");
    webTaskTemplates = Array.isArray(result.templates) ? result.templates : [];
    renderWebTaskTemplates();
    return webTaskTemplates;
  }

  function applyTaskTemplate(template) {
    if (!template) return null;
    const datasource = template.datasource || {};
    selectedExcelFile = null;
    templateDataBinding.type = "excel";
    templateDataBinding.serverPath = datasource.path || "";
    templateDataBinding.fileName = (datasource.path || "").split(/[\\/]/).pop() || "web_rpa_products.csv";
    templateDataBinding.keyField = datasource.unique_key_field || "商品ID";
    templateDataBinding.statusField = datasource.status_field || "状态";
    templateDataBinding.statusValue = datasource.pending_value || "待发布";
    if (bindingWebTemplate) bindingWebTemplate.value = template.template_id || "web_form_fill";
    if (bindingKeyField) bindingKeyField.value = templateDataBinding.keyField;
    if (bindingStatusField) bindingStatusField.value = templateDataBinding.statusField;
    if (bindingStatusValue) bindingStatusValue.value = templateDataBinding.statusValue;
    if (bindingExcelFileName) bindingExcelFileName.textContent = templateDataBinding.fileName;
    if (bindingTaskTemplateHint) bindingTaskTemplateHint.textContent = template.ui_hint || template.description || "";
    renderDataBindingPanel();
    generatePlaywrightScript();
    updateWebPipelineStatus();
    return template;
  }

  function applySelectedTaskTemplate() {
    const template = applyTaskTemplate(selectedTaskTemplate());
    if (!template) {
      if (recordTestLogs) {
        recordTestLogs.innerHTML = '<div class="terminal-line terminal-warn">[TaskTemplate] 未选择可用的 WEB 任务模板。</div>';
      }
      return null;
    }
    if (recordTestLogs) {
      recordTestLogs.innerHTML = [
        `[TaskTemplate] 已应用：${template.name}`,
        `[TaskTemplate] 底层模板：${template.template_id}`,
        "[TaskTemplate] 安全默认：dry-run / block final submit / block business mutation"
      ].map((line) => `<div class="terminal-line">${escapeHtml(line)}</div>`).join("");
    }
    setRecordRunBadge("任务模板已应用", "ok");
    return template;
  }

  function setPipelineCard(name, title, detail, state = "idle") {
    if (!webPipelineStatus) return;
    const card = webPipelineStatus.querySelector(`[data-pipeline-card="${name}"]`);
    if (!card) return;
    const colors = {
      ok: ["#ecfdf5", "#6ee7b7", "#065f46", "#047857"],
      warn: ["#fffbeb", "#fcd34d", "#92400e", "#b45309"],
      error: ["#fef2f2", "#fecaca", "#991b1b", "#dc2626"],
      idle: ["#f8fafc", "#e2e8f0", "#334155", "#64748b"],
    };
    const [bg, border, titleColor, detailColor] = colors[state] || colors.idle;
    card.style.background = bg;
    card.style.borderColor = border;
    const strong = card.querySelector("strong");
    const span = card.querySelector("span");
    if (strong) {
      strong.textContent = title;
      strong.style.color = titleColor;
    }
    if (span) {
      span.textContent = detail;
      span.style.color = detailColor;
    }
    card.style.cursor = "pointer";
    card.setAttribute("role", "button");
    card.setAttribute("tabindex", "0");
    card.title = "点击打开对应设置";
  }

  function focusPipelineTarget(target, message, badgeText = "已打开设置") {
    if (dataBindingPanel) {
      dataBindingPanel.style.display = "block";
    }
    renderDataBindingPanel();
    const node = target || dataBindingPanel;
    window.setTimeout(() => {
      if (!node) return;
      node.scrollIntoView({ block: "center", behavior: "smooth" });
      const oldBoxShadow = node.style.boxShadow;
      node.style.boxShadow = "0 0 0 4px rgba(59, 130, 246, 0.18)";
      window.setTimeout(() => { node.style.boxShadow = oldBoxShadow || ""; }, 1200);
      if (typeof node.focus === "function") node.focus();
    }, 0);
    if (recordTestLogs && message) {
      recordTestLogs.innerHTML = `<div class="terminal-line">${escapeHtml(message)}</div>`;
    }
    setRecordRunBadge(badgeText, "info");
  }

  function setupWebPipelineCardActions() {
    if (!webPipelineStatus) return;
    const actions = {
      datasource: () => focusPipelineTarget(btnBindDatasource || dataBindingPanel, "[Data] 请在这里绑定飞书或 Excel/CSV。绑定成功不等于已连接，必须拉取到数据或真实检测通过。", "数据源设置"),
      variables: () => focusPipelineTarget(btnBindingSuggestVars || dataBindingPanel, "[Variables] 变量用于把步骤里的输入值替换成飞书/表格字段，例如 {{row.标题}}、{{row.正文}}。", "变量设置"),
      waits: () => focusPipelineTarget(bindingWaitMode || bindingVerifyMode || dataBindingPanel, "[Wait/Verify] 等待用于慢加载，校验用于确认步骤是否真的成功。一般保留默认即可；关键提交前建议填校验目标。", "等待校验设置"),
      queue: () => focusPipelineTarget(btnBindingRunBatch || btnBindingWritebackTest || dataBindingPanel, "[Queue/Writeback] 队列/回写不是开关。先绑定数据源，再点“批量执行”；确认结果后点“回写测试”生成真实回写证据。", "队列回写设置"),
    };
    Object.entries(actions).forEach(([name, action]) => {
      const card = webPipelineStatus.querySelector(`[data-pipeline-card="${name}"]`);
      if (!card || card.dataset.pipelineBound === "true") return;
      card.dataset.pipelineBound = "true";
      card.addEventListener("click", action);
      card.addEventListener("keydown", (event) => {
        if (event.key === "Enter" || event.key === " ") {
          event.preventDefault();
          action();
        }
      });
    });
  }

  function updateWebPipelineStatus() {
    const datasourceState = getDatasourceBindingState();
    const variableCount = recordSteps.filter((step) => /\{\{\s*(row\.)?[^}]+\s*\}\}/.test(String(step.val || step.value || ""))).length;
    const waitMode = templateDataBinding.waitMode || "element_visible";
    const verifyMode = templateDataBinding.verifyMode || "auto";
    const waitEnabled = waitMode !== "none";
    const verifyEnabled = verifyMode !== "none";
    const passCount = batchRunResults.filter((item) => item.status === "PASS").length;
    const failCount = batchRunResults.filter((item) => item.status === "FAIL").length;

    setPipelineCard(
      "datasource",
      "数据源",
      datasourceState.detail,
      datasourceState.connected ? "ok" : (datasourceState.detail.includes("未验证") ? "warn" : "idle")
    );
    setPipelineCard(
      "variables",
      "变量",
      variableCount ? `已应用 ${variableCount} 个字段` : "未应用",
      variableCount ? "ok" : (recordSteps.length ? "warn" : "idle")
    );
    setPipelineCard(
      "waits",
      "等待 / 校验",
      `${waitEnabled ? "等待开启" : "无等待"}，${verifyEnabled ? "校验开启" : "无校验"}`,
      waitEnabled && verifyEnabled ? "ok" : "warn"
    );
    const queueDetail = webWritebackStatus === "ok"
      ? `回写测试完成，PASS ${passCount} / FAIL ${failCount}`
      : (webWritebackStatus === "error"
        ? "回写失败"
        : (batchRunResults.length ? `PASS ${passCount} / FAIL ${failCount}` : "未执行"));
    setPipelineCard(
      "queue",
      "队列 / 回写",
      queueDetail,
      webWritebackStatus === "error" ? "error" : (batchRunResults.length || webWritebackStatus === "ok" ? (failCount ? "warn" : "ok") : "idle")
    );
  }

  function showBindingFieldPreview() {
    if (!bindingFieldPreview) return;
    const fields = getSampleFields();
    bindingFieldPreview.style.display = "block";
    if (!fields.length) {
      bindingFieldPreview.innerHTML = "还没有字段。请先选择 Excel/CSV 或拉取一行测试数据。";
      return;
    }
    bindingFieldPreview.innerHTML = `
      <strong style="color:#15803d;">字段预览</strong>
      <div style="margin-top:6px; display:flex; flex-wrap:wrap; gap:6px;">
        ${fields.map((field) => `<span style="background:#f0fdf4; border:1px solid #bbf7d0; border-radius:999px; padding:3px 8px;">${escapeHtml(field)} = ${escapeHtml(sampleDataRow[field])}</span>`).join("")}
      </div>
    `;
  }

  async function suggestStepVariables() {
    if (!bindingVariableSuggestions) return [];
    const payload = { steps: webRpaStepPayload(), row: sampleDataRow };
    const result = await postJson("/api/web-rpa/variables/suggest", payload);
    const suggestions = result.suggestions || [];
    bindingVariableSuggestions.style.display = "block";
    if (!suggestions.length) {
      bindingVariableSuggestions.innerHTML = "没有发现可自动替换的固定值。可以手动在输入值里写 {{row.字段名}}。";
      return [];
    }
    bindingVariableSuggestions.innerHTML = `
      <strong style="color:#1d4ed8;">变量推荐</strong>
      <div style="margin-top:6px;">
        ${suggestions.map((item) => `<div>第 ${item.step_index + 1} 步：${escapeHtml(item.from)} → <code>${escapeHtml(item.to)}</code></div>`).join("")}
      </div>
    `;
    return suggestions;
  }

  async function applySuggestedVariables() {
    const suggestions = await suggestStepVariables();
    if (!suggestions.length) return;
    suggestions.forEach((item) => {
      const step = recordSteps[item.step_index];
      if (!step) return;
      if (!step.original_value && step.val) step.original_value = step.val;
      step.val = item.to;
      step.dataField = item.field;
    });
    renderRecordSteps();
    generatePlaywrightScript();
    generateAndroidScripts();
    runCurrentRowDryRun();
  }

  function parseDelimitedRows(text) {
    const lines = String(text || "").split(/\r?\n/).map((line) => line.trim()).filter(Boolean);
    if (!lines.length) return [];
    const delimiter = lines[0].includes("\t") ? "\t" : ",";
    return lines.map((line) => line.split(delimiter).map((cell) => cell.replace(/^"|"$/g, "").trim()));
  }

  function updateSampleRowFromRows(rows, sourceName) {
    const header = rows[0] || [];
    const bodyRows = rows.slice(1).filter((row) => row.some((cell) => String(cell || "").trim()));
    const nextRows = bodyRows.length ? bodyRows : [[]];
    dataSourceRows = nextRows.map((values, rowIdx) => {
      const row = { record_id: `file_row_${String(rowIdx + 1).padStart(3, "0")}` };
      header.forEach((field, idx) => {
        const key = field || `字段${idx + 1}`;
        row[key] = values[idx] || "";
      });
      return row;
    });
    if (!dataSourceRows.length || !Object.keys(dataSourceRows[0]).some((key) => key !== "record_id")) {
      throw new Error("没有读到有效表头");
    }
    sampleDataRow = dataSourceRows[0];
    batchRunResults = [];
    webWritebackStatus = "";
    templateDataBinding.fileName = sourceName || "";
    renderSampleDataRow();
    renderBatchResults();
    renderRecordSteps();
    generatePlaywrightScript();
  }

  function updateSampleRowFromServerData(data, sourceName) {
    dataSourceRows = Array.isArray(data.rows) ? data.rows : [];
    if (!dataSourceRows.length) {
      throw new Error("没有读到待处理数据行");
    }
    sampleDataRow = dataSourceRows[0];
    batchRunResults = [];
    webWritebackStatus = "";
    templateDataBinding.fileName = sourceName || data.path || "";
    templateDataBinding.serverPath = data.path || "";
    renderSampleDataRow();
    renderBatchResults();
    renderRecordSteps();
    generatePlaywrightScript();
  }

  function rowsFromXlsxPreview(preview) {
    const lines = String(preview || "").split(/\r?\n/);
    const headerLine = lines.find((line) => /^- .+：/.test(line));
    const sampleLines = lines.filter((line) => line.includes("样例行："));
    const header = headerLine ? headerLine.split("：").slice(1).join("：").split(",").map((v) => v.trim()).filter(Boolean) : [];
    const samples = sampleLines.map((line) => line.split("样例行：").slice(1).join("样例行：").split(",").map((v) => v.trim()));
    return header.length ? [header, ...samples] : [];
  }

  function fileToBase64(file) {
    return new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onload = () => {
        const dataUrl = String(reader.result || "");
        resolve(dataUrl.includes(",") ? dataUrl.split(",").pop() : dataUrl);
      };
      reader.onerror = () => reject(reader.error || new Error("文件读取失败"));
      reader.readAsDataURL(file);
    });
  }

  async function loadExcelCsvFile(file) {
    if (!file) return;
    selectedExcelFile = file;
    if (bindingExcelFileName) bindingExcelFileName.textContent = file.name;
    const base64 = await fileToBase64(file);
    try {
      const uploaded = await postJson("/api/web-rpa/datasource/upload", {
        name: file.name,
        mime: file.type || "application/octet-stream",
        contentBase64: base64
      }, { timeoutMs: 60000 });
      updateSampleRowFromServerData(uploaded, file.name);
      if (bindingExcelFileName) bindingExcelFileName.textContent = `${file.name}（已上传到本地队列）`;
      return;
    } catch (err) {
      if (recordTestLogs) {
        recordTestLogs.innerHTML = `<div class="terminal-line terminal-warn">[Excel] 数据源导入失败，未进入本地队列：${escapeHtml(err.message || err)}</div>`;
      }
      throw err;
    }
  }

  function renderRecordSteps() {
    if (!stepsContainer) return;
    stepsContainer.innerHTML = "";
    let dragSourceIndex = null;
    const scrollStepsContainerToActiveRow = () => {
      const activeRow = stepsContainer.querySelector('[data-replay-active="true"]');
      if (!activeRow) return;
      const targetTop = activeRow.offsetTop - (stepsContainer.clientHeight / 2) + (activeRow.offsetHeight / 2);
      stepsContainer.scrollTo({ top: Math.max(0, targetTop), behavior: "smooth" });
    };
    const refreshAfterReorder = () => {
      renderRecordSteps();
      generatePlaywrightScript();
      generateAndroidScripts();
    };
    const moveStepToIndex = (fromIndex, toIndex) => {
      const from = Number(fromIndex);
      let to = Number(toIndex);
      if (!Number.isInteger(from) || !Number.isInteger(to)) return false;
      if (from < 0 || from >= recordSteps.length) return false;
      if (to < 0) to = 0;
      if (to >= recordSteps.length) to = recordSteps.length - 1;
      if (from === to) return false;
      const [item] = recordSteps.splice(from, 1);
      recordSteps.splice(to, 0, item);
      return true;
    };
    const inferFieldFromStep = (step) => {
      const text = `${step && step.note || ""} ${step && step.target || ""} ${step && step.val || ""}`;
      const fields = getSampleFields();
      if (/标题/.test(text) && fields.includes("标题")) return "标题";
      if (/正文|内容|文案/.test(text) && fields.includes("正文")) return "正文";
      if (/图片|素材|封面/.test(text) && fields.includes("图片路径")) return "图片路径";
      return "";
    };
    const createInsertedStep = (referenceStep, insertAfter) => {
      const referenceType = String(referenceStep && referenceStep.type || "");
      const isAndroid = recordMode === "android" || referenceType.startsWith("android_");
      const field = insertAfter ? inferFieldFromStep(referenceStep) : "";
      const step = {
        id: `${Date.now()}-${Math.random().toString(16).slice(2)}`,
        type: isAndroid && insertAfter && field ? "android_text" : (isAndroid ? "android_tap" : "click"),
        target: isAndroid && insertAfter && field ? "" : (isAndroid ? "540,960" : ""),
        val: "",
        dataField: "",
        note: isAndroid && insertAfter && field ? `输入 ${field}` : "手动插入步骤"
      };
      if (field) applyStepFieldBinding(step, field);
      return step;
    };
    const insertStepAt = (index, step) => {
      const safeIndex = Math.max(0, Math.min(recordSteps.length, Number(index)));
      recordSteps.splice(safeIndex, 0, step);
      renderRecordSteps();
      generatePlaywrightScript();
      generateAndroidScripts();
      updateWebPipelineStatus();
    };
    if (!recordSteps.length) {
      stepsContainer.innerHTML = '<div style="border: 1.5px dashed #cbd5e1; border-radius: 8px; padding: 14px; color: var(--text-muted); font-size: 13px;">还没有步骤。开始录制后，在网页或手机上操作，这里会自动生成步骤。</div>';
      return;
    }
    recordSteps.forEach((step, idx) => {
      const quality = locatorQuality(step);
      const valueMeta = stepValueMeta(step);
      const locatorStrategy = locatorStrategyForDisplay(step);
      const locatorValue = locatorValueForDisplay(step);
      const hasBindableFields = getSampleFields().length > 0;
      const isReplayActive = activeReplayStepIndex === idx;
      const card = document.createElement("div");
      card.style.background = isReplayActive ? (activeReplayStepStatus === "error" ? "#fef2f2" : "#eff6ff") : "#ffffff";
      card.style.border = isReplayActive ? `2px solid ${activeReplayStepStatus === "error" ? "#ef4444" : "#3b82f6"}` : "1.5px solid #e2e8f0";
      card.style.borderRadius = "8px";
      card.style.padding = "10px 14px";
      card.style.display = "flex";
      card.style.alignItems = "center";
      card.style.justifyContent = "space-between";
      card.style.gap = "10px";
      card.style.boxShadow = isReplayActive ? (activeReplayStepStatus === "error" ? "0 0 0 4px rgba(239, 68, 68, 0.12)" : "0 0 0 4px rgba(59, 130, 246, 0.14)") : "";
      card.dataset.stepIndex = String(idx);
      card.dataset.replayActive = isReplayActive ? "true" : "false";

      card.innerHTML = `
        <div style="display: flex; align-items: center; gap: 8px; flex: 1;">
          <button class="step-drag-handle" type="button" draggable="true" title="按住拖到任意位置" aria-label="拖动步骤排序" style="width: 24px; height: 24px; border: 1px solid #cbd5e1; border-radius: 6px; background: #f8fafc; color: #64748b; cursor: grab; font-weight: 900; line-height: 1;">☰</button>
          <span style="background: ${isReplayActive ? (activeReplayStepStatus === "error" ? "#ef4444" : "#3b82f6") : "#e2e8f0"}; color: ${isReplayActive ? "#ffffff" : "var(--text-main)"}; font-weight: 700; width: 22px; height: 22px; border-radius: 50%; display: flex; align-items: center; justify-content: center; font-size: 11px;">${idx + 1}</span>
          <select class="step-type" style="padding: 4px; border-radius: 4px; border: 1.5px solid #cbd5e1; font-size: 12px; font-weight: 600;">
            <option value="open" ${step.type === "open" ? "selected" : ""}>打开网页</option>
            <option value="click" ${step.type === "click" ? "selected" : ""}>鼠标点击</option>
            <option value="input" ${step.type === "input" ? "selected" : ""}>键盘输入</option>
            <option value="hotkey" ${step.type === "hotkey" ? "selected" : ""}>快捷键</option>
            <option value="scroll" ${step.type === "scroll" ? "selected" : ""}>页面滚动</option>
            <option value="upload" ${step.type === "upload" ? "selected" : ""}>上传文件</option>
            <option value="android_tap" ${step.type === "android_tap" ? "selected" : ""}>Android 点击</option>
            <option value="android_swipe" ${step.type === "android_swipe" ? "selected" : ""}>Android 滑动</option>
            <option value="android_long_press" ${step.type === "android_long_press" ? "selected" : ""}>Android 长按</option>
            <option value="android_back" ${step.type === "android_back" ? "selected" : ""}>Android 返回</option>
            <option value="android_text" ${step.type === "android_text" ? "selected" : ""}>Android 输入</option>
          </select>
          <input type="text" class="step-target" style="padding: 4px; border: 1.5px solid #cbd5e1; border-radius: 4px; font-size: 12px; flex: 1.2;" placeholder="选择器/元素..." value="${escapeHtml(step.target)}">
          <input type="text" class="step-val" style="padding: 4px; border: 1.5px solid #cbd5e1; border-radius: 4px; font-size: 12px; flex: 0.8; ${valueMeta.disabled ? "background: #f8fafc; color: #94a3b8;" : ""}" placeholder="${valueMeta.placeholder}" value="${escapeHtml(step.val)}" ${valueMeta.disabled ? "disabled" : ""}>
          <select class="step-data-field" title="绑定数据字段" style="display: ${hasBindableFields ? "" : "none"}; padding: 4px; border: 1.5px solid #bbf7d0; border-radius: 4px; font-size: 12px; flex: 0.75; background: #f0fdf4;">
            ${fieldOptionsHtml(step.dataField || "")}
          </select>
          <select class="step-locator-strategy" title="定位方式" style="padding: 4px; border: 1.5px solid #cbd5e1; border-radius: 4px; font-size: 12px; flex: 0.7;">
            ${locatorStrategyOptionsHtml(locatorStrategy)}
          </select>
          <input type="text" class="step-locator-value" title="可选：手动修正定位" style="padding: 4px; border: 1.5px solid #cbd5e1; border-radius: 4px; font-size: 12px; flex: 1;" placeholder="可选：按钮文字 / 控件ID / 坐标" value="${escapeHtml(locatorValue)}">
          <input type="text" class="step-note" style="padding: 4px; border: 1.5px solid #cbd5e1; border-radius: 4px; font-size: 12px; flex: 1;" placeholder="备注说明..." value="${escapeHtml(step.note)}">
          <span title="定位质量" style="white-space: nowrap; font-size: 11px; font-weight: 700; padding: 4px 7px; border-radius: 999px; color: ${quality.color}; background: ${quality.bg};">定位质量：${quality.label}</span>
        </div>
        <div style="display: flex; gap: 4px;">
          <button class="btn-step-insert-before" type="button" title="在本行上方插入一步" style="background: #eff6ff; color: #2563eb; border: 1px solid #bfdbfe; border-radius: 6px; cursor: pointer; font-size: 11px; font-weight: 800; padding: 4px 6px;">+上</button>
          <button class="btn-step-insert-after" type="button" title="在本行下方插入一步" style="background: #f0fdf4; color: #16a34a; border: 1px solid #bbf7d0; border-radius: 6px; cursor: pointer; font-size: 11px; font-weight: 800; padding: 4px 6px;">+下</button>
          <button class="btn-step-del" style="background: transparent; border: none; cursor: pointer; font-size: 12px; color: var(--accent-red);">✕</button>
        </div>
      `;

      if (isReplayActive) {
        window.setTimeout(scrollStepsContainerToActiveRow, 0);
      }

      // Event listeners
      const dragHandle = card.querySelector(".step-drag-handle");
      if (dragHandle) {
        dragHandle.addEventListener("dragstart", (event) => {
          dragSourceIndex = idx;
          card.style.opacity = "0.58";
          card.style.borderColor = "var(--accent-blue)";
          if (event.dataTransfer) {
            event.dataTransfer.effectAllowed = "move";
            event.dataTransfer.setData("text/plain", String(idx));
          }
        });
        dragHandle.addEventListener("dragend", () => {
          dragSourceIndex = null;
          card.style.opacity = "";
          card.style.borderColor = "#e2e8f0";
          Array.from(stepsContainer.querySelectorAll("[data-step-index]")).forEach((node) => {
            node.style.boxShadow = "";
            node.style.transform = "";
          });
        });
      }
      card.addEventListener("dragover", (event) => {
        if (dragSourceIndex === null) return;
        event.preventDefault();
        if (event.dataTransfer) event.dataTransfer.dropEffect = "move";
        card.style.boxShadow = "0 0 0 3px rgba(59, 130, 246, 0.18)";
        card.style.transform = "translateY(-1px)";
      });
      card.addEventListener("dragleave", () => {
        card.style.boxShadow = "";
        card.style.transform = "";
      });
      card.addEventListener("drop", (event) => {
        event.preventDefault();
        const source = event.dataTransfer ? event.dataTransfer.getData("text/plain") : dragSourceIndex;
        const target = Number(card.dataset.stepIndex || idx);
        const rect = card.getBoundingClientRect();
        const shouldInsertAfter = event.clientY > rect.top + rect.height / 2;
        let targetIndex = target + (shouldInsertAfter ? 1 : 0);
        const sourceIndex = Number(source);
        if (sourceIndex < targetIndex) targetIndex -= 1;
        if (moveStepToIndex(sourceIndex, targetIndex)) refreshAfterReorder();
      });
      card.querySelector(".step-type").addEventListener("change", (e) => { step.type = e.target.value; renderRecordSteps(); generatePlaywrightScript(); generateAndroidScripts(); });
      card.querySelector(".step-target").addEventListener("change", (e) => { step.target = e.target.value; generatePlaywrightScript(); generateAndroidScripts(); });
      const stepValInput = card.querySelector(".step-val");
      if (stepValInput) stepValInput.addEventListener("change", (e) => { step.val = e.target.value; generatePlaywrightScript(); generateAndroidScripts(); });
      card.querySelector(".step-data-field").addEventListener("change", (e) => {
        applyStepFieldBinding(step, e.target.value);
        renderRecordSteps();
        generatePlaywrightScript();
        generateAndroidScripts();
      });
      const locatorStrategyInput = card.querySelector(".step-locator-strategy");
      const locatorValueInput = card.querySelector(".step-locator-value");
      const syncLocatorValueFromRow = () => {
        setStepLocatorFromFields(step, locatorStrategyInput ? locatorStrategyInput.value : "", locatorValueInput ? locatorValueInput.value : "");
        renderRecordSteps();
        generatePlaywrightScript();
        generateAndroidScripts();
      };
      const syncLocatorStrategyFromRow = () => {
        if (!locatorStrategyInput) return;
        const strategy = locatorStrategyInput.value;
        const suggested = suggestLocatorValueForStrategy(step, strategy);
        if (locatorValueInput) locatorValueInput.value = suggested;
        setStepLocatorFromFields(step, strategy, suggested);
        renderRecordSteps();
        generatePlaywrightScript();
        generateAndroidScripts();
      };
      if (locatorStrategyInput) locatorStrategyInput.addEventListener("change", syncLocatorStrategyFromRow);
      if (locatorValueInput) locatorValueInput.addEventListener("change", syncLocatorValueFromRow);
      card.querySelector(".step-note").addEventListener("change", (e) => { step.note = e.target.value; generatePlaywrightScript(); generateAndroidScripts(); });

      card.querySelector(".btn-step-insert-before").addEventListener("click", () => {
        insertStepAt(idx, createInsertedStep(step, false));
      });
      card.querySelector(".btn-step-insert-after").addEventListener("click", () => {
        insertStepAt(idx + 1, createInsertedStep(step, true));
      });
      card.querySelector(".btn-step-del").addEventListener("click", () => {
        recordSteps.splice(idx, 1);
        renderRecordSteps();
        generatePlaywrightScript();
        generateAndroidScripts();
      });

      stepsContainer.appendChild(card);
    });
    updateWebPipelineStatus();
  }

  function locatorQuality(step) {
    const locator = step && step.locator;
    if (!String((step && step.type) || "").startsWith("android_")) {
      return { label: "-", color: "#64748b", bg: "#f1f5f9" };
    }
    if (!locator || !locator.strategy) {
      return { label: "仅坐标，建议重录或补定位", color: "#b91c1c", bg: "#fee2e2" };
    }
    if (locator.strategy === "id") {
      if (isWeakAndroidResourceId(locator.value)) {
        return { label: "可用，建议确认", color: "#92400e", bg: "#fef3c7" };
      }
      return { label: "稳定", color: "#047857", bg: "#d1fae5" };
    }
    if (locator.strategy === "accessibility_id") {
      return { label: "稳定", color: "#047857", bg: "#d1fae5" };
    }
    if (locator.strategy === "android_uiautomator_text" || locator.strategy === "android_uiautomator_text_class") {
      if (!isStableAndroidText(locatorValueForDisplay(step))) {
        return { label: "可用，建议确认", color: "#92400e", bg: "#fef3c7" };
      }
      return { label: "稳定", color: "#047857", bg: "#d1fae5" };
    }
    return { label: "可用，建议确认", color: "#92400e", bg: "#fef3c7" };
  }

  function buildPlaywrightCodeFromSteps(steps, row, header = "录制草稿转换的 Playwright 初稿") {
    const pyString = (value) => JSON.stringify(String(value ?? ""));
    const sampleRowLiteral = JSON.stringify(row || {}, null, 4);
    let code = `# ${header}\n# 录制生成草稿，Playwright 执行受控试跑流程。\n# 默认 dry-run / 保存草稿优先；最终提交和业务变更需要人工显式放行。\nfrom playwright.sync_api import sync_playwright\n\nDATA_ROW = ${sampleRowLiteral}\n\ndef resolve_value(value, row):\n    text = str(value or "")\n    for key, val in row.items():\n        text = text.replace("{{" + key + "}}", str(val))\n        text = text.replace("{{row." + key + "}}", str(val))\n    return text\n\ndef run_rpa(data_row=None):\n    data_row = data_row or DATA_ROW\n    with sync_playwright() as p:\n        browser = p.chromium.launch(headless=False)\n        page = browser.new_page()\n`;
    steps.forEach((step) => {
      if (String(step.type || "").startsWith("android_")) {
        code += `        # Android step: ${pyString(step.note || step.target || step.type)}\n`;
        return;
      }
      const action = step.type || step.action || "click";
      const target = step.target && typeof step.target === "object" ? step.target.locator_value : step.target;
      const value = step.value ?? step.val ?? "";
      if (step.wait_before) {
        code += `        # wait_before: ${pyString(JSON.stringify(step.wait_before, null, 0))}\n`;
      }
      if (action === "open" || action === "navigate") {
        code += `        page.goto(resolve_value(${pyString(target || "about:blank")}, data_row))\n`;
      } else if (action === "click") {
        code += `        page.locator(${pyString(target || "button")}).click()\n`;
      } else if (action === "input" || action === "fill") {
        code += `        page.locator(${pyString(target || "input")}).fill(resolve_value(${pyString(value || "")}, data_row))\n`;
      } else if (action === "upload" || action === "upload_file") {
        code += `        page.set_input_files(${pyString(target || "input[type=file]")}, resolve_value(${pyString(value || "")}, data_row))\n`;
      } else if (action === "verify") {
        code += `        assert resolve_value(${pyString(value || "")}, data_row) in page.locator(${pyString(target || "body")}).inner_text()\n`;
      } else if (action === "wait") {
        code += `        page.wait_for_load_state("domcontentloaded")\n`;
      }
      if (step.verify_after) {
        code += `        # verify_after: ${pyString(JSON.stringify(step.verify_after, null, 0))}\n`;
      }
    });
    code += `        browser.close()\n\nif __name__ == "__main__":\n    run_rpa()`;
    return code;
  }

  function generatePlaywrightScript() {
    if (!recordSteps.length) {
      latestPlaywrightScript = "# 等待开始录制或导入数据后生成 Playwright 脚本...";
      latestYingdaoScript = generateYingdaoSteps();
      renderRecordExport();
      return;
    }
    const code = buildPlaywrightCodeFromSteps(recordSteps, sampleDataRow, "录制草稿转换的 Playwright 初稿");
    latestPlaywrightScript = code;
    latestYingdaoScript = generateYingdaoSteps();
    renderRecordExport();
  }

  function updateRecordExportTabs() {
    recordExportTabs.forEach((btn) => {
      const active = btn.dataset.exportTab === activeRecordExportTab;
      btn.classList.toggle("active", active);
      btn.style.background = active ? "var(--accent-blue)" : "white";
      btn.style.color = active ? "white" : "var(--text-main)";
      btn.style.borderColor = active ? "var(--accent-blue)" : "#cbd5e1";
    });
  }

  function renderRecordExport() {
    if (!recordCodeContent) return;
    const outputs = {
      playwright: latestPlaywrightScript,
      adb: latestAdbScript,
      appium: latestAppiumScript,
      yingdao: latestYingdaoScript,
    };
    recordCodeContent.textContent = outputs[activeRecordExportTab] || latestPlaywrightScript;
    updateRecordExportTabs();
  }

  function preferAndroidExportTab() {
    if (recordMode === "android" && activeRecordExportTab === "playwright") {
      activeRecordExportTab = "adb";
    }
  }

  function renderDataBindingPanel() {
    if (bindingFeishuFields) {
      bindingFeishuFields.style.display = templateDataBinding.type === "feishu" ? "grid" : "none";
    }
    if (bindingExcelFields) {
      bindingExcelFields.style.display = templateDataBinding.type === "excel" ? "block" : "none";
    }
    if (bindingExcelFileName) {
      bindingExcelFileName.textContent = selectedExcelFile ? selectedExcelFile.name : (templateDataBinding.fileName || "未选择文件");
    }
    bindingTypeButtons.forEach((btn) => {
      const active = btn.dataset.type === templateDataBinding.type;
      btn.classList.toggle("active", active);
      btn.style.background = active ? "#16a34a" : "white";
      btn.style.color = active ? "white" : "var(--text-main)";
      btn.style.borderColor = active ? "#16a34a" : "#cbd5e1";
    });
    if (bindingFeishuConn) bindingFeishuConn.value = templateDataBinding.connectionId || "";
    if (bindingAppToken) bindingAppToken.value = templateDataBinding.appToken || "";
    if (bindingTableId) bindingTableId.value = templateDataBinding.tableId || "";
    if (bindingViewId) bindingViewId.value = templateDataBinding.viewId || "";
    if (bindingKeyField) bindingKeyField.value = templateDataBinding.keyField || "";
    if (bindingStatusField) bindingStatusField.value = templateDataBinding.statusField || "";
    if (bindingStatusValue) bindingStatusValue.value = templateDataBinding.statusValue || "";
    if (bindingWaitMode) bindingWaitMode.value = templateDataBinding.waitMode || "element_visible";
    if (bindingWaitTimeout) bindingWaitTimeout.value = templateDataBinding.waitTimeoutMs || 15000;
    if (bindingVerifyMode) bindingVerifyMode.value = templateDataBinding.verifyMode || "auto";
    if (bindingVerifyTarget) bindingVerifyTarget.value = templateDataBinding.verifyTarget || "";
    if (bindingVerifyValue) bindingVerifyValue.value = templateDataBinding.verifyValue || "";
    updateWebPipelineStatus();
    renderSampleDataRow();
  }

  function collectDataBindingForm() {
    templateDataBinding.connectionId = bindingFeishuConn ? bindingFeishuConn.value : "";
    templateDataBinding.appToken = bindingAppToken ? bindingAppToken.value.trim() : "";
    templateDataBinding.tableId = bindingTableId ? bindingTableId.value.trim() : "";
    templateDataBinding.viewId = bindingViewId ? bindingViewId.value.trim() : "";
    templateDataBinding.keyField = bindingKeyField ? bindingKeyField.value.trim() : "商品ID";
    templateDataBinding.statusField = bindingStatusField ? bindingStatusField.value.trim() : "状态";
    templateDataBinding.statusValue = bindingStatusValue ? bindingStatusValue.value.trim() : "待发布";
    if (selectedExcelFile) templateDataBinding.fileName = selectedExcelFile.name;
    templateDataBinding.waitMode = bindingWaitMode ? bindingWaitMode.value : (templateDataBinding.waitMode || "element_visible");
    templateDataBinding.waitTimeoutMs = bindingWaitTimeout ? Math.max(1000, Number(bindingWaitTimeout.value || 15000)) : (templateDataBinding.waitTimeoutMs || 15000);
    templateDataBinding.verifyMode = bindingVerifyMode ? bindingVerifyMode.value : (templateDataBinding.verifyMode || "auto");
    templateDataBinding.verifyTarget = bindingVerifyTarget ? bindingVerifyTarget.value.trim() : (templateDataBinding.verifyTarget || "");
    templateDataBinding.verifyValue = bindingVerifyValue ? bindingVerifyValue.value.trim() : (templateDataBinding.verifyValue || "");
    updateWebPipelineStatus();
  }

  function buildDatasourceConfig() {
    collectDataBindingForm();
    const base = {
      unique_key_field: templateDataBinding.keyField || "商品ID",
      status_field: templateDataBinding.statusField || "状态",
      pending_value: templateDataBinding.statusValue || "待发布",
      running_value: "执行中",
      success_value: "成功",
      failure_value: "失败",
      manual_review_value: "待复核",
      failure_reason_field: "失败原因",
      screenshot_path_field: "截图路径",
      log_path_field: "日志路径",
      evidence_dir_field: "证据目录",
      executed_at_field: "执行时间",
      retry_count_field: "重试次数",
      max_retries: 2
    };
    if (templateDataBinding.type === "excel") {
      return {
        ...base,
        source_type: "table_file",
        path: templateDataBinding.serverPath || "",
      };
    }
    return {
      ...base,
      source_type: "feishu",
      path: templateDataBinding.serverPath || "",
      app_token: templateDataBinding.appToken || "",
      table_id: templateDataBinding.tableId || "",
      view_id: templateDataBinding.viewId || "",
      connection_id: templateDataBinding.connectionId || "",
    };
  }

  function validateDatasourcePreviewRequest() {
    if (templateDataBinding.type === "excel") {
      if (!selectedExcelFile && !templateDataBinding.serverPath) {
        throw new Error("请先选择 Excel/CSV 文件，或填写已上传的本地表格路径");
      }
      return;
    }
    if (!templateDataBinding.connectionId && !(templateDataBinding.appToken && templateDataBinding.tableId)) {
      throw new Error("请先选择飞书连接，或填写 App Token 和 Table ID");
    }
  }

  function renderSampleDataRow() {
    if (!bindingTestRow || !bindingTestRowContent) return;
    const entries = Object.entries(sampleDataRow);
    if (!entries.length) {
      bindingTestRow.style.display = "none";
      bindingTestRowContent.innerHTML = "";
      return;
    }
    bindingTestRow.style.display = "block";
    bindingTestRowContent.innerHTML = entries
      .map(([key, value]) => `<div><strong>${escapeHtml(key)}:</strong> ${escapeHtml(value)}</div>`)
      .join("");
  }

  function refreshSampleDataRow() {
    collectDataBindingForm();
    const keyField = templateDataBinding.keyField || "商品ID";
    const statusField = templateDataBinding.statusField || "状态";
    sampleDataRow = {
      record_id: "rec_mock_001",
      [keyField]: sampleDataRow[keyField] || "P001",
      "标题": sampleDataRow["标题"] || "夏季新款T恤",
      "正文": sampleDataRow["正文"] || "清凉透气，适合电商平台批量发布测试。",
      "封面路径": sampleDataRow["封面路径"] || "D:\\covers\\P001.jpg",
      [statusField]: templateDataBinding.statusValue || "待发布"
    };
    renderSampleDataRow();
    renderRecordSteps();
    generatePlaywrightScript();
  }

  function runCurrentRowDryRun() {
    if (!recordTestLogs) return;
    collectDataBindingForm();
    const lines = [
      "[Data] 已加载当前测试行，开始按字段变量试跑。",
      `[Data] 数据源：${templateDataBinding.type === "feishu" ? "飞书多维表格" : templateDataBinding.type}`,
      `[Data] 连接：${templateDataBinding.connectionId || "未绑定真实数据源"}`,
    ];
    recordSteps.forEach((step, idx) => {
      const resolved = resolveStepValue(step.val, sampleDataRow);
      const fieldText = step.dataField ? `字段 ${step.dataField} -> ${resolved}` : "未绑定字段";
      lines.push(`[Step ${idx + 1}] ${step.type} ${step.target || "-"} | ${fieldText} | ${step.note || ""}`);
    });
    lines.push("[Result] DRY RUN PASS：字段对应关系可解析，未执行真实发布与回写。");
    recordTestLogs.innerHTML = lines.map((line) => `<div class="terminal-line">${escapeHtml(line)}</div>`).join("");
    if (recordTestRunBadge) {
      recordTestRunBadge.style.display = "inline-block";
      recordTestRunBadge.style.background = "#dcfce7";
      recordTestRunBadge.style.color = "var(--accent-green)";
      recordTestRunBadge.textContent = "DRY RUN PASS";
    }
  }

  function evaluateRowDryRun(row, index) {
    const missing = [];
    recordSteps.forEach((step) => {
      if (step.dataField && (row[step.dataField] === undefined || row[step.dataField] === "")) {
        missing.push(step.dataField);
      }
    });
    return {
      row_index: index + 1,
      record_id: row.record_id || `row_${index + 1}`,
      key: row[templateDataBinding.keyField] || row["商品ID"] || row["SKU"] || row.record_id || `row_${index + 1}`,
      status: missing.length ? "FAIL" : "PASS",
      reason: missing.length ? `缺少字段：${[...new Set(missing)].join(" / ")}` : "字段解析通过，未执行真实发布",
      checked_at: new Date().toISOString().replace("T", " ").substring(0, 19)
    };
  }

  function renderBatchResults() {
    if (!bindingBatchResults || !bindingBatchResultsContent) return;
    if (!batchRunResults.length) {
      bindingBatchResults.style.display = "none";
      bindingBatchResultsContent.innerHTML = "";
      if (bindingBatchSummary) bindingBatchSummary.textContent = "";
      updateWebPipelineStatus();
      return;
    }
    const passCount = batchRunResults.filter((item) => item.status === "PASS").length;
    const failCount = batchRunResults.length - passCount;
    bindingBatchResults.style.display = "block";
    if (bindingBatchSummary) {
      bindingBatchSummary.textContent = `共 ${batchRunResults.length} 行，PASS ${passCount}，FAIL ${failCount}`;
    }
    bindingBatchResultsContent.innerHTML = `
      <table style="width:100%; border-collapse: collapse;">
        <thead>
          <tr style="text-align:left; color: var(--text-muted);">
            <th style="padding:6px; border-bottom:1px solid #e2e8f0;">行</th>
            <th style="padding:6px; border-bottom:1px solid #e2e8f0;">唯一键</th>
            <th style="padding:6px; border-bottom:1px solid #e2e8f0;">状态</th>
            <th style="padding:6px; border-bottom:1px solid #e2e8f0;">原因</th>
          </tr>
        </thead>
        <tbody>
          ${batchRunResults.map((item) => `
            <tr>
              <td style="padding:6px; border-bottom:1px solid #f1f5f9;">${escapeHtml(item.row_index)}</td>
              <td style="padding:6px; border-bottom:1px solid #f1f5f9;">${escapeHtml(item.key)}</td>
              <td style="padding:6px; border-bottom:1px solid #f1f5f9; color:${item.status === "PASS" ? "var(--accent-green)" : "var(--accent-red)"}; font-weight:700;">${escapeHtml(item.status)}</td>
              <td style="padding:6px; border-bottom:1px solid #f1f5f9;">${escapeHtml(item.reason)}</td>
            </tr>
          `).join("")}
        </tbody>
      </table>
    `;
    updateWebPipelineStatus();
  }

  function runBatchDryRun() {
    collectDataBindingForm();
    const rows = dataSourceRows.length ? dataSourceRows : (Object.keys(sampleDataRow).length ? [sampleDataRow] : []);
    if (!rows.length) {
      if (recordTestLogs) recordTestLogs.innerHTML = `<div class="terminal-line">[Batch] 请先选择 Excel/CSV 文件或拉取一行测试数据。</div>`;
      return;
    }
    batchRunResults = rows.map((row, idx) => evaluateRowDryRun(row, idx));
    renderBatchResults();
    if (recordTestLogs) {
      const passCount = batchRunResults.filter((item) => item.status === "PASS").length;
      recordTestLogs.innerHTML = [
        `[Batch] 已完成批量试跑：共 ${batchRunResults.length} 行`,
        `[Batch] PASS ${passCount} / FAIL ${batchRunResults.length - passCount}`,
        "[Batch] 当前仅验证字段绑定和流程步骤，不执行真实发布，不写回平台。"
      ].map((line) => `<div class="terminal-line">${escapeHtml(line)}</div>`).join("");
    }
    if (recordTestRunBadge) {
      recordTestRunBadge.style.display = "inline-block";
      recordTestRunBadge.style.background = batchRunResults.every((item) => item.status === "PASS") ? "#dcfce7" : "#fef3c7";
      recordTestRunBadge.style.color = batchRunResults.every((item) => item.status === "PASS") ? "var(--accent-green)" : "#92400e";
      recordTestRunBadge.textContent = batchRunResults.every((item) => item.status === "PASS") ? "BATCH PASS" : "BATCH WARN";
    }
  }

  function csvEscape(value) {
    const text = String(value ?? "");
    return /[",\r\n]/.test(text) ? `"${text.replace(/"/g, '""')}"` : text;
  }

  function downloadTextFile(filename, text, mime = "text/plain;charset=utf-8") {
    const blob = new Blob([text], { type: mime });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  }

  async function exportBatchResultsCsv() {
    if (!batchRunResults.length) await runBatchDryRun();
    if (!batchRunResults.length) return;
    const header = ["row_index", "record_id", "key", "status", "reason", "evidence_dir", "checked_at"];
    const lines = [header.join(",")];
    batchRunResults.forEach((item) => {
      lines.push(header.map((field) => csvEscape(item[field])).join(","));
    });
    downloadTextFile("rpa_batch_dry_run_results.csv", `\ufeff${lines.join("\r\n")}`, "text/csv;charset=utf-8");
  }

  function updateRecordModeVisibility() {
    const isAndroidMode = recordMode === "android";
    if (recordModeSwitch) {
      // Keep the mode selector visible in both modes; only the Android controls are mode-specific.
      recordModeSwitch.style.display = "flex";
    }
    if (recordApkRepairPanel) {
      recordApkRepairPanel.style.display = isAndroidMode ? "" : "none";
    }
    recordExportTabs.forEach((btn) => {
      const tab = btn.dataset.exportTab || "playwright";
      const isAndroidTab = ["adb", "appium"].includes(tab);
      btn.style.display = (!isAndroidTab || isAndroidMode) ? "" : "none";
    });
    if (recordExportTabsContainer) {
      recordExportTabsContainer.style.display = "flex";
    }
    if (!isAndroidMode && ["adb", "appium"].includes(activeRecordExportTab)) {
      activeRecordExportTab = "playwright";
    }
  }

  function setRecordMode(mode) {
    recordMode = mode === "android" ? "android" : "external";
    recordModeButtons.forEach((btn) => {
      const active = btn.dataset.mode === recordMode;
      btn.classList.toggle("active", active);
      btn.style.background = active ? "var(--accent-blue)" : "white";
      btn.style.color = active ? "white" : "var(--text-main)";
      btn.style.borderColor = active ? "var(--accent-blue)" : "#cbd5e1";
    });
    if (androidRecorderPanel) androidRecorderPanel.style.display = recordMode === "android" ? "block" : "none";
    if (recordBrowserBox) recordBrowserBox.style.display = recordMode === "android" ? "none" : "block";
    updateRecordModeVisibility();
    if (recordStatusText && !isRecording) {
      recordStatusText.textContent = recordMode === "external"
        ? "外部受控浏览器模式：点击开始录制后会打开真实浏览器，操作会同步到步骤列表。"
        : "Android 设备录制模式：点击开始录制后会打开实时投屏，截图只作兜底证据。";
    }
    if (recordMode === "android") preferAndroidExportTab();
    renderRecordExport();
  }

  function getSelectedAndroidSerial() {
    return androidDeviceSelect ? androidDeviceSelect.value : "";
  }

  function describeStepAction(step) {
    const type = String(step && step.type || "");
    if (type === "open") return "打开网页";
    if (type === "click") return "鼠标点击";
    if (type === "input") return "键盘输入";
    if (type === "hotkey") return "快捷键";
    if (type === "scroll") return "页面滚动";
    if (type === "upload") return "上传文件";
    if (type === "android_tap") return "点击";
    if (type === "android_swipe") return "滑动";
    if (type === "android_long_press") return "长按";
    if (type === "android_back") return "返回";
    if (type === "android_text") return "输入文本";
    return type || "操作";
  }

  function stepLocatorText(step) {
    const locator = step && step.locator;
    if (locator && locator.strategy && locator.value) {
      return `${locator.strategy}: ${locator.value}`;
    }
    return step && step.target ? `坐标/目标: ${step.target}` : "未识别稳定定位";
  }

  function generateYingdaoSteps() {
    if (!recordSteps.length) return "# 影刀步骤会在这里生成";
    const lines = [
      "# 影刀步骤说明",
      "# 用途：给影刀流程搭建时照着配置；强定位优先，坐标兜底需要人工确认。",
      "",
    ];
    recordSteps.forEach((step, idx) => {
      const quality = locatorQuality(step);
      const dataField = step.dataField ? `{{${step.dataField}}}` : "";
      lines.push(`步骤${idx + 1}：${describeStepAction(step)}`);
      lines.push(`目标：${step.note || step.target || step.type || "-"}`);
      lines.push(`定位：${stepLocatorText(step)}`);
      lines.push(`定位质量：${quality.label}`);
      if (step.val || dataField) {
        lines.push(`输入/文件：${dataField || step.val}`);
      }
      if (String(step.type || "").startsWith("android_")) {
        lines.push("影刀建议：移动端自动化组件中按上述定位配置；弱坐标步骤建议补充文本或 resource-id。");
      } else {
        lines.push("影刀建议：网页自动化步骤中使用 CSS/XPath/文本定位；变量用 {{字段名}} 绑定数据源。");
      }
      lines.push("");
    });
    return lines.join("\n");
  }

  function updateAndroidCurrentTarget(step) {
    const currentTarget = lastById("android-current-target");
    const qualityNode = lastById("android-locator-quality");
    if (!step) {
      if (currentTarget) currentTarget.textContent = "还没有录制点击。";
      if (qualityNode) qualityNode.textContent = "强：resource-id / 文本 / 描述；弱：坐标兜底。";
      return;
    }
    const quality = locatorQuality(step);
    if (currentTarget) {
      currentTarget.textContent = `${describeStepAction(step)}：${step.note || step.target || "-"}；${stepLocatorText(step)}`;
    }
    if (qualityNode) {
      qualityNode.textContent = `本步定位质量：${quality.label}。${quality.label.startsWith("strong") ? "适合 Appium/影刀复用。" : "建议人工确认，必要时改成文本或 resource-id。"}`;
    }
  }

  function clearAndroidRecordingSession() {
    recordSteps = recordSteps.filter((step) => !String(step.type || "").startsWith("android_"));
    updateAndroidCurrentTarget(null);
    renderRecordSteps();
    generatePlaywrightScript();
    generateAndroidScripts();
    latestAdbScript = "# Android ADB 回放脚本会在这里生成";
    latestAppiumScript = "# Android Appium Python 脚本会在这里生成";
    latestYingdaoScript = generateYingdaoSteps();
    if (androidScriptPreview) {
      androidScriptPreview.textContent = `${latestAdbScript}\n\n${latestAppiumScript}`;
    }
    renderRecordExport();
    if (androidDeviceStatus) {
      androidDeviceStatus.textContent = "已清空本次 Android 录制，设备连接和截图保留。";
    }
  }
  function generateAndroidScripts() {
    if (!androidScriptPreview) return;
    const androidSteps = recordSteps.filter((step) => String(step.type || "").startsWith("android_"));
    if (!androidSteps.length) {
      latestAdbScript = "# Android ADB 回放脚本会在这里生成";
      latestAppiumScript = "# Android Appium Python 脚本会在这里生成";
      latestYingdaoScript = generateYingdaoSteps();
      androidScriptPreview.textContent = `${latestAdbScript}\n\n${latestAppiumScript}`;
      renderRecordExport();
      return;
    }
    const serial = getSelectedAndroidSerial() || "<serial>";
    const adbLines = [`# ADB replay`, `ADB="${serial}"`];
    const appiumLines = [
      "# Appium sketch",
      "from appium import webdriver",
      "from appium.webdriver.common.appiumby import AppiumBy",
      "from appium.options.android import UiAutomator2Options",
      "",
      "options = UiAutomator2Options()",
      "options.platform_name = 'Android'",
      "options.automation_name = 'UiAutomator2'",
      `options.udid = ${JSON.stringify(serial)}`,
      "options.no_reset = True",
      "driver = webdriver.Remote('http://127.0.0.1:4723', options=options)",
    ];
    function locatorToAppiumExpression(locator) {
      if (!locator || !locator.strategy || !locator.value) return "";
      const value = JSON.stringify(locator.value);
      if (locator.strategy === "id") return `driver.find_element(AppiumBy.ID, ${value})`;
      if (locator.strategy === "accessibility_id") return `driver.find_element(AppiumBy.ACCESSIBILITY_ID, ${value})`;
      if (String(locator.strategy).startsWith("android_uiautomator")) return `driver.find_element(AppiumBy.ANDROID_UIAUTOMATOR, ${value})`;
      return "";
    }
    androidSteps.forEach((step) => {
      if (step.type === "android_tap") {
        const [x, y] = String(step.target || "0,0").split(",");
        adbLines.push(`adb -s ${serial} shell input tap ${x} ${y}`);
        const locatorExpr = locatorToAppiumExpression(step.locator);
        if (locatorExpr) {
          appiumLines.push(`${locatorExpr}.click()  # ${step.locator.label || step.note || ""}`);
        } else {
          appiumLines.push(`driver.tap([(${x}, ${y})])  # fallback: ${step.note || ""}`);
        }
      } else if (step.type === "android_text") {
        adbLines.push(`adb -s ${serial} shell input text ${JSON.stringify(String(step.val || "").replace(/ /g, "%s"))}`);
        appiumLines.push(`# focused element input: ${JSON.stringify(step.val || "")}`);
      } else if (step.type === "android_back") {
        adbLines.push(`adb -s ${serial} shell input keyevent 4`);
        appiumLines.push("driver.back()");
      } else if (step.type === "android_swipe") {
        const [x1, y1, x2, y2] = String(step.target || "540,1500,540,500").split(",");
        const duration = Number(step.val || 500);
        adbLines.push(`adb -s ${serial} shell input swipe ${x1} ${y1} ${x2} ${y2} ${duration}`);
        appiumLines.push(`driver.execute_script("mobile: swipeGesture", {"left": 0, "top": 0, "width": 1080, "height": 1920, "direction": "up", "percent": 0.65})  # ${step.note || ""}`);
      } else if (step.type === "android_long_press") {
        const [x, y] = String(step.target || "540,960").split(",");
        const duration = Number(step.val || 900);
        adbLines.push(`adb -s ${serial} shell input swipe ${x} ${y} ${x} ${y} ${duration}`);
        appiumLines.push(`driver.execute_script("mobile: longClickGesture", {"x": ${x}, "y": ${y}, "duration": ${duration}})  # ${step.note || ""}`);
      }
    });
    appiumLines.push("driver.quit()");
    latestAdbScript = adbLines.join("\n");
    latestAppiumScript = appiumLines.join("\n");
    latestYingdaoScript = generateYingdaoSteps();
    androidScriptPreview.textContent = `${latestAdbScript}\n\n${latestAppiumScript}`;
    preferAndroidExportTab();
    renderRecordExport();
  }

  async function scanAndroidDevices() {
    if (androidDeviceStatus) androidDeviceStatus.textContent = "正在扫描 ADB 设备...";
    const result = await fetchJson("/api/android/devices");
    if (androidDeviceSelect) {
      const previousSerial = androidDeviceSelect.value;
      androidDeviceSelect.innerHTML = '<option value="">未选择设备</option>';
      (result.devices || []).forEach((device) => {
        const option = document.createElement("option");
        option.value = device.serial;
        option.textContent = `${device.serial} ${device.model || ""} ${device.status || ""}`.trim();
        androidDeviceSelect.appendChild(option);
      });
      const devices = result.devices || [];
      if (previousSerial && devices.some((device) => device.serial === previousSerial)) {
        androidDeviceSelect.value = previousSerial;
      } else if (devices.length >= 1) {
        androidDeviceSelect.value = devices[0].serial;
      }
    }
    if (androidDeviceStatus) {
      androidDeviceStatus.textContent = (result.devices || []).length
        ? `ADB: ${result.adb} | 设备数: ${result.devices.length}`
        : `未发现设备。ADB: ${result.adb || "未找到"}`;
    }
    return result;
  }

  async function connectMumuAndroid() {
    if (androidDeviceStatus) androidDeviceStatus.textContent = "正在连接 MuMu 127.0.0.1:7555 / 5555...";
    await postJson("/api/android/connect", { target: "127.0.0.1:7555" }).catch(() => null);
    await postJson("/api/android/connect", { target: "127.0.0.1:5555" }).catch(() => null);
    await scanAndroidDevices();
  }

  async function autoCalibrateAndroidTouch() {
    const serial = getSelectedAndroidSerial();
    if (!serial) {
      if (androidDeviceStatus) androidDeviceStatus.textContent = "请先选择 Android 设备。";
      return null;
    }
    showAndroidActionStatus("正在读取屏幕尺寸和触摸范围，生成坐标校准...", "info");
    const result = await postJson("/api/android/calibration/auto", { serial });
    const calibration = result || {};
    showAndroidActionStatus(`校准完成：screen=${calibration.screen_width}x${calibration.screen_height}, touch=(${calibration.touch_min_x},${calibration.touch_min_y})-(${calibration.touch_max_x},${calibration.touch_max_y})`, "ok");
    if (androidDeviceStatus) androidDeviceStatus.textContent = "坐标校准完成。现在可以监听手机真实点击。";
    return result;
  }

  async function stopAndroidTouchListening() {
    if (androidTouchPollTimer) {
      clearInterval(androidTouchPollTimer);
      androidTouchPollTimer = null;
    }
    const sessionId = androidTouchSessionId;
    androidTouchSessionId = "";
    androidTouchLastSeq = 0;
    if (btnAndroidTouchListen) {
      btnAndroidTouchListen.textContent = "监听手机点击";
      btnAndroidTouchListen.style.background = "#0f766e";
    }
    if (sessionId) {
      await postJson("/api/android/listener/stop", { session_id: sessionId }).catch(() => null);
    }
    showAndroidActionStatus("手机点击监听已停止。", "info");
  }

  async function handleAndroidTouchEvent(item) {
    const serial = getSelectedAndroidSerial();
    if (!serial || !item) return;
    if (item.type === "swipe") {
      const step = {
        id: `android-${Date.now().toString(16)}`,
        type: "android_swipe",
        target: `${item.x1},${item.y1},${item.x2},${item.y2}`,
        val: String(item.duration_ms || 500),
        dataField: "",
        note: `Phone swipe ${item.x1},${item.y1}->${item.x2},${item.y2}`,
        source: "android-device-touch",
        raw: { raw_x: item.raw_x, raw_y: item.raw_y, seq: item.seq, created_at: item.created_at }
      };
      recordSteps.push(step);
      updateAndroidCurrentTarget(step);
      renderRecordSteps();
      renderRecordExport();
      generatePlaywrightScript();
      generateAndroidScripts();
      showAndroidActionStatus(`已捕获手机滑动 #${item.seq}: ${item.x1},${item.y1}->${item.x2},${item.y2}`, "ok");
      await dumpAndroidUi().catch(() => null);
      return;
    }
    const result = await postJson("/api/android/point-step", {
      serial,
      x: item.x,
      y: item.y,
      ui_xml: latestAndroidUiXml || "",
      raw: { raw_x: item.raw_x, raw_y: item.raw_y, seq: item.seq, created_at: item.created_at }
    });
    if (result && result.step) {
      recordSteps.push(result.step);
      updateAndroidCurrentTarget(result.step);
      openAndroidStepEditor(result.step);
      renderRecordSteps();
      renderRecordExport();
      generatePlaywrightScript();
      generateAndroidScripts();
    showAndroidActionStatus(`已捕获手机点击 #${item.seq}: ${item.x},${item.y}`, "ok");
      await runAndroidPostActionPipeline(result.step);
    }
  }

  async function pollAndroidTouchEvents() {
    if (!androidTouchSessionId) return;
    const result = await fetchJson(`/api/android/listener/events?session_id=${encodeURIComponent(androidTouchSessionId)}&after=${androidTouchLastSeq}&t=${Date.now()}`);
    if (!result.active) {
      await stopAndroidTouchListening();
      return;
    }
    const events = Array.isArray(result.events) ? result.events : [];
    for (const item of events) {
      androidTouchLastSeq = Math.max(androidTouchLastSeq, Number(item.seq || 0));
      await handleAndroidTouchEvent(item);
    }
  }

  async function startAndroidTouchListening() {
    const serial = getSelectedAndroidSerial();
    if (!serial) {
      showAndroidActionStatus("请先选择 Android 设备，再开启手机点击监听。", "warn");
      if (androidDeviceStatus) androidDeviceStatus.textContent = "请先选择 Android 设备。";
      return;
    }
    if (!isRecording) {
      showAndroidActionStatus("正在进入 Android 录制并启动监听…", "info");
      await startCurrentRecording();
      return;
    }
    if (!androidTouchSessionId) {
      await autoCalibrateAndroidTouch();
      showAndroidActionStatus("正在抓取点击前控件树；之后请在实时投屏窗口或手机上操作，平台会自动生成步骤。", "info");
      await dumpAndroidUi().catch(() => null);
      const result = await postJson("/api/android/listener/start", { serial });
      androidTouchSessionId = result.session_id || "";
      androidTouchLastSeq = 0;
      if (btnAndroidTouchListen) {
        btnAndroidTouchListen.textContent = "停止监听";
        btnAndroidTouchListen.style.background = "#dc2626";
      }
      const captureModes = Array.isArray(result.capture_modes) ? result.capture_modes : [];
      const scrcpyCapture = captureModes.includes("scrcpy_window_mouse") ? "投屏窗口鼠标点击和手机触摸都会记录。" : "请直接触摸手机屏幕操作。";
      showAndroidActionStatus(`监听中：${scrcpyCapture}`, "ok");
      if (androidTouchPollTimer) clearInterval(androidTouchPollTimer);
      androidTouchPollTimer = setInterval(() => pollAndroidTouchEvents().catch((err) => {
        if (androidTouchListenStatus) androidTouchListenStatus.textContent = `监听轮询失败：${err.message || err}`;
      }), 900);
      return;
    }
    await stopAndroidTouchListening();
  }

  async function refreshAndroidScreenshot() {
    const serial = getSelectedAndroidSerial();
    if (!serial) {
      if (androidDeviceStatus) androidDeviceStatus.textContent = "请先选择 Android 设备。";
      return;
    }
    const url = `/api/android/screenshot?serial=${encodeURIComponent(serial)}&t=${Date.now()}`;
    if (androidDeviceScreen) {
      androidDeviceScreen.onload = () => {
        androidScreenSize.width = androidDeviceScreen.naturalWidth || androidScreenSize.width;
        androidScreenSize.height = androidDeviceScreen.naturalHeight || androidScreenSize.height;
        androidDeviceScreen.style.display = "block";
        if (androidScreenEmpty) androidScreenEmpty.style.display = "none";
      };
      androidDeviceScreen.src = url;
    }
  }

  async function dumpAndroidUi() {
    const serial = getSelectedAndroidSerial();
    if (!serial) {
      showAndroidActionStatus("请先选择 Android 设备，再抓取控件树。", "warn");
      if (androidUiautomatorSummary) androidUiautomatorSummary.textContent = "请先选择 Android 设备。";
      return;
    }
    showAndroidActionStatus("正在抓取当前页面控件树…", "info");
    const result = await fetchJson(`/api/android/uiautomator?serial=${encodeURIComponent(serial)}&t=${Date.now()}`);
    latestAndroidUiXml = result.xmlPreview || "";
    latestAndroidUiNodes = parseAndroidUiNodes(latestAndroidUiXml);
    if (androidUiautomatorSummary) {
      androidUiautomatorSummary.textContent = result.summary || `nodes=${result.node_count || 0}`;
    }
    showAndroidActionStatus(`控件树已抓取：${result.node_count || 0} 个节点，可点击 ${result.clickable_count || 0} 个。`, "ok");
    return result;
  }

  async function startAndroidLiveMirror() {
    const serial = getSelectedAndroidSerial();
    if (!serial) {
      showAndroidActionStatus("请先选择 Android 设备。", "warn");
      if (androidDeviceStatus) androidDeviceStatus.textContent = "请先选择 Android 设备。";
      return null;
    }
    if (androidMirrorSessionId) {
      showAndroidActionStatus("实时投屏已经打开。请在 scrcpy/qtscrcpy 窗口里操作；网页截图只作兜底。", "ok");
      if (androidDeviceStatus) androidDeviceStatus.textContent = `实时投屏运行中：session ${androidMirrorSessionId}`;
      return { status: "already_started", session_id: androidMirrorSessionId };
    }
    showAndroidActionStatus("正在打开实时投屏窗口...", "info");
    const result = await postJson("/api/android/mirror/start", { serial });
    androidMirrorSessionId = result.session_id || "";
    if (btnAndroidLiveMirror) btnAndroidLiveMirror.textContent = "投屏已打开";
    showAndroidActionStatus(`实时投屏已启动：PID ${result.pid || "-"}。请在弹出的 scrcpy/qtscrcpy 窗口里操作。`, "ok");
    if (androidDeviceStatus) androidDeviceStatus.textContent = `实时投屏已启动：PID ${result.pid || "-"}；截图区域仅作兜底证据。`;
    return result;
  }

  async function prepareAndroidLiveRecording() {
    const result = await scanAndroidDevices();
    const serial = getSelectedAndroidSerial();
    if (!serial) {
      showAndroidActionStatus("未发现 Android 设备。请先连接手机/MuMu，再重新扫描。", "warn");
      return result;
    }
    await startAndroidLiveMirror().catch((err) => {
      showAndroidActionStatus(`实时投屏启动失败：${err.message || err}。可暂时使用“截图兜底”。`, "error");
    });
    await dumpAndroidUi().catch(() => null);
    if (isRecording) {
      await startAndroidTouchListening().catch((err) => {
        showAndroidActionStatus(`手机点击监听启动失败：${err.message || err}`, "error");
      });
    }
    return result;
  }

  async function startAndroidScreenRecord() {
    const serial = getSelectedAndroidSerial();
    if (!serial) {
      showAndroidActionStatus("请先选择 Android 设备。", "warn");
      if (androidDeviceStatus) androidDeviceStatus.textContent = "请先选择 Android 设备。";
      return null;
    }
    if (!isRecording) {
      showAndroidActionStatus("正在进入 Android 录制并启动手机点击监听…", "info");
      await startCurrentRecording();
      if (!isRecording || !androidTouchSessionId) {
        throw new Error("手机点击监听没有启动，录屏不会被误标为步骤录制成功");
      }
    }
    showAndroidActionStatus("正在启动高清录屏...", "info");
    const result = await postJson("/api/android/mirror/record/start", { serial });
    androidScreenRecordSessionId = result.session_id || "";
    if (btnAndroidScreenRecord) btnAndroidScreenRecord.style.display = "none";
    if (btnAndroidScreenRecordStop) btnAndroidScreenRecordStop.style.display = "inline-block";
    showAndroidActionStatus("录屏和步骤采集都已启动：现在请在手机或实时投屏窗口操作，手机里的点击才会生成步骤。", "ok");
    if (androidDeviceStatus) androidDeviceStatus.textContent = `录屏中且正在监听手机点击：${result.record_path || ""}`;
    return result;
  }

  async function stopAndroidScreenRecord() {
    if (!androidScreenRecordSessionId) {
      showAndroidActionStatus("当前没有正在记录的录屏 session。", "warn");
      return null;
    }
    const result = await postJson("/api/android/mirror/record/stop", { session_id: androidScreenRecordSessionId });
    androidScreenRecordSessionId = "";
    if (btnAndroidScreenRecord) btnAndroidScreenRecord.style.display = "inline-block";
    if (btnAndroidScreenRecordStop) btnAndroidScreenRecordStop.style.display = "none";
    if (isRecording && recordMode === "android") {
      await stopCurrentRecording();
    }
    const size = Number(result.record_size || 0);
    if (result.record_ready) {
      showAndroidActionStatus(`录屏与步骤采集已停止：已捕获 ${recordSteps.length} 步，视频 ${result.record_path || "请查看 outputs/mirror"}，size=${size}`, "ok");
      if (androidDeviceStatus) androidDeviceStatus.textContent = `录制已停止：步骤 ${recordSteps.length} 个，视频 ${result.record_path || ""}`;
    } else {
      showAndroidActionStatus(`录屏已停止但证据文件不可用或过小：${result.record_path || "未返回路径"}，size=${size}`, "error");
      if (androidDeviceStatus) androidDeviceStatus.textContent = `录屏证据异常：size=${size}`;
    }
    return result;
  }

  async function optimizeAndroidLocators(options = {}) {
    const androidSteps = recordSteps.filter((step) => String(step.type || "").startsWith("android_"));
    if (!androidSteps.length) {
      showAndroidActionStatus("没有可优化的 Android 步骤。", "warn");
      return { updated: 0, total: 0 };
    }
    if (!latestAndroidUiNodes.length) {
      showAndroidActionStatus("正在抓控件树，用于一键优化定位...", "info");
      await dumpAndroidUi();
    }
    let updated = 0;
    const logs = [];
    androidSteps.forEach((step, idx) => {
      const before = locatorQuality(step).label;
      if (before === "稳定") return;
      const better = pickBetterAndroidLocator(step, latestAndroidUiNodes);
      if (!better) {
        logs.push(`[Optimize] 第 ${idx + 1} 步：未找到更稳定定位，保留原定位/坐标。`);
        return;
      }
      step.locator = better;
      const after = locatorQuality(step).label;
      step.note = `${step.note || step.type} · 已优化定位`;
      updated += 1;
      logs.push(`[Optimize] 第 ${idx + 1} 步：${before} -> ${after}，${better.label || better.value}`);
    });
    renderRecordSteps();
    generatePlaywrightScript();
    generateAndroidScripts();
    if (options.writeLogs !== false && recordTestLogs) {
      recordTestLogs.textContent = [
        `[Optimize] 一键优化定位完成：升级 ${updated} / ${androidSteps.length} 步。`,
        ...logs,
      ].join("\n");
    }
    const level = updated ? "ok" : "warn";
    showAndroidActionStatus(updated ? `一键优化定位完成：已升级 ${updated} 个步骤。建议再点“验证定位”和“回放下一步”。` : "一键优化定位完成：没有找到可自动升级的步骤，建议重录或手动补定位。", level);
    if (androidDeviceStatus) {
      androidDeviceStatus.textContent = updated ? `一键优化定位完成：已升级 ${updated} 个步骤。` : "一键优化定位完成：没有找到可自动升级的步骤。";
    }
    return { updated, total: androidSteps.length, logs };
  }

  async function checkAndroidAppium() {
    const serial = getSelectedAndroidSerial();
    if (androidDeviceStatus) androidDeviceStatus.textContent = "正在检测 Appium 环境...";
    const result = await fetchJson(`/api/android/appium/check?serial=${encodeURIComponent(serial || "")}&t=${Date.now()}`);
    const lines = [
      `Appium: ${result.status || "WARN"}`,
      `Python Client: ${result.python_client_ok ? "OK" : "Missing"}`,
      `Appium Server: ${result.server_ok ? "OK" : "Not running"}`,
      `Device: ${result.device_ok ? "OK" : "Not selected/connected"}`,
    ];
    if (result.appium_cli) lines.push(`CLI: ${result.appium_cli} ${result.appium_version || ""}`.trim());
    if (androidDeviceStatus) androidDeviceStatus.textContent = lines.join(" | ");
    return result;
  }

  async function runAndroidAppiumDryRun() {
    const serial = getSelectedAndroidSerial();
    if (!serial) {
      if (androidDeviceStatus) androidDeviceStatus.textContent = "请先选择 Android 设备。";
      return;
    }
    if (androidDeviceStatus) androidDeviceStatus.textContent = "正在执行 Appium validate-only 试跑...";
    const result = await postJson("/api/android/appium/dry-run", { serial, steps: recordSteps, validate_only: true });
    const message = `Appium Dry Run: ${result.status || "WARN"} / ${result.result || ""}`;
    if (androidDeviceStatus) androidDeviceStatus.textContent = message;
    renderAndroidDryRunResult(result, androidScriptPreview);
    return result;
  }

  async function runAndroidPostActionPipeline(step) {
    const quality = locatorQuality(step);
    if (androidDeviceStatus) {
      androidDeviceStatus.textContent = `已录制步骤，定位质量：${quality.label}。正在自动刷新截图、抓控件树并验证 locator...`;
    }
    await new Promise((resolve) => setTimeout(resolve, 700));
    await refreshAndroidScreenshot();
    await dumpAndroidUi();
    generatePlaywrightScript();
    generateAndroidScripts();
    if (step && step.locator && step.locator.strategy && step.locator.value) {
      await runAndroidAppiumDryRun();
    } else if (androidDeviceStatus) {
      androidDeviceStatus.textContent = "已录制坐标步骤。未识别到稳定 locator，已跳过 Appium validate-only。";
    }
  }

  async function checkAndroidAppiumClean() {
    const serial = getSelectedAndroidSerial();
    if (androidDeviceStatus) androidDeviceStatus.textContent = "正在检测 Appium 环境...";
    showAndroidActionStatus("正在检测 Appium 环境...", "info");
    const result = await fetchJson(`/api/android/appium/check?serial=${encodeURIComponent(serial || "")}&t=${Date.now()}`);
    const pythonClientState = result.python_client_ok ? "内置 OK" : (result.external_python_client_ok ? "外部 OK" : "Missing");
    const lines = [
      `Appium: ${result.status || "WARN"}`,
      `Python Client: ${pythonClientState}`,
      `Appium Server: ${result.server_ok ? "OK" : "Not running"}`,
      `Device: ${result.device_ok ? "OK" : "Not selected/connected"}`,
    ];
    if (result.appium_cli) lines.push(`CLI: ${result.appium_cli} ${result.appium_version || ""}`.trim());
    if (androidDeviceStatus) androidDeviceStatus.textContent = lines.join(" | ");
    const level = result.status === "READY" ? "ok" : (result.status === "FAIL" ? "error" : "warn");
    showAndroidActionStatus(`环境检测完成：${lines.join(" | ")}`, level);
    return result;
  }

  async function runAndroidAppiumDryRunClean() {
    const serial = getSelectedAndroidSerial();
    if (!serial) {
      if (androidDeviceStatus) androidDeviceStatus.textContent = "请先选择 Android 设备。";
      return null;
    }
    if (androidDeviceStatus) androidDeviceStatus.textContent = "正在执行 Appium validate-only 试跑...";
    const result = await postJson("/api/android/appium/dry-run", { serial, steps: recordSteps, validate_only: true });
    const message = `Appium Dry Run: ${result.status || "WARN"} / ${result.result || ""}`;
    if (androidDeviceStatus) androidDeviceStatus.textContent = message;
    renderAndroidDryRunResult(result, androidScriptPreview);
    return result;
  }

  async function runAndroidPostActionPipelineClean(step) {
    const quality = locatorQuality(step);
    if (androidDeviceStatus) {
      androidDeviceStatus.textContent = `已录制步骤，定位质量：${quality.label}。正在自动刷新截图、抓控件树并验证 locator...`;
    }
    await new Promise((resolve) => setTimeout(resolve, 700));
    await refreshAndroidScreenshot();
    await dumpAndroidUi();
    generatePlaywrightScript();
    generateAndroidScripts();
    if (step && step.locator && step.locator.strategy && step.locator.value) {
      await runAndroidAppiumDryRunClean();
    } else if (androidDeviceStatus) {
      androidDeviceStatus.textContent = "已录制坐标步骤。未识别到稳定 locator，已跳过 Appium validate-only。";
    }
  }

  function renderAndroidDryRunResult(result, targetEl) {
    const target = targetEl || recordTestLogs || androidScriptPreview;
    if (!target) return;
    const stdout = String((result && result.stdout) || "");
    const stderr = String((result && result.stderr) || "").trim();
    const sourceMatch = stdout.match(/page_source length:\s*(\d+)/i);
    const passLines = stdout.split(/\r?\n/).filter((line) => line.includes("[PASS]"));
    const failLines = stdout.split(/\r?\n/).filter((line) => line.includes("[FAIL]") || line.includes("[ERROR]"));
    const status = (result && result.status) || (failLines.length ? "FAIL" : "WARN");
    const rows = [
      `[Appium] validate-only 真实试跑：${status}`,
      `[Appium] page_source length: ${sourceMatch ? sourceMatch[1] : "N/A"}`,
      `[Appium] 步骤结果：PASS ${passLines.length} / FAIL ${failLines.length}`,
    ];
    passLines.forEach((line) => rows.push(`[Locator] ${line}`));
    failLines.forEach((line) => rows.push(`[Locator] ${line}`));
    if (stderr) rows.push(`[stderr] ${stderr}`);
    if (target === recordTestLogs) {
      target.innerHTML = rows.map((line) => {
        const cls = line.includes("FAIL") || line.includes("[stderr]") ? "terminal-warn" : (line.includes("PASS") ? "terminal-success" : "");
        return `<div class="terminal-line ${cls}">${escapeHtml(line)}</div>`;
      }).join("");
      target.scrollTop = target.scrollHeight;
    } else {
      target.textContent = rows.join("\n");
    }
  }

  function renderAndroidDryRunResultV2(result, targetEl) {
    const target = targetEl || recordTestLogs || androidScriptPreview;
    if (!target) return;
    const stdout = String((result && result.stdout) || "").trim();
    const stderr = String((result && result.stderr) || "").trim();
    const sourceMatch = stdout.match(/page_source length:\s*(\d+)/i);
    const normalizeDryRunLine = (line) => String(line || "").replace(/\s路\s/g, " - ");
    const passLines = stdout.split(/\r?\n/).filter((line) => line.includes("[PASS]")).map(normalizeDryRunLine);
    const failLines = stdout.split(/\r?\n/).filter((line) => line.includes("[FAIL]") || line.includes("[ERROR]")).map(normalizeDryRunLine);
    const locatorKeys = passLines.map((line) => {
      const match = line.match(/->\s*([^=]+)=([^ ]+)/);
      return match ? `${match[1]}=${match[2]}` : "";
    }).filter(Boolean);
    const duplicateLocatorCount = locatorKeys.length - new Set(locatorKeys).size;
    const weakLocatorCount = locatorKeys.filter((key) => {
      return key.includes("resource_name_obfuscated")
        || key.includes("className(")
        || key.includes("android.view.ViewGroup")
        || key.includes("android.widget.FrameLayout");
    }).length;
    const rawStatus = (result && result.status) || (failLines.length ? "FAIL" : "WARN");
    const status = failLines.length ? "FAIL" : ((duplicateLocatorCount || weakLocatorCount) ? "WARN" : rawStatus);
    const rows = [
      `[Appium] validate-only real dry-run: ${status}`,
      `[Appium] page_source length: ${sourceMatch ? sourceMatch[1] : "N/A"}`,
      `[Appium] locator check: PASS ${passLines.length} / FAIL ${failLines.length}`,
    ];
    if (duplicateLocatorCount || weakLocatorCount) {
      rows.push(`[Quality] WARN: locator can be found, but not stable enough. duplicate=${duplicateLocatorCount}, weak=${weakLocatorCount}`);
      rows.push("[Quality] Next: prefer text/content-desc/resource-id with unique match; avoid obfuscated id or broad className.");
    }
    passLines.forEach((line) => rows.push(`[Locator] ${line}`));
    failLines.forEach((line) => rows.push(`[Locator] ${line}`));
    if (stderr) rows.push(`[stderr] ${stderr}`);
    if (target === recordTestLogs) {
      target.innerHTML = rows.map((line) => {
        const cls = line.includes("FAIL") || line.includes("WARN") || line.includes("[stderr]") ? "terminal-warn" : (line.includes("PASS") ? "terminal-success" : "");
        return `<div class="terminal-line ${cls}">${escapeHtml(line)}</div>`;
      }).join("");
      target.scrollTop = target.scrollHeight;
    } else {
      target.textContent = rows.join("\n");
    }
  }

  renderAndroidDryRunResult = renderAndroidDryRunResultV2;

  async function runAndroidAppiumDryRunV2(options = {}) {
    const serial = getSelectedAndroidSerial();
    if (!serial) {
      if (androidDeviceStatus) androidDeviceStatus.textContent = "请先选择 Android 设备。";
      return null;
    }
    if (androidDeviceStatus) androidDeviceStatus.textContent = "正在执行 Appium validate-only 试跑...";
    showAndroidActionStatus("正在验证定位：只检查 locator 是否能找到，不会点击手机。", "info");
    const result = await postJson("/api/android/appium/dry-run", { serial, steps: recordSteps, validate_only: true });
    if (androidDeviceStatus) androidDeviceStatus.textContent = `Appium Dry Run: ${result.status || "WARN"} / ${result.result || ""}`;
    if (options.render !== false) {
      renderAndroidDryRunResult(result, options.targetEl || androidScriptPreview);
    }
    const stdout = String(result.stdout || "");
    const stderr = String(result.stderr || "").trim();
    const passCount = (stdout.match(/\[PASS\]/g) || []).length;
    const failCount = (stdout.match(/\[FAIL\]|\[ERROR\]/g) || []).length;
    const level = result.status === "PASS" && failCount === 0 ? "ok" : (result.status === "FAIL" || failCount > 0 ? "error" : "warn");
    if (result.result === "no_locator_steps" || stderr.includes("No semantic Android locators")) {
      showAndroidActionStatus("验证定位完成：WARN，没有可验证的语义定位。先录制带文字/描述/控件ID的步骤，或在步骤里补“定位方式/定位值”。", "warn");
    } else {
      showAndroidActionStatus(`验证定位完成：${result.status || "WARN"}，PASS ${passCount} / FAIL ${failCount}。`, level);
    }
    return result;
  }

  function getAndroidReplaySteps() {
    return recordSteps.filter((step) => String(step.type || "").startsWith("android_"));
  }

  function getAndroidReplayDelayMs() {
    const mode = androidReplaySpeed ? androidReplaySpeed.value : "safe";
    if (mode === "fast") return 850 + Math.floor(Math.random() * 450);
    if (mode === "normal") return 1400 + Math.floor(Math.random() * 900);
    return 2300 + Math.floor(Math.random() * 1700);
  }

  function setAndroidReplayButtons(running) {
    androidReplayRunning = running;
    if (btnAndroidReplayNext) btnAndroidReplayNext.disabled = running;
    if (btnAndroidReplayContinuous) btnAndroidReplayContinuous.disabled = running;
    if (btnAndroidReplayStop) btnAndroidReplayStop.style.display = running ? "inline-block" : "none";
    if (androidReplaySpeed) androidReplaySpeed.disabled = running;
  }

  function setActiveReplayStep(step, status = "running") {
    activeReplayStepIndex = step ? recordSteps.indexOf(step) : null;
    activeReplayStepStatus = step ? status : "";
    renderRecordSteps();
  }

  function highlightNextAndroidReplayStep(androidSteps) {
    if (androidReplayCursor >= androidSteps.length) {
      setActiveReplayStep(null);
      return;
    }
    setActiveReplayStep(androidSteps[androidReplayCursor], "next");
  }

  function appendReplayLog(lines) {
    if (!recordTestLogs) return;
    const previous = String(recordTestLogs.textContent || "").trim();
    const next = Array.isArray(lines) ? lines.join("\n") : String(lines || "");
    recordTestLogs.textContent = previous ? `${previous}\n${next}` : next;
    recordTestLogs.scrollTop = recordTestLogs.scrollHeight;
  }

  function describeAndroidStepForReplay(step, index, total) {
    const quality = locatorQuality(step);
    const note = step && step.note ? step.note : `${step.type || "android_step"} ${step.target || ""}`;
    const risk = quality.label === "weak-coordinate"
      ? "红色坐标步骤，容易点偏"
      : (String(quality.label || "").startsWith("warn") ? "黄色定位，可能需要人工确认" : "定位较稳");
    return `第 ${index + 1}/${total} 步：${note}（${risk}）`;
  }

  async function refreshAfterAndroidReplayStep() {
    await refreshAndroidScreenshot().catch(() => null);
    await dumpAndroidUi().catch(() => null);
    generateAndroidScripts();
    renderRecordSteps();
  }

  async function runAndroidReplayStep() {
    const serial = getSelectedAndroidSerial();
    if (!serial) {
      setActiveReplayStep(null);
      showAndroidActionStatus("请先选择 Android 设备。", "warn");
      if (androidDeviceStatus) androidDeviceStatus.textContent = "请先选择 Android 设备。";
      return null;
    }
    const androidSteps = getAndroidReplaySteps();
    if (!androidSteps.length) {
      setActiveReplayStep(null);
      showAndroidActionStatus("没有可回放的 Android 步骤。", "warn");
      if (androidDeviceStatus) androidDeviceStatus.textContent = "没有可回放的 Android 步骤。";
      return null;
    }
    if (androidReplayCursor >= androidSteps.length) {
      androidReplayCursor = 0;
      showAndroidActionStatus("已到最后一步，已从第 1 步重新开始回放。", "info");
    }
    const step = androidSteps[androidReplayCursor];
    const stepText = describeAndroidStepForReplay(step, androidReplayCursor, androidSteps.length);
    setActiveReplayStep(step, "running");
    showAndroidActionStatus(`正在回放：${stepText}`, "info");
    if (androidDeviceStatus) androidDeviceStatus.textContent = `正在回放：${stepText}`;
    const result = await postJson("/api/android/replay", { serial, steps: [step] });
    const logs = Array.isArray(result.logs) ? result.logs : [];
    appendReplayLog([
      `[Replay] ${stepText}`,
      `[Replay] 结果：${result.status || "UNKNOWN"}`,
      ...logs,
    ]);
    await refreshAfterAndroidReplayStep();
    if (result.status === "PASS") {
      androidReplayCursor += 1;
      const done = androidReplayCursor >= androidSteps.length;
      highlightNextAndroidReplayStep(androidSteps);
      showAndroidActionStatus(done ? "本次录制已逐步回放完毕。" : `回放成功，下一步是第 ${androidReplayCursor + 1} 步。`, done ? "ok" : "info");
      if (androidDeviceStatus) androidDeviceStatus.textContent = done ? "本次录制已逐步回放完毕。" : `回放成功，下一步是第 ${androidReplayCursor + 1} 步。`;
    } else {
      setActiveReplayStep(step, "error");
      showAndroidActionStatus(`回放失败，已停在第 ${androidReplayCursor + 1} 步，请检查截图和定位。`, "error");
      if (androidDeviceStatus) androidDeviceStatus.textContent = `回放失败，已停在第 ${androidReplayCursor + 1} 步。`;
    }
    return result;
  }

  async function runAndroidReplayContinuous(options = {}) {
    const androidSteps = getAndroidReplaySteps();
    if (!androidSteps.length) {
      setActiveReplayStep(null);
      showAndroidActionStatus("没有可连续回放的 Android 步骤。", "warn");
      return null;
    }
    if (options.confirmBefore !== false) {
      const ok = await openConfirmDialog({
        title: "开始连续回放？",
        message: `将按真人节奏执行 ${androidSteps.length} 个 Android 动作。请确认手机已经停在录制起点页面。`,
        confirmText: "开始回放",
        tone: "primary",
      });
      if (!ok) return null;
    }
    androidReplayStopRequested = false;
    if (androidReplayCursor >= androidSteps.length) {
      androidReplayCursor = 0;
      showAndroidActionStatus("上一轮已结束，本次从第 1 步重新开始。", "info");
    }
    setAndroidReplayButtons(true);
    if (options.clearLogs !== false && recordTestLogs) recordTestLogs.textContent = "";
    let lastResult = null;
    try {
      while (androidReplayCursor < androidSteps.length && !androidReplayStopRequested) {
        const result = await runAndroidReplayStep();
        lastResult = result;
        if (!result || result.status !== "PASS") break;
        if (androidReplayCursor < androidSteps.length && !androidReplayStopRequested) {
          const delayMs = getAndroidReplayDelayMs();
          showAndroidActionStatus(`等待 ${Math.round(delayMs / 100) / 10}s 后回放下一步，避免一秒跑完。`, "info");
          await new Promise((resolve) => setTimeout(resolve, delayMs));
        }
      }
      if (androidReplayStopRequested) {
        setActiveReplayStep(null);
        showAndroidActionStatus(`连续回放已停止，当前停在第 ${androidReplayCursor + 1} 步。`, "warn");
        if (androidDeviceStatus) androidDeviceStatus.textContent = `连续回放已停止，当前停在第 ${androidReplayCursor + 1} 步。`;
      }
    } finally {
      setAndroidReplayButtons(false);
    }
    const replayComplete = androidReplayCursor >= androidSteps.length;
    const status = androidReplayStopRequested ? "STOPPED" : (replayComplete ? "PASS" : "FAIL");
    return { status, cursor: androidReplayCursor, total: androidSteps.length, lastResult };
  }

  async function runAndroidReplay() {
    const serial = getSelectedAndroidSerial();
    if (!serial) {
      if (androidDeviceStatus) androidDeviceStatus.textContent = "请先选择 Android 设备。";
      return null;
    }
    const androidSteps = recordSteps.filter((step) => String(step.type || "").startsWith("android_"));
    if (!androidSteps.length) {
      if (androidDeviceStatus) androidDeviceStatus.textContent = "没有可回放的 Android 步骤。";
      return null;
    }
    const ok = await openConfirmDialog({
      title: "开始真实回放？",
      message: `将在当前手机上执行 ${androidSteps.length} 个动作。请确认手机已经停在录制起点页面。`,
      confirmText: "开始回放",
      tone: "primary",
    });
    if (!ok) return null;
    if (androidDeviceStatus) androidDeviceStatus.textContent = "正在真实回放 Android 步骤...";
    const result = await postJson("/api/android/replay", { serial, steps: androidSteps });
    const logs = Array.isArray(result.logs) ? result.logs : [];
    if (recordTestLogs) {
      recordTestLogs.textContent = [
        `[Replay] 真实回放：${result.status || "UNKNOWN"}`,
        `[Replay] 已执行：${result.executed || 0} / ${androidSteps.length}`,
        ...logs,
      ].join("\n");
    }
    if (androidDeviceStatus) {
      androidDeviceStatus.textContent = `真实回放完成：${result.status || "UNKNOWN"}，执行 ${result.executed || 0} 步。`;
    }
    await refreshAndroidScreenshot().catch(() => null);
    await dumpAndroidUi().catch(() => null);
    return result;
  }

  async function runAndroidPostActionPipelineV2(step) {
    const quality = locatorQuality(step);
    if (androidDeviceStatus) {
      androidDeviceStatus.textContent = `已录制 Android 步骤，定位质量：${quality.label}。实时画面看投屏窗口；正在抓取控件树用于定位。`;
    }
    await new Promise((resolve) => setTimeout(resolve, 700));
    await dumpAndroidUi();
    generatePlaywrightScript();
    generateAndroidScripts();
    if (androidDeviceStatus) {
      const hasLocator = Boolean(step && step.locator && step.locator.strategy && step.locator.value);
      androidDeviceStatus.textContent = hasLocator
        ? '已录制 Android 步骤，已生成 locator；需要检查定位时请点“验证定位”。'
        : '已录制坐标步骤。未识别到稳定 locator；需要检查定位时请点“验证定位”。';
    }
  }
  checkAndroidAppium = checkAndroidAppiumClean;
  runAndroidAppiumDryRun = runAndroidAppiumDryRunV2;
  runAndroidPostActionPipeline = runAndroidPostActionPipelineV2;

  function openAndroidStepEditor(step) {
    const target = step || [...recordSteps].reverse().find((item) => String(item.type || "").startsWith("android_"));
    if (!target) return;
    const locator = target.locator || {};
    if (locatorEditStrategy) locatorEditStrategy.value = locator.strategy || "";
    if (locatorEditValue) locatorEditValue.value = locator.value || "";
  }

  function applyAndroidLocatorEdit() {
    const target = [...recordSteps].reverse().find((item) => String(item.type || "").startsWith("android_"));
    if (!target) return;
    const strategy = locatorEditStrategy ? locatorEditStrategy.value : "";
    const value = locatorEditValue ? locatorEditValue.value.trim() : "";
    setStepLocatorFromFields(target, strategy, value);
    target.note = target.locator
      ? `${target.note || target.type} · locator edited`
      : `${target.note || target.type} · coordinate fallback`;
    renderRecordSteps();
    generateAndroidScripts();
  }

  async function refreshAndroidDeviceLedger() {
    if (androidDeviceLedger) androidDeviceLedger.textContent = "正在刷新多设备台账...";
    const result = await fetchJson(`/api/android/device-ledger?t=${Date.now()}`);
    if (androidDeviceLedger) {
      if (!result.devices || !result.devices.length) {
        androidDeviceLedger.textContent = "未发现在线设备。";
      } else {
        androidDeviceLedger.innerHTML = result.devices.map((device) => (
          `<div style="display:flex; justify-content:space-between; gap:8px; border-bottom:1px solid #e2e8f0; padding:4px 0;">` +
          `<span>${escapeHtml(device.serial)} ${escapeHtml(device.model || "")}</span>` +
          `<strong style="color:${device.online ? "#16a34a" : "#b91c1c"}">${device.online ? "online" : escapeHtml(device.status || "offline")}</strong>` +
          `</div>`
        )).join("");
      }
    }
    return result;
  }

  async function saveAndroidResultWriteback() {
    const serial = getSelectedAndroidSerial();
    const payload = {
      task_id: `manual-${Date.now()}`,
      flow_id: "android-recording",
      source: "android-recorder",
      status: "success",
      message: "manual result writeback from recording center",
      serial,
    };
    const result = await postJson("/api/rpa/results/writeback", payload);
    if (androidDeviceStatus) androidDeviceStatus.textContent = `结果已回写：${result.csv_path || result.jsonl_path || ""}`;
    return result;
  }

  async function archiveAndroidFailurePack() {
    const serial = getSelectedAndroidSerial();
    const result = await postJson("/api/failure-packs/archive", {
      serial,
      flow_id: "android-recording",
      task_id: `failure-${Date.now()}`,
      reason: "manual archive from recording center",
      steps: recordSteps,
      log: androidDeviceStatus ? androidDeviceStatus.textContent : "",
    });
    if (androidDeviceStatus) androidDeviceStatus.textContent = `失败包已归档：${result.pack_dir || result.pack_id}`;
    return result;
  }

  async function recordAndroidTap(event) {
    const serial = getSelectedAndroidSerial();
    if (!serial || !androidDeviceScreen) return;
    if (!isRecording) {
      if (androidDeviceStatus) androidDeviceStatus.textContent = "请先点击“开始录制”，再点击左侧手机截图生成步骤。";
      return;
    }
    const rect = androidDeviceScreen.getBoundingClientRect();
    const x = Math.round((event.clientX - rect.left) * (androidDeviceScreen.naturalWidth || androidScreenSize.width) / rect.width);
    const y = Math.round((event.clientY - rect.top) * (androidDeviceScreen.naturalHeight || androidScreenSize.height) / rect.height);
    const result = await postJson("/api/android/action", { serial, action: "tap", x, y });
    recordSteps.push(result.step);
    updateAndroidCurrentTarget(result.step);
    openAndroidStepEditor(result.step);
    renderRecordSteps();
    renderRecordExport();
    generatePlaywrightScript();
    generateAndroidScripts();
    await runAndroidPostActionPipeline(result.step);
  }

  function updateExternalRecordingMonitor(recording, events) {
    const latest = events && events.length ? events[events.length - 1] : null;
    if (recordExternalCurrentUrl) {
      recordExternalCurrentUrl.textContent = (recording && recording.url) || "-";
      recordExternalCurrentUrl.title = (recording && recording.url) || "";
    }
    if (recordExternalEventCount) {
      recordExternalEventCount.textContent = String((recording && recording.event_count) || (events ? events.length : 0));
    }
    if (recordExternalLastEvent) {
      recordExternalLastEvent.textContent = latest ? `${latest.type || "event"} ${latest.target || ""}` : "-";
    }
    const screenshotReady = Boolean(recording && recording.screenshot_path);
    const videoFiles = recording && Array.isArray(recording.video_files) ? recording.video_files : [];
    if (recordExternalVisualEvidence) {
      const screenshotText = screenshotReady ? "screenshot ready" : "screenshot pending";
      const videoText = videoFiles.length ? `video ${videoFiles.length}` : "video pending";
      recordExternalVisualEvidence.textContent = `${screenshotText} / ${videoText}`;
      recordExternalVisualEvidence.title = videoFiles.length ? videoFiles[videoFiles.length - 1] : ((recording && recording.video_dir) || "");
      recordExternalVisualEvidence.style.color = screenshotReady ? "var(--accent-green)" : "var(--text-muted)";
    }
    if (recordExternalScreenshot) {
      if (externalRecordingSessionId && screenshotReady) {
        recordExternalScreenshot.style.display = "block";
        recordExternalScreenshot.src = `/api/recording/external/screenshot?session_id=${encodeURIComponent(externalRecordingSessionId)}&t=${Date.now()}`;
      } else {
        recordExternalScreenshot.style.display = "none";
        recordExternalScreenshot.removeAttribute("src");
      }
    }
  }

  function syncExternalRecordingSteps(steps) {
    if (!Array.isArray(steps)) return;
    const openStep = recordSteps.find((step) => step.type === "open");
    recordSteps = openStep ? [openStep] : [];
    steps.forEach((step) => {
      recordSteps.push({
        id: step.id || Date.now(),
        type: step.type || "click",
        target: step.target || "",
        val: step.val || "",
        dataField: "",
        note: step.note || "外部浏览器捕获"
      });
    });
    renderRecordSteps();
    generatePlaywrightScript();
  }

  async function pollExternalRecording() {
    if (!externalRecordingSessionId || !isRecording || recordMode !== "external") return;
    try {
      const result = await fetchJson(`/api/recording/external/status?session_id=${encodeURIComponent(externalRecordingSessionId)}`);
      updateExternalRecordingMonitor(result.recording || {}, result.events || []);
      syncExternalRecordingSteps(result.steps || []);
      if (recordStatusIndicator) {
        recordStatusIndicator.textContent = result.recording && result.recording.status ? result.recording.status : "recording";
        recordStatusIndicator.style.background = result.recording && result.recording.status === "failed" ? "var(--accent-red)" : "var(--accent-green)";
      }
      if (recordStatusText) {
        const count = result.events ? result.events.length : 0;
        recordStatusText.textContent = `外部浏览器录制中：已同步 ${count} 个步骤。请在弹出的浏览器窗口里正常操作。`;
      }
    } catch (err) {
      if (recordStatusText) recordStatusText.textContent = `外部浏览器同步失败：${err.message || err}`;
    }
  }

  async function startExternalRecording(targetUrl) {
    const result = await postJson("/api/recording/external/start", {
      url: targetUrl,
      account_id: simpleSelectedAccount ? simpleSelectedAccount.account_id : ""
    });
    externalRecordingSessionId = result.session_id;
    recordSteps = [
      { id: Date.now(), type: "open", target: result.target_url || targetUrl, val: "", dataField: "", note: `打开目标网页: ${result.target_url || targetUrl}` }
    ];
    renderRecordSteps();
    generatePlaywrightScript();
    if (recordOverlay) recordOverlay.style.display = "flex";
    if (recordIframe) {
      recordIframe.style.display = "none";
      recordIframe.src = "";
    }
    updateExternalRecordingMonitor({ status: "starting", url: result.target_url || targetUrl, event_count: 0 }, []);
    if (recordStatusIndicator) {
      recordStatusIndicator.textContent = "启动中";
      recordStatusIndicator.style.background = "var(--accent-blue)";
    }
    if (recordStatusText) {
      recordStatusText.textContent = "正在打开外部受控浏览器。打开后请在外部浏览器里登录和操作，步骤会自动同步到这里。";
    }
    if (externalRecordingPollTimer) clearInterval(externalRecordingPollTimer);
    externalRecordingPollTimer = setInterval(pollExternalRecording, 1000);
    setTimeout(pollExternalRecording, 800);
  }

  async function stopExternalRecording() {
    if (!externalRecordingSessionId) return;
    try {
      const result = await postJson("/api/recording/external/stop", { session_id: externalRecordingSessionId });
      updateExternalRecordingMonitor(result.recording || {}, result.events || []);
      if (result.account && result.account.account_id) {
        simpleSelectedAccount = result.account;
        await loadSimpleAccounts(simpleSelectedAccount.account_id);
      }
      externalRecordingSessionId = "";
      return result;
    } catch (err) {
      if (recordStatusText) recordStatusText.textContent = `停止外部录制失败：${err.message || err}`;
      return null;
    } finally {
      if (externalRecordingPollTimer) clearInterval(externalRecordingPollTimer);
      externalRecordingPollTimer = null;
    }
  }

  recordModeButtons.forEach((btn) => {
    btn.addEventListener("click", () => setRecordMode(btn.dataset.mode || "external"));
  });
  setRecordMode("external");

  if (btnAndroidScan) {
    btnAndroidScan.addEventListener("click", () => scanAndroidDevices().catch((err) => {
      if (androidDeviceStatus) androidDeviceStatus.textContent = `扫描失败：${err.message || err}`;
    }));
  }
  if (btnAndroidConnectMumu) {
    btnAndroidConnectMumu.addEventListener("click", () => connectMumuAndroid().catch((err) => {
      if (androidDeviceStatus) androidDeviceStatus.textContent = `连接失败：${err.message || err}`;
    }));
  }
  if (btnAndroidRefreshScreen) {
    btnAndroidRefreshScreen.addEventListener("click", () => refreshAndroidScreenshot().catch((err) => {
      if (androidDeviceStatus) androidDeviceStatus.textContent = `截图失败：${err.message || err}`;
    }));
  }
  if (btnAndroidDumpUi) {
    btnAndroidDumpUi.addEventListener("click", () => dumpAndroidUi().catch((err) => {
      if (androidUiautomatorSummary) androidUiautomatorSummary.textContent = `控件树失败：${err.message || err}`;
    }));
  }
  if (btnAndroidLiveMirror) {
    btnAndroidLiveMirror.addEventListener("click", () => runWithButtonBusy(btnAndroidLiveMirror, "打开中...", startAndroidLiveMirror).catch((err) => {
      showAndroidActionStatus(`实时投屏启动失败：${err.message || err}`, "error");
    }));
  }
  if (btnAndroidScreenRecord) {
    btnAndroidScreenRecord.addEventListener("click", () => runWithButtonBusy(btnAndroidScreenRecord, "启动中...", startAndroidScreenRecord).catch((err) => {
      showAndroidActionStatus(`录屏启动失败：${err.message || err}`, "error");
    }));
  }
  if (btnAndroidScreenRecordStop) {
    btnAndroidScreenRecordStop.addEventListener("click", () => runWithButtonBusy(btnAndroidScreenRecordStop, "停止中...", stopAndroidScreenRecord).catch((err) => {
      showAndroidActionStatus(`录屏停止失败：${err.message || err}`, "error");
    }));
  }
  if (btnAndroidOptimizeLocators) {
    btnAndroidOptimizeLocators.addEventListener("click", () => runWithButtonBusy(btnAndroidOptimizeLocators, "优化中...", optimizeAndroidLocators).catch((err) => {
      showAndroidActionStatus(`一键优化定位失败：${err.message || err}`, "error");
      if (androidDeviceStatus) androidDeviceStatus.textContent = `一键优化定位失败：${err.message || err}`;
    }));
  }
  if (btnAndroidReplayNext) {
    btnAndroidReplayNext.addEventListener("click", () => runWithButtonBusy(btnAndroidReplayNext, "回放中...", runAndroidReplayStep).catch((err) => {
      showAndroidActionStatus(`回放下一步失败：${err.message || err}`, "error");
      if (androidDeviceStatus) androidDeviceStatus.textContent = `回放下一步失败：${err.message || err}`;
    }));
  }
  if (btnAndroidReplayContinuous) {
    btnAndroidReplayContinuous.addEventListener("click", () => runAndroidReplayContinuous().catch((err) => {
      setAndroidReplayButtons(false);
      showAndroidActionStatus(`连续回放失败：${err.message || err}`, "error");
      if (androidDeviceStatus) androidDeviceStatus.textContent = `连续回放失败：${err.message || err}`;
    }));
  }
  if (btnAndroidReplayStop) {
    btnAndroidReplayStop.addEventListener("click", () => {
      androidReplayStopRequested = true;
      showAndroidActionStatus("正在停止连续回放，当前步骤结束后停止。", "warn");
    });
  }
  if (btnAndroidAppiumCheck) {
    btnAndroidAppiumCheck.addEventListener("click", () => runWithButtonBusy(btnAndroidAppiumCheck, "检测中...", checkAndroidAppium).catch((err) => {
      if (androidDeviceStatus) androidDeviceStatus.textContent = `Appium 检测失败：${err.message || err}`;
      showAndroidActionStatus(`环境检测失败：${err.message || err}`, "error");
    }));
  }
  if (btnAndroidAppiumDryRun) {
    btnAndroidAppiumDryRun.addEventListener("click", () => runWithButtonBusy(btnAndroidAppiumDryRun, "验证中...", runAndroidAppiumDryRun).catch((err) => {
      if (androidDeviceStatus) androidDeviceStatus.textContent = `验证定位失败：${err.message || err}`;
      showAndroidActionStatus(`验证定位失败：${err.message || err}`, "error");
    }));
  }
  if (btnAndroidAutoCalibrate) {
    btnAndroidAutoCalibrate.addEventListener("click", () => runWithButtonBusy(btnAndroidAutoCalibrate, "校准中...", autoCalibrateAndroidTouch).catch((err) => {
      showAndroidActionStatus(`校准失败：${err.message || err}`, "error");
    }));
  }
  if (btnAndroidTouchListen) {
    btnAndroidTouchListen.addEventListener("click", async () => {
      try {
        await runWithButtonBusy(
          btnAndroidTouchListen,
          androidTouchSessionId ? "停止中..." : "启动中...",
          startAndroidTouchListening
        );
        btnAndroidTouchListen.textContent = androidTouchSessionId ? "停止监听" : "监听手机点击";
        btnAndroidTouchListen.style.background = androidTouchSessionId ? "#dc2626" : "#0f766e";
      } catch (err) {
        btnAndroidTouchListen.textContent = androidTouchSessionId ? "停止监听" : "监听手机点击";
        btnAndroidTouchListen.style.background = androidTouchSessionId ? "#dc2626" : "#0f766e";
        showAndroidActionStatus(`监听失败：${err.message || err}`, "error");
      }
    });
  }
  if (btnAndroidRefreshLedger) {
    btnAndroidRefreshLedger.addEventListener("click", () => refreshAndroidDeviceLedger().catch((err) => {
      if (androidDeviceLedger) androidDeviceLedger.textContent = `台账刷新失败：${err.message || err}`;
    }));
  }
  if (btnAndroidSaveResult) {
    btnAndroidSaveResult.addEventListener("click", () => saveAndroidResultWriteback().catch((err) => {
      if (androidDeviceStatus) androidDeviceStatus.textContent = `结果回写失败：${err.message || err}`;
    }));
  }
  if (btnAndroidArchiveFailure) {
    btnAndroidArchiveFailure.addEventListener("click", () => archiveAndroidFailurePack().catch((err) => {
      if (androidDeviceStatus) androidDeviceStatus.textContent = `失败包归档失败：${err.message || err}`;
    }));
  }
  if (btnAndroidApplyLocator) {
    btnAndroidApplyLocator.addEventListener("click", applyAndroidLocatorEdit);
  }
  if (btnAndroidSwipeUp) {
    btnAndroidSwipeUp.addEventListener("click", async () => {
      const serial = getSelectedAndroidSerial();
      if (!serial) {
        showAndroidActionStatus("请先选择 Android 设备。", "warn");
        if (androidDeviceStatus) androidDeviceStatus.textContent = "请先选择 Android 设备。";
        return;
      }
      const result = await postJson("/api/android/action", { serial, action: "swipe", x1: 540, y1: 1500, x2: 540, y2: 500, duration: 500 });
      recordSteps.push(result.step);
      renderRecordSteps();
      generateAndroidScripts();
      await refreshAndroidScreenshot();
    });
  }
  if (btnAndroidLongPress) {
    btnAndroidLongPress.addEventListener("click", async () => {
      const serial = getSelectedAndroidSerial();
      if (!serial) {
        showAndroidActionStatus("请先选择 Android 设备。", "warn");
        if (androidDeviceStatus) androidDeviceStatus.textContent = "请先选择 Android 设备。";
        return;
      }
      const result = await postJson("/api/android/action", { serial, action: "long_press", x: 540, y: 960, duration: 900 });
      recordSteps.push(result.step);
      renderRecordSteps();
      generateAndroidScripts();
      await refreshAndroidScreenshot();
    });
  }
  if (btnAndroidBack) {
    btnAndroidBack.addEventListener("click", async () => {
      const serial = getSelectedAndroidSerial();
      if (!serial) {
        showAndroidActionStatus("请先选择 Android 设备。", "warn");
        if (androidDeviceStatus) androidDeviceStatus.textContent = "请先选择 Android 设备。";
        return;
      }
      const result = await postJson("/api/android/action", { serial, action: "back" });
      recordSteps.push(result.step);
      renderRecordSteps();
      generateAndroidScripts();
      await refreshAndroidScreenshot();
    });
  }
  if (androidDeviceScreen) {
    androidDeviceScreen.addEventListener("click", (event) => recordAndroidTap(event).catch((err) => {
      if (androidDeviceStatus) androidDeviceStatus.textContent = `点击录制失败：${err.message || err}`;
    }));
  }

  function normalizeWebBatchItem(item, idx) {
    return {
      row_index: item.row_index || idx + 1,
      record_id: item.task_id || item.record_id || `row_${idx + 1}`,
      task_id: item.task_id || item.record_id || `row_${idx + 1}`,
      key: item.key || item.record_id || item.task_id || `row_${idx + 1}`,
      status: item.status || "FAIL",
      reason: item.reason || "",
      evidence_dir: item.evidence_dir || "",
      checked_at: item.checked_at || new Date().toISOString().replace("T", " ").substring(0, 19),
    };
  }

  function renderBatchResults() {
    if (!batchRunResults.length) {
      if (bindingBatchResults) bindingBatchResults.style.display = "none";
      if (bindingBatchResultsContent) bindingBatchResultsContent.innerHTML = "";
      if (bindingBatchSummary) bindingBatchSummary.textContent = "";
      if (bindingBatchSimpleStatus) {
        bindingBatchSimpleStatus.style.display = "none";
        bindingBatchSimpleStatus.textContent = "";
      }
      return;
    }
    const passCount = batchRunResults.filter((item) => item.status === "PASS").length;
    const warnCount = batchRunResults.filter((item) => item.status === "WARN").length;
    const failCount = batchRunResults.filter((item) => item.status === "FAIL").length;
    if (bindingBatchSimpleStatus) {
      bindingBatchSimpleStatus.style.display = "block";
      bindingBatchSimpleStatus.textContent = `批量执行完成：共 ${batchRunResults.length} 行，成功 ${passCount}，需确认 ${warnCount}，失败 ${failCount}。`;
      bindingBatchSimpleStatus.style.borderColor = failCount ? "#fecaca" : (warnCount ? "#fde68a" : "#bbf7d0");
      bindingBatchSimpleStatus.style.color = failCount ? "var(--accent-red)" : (warnCount ? "#92400e" : "var(--accent-green)");
    }
    if (!bindingBatchResults || !bindingBatchResultsContent) return;
    bindingBatchResults.style.display = "block";
    if (bindingBatchSummary) {
      bindingBatchSummary.textContent = `共 ${batchRunResults.length} 行，PASS ${passCount}，WARN ${warnCount}，FAIL ${failCount}`;
    }
    bindingBatchResultsContent.innerHTML = `
      <table style="width:100%; border-collapse: collapse;">
        <thead>
          <tr style="text-align:left; color: var(--text-muted);">
            <th style="padding:6px; border-bottom:1px solid #e2e8f0;">行</th>
            <th style="padding:6px; border-bottom:1px solid #e2e8f0;">唯一键</th>
            <th style="padding:6px; border-bottom:1px solid #e2e8f0;">结果</th>
            <th style="padding:6px; border-bottom:1px solid #e2e8f0;">原因</th>
            <th style="padding:6px; border-bottom:1px solid #e2e8f0;">证据目录</th>
          </tr>
        </thead>
        <tbody>
          ${batchRunResults.map((item) => `
            <tr>
              <td style="padding:6px; border-bottom:1px solid #f1f5f9;">${escapeHtml(item.row_index || "")}</td>
              <td style="padding:6px; border-bottom:1px solid #f1f5f9;">${escapeHtml(item.key || item.task_id || "")}</td>
              <td style="padding:6px; border-bottom:1px solid #f1f5f9; color:${item.status === "PASS" ? "var(--accent-green)" : (item.status === "WARN" ? "#92400e" : "var(--accent-red)")}; font-weight:700;">${escapeHtml(item.status)}</td>
              <td style="padding:6px; border-bottom:1px solid #f1f5f9;">${escapeHtml(item.reason || "")}</td>
              <td style="padding:6px; border-bottom:1px solid #f1f5f9; font-size:12px;">${escapeHtml(item.evidence_dir || "")}</td>
            </tr>
          `).join("")}
        </tbody>
      </table>
    `;
  }

  async function runCurrentRowDryRun() {
    if (!recordTestLogs) return null;
    collectDataBindingForm();
    const steps = webRpaStepPayload();
    const usingDraftOverride = steps.length > 0;
    recordTestLogs.innerHTML = `<div class="terminal-line">[Web RPA] 正在使用 Playwright 受控模板校验当前行：变量、字段、等待条件、安全拦截...</div>`;
    try {
      const response = await postJson("/api/web-rpa/run/single", {
        row: sampleDataRow,
        steps: usingDraftOverride ? steps : [],
        source: {
          type: templateDataBinding.type,
          file_name: templateDataBinding.fileName || "",
          key_field: templateDataBinding.keyField || ""
        },
        key_field: templateDataBinding.keyField || "",
        template_id: selectedWebTemplateId(),
        allow_business_mutation: false,
        allow_final_submit: false
      });
      const task = response.result || {};
      const timeline = task.timeline || [];
      const lines = [
        `[Web RPA] Playwright 模板当前行 Dry Run：${task.status || "UNKNOWN"}`,
        `[Web RPA] 模板：${task.template_name || selectedWebTemplateId()}`,
        `[Web RPA] 任务ID：${task.task_id || "-"}`,
        `[Web RPA] 唯一键：${task.key || "-"}`,
        `[Web RPA] 结果：${task.reason || "-"}`,
        `[Evidence] 证据目录：${task.evidence_dir || "-"}`
      ];
      timeline.forEach((item) => {
        const target = item.target && item.target.locator_value ? item.target.locator_value : (item.target || "-");
        lines.push(`[Step ${item.step_index}] ${item.action} ${item.status} | ${target} | ${item.resolved_value || item.value || ""} | ${item.reason || ""}`);
      });
      recordTestLogs.innerHTML = lines.map((line) => `<div class="terminal-line">${escapeHtml(line)}</div>`).join("");
      setRecordRunBadge(
        task.status === "PASS" ? "当前行 PASS" : (task.status === "WARN" ? "当前行 WARN" : "当前行 FAIL"),
        task.status === "PASS" ? "ok" : (task.status === "WARN" ? "warn" : "error")
      );
      return task;
    } catch (err) {
      recordTestLogs.innerHTML = `<div class="terminal-line terminal-warn">[Web RPA] 当前行试跑失败：${escapeHtml(err.message || err)}</div>`;
      setRecordRunBadge("当前行失败", "error");
      return null;
    }
  }

  async function runBatchDryRun() {
    collectDataBindingForm();
    const rows = dataSourceRows.length ? dataSourceRows : (Object.keys(sampleDataRow).length ? [sampleDataRow] : []);
    const steps = webRpaStepPayload();
    const datasource = buildDatasourceConfig();
    if (!rows.length && !datasource.path) {
      if (recordTestLogs) recordTestLogs.innerHTML = `<div class="terminal-line terminal-warn">[Batch] 请先选择 Excel/CSV 文件，或拉取一行测试数据。</div>`;
      return [];
    }
    const usingDraftOverride = steps.length > 0;
    webWritebackStatus = "";
    if (recordTestLogs) {
      recordTestLogs.innerHTML = `<div class="terminal-line">[Batch] 正在使用 Playwright 受控模板执行：数据源队列、变量解析、等待校验、安全拦截、证据归档...</div>`;
    }
    try {
      const useDatasourceQueue = Boolean(datasource.path);
      const response = useDatasourceQueue
        ? await postJson("/api/web-rpa/run/datasource-queue", {
            datasource,
            steps: usingDraftOverride ? steps : [],
            key_field: templateDataBinding.keyField || "",
            template_id: selectedWebTemplateId(),
            account_id: simpleSelectedAccount ? simpleSelectedAccount.account_id : "",
            allow_business_mutation: false,
            allow_final_submit: false,
            limit: 0
          }, { timeoutMs: 180000 })
        : await postJson("/api/web-rpa/run/playwright-batch", {
            rows,
            steps: usingDraftOverride ? steps : [],
            source: {
              type: templateDataBinding.type,
              file_name: templateDataBinding.fileName || "",
              key_field: templateDataBinding.keyField || ""
            },
            key_field: templateDataBinding.keyField || "",
            template_id: selectedWebTemplateId(),
            account_id: simpleSelectedAccount ? simpleSelectedAccount.account_id : "",
            allow_business_mutation: false,
            allow_final_submit: false
          }, { timeoutMs: 180000 });
      if (!Array.isArray(response.results) || !response.results.length) {
        throw new Error("后端没有返回批量执行结果，未生成真实证据。");
      }
      batchRunResults = response.results.map(normalizeWebBatchItem);
      renderBatchResults();
      if (recordTestLogs) {
        const passCount = batchRunResults.filter((item) => item.status === "PASS").length;
        const warnCount = batchRunResults.filter((item) => item.status === "WARN").length;
        const failCount = batchRunResults.filter((item) => item.status === "FAIL").length;
        const lines = [
          `[Batch] Playwright 模板批量执行完成：共 ${batchRunResults.length} 行`,
          `[Batch] 执行模式：${useDatasourceQueue ? "数据源队列 + 状态回写" : "内存数据批量试跑"}`,
          `[Batch] 模板：${response.template_name || selectedWebTemplateId()}`,
          `[Batch] PASS ${passCount} / WARN ${warnCount} / FAIL ${failCount}`,
          "[Batch] 安全门禁：最终发布和业务变更默认拦截；表格/Mock 数据源会回写状态，真实平台需显式放行。",
        ];
        if (response.checkpoint) lines.push(`[Queue] 检查点：${response.checkpoint}`);
        if (response.result_table) lines.push(`[Writeback] 结果表：${response.result_table}`);
        batchRunResults.slice(0, 20).forEach((item) => {
          lines.push(`[Row ${item.row_index}] ${item.status} | ${item.key || item.task_id || "-"} | ${item.reason || "-"} | ${item.evidence_dir || "-"}`);
        });
        recordTestLogs.innerHTML = lines.map((line) => `<div class="terminal-line">${escapeHtml(line)}</div>`).join("");
      }
      const allPass = batchRunResults.length && batchRunResults.every((item) => item.status === "PASS");
      setRecordRunBadge(allPass ? "批量 PASS" : "批量需确认", allPass ? "ok" : "warn");
      return batchRunResults;
    } catch (err) {
      if (recordTestLogs) recordTestLogs.innerHTML = `<div class="terminal-line terminal-warn">[Batch] 批量试跑失败：${escapeHtml(err.message || err)}</div>`;
      setRecordRunBadge("批量失败", "error");
      return [];
    }
  }

  if (btnAddStep) {
    btnAddStep.addEventListener("click", () => {
      recordSteps.push({ id: Date.now(), type: "click", target: "button.submit", val: "", dataField: "", note: "新点击操作" });
      renderRecordSteps();
      generatePlaywrightScript();
    });
  }

  if (btnRecordGenerate) {
    btnRecordGenerate.addEventListener("click", async () => {
      collectDataBindingForm();
      const steps = webRpaStepPayload();
      if (recordTestLogs) {
        recordTestLogs.innerHTML = `<div class="terminal-line">[Template] 正在生成 Playwright 模板初稿。录制步骤只作为草稿，真实批量前必须先试跑留证。</div>`;
      }
      try {
        const response = await postJson("/api/web-rpa/template/compile", {
          template_id: selectedWebTemplateId(),
          steps: steps.length ? steps : []
        });
        const template = response.template || {};
        latestPlaywrightScript = buildPlaywrightCodeFromSteps(
          template.steps || [],
          sampleDataRow,
          `${template.name || selectedWebTemplateId()} - Playwright 受控模板初稿`
        );
        latestYingdaoScript = generateYingdaoSteps();
        activeRecordExportTab = "playwright";
        renderRecordExport();
        if (recordTestLogs) {
          recordTestLogs.innerHTML = [
            `[Template] 已生成：${template.name || selectedWebTemplateId()}`,
            "[Template] 说明：录制生成草稿，Playwright 执行受控试跑流程。",
            "[Template] 默认：dry-run 开启、最终提交 blocked、业务变更 blocked、优先保存草稿。"
          ].map((line) => `<div class="terminal-line">${escapeHtml(line)}</div>`).join("");
        }
        setRecordRunBadge("模板已生成", "ok");
      } catch (err) {
        if (recordTestLogs) recordTestLogs.innerHTML = `<div class="terminal-line terminal-warn">[Template] 生成失败：${escapeHtml(err.message || err)}</div>`;
        setRecordRunBadge("模板失败", "error");
      }
    });
  }

  if (btnBindDatasource && dataBindingPanel) {
    btnBindDatasource.addEventListener("click", () => {
      dataBindingPanel.style.display = dataBindingPanel.style.display === "none" ? "block" : "none";
      renderDataBindingPanel();
    });
  }

  setupWebPipelineCardActions();

  if (bindingTaskTemplate) {
    bindingTaskTemplate.addEventListener("change", () => {
      const template = selectedTaskTemplate();
      if (bindingTaskTemplateHint && template) {
        bindingTaskTemplateHint.textContent = template.ui_hint || template.description || "";
      }
    });
  }

  if (btnBindingApplyTaskTemplate) {
    btnBindingApplyTaskTemplate.addEventListener("click", () => {
      applySelectedTaskTemplate();
    });
  }

  if (btnBindingClose && dataBindingPanel) {
    btnBindingClose.addEventListener("click", () => {
      dataBindingPanel.style.display = "none";
    });
  }

  bindingTypeButtons.forEach((btn) => {
    btn.addEventListener("click", () => {
      templateDataBinding.type = btn.dataset.type || "feishu";
      renderDataBindingPanel();
    });
  });

  [bindingWaitMode, bindingWaitTimeout, bindingVerifyMode, bindingVerifyTarget, bindingVerifyValue].forEach((control) => {
    if (!control) return;
    control.addEventListener("change", () => {
      collectDataBindingForm();
      generatePlaywrightScript();
      updateWebPipelineStatus();
    });
  });

  if (btnBindingRunBatch) {
    btnBindingRunBatch.addEventListener("click", () => runBatchDryRun());
  }

  if (btnBindingPreviewFields) {
    btnBindingPreviewFields.addEventListener("click", () => showBindingFieldPreview());
  }

  if (btnBindingSuggestVars) {
    btnBindingSuggestVars.addEventListener("click", () => {
      suggestStepVariables().catch((err) => {
        if (bindingVariableSuggestions) {
          bindingVariableSuggestions.style.display = "block";
          bindingVariableSuggestions.innerHTML = `变量推荐失败：${escapeHtml(err.message || err)}`;
        }
      });
    });
  }

  if (btnBindingApplyVars) {
    btnBindingApplyVars.addEventListener("click", () => {
      applySuggestedVariables().catch((err) => {
        if (recordTestLogs) recordTestLogs.innerHTML = `<div class="terminal-line terminal-warn">[Variables] 应用变量失败：${escapeHtml(err.message || err)}</div>`;
      });
    });
  }

  if (btnBindingWritebackTest) {
    btnBindingWritebackTest.addEventListener("click", async () => {
      const rows = batchRunResults.length ? batchRunResults : await runBatchDryRun();
      if (!rows.length) return;
      try {
        const result = await postJson("/api/web-rpa/writeback/test", { rows });
        if (!result || result.status !== "ok" || !result.path || Number(result.rows || 0) <= 0) {
          throw new Error("后端未返回有效回写文件，不能标记为完成。");
        }
        if (recordTestLogs) {
          recordTestLogs.innerHTML = [
            "[Writeback] 已生成本地回写测试表。",
            `[Writeback] 路径：${result.path || "-"}`
          ].map((line) => `<div class="terminal-line">${escapeHtml(line)}</div>`).join("");
        }
        webWritebackStatus = "ok";
        updateWebPipelineStatus();
        setRecordRunBadge("回写测试完成", "ok");
      } catch (err) {
        if (recordTestLogs) recordTestLogs.innerHTML = `<div class="terminal-line terminal-warn">[Writeback] 回写测试失败：${escapeHtml(err.message || err)}</div>`;
        webWritebackStatus = "error";
        updateWebPipelineStatus();
        setRecordRunBadge("回写失败", "error");
      }
    });
  }

  if (btnBindingExportFlow) {
    btnBindingExportFlow.addEventListener("click", async () => {
      collectDataBindingForm();
      try {
        const result = await postJson("/api/web-rpa/flow/export", {
          steps: webRpaStepPayload(),
          template_id: selectedWebTemplateId(),
          data_binding: templateDataBinding,
          safety: {
            allow_business_mutation: false,
            allow_final_submit: false
          }
        });
        downloadTextFile("web_rpa_flow.json", JSON.stringify(result.flow || result, null, 2), "application/json;charset=utf-8");
        if (recordTestLogs) recordTestLogs.innerHTML = `<div class="terminal-line">[Flow] 已导出 web_rpa_flow.json，可作为后续任务模板。</div>`;
        setRecordRunBadge("Flow 已导出", "ok");
      } catch (err) {
        if (recordTestLogs) recordTestLogs.innerHTML = `<div class="terminal-line terminal-warn">[Flow] 导出失败：${escapeHtml(err.message || err)}</div>`;
        setRecordRunBadge("Flow 失败", "error");
      }
    });
  }

  if (btnBindingExportResults) {
    btnBindingExportResults.addEventListener("click", () => exportBatchResultsCsv());
  }

  if (btnBindingSelectExcel && bindingExcelFileInput) {
    btnBindingSelectExcel.addEventListener("click", () => {
      bindingExcelFileInput.click();
    });
    bindingExcelFileInput.addEventListener("change", async () => {
      const file = bindingExcelFileInput.files && bindingExcelFileInput.files[0];
      if (!file) return;
      templateDataBinding.type = "excel";
      try {
        await loadExcelCsvFile(file);
        runCurrentRowDryRun();
      } catch (err) {
        if (bindingExcelFileName) bindingExcelFileName.textContent = `解析失败：${err.message || err}`;
      }
    });
  }

  if (btnBindingSave) {
    btnBindingSave.addEventListener("click", async () => {
      collectDataBindingForm();
      const previous = opsSettings.record_data_binding ? { ...opsSettings.record_data_binding } : null;
      opsSettings.record_data_binding = { ...templateDataBinding };
      try {
        await saveOpsState();
        await runCurrentRowDryRun();
        const datasourceState = getDatasourceBindingState();
        setRecordRunBadge(datasourceState.connected ? "数据源已保存" : "配置已保存，未验证", datasourceState.connected ? "ok" : "warn");
      } catch (err) {
        opsSettings.record_data_binding = previous;
        setRecordRunBadge("保存失败", "error");
        if (recordTestLogs) recordTestLogs.innerHTML = `<div class="terminal-line terminal-warn">[Binding] 保存数据源配置失败：${escapeHtml(err.message || err)}</div>`;
      }
    });
  }

  if (btnRecordReplay) {
    btnRecordReplay.addEventListener("click", (event) => {
      event.preventDefault();
      event.stopImmediatePropagation();
      runRecordReplay().catch((err) => {
        appendRecordRunLog(`[Replay] 回放异常：${err.message || err}`, "terminal-warn");
        setRecordRunBadge("回放异常", "error");
        setRecordReplayButtons(false);
      });
    }, true);
  }

  if (btnRecordReplayStop) {
    btnRecordReplayStop.addEventListener("click", () => {
      recordReplayStopRequested = true;
      androidReplayStopRequested = true;
      appendRecordRunLog("[Replay] 已请求停止。Android 会在当前步骤结束后停止；WEB 单次回放会在当前请求结束后返回。", "terminal-warn");
      setRecordRunBadge("正在停止", "warn");
    });
  }

  if (btnStartRecord) {
    btnStartRecord.addEventListener("click", async () => {
      isRecording = true;
      const targetUrl = document.getElementById("record-target-url").value.trim();
      if (recordMode === "android") {
        recordSteps = [];
        renderRecordSteps();
        generatePlaywrightScript();
        generateAndroidScripts();
        if (recordStatusIndicator) {
          recordStatusIndicator.textContent = "Android";
          recordStatusIndicator.style.background = "var(--accent-blue)";
        }
        if (recordStatusText) {
          recordStatusText.textContent = "Android 设备录制已准备。正在打开实时投屏，请在弹出的 scrcpy/qtscrcpy 窗口里操作。";
        }
        prepareAndroidLiveRecording().catch((err) => {
          if (androidDeviceStatus) androidDeviceStatus.textContent = `扫描失败：${err.message || err}`;
        });
        return;
      }
      if (recordMode === "external") {
        try {
          await startExternalRecording(targetUrl);
        } catch (err) {
          isRecording = false;
          if (recordStatusIndicator) {
            recordStatusIndicator.textContent = "启动失败";
            recordStatusIndicator.style.background = "var(--accent-red)";
          }
          if (recordStatusText) {
            recordStatusText.textContent = `外部浏览器启动失败：${err.message || err}`;
          }
        }
        return;
      }

      recordOverlay.style.display = "none";
      recordIframe.style.display = "block";
      recordIframe.src = targetUrl;

      recordSteps = [
        { id: Date.now(), type: "open", target: targetUrl, val: "", dataField: "", note: `打开目标网页: ${targetUrl}` }
      ];
      renderRecordSteps();
      generatePlaywrightScript();
    });
  }

  if (btnStopRecord) {
    btnStopRecord.addEventListener("click", async () => {
      let stopResult = null;
      if (recordMode === "external") {
        stopResult = await stopExternalRecording();
        if (!stopResult) return;
      }
      const stoppedRecording = stopResult && stopResult.recording ? stopResult.recording : {};
      const stoppedEvents = stopResult && Array.isArray(stopResult.events) ? stopResult.events : [];
      isRecording = false;
      recordOverlay.style.display = "flex";
      recordIframe.style.display = "none";
      if (recordMode === "external" && (stoppedRecording.status === "failed" || stoppedEvents.length === 0)) {
        recordStatusIndicator.textContent = "证据不足";
        recordStatusIndicator.style.background = "var(--accent-red)";
        recordStatusText.textContent = stoppedRecording.status === "failed"
          ? `录制进程失败：${stoppedRecording.error || "unknown"}`
          : "录制已停止，但没有捕获到网页操作步骤。";
      } else {
        recordStatusIndicator.textContent = "已完成";
        recordStatusIndicator.style.background = "#8b5cf6";
        recordStatusText.textContent = "录制已挂起结束。生成的 Playwright 脚本已准备就绪，可以试跑验证。";
      }
    });
  }

  function setRecordToggleState(recording) {
    if (!btnStartRecord) return;
    btnStartRecord.textContent = recording ? "停止录制" : "开始录制";
    btnStartRecord.style.background = recording ? "var(--accent-red)" : "var(--accent-blue)";
    btnStartRecord.style.color = "white";
    if (btnSimpleStartRecording) btnSimpleStartRecording.style.display = recording ? "none" : "inline-block";
    if (btnSimpleStopRecording) btnSimpleStopRecording.style.display = recording ? "inline-block" : "none";
    if (btnSimpleReopenBrowser) btnSimpleReopenBrowser.style.display = recording && recordMode === "external" ? "inline-block" : "none";
  }

  function setSimpleRecordingStatus(message, level = "info") {
    if (!simpleRecordingStatus) return;
    const palette = {
      info: ["#eff6ff", "#bfdbfe", "#0369a1"],
      ok: ["#ecfdf5", "#bbf7d0", "#047857"],
      warn: ["#fffbeb", "#fde68a", "#92400e"],
      error: ["#fef2f2", "#fecaca", "#b91c1c"],
    };
    const [background, border, color] = palette[level] || palette.info;
    simpleRecordingStatus.textContent = message;
    simpleRecordingStatus.style.background = background;
    simpleRecordingStatus.style.borderColor = border;
    simpleRecordingStatus.style.color = color;
  }

  let simpleSelectedAccount = null;
  let simpleLastSopPlan = null;

  function setSmallPanelStatus(el, message, level = "info") {
    if (!el) return;
    const color = {
      info: "#64748b",
      ok: "#047857",
      warn: "#b45309",
      error: "#b91c1c",
    }[level] || "#64748b";
    el.textContent = message;
    el.style.color = color;
  }

  async function loadSimpleAccounts(preferredId = "") {
    if (!simpleAccountStatus) return;
    try {
      const suffix = preferredId ? `?preferred_id=${encodeURIComponent(preferredId)}` : "";
      const result = await fetchJson(`/api/web-rpa/accounts${suffix}`);
      simpleSelectedAccount = result.selected || null;
      const accounts = Array.isArray(result.accounts) ? result.accounts : [];
      if (simpleAccountSelect) {
        simpleAccountSelect.innerHTML = "";
        accounts.forEach((account) => {
          const option = document.createElement("option");
          option.value = account.account_id;
          option.textContent = `${account.label || account.account_id} (${account.session_status === "ready" ? "可用" : "需登录"})`;
          option.selected = simpleSelectedAccount && account.account_id === simpleSelectedAccount.account_id;
          simpleAccountSelect.appendChild(option);
        });
        simpleAccountSelect.style.display = accounts.length > 1 ? "block" : "none";
      }
      if (!simpleSelectedAccount || !simpleSelectedAccount.account_id) {
        setSmallPanelStatus(simpleAccountStatus, "未配置账号；可先录制，后续再绑定登录态", "warn");
        return;
      }
      const state = simpleSelectedAccount.session_status === "ready" ? "登录态可用" : "需要登录/刷新";
      const password = simpleSelectedAccount.password_status === "saved" ? "密码已保存" : "未保存密码";
      setSmallPanelStatus(simpleAccountStatus, `${simpleSelectedAccount.label || simpleSelectedAccount.account_id}：${state}，${password}`, simpleSelectedAccount.session_status === "ready" ? "ok" : "warn");
    } catch (err) {
      setSmallPanelStatus(simpleAccountStatus, `账号状态读取失败：${err.message || err}`, "error");
    }
  }

  async function saveSimpleAccount() {
    const username = simpleAccountUsername ? simpleAccountUsername.value.trim() : "";
    const password = simpleAccountPassword ? simpleAccountPassword.value : "";
    const label = simpleAccountLabel ? simpleAccountLabel.value.trim() : "";
    const loginUrl = syncSimpleRecordUrlToMain();
    if (!username && !label) {
      setSmallPanelStatus(simpleAccountStatus, "先填账号或备注", "warn");
      return;
    }
    try {
      const accountId = (label || username || "web-account").replace(/[^\w-]+/g, "-").replace(/^-+|-+$/g, "") || "web-account";
      const result = await postJson("/api/web-rpa/accounts/save", {
        account_id: accountId,
        label: label || accountId,
        username,
        password,
        login_url: loginUrl,
        session_status: "unknown"
      });
      simpleSelectedAccount = result.account || null;
      if (simpleAccountPassword) simpleAccountPassword.value = "";
      await loadSimpleAccounts();
      setSimpleRecordingStatus("账号已保存。密码只保存在本机密文里，界面不会回显。", "ok");
    } catch (err) {
      setSmallPanelStatus(simpleAccountStatus, `保存失败：${err.message || err}`, "error");
    }
  }

  function buildSopInputSteps() {
    const targetUrl = syncSimpleRecordUrlToMain();
    if (recordSteps && recordSteps.length) return recordSteps;
    return targetUrl ? [{ id: "open_target", type: "open", target: targetUrl, val: "", note: `打开目标网页: ${targetUrl}` }] : [];
  }

  async function buildSimpleSopPlan(showToast = true) {
    const targetUrl = syncSimpleRecordUrlToMain();
    const steps = buildSopInputSteps();
    if (!steps.length) {
      setSmallPanelStatus(simpleSopStatus, "先录制或填一个网址", "warn");
      return null;
    }
    try {
      const result = await postJson("/api/web-rpa/sop/plan", {
        flow_id: "simple-web-recording",
        target_url: targetUrl,
        account_id: simpleSelectedAccount ? simpleSelectedAccount.account_id : "",
        steps
      });
      simpleLastSopPlan = result.plan || null;
      const count = simpleLastSopPlan && Array.isArray(simpleLastSopPlan.steps) ? simpleLastSopPlan.steps.length : steps.length;
      setSmallPanelStatus(simpleSopStatus, `已生成 ${count} 步契约；支持失败留证和从上次安全点续跑`, "ok");
      if (showToast) setSimpleRecordingStatus("SOP 契约已生成：每步都有成功标准、证据产物和续跑策略。", "ok");
      return simpleLastSopPlan;
    } catch (err) {
      setSmallPanelStatus(simpleSopStatus, `生成失败：${err.message || err}`, "error");
      return null;
    }
  }

  async function saveSimpleRecordingAsFlow(plan) {
    const targetUrl = syncSimpleRecordUrlToMain();
    const steps = buildSopInputSteps();
    if (!steps.length) return null;
    let host = "网页流程";
    try { host = new URL(targetUrl).host || host; } catch (_) {}
    try {
      const result = await postJson("/api/web-rpa/flows/save-recording", {
        flow_id: `web-recording-${host.replace(/[^\w-]+/g, "-")}`,
        name: `网页流程 - ${host}`,
        target_url: targetUrl,
        account_id: simpleSelectedAccount ? simpleSelectedAccount.account_id : "",
        steps,
        sop_plan: plan || undefined
      });
      const flow = result.flow || {};
      setSmallPanelStatus(simpleSopStatus, `已保存为流程：${flow.name || host}，现在可到运维中心试跑或入队`, "ok");
      return flow;
    } catch (err) {
      setSmallPanelStatus(simpleSopStatus, `保存流程失败：${err.message || err}`, "error");
      return null;
    }
  }

  async function scanSimpleRisk() {
    const currentUrl = (recordExternalCurrentUrl && recordExternalCurrentUrl.textContent !== "-")
      ? recordExternalCurrentUrl.textContent
      : syncSimpleRecordUrlToMain();
    const recentEvents = recordSteps.slice(-5).map((step) => ({
      type: step.type || step.action || "click",
      target: step.target || "",
      note: step.note || ""
    }));
    try {
      const result = await postJson("/api/web-rpa/sop/risk-scan", {
        url: currentUrl,
        html: "",
        recent_events: recentEvents
      });
      const risk = result.risk || {};
      if (risk.should_pause) {
        setSmallPanelStatus(simpleRiskStatus, `需要人工处理后继续：${(risk.types || []).join(" / ")}`, "warn");
        setSimpleRecordingStatus("检测到登录/验证码/弹窗类风险：平台会暂停，等你处理完再续跑。", "warn");
      } else if ((risk.types || []).length) {
        setSmallPanelStatus(simpleRiskStatus, `可继续但要观察：${risk.types.join(" / ")}`, "warn");
      } else {
        setSmallPanelStatus(simpleRiskStatus, "暂无阻断风险；继续按步骤契约执行", "ok");
      }
    } catch (err) {
      setSmallPanelStatus(simpleRiskStatus, `风险扫描失败：${err.message || err}`, "error");
    }
  }

  function syncSimpleRecordUrlToMain() {
    const mainUrlInput = document.getElementById("record-target-url");
    if (!mainUrlInput || !simpleRecordUrl) return mainUrlInput ? mainUrlInput.value.trim() : "";
    const value = simpleRecordUrl.value.trim() || mainUrlInput.value.trim();
    simpleRecordUrl.value = value;
    mainUrlInput.value = value;
    return value;
  }

  function toggleAdvancedRecordingOptions(force) {
    const show = typeof force === "boolean"
      ? force
      : !(advancedRecordingOptions && advancedRecordingOptions.style.display !== "none");
    if (advancedRecordingOptions) advancedRecordingOptions.style.display = show ? "block" : "none";
    if (btnSimpleShowAdvanced) btnSimpleShowAdvanced.textContent = show ? "收起高级 / 批量 / 证据" : "高级 / 批量 / 证据";
    return show;
  }

  function showRecordingWorkbench(force = true) {
    if (recordingAdvancedWorkbench) recordingAdvancedWorkbench.style.display = force ? "grid" : "none";
  }

  function toggleSimpleWorkbench(force) {
    const currentlyOpen = recordingAdvancedWorkbench && recordingAdvancedWorkbench.style.display !== "none";
    const show = typeof force === "boolean" ? force : !currentlyOpen;
    showRecordingWorkbench(show);
    if (show) toggleAdvancedRecordingOptions(true);
    if (!show) toggleAdvancedRecordingOptions(false);
    if (btnSimpleOpenWorkbench) btnSimpleOpenWorkbench.textContent = show ? "收起完整工作台" : "打开完整工作台";
    setSimpleRecordingStatus(
      show ? "完整工作台已展开：可以查看步骤、脚本、试跑和保存到运维中心。" : "已收起完整工作台，回到一键录制界面。",
      "info"
    );
    return show;
  }

  async function startCurrentRecording() {
    isRecording = true;
    setRecordToggleState(true);
    const targetUrl = document.getElementById("record-target-url").value.trim();
    if (!targetUrl && recordMode !== "android") {
      isRecording = false;
      setRecordToggleState(false);
      setSimpleRecordingStatus("先粘贴一个要录制的真实网页地址。", "warn");
      if (recordStatusText) recordStatusText.textContent = "请先输入目标网页 URL。";
      return;
    }
    if (recordMode === "android") {
      if (recordStatusIndicator) {
        recordStatusIndicator.textContent = "Android";
        recordStatusIndicator.style.background = "var(--accent-blue)";
      }
      if (recordStatusText) {
        recordStatusText.textContent = "Android 设备录制中。正在打开实时投屏，请在弹出的 scrcpy/qtscrcpy 窗口或手机上操作。";
      }
      await prepareAndroidLiveRecording();
      return;
    }
    if (recordMode === "external") {
      try {
        await startExternalRecording(targetUrl);
      } catch (err) {
        isRecording = false;
        setRecordToggleState(false);
        if (recordStatusIndicator) {
          recordStatusIndicator.textContent = "启动失败";
          recordStatusIndicator.style.background = "var(--accent-red)";
        }
      if (recordStatusText) {
        recordStatusText.textContent = `外部浏览器启动失败：${err.message || err}`;
      }
      setSimpleRecordingStatus(`启动失败：${err.message || err}`, "error");
      }
      return;
    }

    recordOverlay.style.display = "none";
    recordIframe.style.display = "block";
    recordIframe.src = targetUrl;
    recordSteps = [
      { id: Date.now(), type: "open", target: targetUrl, val: "", dataField: "", note: `打开目标网页: ${targetUrl}` }
    ];
    renderRecordSteps();
    generatePlaywrightScript();
  }

  async function stopCurrentRecording() {
    let stopResult = null;
    if (recordMode === "external") {
      stopResult = await stopExternalRecording();
      if (!stopResult) {
        setSimpleRecordingStatus("停止录制失败，录制 session 已保留，可重试停止。", "error");
        return null;
      }
    }
    if (recordMode === "android") {
      await stopAndroidTouchListening();
    }
    const stoppedRecording = stopResult && stopResult.recording ? stopResult.recording : {};
    const stoppedEvents = stopResult && Array.isArray(stopResult.events) ? stopResult.events : [];
    if (recordMode === "external" && (stoppedRecording.status === "failed" || stoppedEvents.length === 0)) {
      const reason = stoppedRecording.status === "failed" ? (stoppedRecording.error || "录制进程失败") : "没有捕获到网页操作步骤";
      setSimpleRecordingStatus(`录制停止但草稿不可用：${reason}`, "error");
      if (recordStatusText) recordStatusText.textContent = `录制停止但草稿不可用：${reason}`;
      isRecording = false;
      setRecordToggleState(false);
      return stopResult;
    }
    isRecording = false;
    setRecordToggleState(false);
    if (recordMode !== "android") {
      recordOverlay.style.display = "flex";
      recordIframe.style.display = "none";
    }
    if (recordStatusIndicator) {
      recordStatusIndicator.textContent = "已停止";
      recordStatusIndicator.style.background = "#8b5cf6";
    }
    if (recordStatusText) {
      recordStatusText.textContent = recordMode === "android"
        ? "Android 录制已停止。已生成的 ADB / Appium 步骤仍保留。"
        : "录制已停止。生成的脚本已准备就绪，可以试跑验证。";
    }
    setSimpleRecordingStatus("已停止并生成草稿。需要看步骤、脚本或证据时打开高级区。", "ok");
    const plan = await buildSimpleSopPlan(false);
    await saveSimpleRecordingAsFlow(plan);
    return stopResult;
  }

  if (btnSimpleStartRecording) {
    btnSimpleStartRecording.addEventListener("click", async () => {
      const targetUrl = syncSimpleRecordUrlToMain();
      if (!targetUrl) {
        setSimpleRecordingStatus("先粘贴一个要录制的真实网页地址。", "warn");
        if (simpleRecordUrl) simpleRecordUrl.focus();
        return;
      }
      setRecordMode("external");
      setSimpleRecordingStatus("正在弹出外部受控浏览器。弹出后请在那个浏览器窗口里操作。", "info");
      await startCurrentRecording();
      if (isRecording) setSimpleRecordingStatus("录制中：请在弹出的外部浏览器里点。没看到窗口就点“没弹出？重新打开浏览器”。", "ok");
    });
  }

  if (btnSimpleReopenBrowser) {
    btnSimpleReopenBrowser.addEventListener("click", async () => {
      const targetUrl = syncSimpleRecordUrlToMain();
      if (!targetUrl) {
        setSimpleRecordingStatus("先粘贴一个要录制的真实网页地址。", "warn");
        if (simpleRecordUrl) simpleRecordUrl.focus();
        return;
      }
      setRecordMode("external");
      setSimpleRecordingStatus("正在重新弹出外部受控浏览器...", "info");
      if (externalRecordingSessionId) {
        await stopExternalRecording();
      }
      isRecording = false;
      setRecordToggleState(false);
      await startCurrentRecording();
      if (isRecording) setSimpleRecordingStatus("已重新打开外部浏览器。请在新弹出的窗口里操作。", "ok");
    });
  }

  if (btnSimpleStopRecording) {
    btnSimpleStopRecording.addEventListener("click", async () => {
      setSimpleRecordingStatus("正在停止录制并整理草稿...", "info");
      await stopCurrentRecording();
    });
  }

  if (btnSimpleSaveAccount) {
    btnSimpleSaveAccount.addEventListener("click", saveSimpleAccount);
  }

  if (simpleAccountSelect) {
    simpleAccountSelect.addEventListener("change", () => loadSimpleAccounts(simpleAccountSelect.value));
  }

  if (btnSimpleRiskScan) {
    btnSimpleRiskScan.addEventListener("click", scanSimpleRisk);
  }

  if (btnSimpleBuildSop) {
    btnSimpleBuildSop.addEventListener("click", () => buildSimpleSopPlan(true));
  }

  if (simpleRecordUrl) {
    const mainUrlInput = document.getElementById("record-target-url");
    if (mainUrlInput && mainUrlInput.value) simpleRecordUrl.value = mainUrlInput.value;
    simpleRecordUrl.addEventListener("change", syncSimpleRecordUrlToMain);
  }

  if (btnSimpleShowAdvanced) {
    btnSimpleShowAdvanced.addEventListener("click", () => toggleAdvancedRecordingOptions());
  }

  if (btnSimpleOpenWorkbench) {
    btnSimpleOpenWorkbench.addEventListener("click", () => toggleSimpleWorkbench());
  }

  loadSimpleAccounts();


  if (btnStartRecord) {
    setRecordToggleState(false);
    btnStartRecord.addEventListener("click", async (event) => {
      event.preventDefault();
      event.stopImmediatePropagation();
      if (isRecording) {
        await stopCurrentRecording();
      } else {
        await startCurrentRecording();
      }
    }, true);
  }

  // Intercept events from iframe recorder
  window.addEventListener("message", (event) => {
    if (!isRecording) return;
    if (event.data && event.data.type === "rpa_record_event") {
      const detail = event.data.detail;
      recordSteps.push({
        id: Date.now(),
        type: detail.type,
        target: detail.target,
        val: detail.val,
        dataField: "",
        note: detail.note
      });
      renderRecordSteps();
      generatePlaywrightScript();
    }
  });

  function makeImportedAndroidStep(type, target, note, locator = null, extra = {}) {
    const step = {
      id: `android-import-${Date.now().toString(16)}-${Math.random().toString(16).slice(2, 8)}`,
      type,
      target: String(target || ""),
      val: "",
      dataField: "",
      note: String(note || type),
      ...extra,
    };
    if (locator) step.locator = locator;
    return step;
  }

  function parseAppiumLocator(strategyText, rawValue) {
    const value = String(rawValue || "").trim();
    if (!value) return null;
    const strategy = String(strategyText || "").toUpperCase();
    if (strategy.includes("ID")) return makeAndroidLocator("id", value, value);
    if (strategy.includes("ACCESSIBILITY_ID")) return makeAndroidLocator("accessibility_id", value, `按钮描述：${value}`);
    if (strategy.includes("ANDROID_UIAUTOMATOR")) return makeAndroidLocator("android_uiautomator_text", value, value);
    return null;
  }

  function parseApkMaterialText(text) {
    const lines = String(text || "").split(/\r?\n/);
    const steps = [];
    let lastStep = null;
    lines.forEach((rawLine) => {
      const line = String(rawLine || "").trim();
      if (!line) return;
      let match = line.match(/\badb(?:\.exe)?(?:\s+-s\s+\S+)?\s+shell\s+input\s+tap\s+(\d+)\s+(\d+)/i);
      if (match) {
        const [, x, y] = match;
        lastStep = makeImportedAndroidStep("android_tap", `${x},${y}`, `导入 ADB tap ${x},${y}`);
        steps.push(lastStep);
        return;
      }
      match = line.match(/\badb(?:\.exe)?(?:\s+-s\s+\S+)?\s+shell\s+input\s+swipe\s+(\d+)\s+(\d+)\s+(\d+)\s+(\d+)(?:\s+(\d+))?/i);
      if (match) {
        const [, x1, y1, x2, y2, duration] = match;
        lastStep = makeImportedAndroidStep("android_swipe", `${x1},${y1},${x2},${y2}`, `导入 ADB swipe ${x1},${y1} -> ${x2},${y2}`, null, {
          x1: Number(x1), y1: Number(y1), x2: Number(x2), y2: Number(y2), duration: Number(duration || 500),
        });
        steps.push(lastStep);
        return;
      }
      match = line.match(/driver\.tap\(\s*\[\s*\(?\s*(\d+)\s*,\s*(\d+)\s*\)?\s*\]/i);
      if (match) {
        const [, x, y] = match;
        lastStep = makeImportedAndroidStep("android_tap", `${x},${y}`, `导入 Appium tap ${x},${y}`);
        steps.push(lastStep);
        return;
      }
      match = line.match(/find_element\(\s*AppiumBy\.([A-Z_]+)\s*,\s*["']([^"']+)["']\s*\)\.click\(\)/i);
      if (match) {
        const locator = parseAppiumLocator(match[1], match[2]);
        lastStep = makeImportedAndroidStep("android_tap", "", `导入 Appium 点击：${match[2]}`, locator);
        steps.push(lastStep);
        return;
      }
      match = line.match(/定位[:：]\s*(?:id|控件\s*ID)\s*[:：]\s*(.+)$/i);
      if (match && lastStep) {
        lastStep.locator = makeAndroidLocator("id", match[1].trim(), match[1].trim());
        lastStep.note = `${lastStep.note} - ${match[1].trim()}`;
        return;
      }
      match = line.match(/定位[:：]\s*(?:text|文本|界面文字)\s*[:：]\s*(.+)$/i);
      if (match && lastStep) {
        const textValue = match[1].trim();
        lastStep.locator = makeAndroidLocator("android_uiautomator_text", `new UiSelector().text(${JSON.stringify(textValue)})`, textValue);
        lastStep.note = `${lastStep.note} - ${textValue}`;
        return;
      }
      match = line.match(/定位[:：]\s*(?:desc|描述|按钮描述|content-desc)\s*[:：]\s*(.+)$/i);
      if (match && lastStep) {
        const descValue = match[1].trim();
        lastStep.locator = makeAndroidLocator("accessibility_id", descValue, `按钮描述：${descValue}`);
      }
    });
    return steps;
  }

  function importApkMaterialText(text, sourceLabel = "粘贴材料") {
    const steps = parseApkMaterialText(text);
    resetRecordRunLogs();
    if (!steps.length) {
      appendRecordRunLog(`[Import] ${sourceLabel} 未识别出可执行 APK 步骤。请粘贴 ADB tap/swipe、Appium click/tap 或影刀定位步骤。`, "terminal-warn");
      setRecordRunBadge("未识别步骤", "warn");
      return [];
    }
    recordMode = "android";
    recordSteps.push(...steps);
    renderRecordSteps();
    generatePlaywrightScript();
    generateAndroidScripts();
    appendRecordRunLog(`[Import] ${sourceLabel} 已导入 ${steps.length} 个 Android 步骤，可先试跑验证；失败后再生成恢复建议并试跑。`, "terminal-success");
    setRecordRunBadge(`已导入 ${steps.length} 步`, "ok");
    return steps;
  }

  function setRecordRunBadge(text, level = "info") {
    if (!recordTestRunBadge) return;
    const palette = {
      ok: ["#dcfce7", "var(--accent-green)"],
      warn: ["#fef3c7", "#92400e"],
      error: ["#fee2e2", "#b91c1c"],
      info: ["#dbeafe", "#1d4ed8"],
    };
    const [background, color] = palette[level] || palette.info;
    recordTestRunBadge.textContent = text;
    recordTestRunBadge.style.background = background;
    recordTestRunBadge.style.color = color;
    recordTestRunBadge.style.display = "inline-block";
  }

  function resetRecordRunLogs() {
    if (recordTestLogs) recordTestLogs.textContent = "";
    if (recordTestRunBadge) recordTestRunBadge.style.display = "none";
  }

  function appendRecordRunLog(line, level = "") {
    if (!recordTestLogs) return;
    const div = document.createElement("div");
    div.className = `terminal-line ${level}`.trim();
    div.textContent = line;
    recordTestLogs.appendChild(div);
    recordTestLogs.scrollTop = recordTestLogs.scrollHeight;
  }

  function setRecordReplayButtons(running) {
    recordReplayRunning = running;
    if (btnRecordReplay) {
      btnRecordReplay.disabled = running;
      btnRecordReplay.textContent = running ? "回放中..." : "回放验证";
      btnRecordReplay.style.opacity = running ? "0.72" : "";
    }
    if (btnRecordReplayStop) {
      btnRecordReplayStop.style.display = running ? "inline-block" : "none";
    }
  }

  async function runRecordWebReplay() {
    resetRecordRunLogs();
    collectDataBindingForm();
    const steps = webRpaStepPayload();
    if (!steps.length) {
      appendRecordRunLog("[Replay] 还没有可回放的 WEB 步骤。请先开始录制，在弹出的网页里点完流程。", "terminal-warn");
      setRecordRunBadge("没有步骤", "warn");
      return null;
    }
    const row = Object.keys(sampleDataRow || {}).length ? sampleDataRow : { record_id: "manual_replay_001" };
    appendRecordRunLog(`[Replay] 开始 WEB 回放验证：${steps.length} 个步骤。`, "terminal-warn");
    appendRecordRunLog("[Replay] 会打开受控浏览器真实执行；默认拦截最终提交和业务变更。");
    try {
      const response = await postJson("/api/web-rpa/run/playwright-single", {
        row,
        steps,
        source: {
          type: templateDataBinding.type,
          file_name: templateDataBinding.fileName || "",
          key_field: templateDataBinding.keyField || ""
        },
        key_field: templateDataBinding.keyField || "",
        template_id: selectedWebTemplateId(),
        account_id: simpleSelectedAccount ? simpleSelectedAccount.account_id : "",
        headless: false,
        allow_business_mutation: false,
        allow_final_submit: false
      }, { timeoutMs: 180000 });
      const result = response.result || {};
      const timeline = Array.isArray(result.timeline) ? result.timeline : [];
      appendRecordRunLog(`[Replay] WEB 回放结果：${result.status || "UNKNOWN"}`, result.status === "PASS" ? "terminal-success" : "terminal-warn");
      appendRecordRunLog(`[Evidence] 证据目录：${result.evidence_dir || "-"}`);
      timeline.forEach((item) => {
        const target = item.target && item.target.locator_value ? item.target.locator_value : (item.target || "-");
        appendRecordRunLog(`[Step ${item.step_index || "-"}] ${item.action || "-"} ${item.status || "-"} | ${target} | ${item.reason || ""}`);
      });
      if (response.account && response.account.session_status !== "ready") {
        appendRecordRunLog("[Account] 登录态可能已失效，需要重新登录后再回放。", "terminal-warn");
      }
      const level = result.status === "PASS" ? "ok" : (result.status === "WARN" ? "warn" : "error");
      setRecordRunBadge(result.status === "PASS" ? "回放通过" : (result.status === "WARN" ? "需要确认" : "回放失败"), level);
      return result;
    } catch (err) {
      appendRecordRunLog(`[Replay] WEB 回放异常：${err.message || err}`, "terminal-warn");
      setRecordRunBadge("回放异常", "error");
      return null;
    }
  }

  async function runRecordReplay() {
    if (recordReplayRunning) return null;
    recordReplayStopRequested = false;
    setRecordReplayButtons(true);
    try {
      if (recordMode === "android") {
        resetRecordRunLogs();
        const androidSteps = getAndroidReplaySteps();
        if (!androidSteps.length) {
          appendRecordRunLog("[Replay] 没有可回放的 Android 步骤。请先录制手机操作。", "terminal-warn");
          setRecordRunBadge("没有步骤", "warn");
          return null;
        }
        androidReplayCursor = 0;
        appendRecordRunLog(`[Replay] 开始 Android 连续回放：${androidSteps.length} 个步骤。`, "terminal-warn");
        const result = await runAndroidReplayContinuous({ confirmBefore: false, clearLogs: false });
        if (result && result.status === "PASS") {
          appendRecordRunLog("[Replay] Android 回放通过。", "terminal-success");
          setRecordRunBadge("回放通过", "ok");
        } else if (result && result.status === "STOPPED") {
          appendRecordRunLog("[Replay] Android 回放已停止。", "terminal-warn");
          setRecordRunBadge("已停止", "warn");
        } else {
          appendRecordRunLog("[Replay] Android 回放失败，请查看截图和定位。", "terminal-warn");
          setRecordRunBadge("回放失败", "error");
        }
        return result;
      }
      return await runRecordWebReplay();
    } finally {
      setRecordReplayButtons(false);
    }
  }

  async function runRecordRealTest() {
    resetRecordRunLogs();
    if (recordMode !== "android") {
      appendRecordRunLog("[Test] 当前不是 Android 设备录制模式。网页流程请先生成脚本，Android/APK 流程请切到 Android 设备录制。", "terminal-warn");
      setRecordRunBadge("请选择 Android 模式", "warn");
      return null;
    }
    const androidSteps = getAndroidReplaySteps();
    if (!androidSteps.length) {
      appendRecordRunLog("[Test] 没有可试跑的 Android 步骤。请先录制或导入 APK 自动化材料。", "terminal-warn");
      setRecordRunBadge("没有步骤", "warn");
      return null;
    }
    androidReplayCursor = 0;
    appendRecordRunLog(`[Test] 开始真实试跑：将按真人节奏回放 ${androidSteps.length} 个动作。`, "terminal-warn");
    const result = await runAndroidReplayContinuous({ confirmBefore: false, clearLogs: false });
    if (result && result.status === "PASS") {
      appendRecordRunLog("[Test] 试跑完成：所有步骤已真实回放通过。", "terminal-success");
      setRecordRunBadge("试跑通过", "ok");
    } else if (result && result.status === "STOPPED") {
      appendRecordRunLog("[Test] 试跑已停止。", "terminal-warn");
      setRecordRunBadge("已停止", "warn");
    } else {
      appendRecordRunLog("[Test] 试跑失败：已停在失败步骤，可点击“生成建议并试跑”。", "terminal-warn");
      setRecordRunBadge("试跑失败", "error");
    }
    return result;
  }

  async function runRecordAutoRepair() {
    resetRecordRunLogs();
    if (recordMode !== "android") {
      appendRecordRunLog("[Repair] 当前不是 Android 设备录制模式。APK 修复能力只对 Android 步骤生效。", "terminal-warn");
      setRecordRunBadge("请选择 Android 模式", "warn");
      return null;
    }
    const androidSteps = getAndroidReplaySteps();
    if (!androidSteps.length) {
      appendRecordRunLog("[Repair] 没有可修复的 Android 步骤。请先录制、粘贴或导入 APK 材料。", "terminal-warn");
      setRecordRunBadge("没有步骤", "warn");
      return null;
    }
    appendRecordRunLog("[Repair] 1/5 刷新截图并抓取控件树。");
    await refreshAndroidScreenshot().catch((err) => appendRecordRunLog(`[Repair] 截图刷新失败：${err.message || err}`, "terminal-warn"));
    await dumpAndroidUi().catch((err) => appendRecordRunLog(`[Repair] 控件树抓取失败：${err.message || err}`, "terminal-warn"));

    appendRecordRunLog("[Repair] 2/5 调用已沉淀的定位优化能力。");
    const optimizeResult = await optimizeAndroidLocators({ writeLogs: false });
    appendRecordRunLog(`[Repair] 定位优化完成：升级 ${optimizeResult.updated || 0} / ${optimizeResult.total || androidSteps.length} 步。`);
    (optimizeResult.logs || []).forEach((line) => appendRecordRunLog(line));

    appendRecordRunLog("[Repair] 3/5 用 Appium 验证定位是否能找到。");
    const validateResult = await runAndroidAppiumDryRunV2({ render: false });
    appendRecordRunLog(`[Repair] 定位验证结果：${validateResult ? (validateResult.status || "WARN") : "WARN"}`);

    appendRecordRunLog("[Repair] 4/5 修复后真实回放手机，验证是否真的跑通。", "terminal-warn");
    androidReplayCursor = 0;
    const replayResult = await runAndroidReplayContinuous({ confirmBefore: false, clearLogs: false });
    if (replayResult && replayResult.status === "PASS") {
      appendRecordRunLog("[Repair] 5/5 修复成功：已真实回放通过。", "terminal-success");
      setRecordRunBadge("修复并试跑通过", "ok");
      return replayResult;
    }

    appendRecordRunLog("[Repair] 5/5 修复后仍未跑通，正在归档失败包。", "terminal-warn");
    const archiveResult = await archiveAndroidFailurePack().catch((err) => {
      appendRecordRunLog(`[Repair] 失败包归档失败：${err.message || err}`, "terminal-warn");
      return null;
    });
    if (archiveResult) appendRecordRunLog(`[Repair] 失败包已归档：${archiveResult.pack_dir || archiveResult.pack_id || "已保存"}`);
    setRecordRunBadge("仍需人工确认", "warn");
    return replayResult;
  }

  if (btnRecordTestRun) {
    btnRecordTestRun.addEventListener("click", (event) => {
      event.preventDefault();
      event.stopImmediatePropagation();
      runWithButtonBusy(btnRecordTestRun, "试跑中...", runRecordRealTest).catch((err) => {
        appendRecordRunLog(`[Test] 试跑异常：${err.message || err}`, "terminal-warn");
        setRecordRunBadge("试跑异常", "error");
      });
    }, true);
  }
  if (btnRecordAutoRepair) {
    btnRecordAutoRepair.addEventListener("click", (event) => {
      event.preventDefault();
      event.stopImmediatePropagation();
      runWithButtonBusy(btnRecordAutoRepair, "修复中...", runRecordAutoRepair).catch((err) => {
        appendRecordRunLog(`[Repair] 修复异常：${err.message || err}`, "terminal-warn");
        setRecordRunBadge("修复异常", "error");
      });
    }, true);
  }
  if (btnRecordImportApkMaterial) {
    btnRecordImportApkMaterial.addEventListener("click", () => {
      importApkMaterialText(recordApkMaterialInput ? recordApkMaterialInput.value : "", "粘贴材料");
    });
  }
  if (btnRecordUploadApkMaterial && recordApkMaterialFile) {
    btnRecordUploadApkMaterial.addEventListener("click", () => recordApkMaterialFile.click());
    recordApkMaterialFile.addEventListener("change", async () => {
      const file = recordApkMaterialFile.files && recordApkMaterialFile.files[0];
      if (!file) return;
      const text = await file.text();
      if (recordApkMaterialInput) recordApkMaterialInput.value = text;
      importApkMaterialText(text, file.name || "上传文件");
      recordApkMaterialFile.value = "";
    });
  }

  // Save / Clear Script Handlers
  const btnSaveRecordScript = document.getElementById("btn-save-record-script");
  const btnClearRecordScript = document.getElementById("btn-clear-record-script");

  recordExportTabs.forEach((btn) => {
    btn.addEventListener("click", () => {
      activeRecordExportTab = btn.dataset.exportTab || "playwright";
      renderRecordExport();
    });
  });

  if (btnCopyRecordCode) {
    btnCopyRecordCode.addEventListener("click", async () => {
      const text = recordCodeContent ? recordCodeContent.textContent : "";
      if (!String(text || "").trim()) return;
      await copyTextToClipboard(text);
      btnCopyRecordCode.textContent = "Copied!";
      setTimeout(() => { btnCopyRecordCode.textContent = "Copy"; }, 1500);
    });
  }

  if (btnSaveRecordScript) {
    btnSaveRecordScript.addEventListener("click", async () => {
      const scriptText = recordCodeContent ? recordCodeContent.textContent.trim() : "";
      if (!scriptText || scriptText.startsWith("# 等待开始录制") || scriptText.includes("会在这里生成")) {
        await openNoticeDialog({ title: "还不能保存", message: "当前还没有可保存的导出内容，请先录制或添加步骤。", tone: "info" });
        return;
      }

      const blob = new Blob([scriptText + "\n"], { type: "text/plain;charset=utf-8" });
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      const timestamp = new Date().toISOString().replace(/[:.]/g, "-").slice(0, 19);
      const ext = activeRecordExportTab === "yingdao" ? "txt" : (activeRecordExportTab === "adb" ? "sh" : "py");
      link.href = url;
      link.download = `rpa_${activeRecordExportTab}_${timestamp}.${ext}`;
      document.body.appendChild(link);
      link.click();
      link.remove();
      URL.revokeObjectURL(url);
    });
  }

  if (btnClearRecordScript) {
    btnClearRecordScript.addEventListener("click", async () => {
      const accepted = await openConfirmDialog({
        title: "清空本次录制？",
        message: "当前录制的所有步骤与脚本代码会被清空。",
        confirmText: "清空录制",
      });
      if (!accepted) return;
      recordSteps = [];
      updateAndroidCurrentTarget(null);
      renderRecordSteps();
      generatePlaywrightScript();
      generateAndroidScripts();
      recordOverlay.style.display = "flex";
      recordIframe.style.display = "none";
      recordIframe.src = "";
      recordStatusIndicator.textContent = "未开始";
      recordStatusIndicator.style.background = "#94a3b8";
      recordStatusText.textContent = "录制窗口未载入。在上方选择网页并点击“开始录制”。";
    });
  }

  if (btnAndroidClearSession) {
    btnAndroidClearSession.addEventListener("click", async () => {
      const accepted = await openConfirmDialog({
        title: "清空 Android 录制？",
        message: "本次 Android 录制步骤和导出脚本会被清空，设备连接和截图会保留。",
        confirmText: "清空步骤",
      });
      if (accepted) clearAndroidRecordingSession();
    });
  }

  // Save to Ops Logic
  if (btnSaveToOps) {
    btnSaveToOps.addEventListener("click", async () => {
      const name = document.getElementById("save-flow-name").value.trim();
      const system = document.getElementById("save-flow-system").value.trim();
      const owner = document.getElementById("save-flow-owner").value.trim();
      const freq = document.getElementById("save-flow-freq").value;
      const feishu = document.getElementById("save-flow-feishu").checked;
      const autofix = document.getElementById("save-flow-autofix").checked;

      if (!name) {
        await openNoticeDialog({ title: "缺少流程名称", message: "请输入流程名称后再保存到运维中心。", tone: "info" });
        return;
      }
      if (!recordSteps.length) {
        await openNoticeDialog({ title: "没有录制步骤", message: "请先完成网页或 Android 录制，再保存为可运行流程。", tone: "info" });
        return;
      }
      try {
        const result = await postJson("/api/web-rpa/flows/save-recording", {
          flow_id: stableId("web-flow", name),
          name,
          system,
          owner,
          freq,
          steps: recordSteps.map((step) => ({ ...step })),
          target_url: simpleRecordUrl ? simpleRecordUrl.value.trim() : "",
          account_id: simpleAccountSelect ? simpleAccountSelect.value : "",
          data_binding: { ...templateDataBinding },
          result_table: batchRunResults.map((item) => ({ ...item })),
          row: { ...sampleDataRow },
          autofix,
          feishu,
        });
        const saved = result.flow;
        if (!saved || !saved.id || !Array.isArray(saved.steps) || !saved.steps.length) {
          throw new Error("后端未返回可执行的录制流程");
        }
        opsFlows = opsFlows.filter((item) => item.id !== saved.id);
        opsFlows.unshift(saved);
      } catch (err) {
        await openNoticeDialog({ title: "保存失败", message: `流程没有写入运维中心：${err.message || err}`, tone: "danger" });
        return;
      }
      renderOpsTable();
      await openNoticeDialog({ title: "流程已保存", message: "录制步骤与 SOP 契约已写入运维中心。先试跑验证通过，再入队运行。", tone: "success" });

      // Switch to Ops Center
      tabs.forEach((t) => t.classList.remove("active-tab"));
      panels.forEach((p) => p.classList.remove("active-view"));

      const opsTab = document.querySelector(".sidebar button[data-view='rpa-ops']");
      if (opsTab) opsTab.classList.add("active-tab");
      document.getElementById("rpa-ops").classList.add("active-view");
    });
  }

  // ==========================================
  // RPA Operations Center Logic (⚙️ RPA 运维中心)
  // ==========================================
  let opsFlows = [];


  let opsSettings = {
    retry_limit: 0,
    feishu_webhook_url: "",
    feishu_connections: [],
    record_data_binding: null
  };
  let opsQueue = [];
  let opsVersions = [];
  let opsAccounts = [];
  let activeWorkerId = "";

  const opsTableBody = document.getElementById("ops-table-body");
  const statTotal = document.getElementById("ops-stat-total");
  const statActive = document.getElementById("ops-stat-active");
  const statFailed = document.getElementById("ops-stat-failed");
  const statHealed = document.getElementById("ops-stat-healed");
  const opsBackboneStatus = document.getElementById("ops-backbone-status");
  const opsActionToast = document.getElementById("ops-action-toast");
  const btnOpsScheduleTick = document.getElementById("btn-ops-schedule-tick");
  const btnOpsProcessQueue = document.getElementById("btn-ops-process-queue");
  const btnOpsAddControlScript = document.getElementById("btn-ops-add-control-script");
  const opsWorkerToggle = document.getElementById("ops-worker-toggle");
  const opsWorkerToggleLabel = document.getElementById("ops-worker-toggle-label");
  const opsWorkerToggleTrack = document.getElementById("ops-worker-toggle-track");
  const opsWorkerToggleThumb = document.getElementById("ops-worker-toggle-thumb");
  const btnOpsFeishuBaseSync = document.getElementById("btn-ops-feishu-base-sync");
  const opsViewTabs = Array.from(document.querySelectorAll(".ops-view-tab"));
  const opsRunningList = document.getElementById("ops-running-list");
  const opsQueuedList = document.getElementById("ops-queued-list");
  const opsWaitingList = document.getElementById("ops-waiting-list");
  const opsFailedList = document.getElementById("ops-failed-list");
  const opsAllList = document.getElementById("ops-all-list");
  const opsDetailTitle = document.getElementById("ops-detail-title");
  const opsDetailSubtitle = document.getElementById("ops-detail-subtitle");
  const opsDetailStatus = document.getElementById("ops-detail-status");
  const opsDetailTimer = document.getElementById("ops-detail-timer");
  const opsDetailMeta = document.getElementById("ops-detail-meta");
  const opsDetailActions = document.getElementById("ops-detail-actions");
  let activeOpsView = "running";
  let selectedOpsFlowId = "";

  function updateOpsBackboneStatus() {
    if (!opsBackboneStatus) return;
    const queued = opsQueue.filter((item) => {
      if (!(item.status === "queued" || item.status === "running")) return false;
      const flow = opsFlowById(item.flow_id || item.flowId);
      return !isOpsFlowDisabled(flow);
    }).length;
    const workerText = activeWorkerId ? "Worker 运行中" : "Worker 未启动";
    opsBackboneStatus.textContent = `队列 ${queued} 个 · 版本快照 ${opsVersions.length} 个 · 账号隔离 ${opsAccounts.length} 个 · ${workerText}`;
  }

  function updateOpsWorkerSwitch() {
    const running = Boolean(activeWorkerId);
    if (opsWorkerToggle) opsWorkerToggle.checked = running;
    if (opsWorkerToggleLabel) opsWorkerToggleLabel.textContent = running ? "Worker 运行中" : "Worker 未启动";
    if (opsWorkerToggleTrack) opsWorkerToggleTrack.style.background = running ? "var(--accent-green)" : "#cbd5e1";
    if (opsWorkerToggleThumb) opsWorkerToggleThumb.style.left = running ? "20px" : "2px";
    updateOpsBackboneStatus();
  }

  function showOpsToast(message, tone = "info") {
    if (!opsActionToast) return;
    const palette = {
      info: { bg: "#f8fafc", border: "#e2e8f0", color: "var(--text-muted)" },
      success: { bg: "#ecfdf5", border: "#bbf7d0", color: "var(--accent-green)" },
      error: { bg: "#fef2f2", border: "#fecaca", color: "var(--accent-red)" }
    };
    const style = palette[tone] || palette.info;
    opsActionToast.textContent = message;
    opsActionToast.style.display = "block";
    opsActionToast.style.background = style.bg;
    opsActionToast.style.borderColor = style.border;
    opsActionToast.style.color = style.color;
  }

  function isOpsFlowDisabled(flow) {
    return Boolean(flow && flow.status === "已停用");
  }

  function cancelQueuedOpsTasksForFlow(flow, reason = "流程已停用") {
    if (!flow) return 0;
    const flowKey = flow.id || flow.name;
    let canceled = 0;
    opsQueue.forEach((task) => {
      if ((task.flow_id === flowKey || task.flowId === flowKey) && task.status === "queued") {
        task.status = "canceled";
        task.finished_at = new Date().toISOString();
        task.error = reason;
        canceled += 1;
      }
    });
    return canceled;
  }

  function guardOpsFlowRunnable(flow, actionText = "执行") {
    if (!isOpsFlowDisabled(flow)) return true;
    showOpsToast(`流程已停用，不能${actionText}。请先点“启用”。`, "error");
    return false;
  }

  function mergeOpsState(state) {
    if (!state || typeof state !== "object") return;
    if (state.settings) opsSettings = { ...opsSettings, ...state.settings };
    normalizeFeishuConnections();
    if (opsSettings.record_data_binding) {
      templateDataBinding = { ...templateDataBinding, ...opsSettings.record_data_binding };
    }
    if (Array.isArray(state.flows)) opsFlows = state.flows;
    if (Array.isArray(state.tickets)) ticketList = state.tickets;
    if (Array.isArray(state.queue)) opsQueue = state.queue;
    if (Array.isArray(state.versions)) opsVersions = state.versions;
    if (Array.isArray(state.accounts)) opsAccounts = state.accounts;
    ensureOpsFlowIds();
    updateOpsWorkerSwitch();
  }

  async function refreshOpsState() {
    const state = await fetchJson("/api/ops/state");
    mergeOpsState(state);
    renderOpsTable();
  }

  function formatOpsDuration(ms) {
    const totalSeconds = Math.max(0, Math.floor(Number(ms || 0) / 1000));
    const hours = Math.floor(totalSeconds / 3600);
    const minutes = Math.floor((totalSeconds % 3600) / 60);
    const seconds = totalSeconds % 60;
    if (hours) return `${hours}小时 ${minutes}分`;
    if (minutes) return `${minutes}分 ${seconds}秒`;
    return `${seconds}秒`;
  }

  function parseOpsTime(value) {
    if (!value) return null;
    const normalized = String(value).replace(" ", "T");
    const date = new Date(normalized);
    return Number.isNaN(date.getTime()) ? null : date;
  }

  function getOpsFlowTiming(flow) {
    const now = new Date();
    const startedAt = parseOpsTime(flow.started_at || flow.startedAt || flow.run_started_at);
    const nextRunAt = parseOpsTime(flow.next_run_at || (flow.schedule && flow.schedule.next_run_at));
    const updatedAt = parseOpsTime(flow.updated_at || flow.time);
    const runningMs = flow.status === "运行中" && startedAt ? now - startedAt : 0;
    const nextMs = nextRunAt ? nextRunAt - now : null;
    return {
      runningText: runningMs ? `已运行 ${formatOpsDuration(runningMs)}` : "未运行",
      nextText: nextRunAt ? (nextMs > 0 ? `倒计时 ${formatOpsDuration(nextMs)}` : "已到期") : "手动触发",
      updatedText: updatedAt ? updatedAt.toLocaleString("zh-CN", { hour12: false }) : (flow.time || "-"),
    };
  }

  function opsStatusColor(status) {
    if (status === "运行中") return ["#dbeafe", "#1d4ed8"];
    if (status === "等待人工处理") return ["#fef3c7", "#92400e"];
    if (status === "失败") return ["#fee2e2", "#b91c1c"];
    if (status === "已修复") return ["#ede9fe", "#6d28d9"];
    if (status === "已停用") return ["#f1f5f9", "#64748b"];
    return ["#dcfce7", "#15803d"];
  }

  function opsFlowById(id) {
    return opsFlows.find((flow) => (flow.id || flow.name) === id) || null;
  }

  function selectOpsFlow(id) {
    selectedOpsFlowId = id || "";
    renderOpsWorkspace();
  }

  function setOpsView(view) {
    activeOpsView = ["running", "queued", "waiting", "failed", "all"].includes(view) ? view : "running";
    renderOpsWorkspace();
  }

  function renderOpsEmpty(container, text) {
    if (!container) return;
    container.innerHTML = `<div style="border:1.5px dashed #cbd5e1; border-radius:10px; padding:22px; color:var(--text-muted); background:#f8fafc; text-align:center; font-weight:700;">${escapeHtml(text)}</div>`;
  }

  function renderOpsFlowCard(flow, container, tone = "normal") {
    if (!container) return;
    const id = flow.id || flow.name;
    const timing = getOpsFlowTiming(flow);
    const [statusBg, statusColor] = opsStatusColor(flow.status);
    const selected = selectedOpsFlowId === id;
    const card = document.createElement("button");
    card.type = "button";
    card.style.cssText = `width:100%; text-align:left; background:${selected ? "#eff6ff" : "white"}; border:${selected ? "1.5px solid #60a5fa" : "1px solid #e2e8f0"}; border-radius:10px; padding:13px; cursor:pointer; display:grid; grid-template-columns:minmax(0,1fr) auto; gap:12px; align-items:center;`;
    card.innerHTML = `
      <div>
        <div style="display:flex; gap:8px; align-items:center; flex-wrap:wrap;">
          <strong style="font-size:14px; color:var(--text-main);">${escapeHtml(flow.name)}</strong>
          <span style="background:${statusBg}; color:${statusColor}; border-radius:999px; padding:3px 8px; font-size:12px; font-weight:800;">${escapeHtml(flow.status || "正常")}</span>
        </div>
        <div style="margin-top:6px; color:var(--text-muted); font-size:12.5px;">${escapeHtml(flow.system || "-")} · ${escapeHtml(flow.owner || "-")} · ${escapeHtml(flow.freq || "手动")}</div>
      </div>
      <div style="text-align:right; font-size:12.5px; color:${tone === "failed" ? "var(--accent-red)" : "var(--text-muted)"}; font-weight:800;">
        <div>${escapeHtml(flow.status === "运行中" ? timing.runningText : timing.nextText)}</div>
        <div style="font-weight:600; margin-top:4px;">失败 ${Number(flow.failures || 0)} 次</div>
      </div>
    `;
    card.addEventListener("click", () => selectOpsFlow(id));
    container.appendChild(card);
  }

  function renderOpsQueueCard(task, container) {
    if (!container) return;
    const flow = opsFlowById(task.flow_id || task.flowId) || {};
    const queuedAt = parseOpsTime(task.queued_at || task.created_at || task.createdAt);
    const waited = queuedAt ? formatOpsDuration(Date.now() - queuedAt.getTime()) : "刚刚";
    const card = document.createElement("button");
    card.type = "button";
    card.style.cssText = "width:100%; text-align:left; background:white; border:1px solid #e2e8f0; border-radius:10px; padding:13px; cursor:pointer; display:grid; grid-template-columns:minmax(0,1fr) auto; gap:12px; align-items:center;";
    card.innerHTML = `
      <div>
        <strong style="font-size:14px;">${escapeHtml(flow.name || task.flow_name || task.flow_id || "队列任务")}</strong>
        <div style="margin-top:6px; color:var(--text-muted); font-size:12.5px;">${escapeHtml(task.task_id || "-")} · ${escapeHtml(task.status || "queued")}</div>
      </div>
      <div style="text-align:right; color:#0369a1; font-size:12.5px; font-weight:800;">等待 ${escapeHtml(waited)}</div>
    `;
    if (flow.id || flow.name) card.addEventListener("click", () => selectOpsFlow(flow.id || flow.name));
    container.appendChild(card);
  }

  function renderOpsFlowDetail(flow) {
    if (!opsDetailTitle) return;
    if (!flow) {
      opsDetailTitle.textContent = "请选择一个流程";
      opsDetailSubtitle.textContent = "点左侧卡片或“详情”后在这里操作。";
      opsDetailStatus.textContent = "未选择";
      opsDetailTimer.textContent = "运行时长 / 排队倒计时会显示在这里。";
      opsDetailMeta.innerHTML = "";
      opsDetailActions.innerHTML = "";
      return;
    }
    const timing = getOpsFlowTiming(flow);
    const [statusBg, statusColor] = opsStatusColor(flow.status);
    opsDetailTitle.textContent = flow.name || "未命名流程";
    opsDetailSubtitle.textContent = `${flow.system || "-"} · ${flow.owner || "-"} · ${flow.type || "-"}`;
    opsDetailStatus.textContent = flow.status || "正常";
    opsDetailStatus.style.background = statusBg;
    opsDetailStatus.style.color = statusColor;
    opsDetailTimer.textContent = flow.status === "运行中" ? timing.runningText : `下次运行：${timing.nextText}`;
    const controlScriptMeta = isExternalControlFlow(flow) ? `
      <div style="background:white; border:1px solid #e2e8f0; border-radius:8px; padding:9px;"><strong>执行入口</strong><br>${escapeHtml(flow.execution_kind === "remote_control_script" ? "局域网总控" : "本机总控")}</div>
      <div style="background:white; border:1px solid #e2e8f0; border-radius:8px; padding:9px;"><strong>主机</strong><br>${escapeHtml(flow.remote_host || "本机")}</div>
      <div style="background:white; border:1px solid #e2e8f0; border-radius:8px; padding:9px;"><strong>目录</strong><br>${escapeHtml(flow.cwd || ".")}</div>
      <div style="background:white; border:1px solid #e2e8f0; border-radius:8px; padding:9px;"><strong>日志</strong><br>${escapeHtml(flow.external_log_path || "未配置")}</div>
    ` : "";
    opsDetailMeta.innerHTML = `
      <div style="background:white; border:1px solid #e2e8f0; border-radius:8px; padding:9px;"><strong>最近运行</strong><br>${escapeHtml(timing.updatedText)}</div>
      <div style="background:white; border:1px solid #e2e8f0; border-radius:8px; padding:9px;"><strong>当前步骤</strong><br>${escapeHtml(flow.current_step_name || "待开始")}</div>
      <div style="background:white; border:1px solid #e2e8f0; border-radius:8px; padding:9px;"><strong>今日失败</strong><br>${Number(flow.failures || 0)} 次</div>
      <div style="background:white; border:1px solid #e2e8f0; border-radius:8px; padding:9px;"><strong>自动修复</strong><br>${flow.autofix ? "开启" : "关闭"}</div>
      <div style="background:white; border:1px solid #e2e8f0; border-radius:8px; padding:9px;"><strong>飞书通知</strong><br>${flow.feishu ? "开启" : "关闭"}</div>
      ${controlScriptMeta}
    `;
    const isDisabled = isOpsFlowDisabled(flow);
    if (isDisabled) {
      opsDetailTimer.textContent = "流程已停用，不会运行或进入队列。";
    }
    const remoteCheckButton = isExternalControlFlow(flow) ? '<button class="btn-ops-remote-check" style="background:#ecfeff; color:#0e7490; border:1px solid #a5f3fc; padding:8px 12px; border-radius:8px; font-weight:800; cursor:pointer;">检测入口</button>' : "";
    const runnableButtons = isDisabled ? "" : `
      <button class="btn-ops-run" style="background:#e0f2fe; color:#0369a1; border:none; padding:8px 12px; border-radius:8px; font-weight:800; cursor:pointer;">运行</button>
      ${flow.status === "等待人工处理" ? '<button class="btn-ops-resume" style="background:#fef3c7; color:#92400e; border:none; padding:8px 12px; border-radius:8px; font-weight:800; cursor:pointer;">处理完成后续跑</button>' : ""}
      <button class="btn-ops-enqueue" style="background:#dcfce7; color:#166534; border:none; padding:8px 12px; border-radius:8px; font-weight:800; cursor:pointer;">入队</button>
      <button class="btn-ops-fix" style="background:#f3e8ff; color:#6b21a8; border:none; padding:8px 12px; border-radius:8px; font-weight:800; cursor:pointer;">修复</button>
    `;
    opsDetailActions.innerHTML = `
      ${remoteCheckButton}
      ${runnableButtons}
      <button class="btn-ops-logs" style="background:#f1f5f9; color:var(--text-main); border:none; padding:8px 12px; border-radius:8px; font-weight:800; cursor:pointer;">日志</button>
      <button class="btn-ops-version" style="background:#fef9c3; color:#854d0e; border:none; padding:8px 12px; border-radius:8px; font-weight:800; cursor:pointer;">快照</button>
      <button class="btn-ops-rollback" style="background:#fee2e2; color:#991b1b; border:none; padding:8px 12px; border-radius:8px; font-weight:800; cursor:pointer;">回滚</button>
      <button class="btn-ops-edit" style="background:#fff7ed; color:#c2410c; border:none; padding:8px 12px; border-radius:8px; font-weight:800; cursor:pointer;">编辑</button>
      <button class="btn-ops-toggle" style="background:white; color:#334155; border:1px solid #cbd5e1; padding:8px 12px; border-radius:8px; font-weight:800; cursor:pointer;">${flow.status === "已停用" ? "启用" : "停用"}</button>
      <button class="btn-ops-del" style="background:#fef2f2; color:var(--accent-red); border:none; padding:8px 12px; border-radius:8px; font-weight:800; cursor:pointer;">删除</button>
    `;
    bindOpsDetailActions(flow);
  }

  function getOpsRepairAssessment(flow) {
    const issues = [];
    const command = Array.isArray(flow.command) ? flow.command.join(" ").trim() : String(flow.command || "").trim();
    if (!command && flow.execution_kind !== "web_recording") issues.push("没有运行命令，平台不能判断如何修复。");
    if (flow.status === "正常" || flow.status === "已修复") issues.push("当前流程没有失败状态，不需要执行修复。");
    if (flow.manual_intervention && Array.isArray(flow.manual_intervention.types) && flow.manual_intervention.types.length) {
      issues.push(`需要人工处理：${flow.manual_intervention.types.join(" / ")}。`);
    }
    return {
      canRun: issues.length === 0,
      command: command || (flow.execution_kind === "web_recording" ? "网页录制流程" : "未配置"),
      evidence: flow.latest_log_path || flow.latest_run_id || "修复后生成",
      issues,
    };
  }

  function buildOpsRepairSteps(flow) {
    const assessment = getOpsRepairAssessment(flow);
    return [
      {
        title: "诊断修复条件",
        desc: assessment.canRun ? "配置完整，可以进入修复试跑。" : assessment.issues.join(" "),
        state: assessment.canRun ? "done" : "blocked",
      },
      { title: "创建修复前快照", desc: "先保存当前流程配置，修坏了可以回滚。", state: "pending" },
      { title: "真实试跑验证", desc: "调用后端运行流程，不凭按钮结果直接改状态。", state: "pending" },
      { title: "证据确认", desc: "只有成功状态和运行日志齐全时才标记为已修复。", state: "pending" },
    ];
  }

  function renderOpsRepairDialog() {
    if (!activeRepairFlow || !opsRepairSummary || !opsRepairSteps) return;
    const assessment = getOpsRepairAssessment(activeRepairFlow);
    if (opsRepairModalTitle) opsRepairModalTitle.textContent = `修复诊断：${activeRepairFlow.name || "未命名流程"}`;
    if (opsRepairModalSubtitle) {
      opsRepairModalSubtitle.textContent = assessment.canRun
        ? "不会直接改成已修复；会先快照，再真实试跑，最后按证据更新状态。"
        : "当前不满足自动修复条件，需要先补齐配置或人工处理风险。";
    }
    opsRepairSummary.innerHTML = `
      <div class="ops-repair-card"><strong>当前状态</strong><span>${escapeHtml(activeRepairFlow.status || "-")}</span></div>
      <div class="ops-repair-card"><strong>执行入口</strong><span>${escapeHtml(assessment.command)}</span></div>
      <div class="ops-repair-card"><strong>证据位置</strong><span>${escapeHtml(assessment.evidence)}</span></div>
    `;
    opsRepairSteps.innerHTML = activeRepairSteps.map((step, index) => `
      <div class="ops-repair-step" data-state="${escapeHtml(step.state || "pending")}">
        <div class="ops-repair-step-index">${index + 1}</div>
        <div>
          <div class="ops-repair-step-title">${escapeHtml(step.title)}</div>
          <div class="ops-repair-step-desc">${escapeHtml(step.desc)}</div>
        </div>
        <div class="ops-repair-step-state">${escapeHtml({
          done: "完成",
          running: "进行中",
          blocked: "需处理",
          failed: "失败",
          pending: "等待",
        }[step.state] || "等待")}</div>
      </div>
    `).join("");
    if (btnOpsRepairRun) {
      btnOpsRepairRun.disabled = !assessment.canRun;
      btnOpsRepairRun.style.opacity = assessment.canRun ? "1" : "0.48";
      btnOpsRepairRun.style.cursor = assessment.canRun ? "pointer" : "not-allowed";
    }
    if (btnOpsRepairLog) {
      btnOpsRepairLog.disabled = !activeRepairFlow.latest_run_id;
      btnOpsRepairLog.style.opacity = activeRepairFlow.latest_run_id ? "1" : "0.48";
    }
  }

  function closeOpsRepairDialog() {
    if (opsRepairModal) opsRepairModal.style.display = "none";
    activeRepairFlow = null;
    activeRepairSteps = [];
  }

  function openOpsRepairDialog(flow) {
    if (!opsRepairModal || !flow) return;
    if (!guardOpsFlowRunnable(flow, "修复")) return;
    activeRepairFlow = flow;
    activeRepairSteps = buildOpsRepairSteps(flow);
    renderOpsRepairDialog();
    opsRepairModal.style.display = "flex";
  }

  function setOpsRepairStep(index, state, desc) {
    if (!activeRepairSteps[index]) return;
    activeRepairSteps[index] = { ...activeRepairSteps[index], state, desc: desc || activeRepairSteps[index].desc };
    renderOpsRepairDialog();
  }

  async function executeOpsRepairFlow() {
    const flow = activeRepairFlow;
    if (!flow || !btnOpsRepairRun) return;
    const assessment = getOpsRepairAssessment(flow);
    if (!assessment.canRun) {
      renderOpsRepairDialog();
      return;
    }
    btnOpsRepairRun.disabled = true;
    btnOpsRepairRun.textContent = "修复试跑中...";
    setOpsRepairStep(1, "running", "正在创建修复前快照。");
    try {
      const versionResult = await postJson(`/api/ops/flows/${encodeURIComponent(flow.id || flow.name)}/version`, { note: "repair preflight snapshot" });
      if (versionResult.version) opsVersions.push(versionResult.version);
      setOpsRepairStep(1, "done", `已创建快照：${(versionResult.version && versionResult.version.version_id) || "已保存"}`);

      setOpsRepairStep(2, "running", "正在执行真实修复试跑。");
      flow.status = "运行中";
      flow.started_at = new Date().toISOString();
      renderOpsWorkspace();
      const result = await postJson(`/api/ops/flows/${encodeURIComponent(flow.id || flow.name)}/run`, { flow: { ...flow, retry: Math.max(Number(flow.retry) || 0, 1) } }, { timeoutMs: 120000 });
      Object.assign(flow, result.flow || {});
      delete flow.started_at;

      if (result.run && result.run.status === "success" && result.run.log_path) {
        setOpsRepairStep(2, "done", "真实试跑通过。");
        flow.status = "已修复";
        flow.failures = 0;
        flow.repair_verified_at = new Date().toISOString();
        flow.repair_evidence = { run_id: result.run.run_id, log_path: result.run.log_path };
        setOpsRepairStep(3, "done", `证据已保存：${result.run.log_path}`);
        showOpsToast(`修复验证通过：${flow.name}`, "success");
      } else if (result.run && result.run.status === "waiting_manual_intervention") {
        setOpsRepairStep(2, "blocked", "试跑遇到登录、验证码、滑块或浮层风险，需要人工处理后续跑。");
        setOpsRepairStep(3, "pending", "人工处理完成后再验证证据。");
        showOpsToast(`修复暂停：${flow.name} 需要人工处理`, "error");
      } else {
        flow.status = "失败";
        setOpsRepairStep(2, "failed", `试跑未通过：${(result.run && result.run.status) || "unknown"}`);
        setOpsRepairStep(3, "pending", "未通过验证，不会标记为已修复。");
        showOpsToast(`修复试跑未通过：${flow.name}`, "error");
      }
      await persistOpsStateQuietly();
    } catch (err) {
      delete flow.started_at;
      flow.status = "失败";
      flow.failures = (Number(flow.failures) || 0) + 1;
      setOpsRepairStep(2, "failed", `修复试跑异常：${err.message || err}`);
      setOpsRepairStep(3, "pending", "异常时不更新为已修复。");
      showOpsToast(`修复失败：${err.message || err}`, "error");
    } finally {
      btnOpsRepairRun.textContent = "执行修复试跑";
      renderOpsRepairDialog();
      renderOpsWorkspace();
    }
  }

  if (btnOpsRepairClose) btnOpsRepairClose.addEventListener("click", closeOpsRepairDialog);
  if (btnOpsRepairRun) btnOpsRepairRun.addEventListener("click", executeOpsRepairFlow);
  if (btnOpsRepairLog) {
    btnOpsRepairLog.addEventListener("click", () => {
      if (activeRepairFlow) showOpsFlowLogs(activeRepairFlow);
    });
  }
  if (opsRepairModal) {
    opsRepairModal.addEventListener("click", (event) => {
      if (event.target === opsRepairModal) closeOpsRepairDialog();
    });
  }


  async function addControlScriptFlow() {
    const values = await openInputDialog({
      title: "接入总控脚本",
      message: "把现成项目的总控脚本登记成一个 RPA Flow。局域网电脑可以先登记，回到同一网络后再检测远端执行入口。",
      confirmText: "保存到运维中心",
      fields: [
        { name: "name", label: "流程名称", placeholder: "例如：小红书发布总控" },
        { name: "system", label: "所属系统", placeholder: "例如：小红书商家后台" },
        { name: "command", label: "总控命令", placeholder: "例如：python D:\\rpa\\main.py --once" },
        { name: "cwd", label: "工作目录", placeholder: "例如：D:\\rpa_project" },
        { name: "remote_host", label: "局域网电脑", placeholder: "可选，例如：192.168.1.23 或 RPA-PC-01" },
        { name: "log_path", label: "日志路径", placeholder: "可选，例如：\\\\RPA-PC-01\\rpa_logs\\main.log" },
      ],
    });
    if (!values) return;
    const name = String(values.name || "").trim();
    const command = String(values.command || "").trim();
    if (!name || !command) {
      await openNoticeDialog({ title: "缺少必要信息", message: "流程名称和总控命令必须填写。", tone: "info" });
      return;
    }
    const remoteHost = String(values.remote_host || "").trim();
    const flow = {
      id: stableId("flow", `${name}-${Date.now()}`),
      name,
      system: String(values.system || "外部 RPA 项目").trim() || "外部 RPA 项目",
      type: remoteHost ? "LAN 总控" : "本机总控",
      owner: "本地运维",
      freq: "手动触发",
      time: new Date().toISOString().replace("T", " ").substring(0, 16),
      status: remoteHost ? "待接入" : "待试跑",
      failures: 0,
      autofix: false,
      feishu: false,
      execution_kind: remoteHost ? "remote_control_script" : "external_control_script",
      command,
      cwd: String(values.cwd || ".").trim() || ".",
      retry: 0,
      remote_host: remoteHost,
      remote_mode: remoteHost ? "powershell_remoting" : "local",
      external_log_path: String(values.log_path || "").trim(),
      current_step_name: remoteHost ? "等待远端执行入口检测" : "等待试跑",
      manual_intervention: remoteHost ? { types: ["remote_executor_required"], reason: "局域网电脑上的总控脚本需要先完成入口检测，确认远端执行或日志共享可用。" } : null,
    };
    opsFlows.unshift(flow);
    selectedOpsFlowId = flow.id;
    activeOpsView = remoteHost ? "waiting" : "all";
    try {
      await saveOpsState();
    } catch (err) {
      opsFlows = opsFlows.filter((item) => item !== flow && item.id !== flow.id);
      selectedOpsFlowId = opsFlows[0] ? opsFlows[0].id : "";
      renderOpsWorkspace();
      await openNoticeDialog({ title: "接入失败", message: `总控脚本没有写入运维中心：${err.message || err}`, tone: "danger" });
      return;
    }
    renderOpsWorkspace();
    await openNoticeDialog({ title: "已接入总控脚本", message: remoteHost ? "已登记为局域网总控 Flow。回到同一网络后点“检测入口”确认远端能力。" : "已登记为本机总控 Flow，可以先检测入口或试跑。", tone: "success" });
  }

  function isExternalControlFlow(flow) {
    return flow && ["external_control_script", "remote_control_script"].includes(String(flow.execution_kind || ""));
  }

  function renderRemoteCheckMessage(result) {
    const checks = Array.isArray(result.checks) ? result.checks : [];
    const lines = checks.map((item) => `${item.ok ? "OK" : "MISS"} ${item.name}: ${item.detail || ""}`);
    if (result.log_tail) {
      lines.push("");
      lines.push("log tail:");
      lines.push(result.log_tail);
    }
    return lines.join("\n") || "No check result.";
  }

  async function checkOpsRemoteTarget(flow) {
    try {
      const result = await postJson("/api/ops/remote/check", { flow });
      if (flow && result.remote) {
        flow.remote_ready = Boolean(result.remote_ready || result.ready);
        flow.remote_checked_at = result.remote_checked_at || new Date().toISOString();
        flow.remote_check_hash = result.remote_check_hash || "";
        flow.remote_check_summary = Array.isArray(result.checks) ? result.checks : [];
        flow.current_step_name = flow.remote_ready ? "远端传输与目录检查通过" : "远端传输或目录检查未通过";
        if (flow.remote_ready && flow.status === "等待人工处理") flow.status = "待试跑";
        await saveOpsState();
        renderOpsWorkspace();
      }
      await openNoticeDialog({ title: result.ready ? "远端传输与目录检查通过" : "远端传输或目录检查未通过", message: renderRemoteCheckMessage(result), tone: result.ready ? "success" : "info" });
      return result;
    } catch (err) {
      await openNoticeDialog({ title: "检测失败", message: err.message, tone: "danger" });
      return null;
    }
  }

  async function runOpsFlowNow(flow, mode = "run") {
    if (!guardOpsFlowRunnable(flow, "运行")) return;
    flow.status = "运行中";
    flow.started_at = new Date().toISOString();
    renderOpsWorkspace();
    try {
      const result = await postJson(`/api/ops/flows/${encodeURIComponent(flow.id || flow.name)}/run`, {});
      Object.assign(flow, result.flow || {});
      delete flow.started_at;
      showOpsToast(`运行完成：${flow.name}`, result.run && result.run.status === "success" ? "success" : "error");
      await persistOpsStateQuietly();
    } catch (err) {
      delete flow.started_at;
      flow.status = "失败";
      flow.failures = (Number(flow.failures) || 0) + 1;
      showOpsToast(`运行失败：${err.message}`, "error");
    }
    renderOpsWorkspace();
  }

  async function enqueueOpsFlowNow(flow) {
    if (!guardOpsFlowRunnable(flow, "入队")) return;
    try {
      const result = await postJson(`/api/ops/flows/${encodeURIComponent(flow.id || flow.name)}/enqueue`, { trigger: "manual", priority: "normal" });
      const task = {
        ...(result.task || {}),
        flow_id: (result.task && result.task.flow_id) || flow.id || flow.name,
        flow_name: flow.name,
        status: (result.task && result.task.status) || "queued",
        queued_at: (result.task && (result.task.queued_at || result.task.created_at)) || new Date().toISOString(),
      };
      opsQueue.push(task);
      activeOpsView = "queued";
      showOpsToast(`已加入队列：${flow.name}`, "success");
      renderOpsWorkspace();
      return task;
    } catch (err) {
      showOpsToast(`入队失败：${err.message}`, "error");
      return null;
    }
  }

  async function resumeManualOpsFlow(flow) {
    if (!guardOpsFlowRunnable(flow, "续跑")) return;
    flow.status = "待试跑";
    flow.manual_intervention = null;
    await persistOpsStateQuietly();
    const task = await enqueueOpsFlowNow(flow);
    if (task) {
      showOpsToast(`已安排续跑：${flow.name}。平台会从安全点前复核并重新验证步骤契约。`, "success");
    }
  }

  async function snapshotOpsFlow(flow) {
    try {
      const result = await postJson(`/api/ops/flows/${encodeURIComponent(flow.id || flow.name)}/version`, { note: "UI snapshot before change/run" });
      opsVersions.push(result.version);
      showOpsToast(`版本快照已创建：${result.version.version_id}`, "success");
      renderOpsWorkspace();
    } catch (err) {
      showOpsToast(`创建快照失败：${err.message}`, "error");
    }
  }

  function closeVersionManager() {
    if (opsVersionModal) opsVersionModal.style.display = "none";
    activeVersionFlow = null;
  }

  function renderVersionManager() {
    if (!opsVersionList || !activeVersionFlow) return;
    const flowId = activeVersionFlow.id || activeVersionFlow.name;
    const versions = opsVersions.filter((version) => version.flow_id === flowId).slice().reverse();
    opsVersionList.innerHTML = "";
    if (!versions.length) {
      opsVersionList.innerHTML = '<div style="padding:18px; border:1px dashed #bfdbfe; border-radius:8px; color:#64748b; text-align:center;">还没有历史快照。先创建一个快照，再进行回滚管理。</div>';
      if (btnOpsVersionRestore) btnOpsVersionRestore.disabled = true;
      return;
    }
    if (btnOpsVersionRestore) btnOpsVersionRestore.disabled = false;
    versions.forEach((version, index) => {
      const label = document.createElement("label");
      label.className = "ops-version-option";
      label.innerHTML = `
        <input type="radio" name="ops-version-choice" value="${escapeHtml(version.version_id)}" ${index === 0 ? "checked" : ""}>
        <span><strong>${escapeHtml(version.version_id)}</strong><span>${escapeHtml(version.created_at || "-")} · ${escapeHtml(version.note || "未填写说明")}</span></span>
      `;
      opsVersionList.appendChild(label);
    });
  }

  function openVersionManager(flow) {
    if (!opsVersionModal || !flow) return;
    activeVersionFlow = flow;
    if (opsVersionModalTitle) opsVersionModalTitle.textContent = `快照与回滚：${flow.name}`;
    if (opsVersionModalSubtitle) opsVersionModalSubtitle.textContent = "创建当前状态快照，或选择一个历史版本再回滚。回滚前会再次要求确认。";
    renderVersionManager();
    opsVersionModal.style.display = "flex";
  }

  if (btnOpsVersionClose) btnOpsVersionClose.addEventListener("click", closeVersionManager);
  if (opsVersionModal) {
    opsVersionModal.addEventListener("click", (event) => {
      if (event.target === opsVersionModal) closeVersionManager();
    });
  }
  if (btnOpsVersionCreate) {
    btnOpsVersionCreate.addEventListener("click", async () => {
      if (!activeVersionFlow) return;
      await snapshotOpsFlow(activeVersionFlow);
      renderVersionManager();
    });
  }
  if (btnOpsVersionRestore) {
    btnOpsVersionRestore.addEventListener("click", async () => {
      if (!activeVersionFlow || !opsVersionList) return;
      const selected = opsVersionList.querySelector("input[name='ops-version-choice']:checked");
      const versionId = selected ? selected.value : "";
      if (!versionId) return;
      const accepted = await openConfirmDialog({
        title: "回滚流程版本？",
        message: `将“${activeVersionFlow.name}”恢复到 ${versionId}。当前未保存的流程配置会被该版本覆盖。`,
        confirmText: "确认回滚",
      });
      if (!accepted) return;
      try {
        const result = await postJson(`/api/ops/versions/${encodeURIComponent(versionId)}/restore`, {});
        Object.assign(activeVersionFlow, result.flow || {});
        await loadOpsState();
        closeVersionManager();
        showOpsToast(`已回滚到快照：${versionId}`, "success");
        renderOpsWorkspace();
      } catch (err) {
        showOpsToast(`回滚失败：${err.message}`, "error");
      }
    });
  }

  async function rollbackOpsFlow(flow) {
    openVersionManager(flow);
  }

  function isPlatformRecordingFlow(flow) {
    return Boolean(flow && (flow.execution_kind === "web_recording" || flow.execution_kind === "android_recording"));
  }

  function intervalMinutesForFrequency(freq) {
    if (freq === "每小时") return 60;
    if (freq === "每周") return 10080;
    return 1440;
  }

  function prepareOpsEditCommandField(flow) {
    const commandInput = document.getElementById("edit-ops-command");
    if (!commandInput) return;
    if (isPlatformRecordingFlow(flow)) {
      commandInput.value = "平台自动生成：录制步骤回放（无需填写命令）";
      commandInput.disabled = true;
      commandInput.style.background = "#f8fafc";
      commandInput.title = "录制流程由平台内置回放执行，不需要手写 python/cmd 命令。";
      return;
    }
    commandInput.disabled = false;
    commandInput.style.background = "";
    commandInput.title = "";
    commandInput.value = Array.isArray(flow.command) ? flow.command.join(" ") : (flow.command || "");
  }

  function bindOpsScheduleFrequencyHint() {
    const freqInput = document.getElementById("edit-ops-freq");
    const minutesInput = document.getElementById("edit-ops-schedule-minutes");
    if (!freqInput || !minutesInput || freqInput.dataset.scheduleHintBound === "true") return;
    freqInput.dataset.scheduleHintBound = "true";
    freqInput.addEventListener("change", () => {
      minutesInput.value = intervalMinutesForFrequency(freqInput.value);
    });
    minutesInput.title = "每天=1440 分钟，每小时=60 分钟，每周=10080 分钟。开启定时调度后才会按此间隔自动入队。";
  }

  function opsRemoteSignature(flow) {
    if (!flow || !String(flow.remote_host || "").trim()) return "";
    return JSON.stringify({
      remote_host: String(flow.remote_host || "").trim(),
      remote_mode: String(flow.remote_mode || "").trim(),
      cwd: String(flow.cwd || "").trim(),
      command: Array.isArray(flow.command) ? flow.command : String(flow.command || "").trim(),
    });
  }

  function resetRemoteReadyIfConfigChanged(flow, previousSignature) {
    if (!flow || !previousSignature) return;
    if (opsRemoteSignature(flow) === previousSignature) return;
    flow.remote_ready = false;
    flow.remote_checked_at = "";
    flow.remote_check_hash = "";
    flow.current_step_name = "远端配置已变更，需重新检测";
  }

  function editOpsFlow(flow) {
    const modal = document.getElementById("edit-ops-modal");
    if (!modal) return;
    document.getElementById("edit-ops-name").value = flow.name;
    document.getElementById("edit-ops-system").value = flow.system;
    document.getElementById("edit-ops-owner").value = flow.owner;
    document.getElementById("edit-ops-freq").value = flow.freq;
    prepareOpsEditCommandField(flow);
    document.getElementById("edit-ops-cwd").value = flow.cwd || ".";
    document.getElementById("edit-ops-retry").value = flow.retry || 0;
    document.getElementById("edit-ops-account").value = flow.account_id || "";
    document.getElementById("edit-ops-env").value = flow.env_profile || "";
    document.getElementById("edit-ops-schedule-enabled").checked = Boolean(flow.schedule && flow.schedule.enabled);
    document.getElementById("edit-ops-schedule-minutes").value = (flow.schedule && flow.schedule.interval_minutes) || 1440;
    bindOpsScheduleFrequencyHint();
    modal.style.display = "flex";
    const previousRemoteSignature = opsRemoteSignature(flow);

    const btnSave = document.getElementById("btn-save-edit-ops");
    const btnCancel = document.getElementById("btn-cancel-edit-ops");
    const saveHandler = () => {
      flow.name = document.getElementById("edit-ops-name").value.trim();
      flow.system = document.getElementById("edit-ops-system").value.trim();
      flow.owner = document.getElementById("edit-ops-owner").value.trim();
      flow.freq = document.getElementById("edit-ops-freq").value;
      if (!isPlatformRecordingFlow(flow)) {
        flow.command = document.getElementById("edit-ops-command").value.trim();
      }
      flow.cwd = document.getElementById("edit-ops-cwd").value.trim() || ".";
      flow.retry = Number(document.getElementById("edit-ops-retry").value || 0);
      flow.account_id = document.getElementById("edit-ops-account").value.trim();
      flow.env_profile = document.getElementById("edit-ops-env").value.trim();
      resetRemoteReadyIfConfigChanged(flow, previousRemoteSignature);
      if (flow.account_id && !opsAccounts.some((account) => account.id === flow.account_id)) {
        opsAccounts.push({ id: flow.account_id, name: flow.account_id, profile_dir: `profiles/${flow.account_id}` });
      }
      flow.schedule = {
        ...(flow.schedule || {}),
        enabled: document.getElementById("edit-ops-schedule-enabled").checked,
        interval_minutes: Number(document.getElementById("edit-ops-schedule-minutes").value || 1440),
        next_run_at: (flow.schedule && flow.schedule.next_run_at) || new Date().toISOString().replace("T", " ").substring(0, 19),
      };
      modal.style.display = "none";
      renderOpsWorkspace();
      persistOpsStateQuietly();
      cleanup();
    };
    const cancelHandler = () => {
      modal.style.display = "none";
      cleanup();
    };
    function cleanup() {
      btnSave.removeEventListener("click", saveHandler);
      btnCancel.removeEventListener("click", cancelHandler);
    }
    btnSave.addEventListener("click", saveHandler);
    btnCancel.addEventListener("click", cancelHandler);
  }

  async function showOpsFlowLogs(flow) {
    const logModal = document.getElementById("log-modal");
    const logTitle = document.getElementById("log-modal-title");
    const logContent = document.getElementById("log-modal-content");
    if (!logModal || !logTitle || !logContent) return;
    logTitle.textContent = `📝 RPA 运行日志明细: ${flow.name}`;
    if (!flow.latest_run_id) {
      logContent.textContent = `流程“${flow.name}”还没有真实运行日志。\n请先点击“运行”或“修复”。\n\n当前运行命令：${flow.command || "未配置"}`;
    } else {
      try {
        const response = await fetch(`/api/ops/runs/${encodeURIComponent(flow.latest_run_id)}/log`, { cache: "no-store" });
        logContent.textContent = await response.text();
      } catch (err) {
        logContent.textContent = `读取真实日志失败：${err.message}`;
      }
    }
    logModal.style.display = "flex";
    const btnClose = document.getElementById("btn-close-log-modal");
    const closeHandler = () => {
      logModal.style.display = "none";
      btnClose.removeEventListener("click", closeHandler);
    };
    btnClose.addEventListener("click", closeHandler);
  }

  function bindOpsDetailActions(flow) {
    if (!opsDetailActions || !flow) return;
    const bind = (selector, handler) => {
      const node = opsDetailActions.querySelector(selector);
      if (node) node.addEventListener("click", handler);
    };
    bind(".btn-ops-remote-check", () => checkOpsRemoteTarget(flow));
    bind(".btn-ops-run", () => runOpsFlowNow(flow, "run"));
    bind(".btn-ops-resume", () => resumeManualOpsFlow(flow));
    bind(".btn-ops-enqueue", () => enqueueOpsFlowNow(flow));
    bind(".btn-ops-fix", () => openOpsRepairDialog(flow));
    bind(".btn-ops-logs", () => showOpsFlowLogs(flow));
    bind(".btn-ops-version", () => openVersionManager(flow));
    bind(".btn-ops-rollback", () => openVersionManager(flow));
    bind(".btn-ops-edit", () => editOpsFlow(flow));
    bind(".btn-ops-toggle", async () => {
      const disabling = flow.status !== "已停用";
      const previousStatus = flow.status;
      const previousQueue = opsQueue.map((task) => ({ ...task }));
      flow.status = disabling ? "已停用" : "正常";
      if (disabling) {
        const canceled = cancelQueuedOpsTasksForFlow(flow);
        if (canceled) showOpsToast(`流程已停用，已取消 ${canceled} 个等待入队任务。`, "success");
      }
      renderOpsWorkspace();
      try {
        await saveOpsState();
        showOpsToast(disabling ? `已停用：${flow.name}` : `已启用：${flow.name}`, "success");
      } catch (err) {
        flow.status = previousStatus;
        opsQueue = previousQueue;
        renderOpsWorkspace();
        showOpsToast(`状态保存失败：${err.message || err}`, "error");
      }
    });
    bind(".btn-ops-del", async () => {
      const accepted = await openConfirmDialog({
        title: "删除流程？",
        message: `“${flow.name}”会从运维中心移除，已保存的运行日志和证据不会被删除。`,
        confirmText: "删除流程",
      });
      if (!accepted) return;
      const previousFlows = opsFlows.slice();
      const previousQueue = opsQueue.map((task) => ({ ...task }));
      cancelQueuedOpsTasksForFlow(flow, "流程已删除");
      const idx = opsFlows.indexOf(flow);
      if (idx >= 0) opsFlows.splice(idx, 1);
      selectedOpsFlowId = "";
      renderOpsWorkspace();
      try {
        await saveOpsState();
        showOpsToast(`已删除流程：${flow.name}`, "success");
      } catch (err) {
        opsFlows = previousFlows;
        opsQueue = previousQueue;
        selectedOpsFlowId = flow.id || flow.name || "";
        renderOpsWorkspace();
        showOpsToast(`删除保存失败：${err.message || err}`, "error");
      }
    });
  }

  function renderOpsWorkspace() {
    let total = opsFlows.length;
    let active = 0;
    let failed = 0;
    let healed = 0;
    opsFlows.forEach((flow) => {
      if (flow.status === "正常" || flow.status === "已修复" || flow.status === "运行中") active++;
      if (flow.status === "失败") failed++;
      if (flow.status === "已修复") healed++;
    });
    if (statTotal) statTotal.textContent = total;
    if (statActive) statActive.textContent = active;
    if (statFailed) statFailed.textContent = failed;
    if (statHealed) statHealed.textContent = healed;

    opsViewTabs.forEach((tab) => {
      const activeTab = tab.dataset.opsView === activeOpsView;
      tab.classList.toggle("active", activeTab);
      tab.style.background = activeTab ? "var(--accent-blue)" : "white";
      tab.style.color = activeTab ? "white" : "var(--text-main)";
      tab.style.borderColor = activeTab ? "var(--accent-blue)" : "#cbd5e1";
    });
    [
      ["running", opsRunningList],
      ["queued", opsQueuedList],
      ["waiting", opsWaitingList],
      ["failed", opsFailedList],
      ["all", opsAllList],
    ].forEach(([view, node]) => {
      if (node) node.style.display = activeOpsView === view ? (view === "all" ? "block" : "grid") : "none";
    });

    if (opsRunningList) {
      opsRunningList.innerHTML = "";
      const running = opsFlows.filter((flow) => flow.status === "运行中");
      if (running.length) running.forEach((flow) => renderOpsFlowCard(flow, opsRunningList));
      else renderOpsEmpty(opsRunningList, "当前没有正在运行的流程。");
    }
    if (opsQueuedList) {
      opsQueuedList.innerHTML = "";
      const queued = opsQueue.filter((item) => {
        if (!(item.status === "queued" || item.status === "running")) return false;
        const flow = opsFlowById(item.flow_id || item.flowId);
        return !isOpsFlowDisabled(flow);
      });
      if (queued.length) queued.forEach((task) => renderOpsQueueCard(task, opsQueuedList));
      else renderOpsEmpty(opsQueuedList, "当前没有等待入队的任务。");
    }
    if (opsWaitingList) {
      opsWaitingList.innerHTML = "";
      const waitingFlows = opsFlows.filter((flow) => flow.status === "等待人工处理");
      if (waitingFlows.length) waitingFlows.forEach((flow) => renderOpsFlowCard(flow, opsWaitingList, "waiting"));
      else renderOpsEmpty(opsWaitingList, "当前没有等待人工处理的流程。");
    }
    if (opsFailedList) {
      opsFailedList.innerHTML = "";
      const failedFlows = opsFlows.filter((flow) => flow.status === "失败");
      if (failedFlows.length) failedFlows.forEach((flow) => renderOpsFlowCard(flow, opsFailedList, "failed"));
      else renderOpsEmpty(opsFailedList, "当前没有失败待修流程。");
    }
    if (opsTableBody) {
      opsTableBody.innerHTML = "";
      opsFlows.forEach((flow) => {
        const timing = getOpsFlowTiming(flow);
        const [statusBg, statusColor] = opsStatusColor(flow.status);
        const tr = document.createElement("tr");
        tr.style.borderBottom = "1px solid #e2e8f0";
        tr.innerHTML = `
          <td style="padding:12px 8px; font-weight:700;">${escapeHtml(flow.name)}</td>
          <td style="padding:12px 8px;"><span style="background:${statusBg}; color:${statusColor}; border-radius:999px; padding:4px 9px; font-size:12px; font-weight:800;">${escapeHtml(flow.status || "正常")}</span></td>
          <td style="padding:12px 8px; color:var(--text-muted);">${escapeHtml(flow.status === "运行中" ? timing.runningText : "-")}</td>
          <td style="padding:12px 8px; color:var(--text-muted);">${escapeHtml(timing.nextText)}</td>
          <td style="padding:12px 8px; text-align:center;"><button class="btn-ops-select" style="background:#eff6ff; color:#1d4ed8; border:1px solid #bfdbfe; padding:6px 10px; border-radius:7px; font-weight:800; cursor:pointer;">详情</button></td>
        `;
        tr.querySelector(".btn-ops-select").addEventListener("click", () => selectOpsFlow(flow.id || flow.name));
        opsTableBody.appendChild(tr);
      });
    }
    if (!selectedOpsFlowId && opsFlows.length) {
      const first = opsFlows.find((flow) => flow.status === "运行中") || opsFlows.find((flow) => flow.status === "失败") || opsFlows[0];
      selectedOpsFlowId = first.id || first.name;
    }
    renderOpsFlowDetail(opsFlowById(selectedOpsFlowId));
    updateOpsBackboneStatus();
  }

  function renderOpsTable() {
    renderOpsWorkspace();
    return;
    if (!opsTableBody) return;
    opsTableBody.innerHTML = "";

    let total = opsFlows.length;
    let active = 0;
    let failed = 0;
    let healed = 0;

    opsFlows.forEach((flow, idx) => {
      if (flow.status === "正常" || flow.status === "已修复") active++;
      if (flow.status === "失败") failed++;
      if (flow.status === "已修复") healed++;

      const tr = document.createElement("tr");
      tr.style.borderBottom = "1px solid #e2e8f0";

      let statusStyle = "";
      if (flow.status === "正常") statusStyle = "color: var(--accent-green); font-weight: 700;";
      if (flow.status === "失败") statusStyle = "color: var(--accent-red); font-weight: 700;";
      if (flow.status === "已修复") statusStyle = "color: var(--accent-purple); font-weight: 700;";
      if (flow.status === "已停用") statusStyle = "color: var(--text-muted);";
      if (flow.status === "运行中") statusStyle = "color: var(--accent-blue); font-weight: 700; animation: pulse 1s infinite;";

      tr.innerHTML = `
        <td style="padding: 12px 8px; font-weight: 600;">${flow.name}</td>
        <td style="padding: 12px 8px;">${flow.system}</td>
        <td style="padding: 12px 8px;"><span style="background:#eef4fb; padding: 2px 8px; border-radius:4px; font-weight:700;">${flow.type}</span></td>
        <td style="padding: 12px 8px;">${flow.owner}</td>
        <td style="padding: 12px 8px;">${flow.freq}</td>
        <td style="padding: 12px 8px; color: var(--text-muted);">${flow.time}</td>
        <td style="padding: 12px 8px; ${statusStyle}">${flow.status}</td>
        <td style="padding: 12px 8px; text-align: center;">${flow.failures}</td>
        <td style="padding: 12px 8px;">
          <button class="btn-ops-autofix-toggle" style="background:${flow.autofix ? 'rgba(16,185,129,0.15)' : '#f1f5f9'}; color:${flow.autofix ? 'var(--accent-green)' : 'var(--text-muted)'}; border:none; padding:4px 10px; border-radius:6px; font-size:11.5px; font-weight:700; cursor:pointer;">${flow.autofix ? "开启" : "关闭"}</button>
        </td>
        <td style="padding: 12px 8px;">
          <button class="btn-ops-feishu-toggle" style="background:${flow.feishu ? 'rgba(14,165,233,0.15)' : '#f1f5f9'}; color:${flow.feishu ? 'var(--accent-blue)' : 'var(--text-muted)'}; border:none; padding:4px 10px; border-radius:6px; font-size:11.5px; font-weight:700; cursor:pointer;">${flow.feishu ? "开启" : "关闭"}</button>
        </td>
        <td style="padding: 12px 8px; text-align: center;">
          <button class="btn-ops-run" style="background:#e0f2fe; color:#0369a1; border:none; padding:4px 8px; border-radius:4px; font-size:11px; font-weight:700; cursor:pointer; margin-right:4px; ${isOpsFlowDisabled(flow) ? "display:none;" : ""}">运行</button>
          <button class="btn-ops-enqueue" style="background:#dcfce7; color:#166534; border:none; padding:4px 8px; border-radius:4px; font-size:11px; font-weight:700; cursor:pointer; margin-right:4px; ${isOpsFlowDisabled(flow) ? "display:none;" : ""}">入队</button>
          <button class="btn-ops-fix" style="background:#f3e8ff; color:#6b21a8; border:none; padding:4px 8px; border-radius:4px; font-size:11px; font-weight:700; cursor:pointer; margin-right:4px; ${flow.status === "正常" || flow.status === "已停用" ? "display:none;" : ""}">修复</button>
          <button class="btn-ops-version" style="background:#fef9c3; color:#854d0e; border:none; padding:4px 8px; border-radius:4px; font-size:11px; font-weight:700; cursor:pointer; margin-right:4px;">快照</button>
          <button class="btn-ops-rollback" style="background:#fee2e2; color:#991b1b; border:none; padding:4px 8px; border-radius:4px; font-size:11px; font-weight:700; cursor:pointer; margin-right:4px;">回滚</button>
          <button class="btn-ops-logs" style="background:#f1f5f9; color:var(--text-main); border:none; padding:4px 8px; border-radius:4px; font-size:11px; font-weight:700; cursor:pointer; margin-right:4px;">日志</button>
          <button class="btn-ops-edit" style="background:#fff7ed; color:#c2410c; border:none; padding:4px 8px; border-radius:4px; font-size:11px; font-weight:700; cursor:pointer; margin-right:4px;">编辑</button>
          <button class="btn-ops-del" style="background:#fef2f2; color:var(--accent-red); border:none; padding:4px 8px; border-radius:4px; font-size:11px; font-weight:700; cursor:pointer; margin-right:4px;">删除</button>
          <button class="btn-ops-toggle" style="background:white; border:1px solid #cbd5e1; padding:4px 8px; border-radius:4px; font-size:11px; font-weight:700; cursor:pointer;">${flow.status === "已停用" ? "启用" : "停用"}</button>
        </td>
      `;

      // Button listeners
      tr.querySelector(".btn-ops-autofix-toggle").addEventListener("click", () => {
        flow.autofix = !flow.autofix;
        renderOpsTable();
        persistOpsStateQuietly();
      });

      tr.querySelector(".btn-ops-feishu-toggle").addEventListener("click", () => {
        flow.feishu = !flow.feishu;
        renderOpsTable();
        persistOpsStateQuietly();
      });

      tr.querySelector(".btn-ops-run").addEventListener("click", async () => {
        if (!guardOpsFlowRunnable(flow, "运行")) return;
        flow.status = "运行中";
        renderOpsTable();
        try {
          const result = await postJson(`/api/ops/flows/${encodeURIComponent(flow.id || flow.name)}/run`, {});
          Object.assign(flow, result.flow || {});
          renderOpsTable();
          await openNoticeDialog({
            title: "试跑完成",
            message: `${flow.name}：${result.run.status === "success" ? "成功" : "失败"}。日志：${result.run.log_path}`,
            tone: result.run.status === "success" ? "success" : "danger",
          });
        } catch (err) {
          flow.status = "失败";
          flow.failures = (Number(flow.failures) || 0) + 1;
          renderOpsTable();
          await openNoticeDialog({ title: "试跑失败", message: err.message, tone: "danger" });
        }
      });

      tr.querySelector(".btn-ops-enqueue").addEventListener("click", async () => {
        if (!guardOpsFlowRunnable(flow, "入队")) return;
        try {
          const result = await postJson(`/api/ops/flows/${encodeURIComponent(flow.id || flow.name)}/enqueue`, { trigger: "manual", priority: "normal" });
          opsQueue.push(result.task);
          updateOpsBackboneStatus();
          await openNoticeDialog({ title: "已加入队列", message: `${flow.name} 已加入运维任务队列。任务ID：${result.task.task_id}`, tone: "success" });
        } catch (err) {
          await openNoticeDialog({ title: "入队失败", message: err.message, tone: "danger" });
        }
      });

      tr.querySelector(".btn-ops-version").addEventListener("click", async () => {
        try {
          const result = await postJson(`/api/ops/flows/${encodeURIComponent(flow.id || flow.name)}/version`, { note: "UI snapshot before change/run" });
          opsVersions.push(result.version);
          updateOpsBackboneStatus();
          await openNoticeDialog({ title: "快照已创建", message: `版本快照已创建：${result.version.version_id}`, tone: "success" });
        } catch (err) {
          await openNoticeDialog({ title: "创建快照失败", message: err.message, tone: "danger" });
        }
      });

      tr.querySelector(".btn-ops-rollback").addEventListener("click", async () => {
        const flowVersions = opsVersions.filter((version) => version.flow_id === (flow.id || flow.name));
        const latest = flowVersions[flowVersions.length - 1];
        if (!latest) {
          await openNoticeDialog({ title: "还没有快照", message: `流程“${flow.name}”还没有版本快照，请先创建快照。`, tone: "info" });
          return;
        }
        const accepted = await openConfirmDialog({
          title: "回滚流程版本？",
          message: `将“${flow.name}”恢复到最近快照 ${latest.version_id}。当前未保存配置会被覆盖。`,
          confirmText: "确认回滚",
        });
        if (!accepted) return;
        try {
          const result = await postJson(`/api/ops/versions/${encodeURIComponent(latest.version_id)}/restore`, {});
          Object.assign(flow, result.flow || {});
          await loadOpsState();
          renderOpsTable();
          await openNoticeDialog({ title: "已回滚", message: `已回滚到快照：${latest.version_id}`, tone: "success" });
        } catch (err) {
          await openNoticeDialog({ title: "回滚失败", message: err.message, tone: "danger" });
        }
      });

      tr.querySelector(".btn-ops-fix").addEventListener("click", async () => {
        if (!guardOpsFlowRunnable(flow, "修复")) return;
        openOpsRepairDialog(flow);
      });

      tr.querySelector(".btn-ops-del").addEventListener("click", async () => {
        const accepted = await openConfirmDialog({
          title: "删除流程？",
          message: `“${flow.name}”会从运维中心移除，已保存的日志和证据不会被删除。`,
          confirmText: "删除流程",
        });
        if (!accepted) return;
        const previousFlows = opsFlows.slice();
        const previousQueue = opsQueue.map((task) => ({ ...task }));
        cancelQueuedOpsTasksForFlow(flow, "流程已删除");
        opsFlows.splice(idx, 1);
        renderOpsTable();
        try {
          await saveOpsState();
          showOpsToast(`已删除流程：${flow.name}`, "success");
        } catch (err) {
          opsFlows = previousFlows;
          opsQueue = previousQueue;
          renderOpsTable();
          showOpsToast(`删除保存失败：${err.message || err}`, "error");
        }
      });

      tr.querySelector(".btn-ops-edit").addEventListener("click", () => {
        const modal = document.getElementById("edit-ops-modal");
        document.getElementById("edit-ops-name").value = flow.name;
        document.getElementById("edit-ops-system").value = flow.system;
        document.getElementById("edit-ops-owner").value = flow.owner;
        document.getElementById("edit-ops-freq").value = flow.freq;
        prepareOpsEditCommandField(flow);
        document.getElementById("edit-ops-cwd").value = flow.cwd || ".";
        document.getElementById("edit-ops-retry").value = flow.retry || 0;
        document.getElementById("edit-ops-account").value = flow.account_id || "";
        document.getElementById("edit-ops-env").value = flow.env_profile || "";
        document.getElementById("edit-ops-schedule-enabled").checked = Boolean(flow.schedule && flow.schedule.enabled);
        document.getElementById("edit-ops-schedule-minutes").value = (flow.schedule && flow.schedule.interval_minutes) || 1440;
        bindOpsScheduleFrequencyHint();
        modal.style.display = "flex";

        const btnSave = document.getElementById("btn-save-edit-ops");
        const btnCancel = document.getElementById("btn-cancel-edit-ops");

        const saveHandler = () => {
          flow.name = document.getElementById("edit-ops-name").value.trim();
          flow.system = document.getElementById("edit-ops-system").value.trim();
          flow.owner = document.getElementById("edit-ops-owner").value.trim();
          flow.freq = document.getElementById("edit-ops-freq").value;
          if (!isPlatformRecordingFlow(flow)) {
            flow.command = document.getElementById("edit-ops-command").value.trim();
          }
          flow.cwd = document.getElementById("edit-ops-cwd").value.trim() || ".";
          flow.retry = Number(document.getElementById("edit-ops-retry").value || 0);
          flow.account_id = document.getElementById("edit-ops-account").value.trim();
          flow.env_profile = document.getElementById("edit-ops-env").value.trim();
          if (flow.account_id && !opsAccounts.some((account) => account.id === flow.account_id)) {
            opsAccounts.push({ id: flow.account_id, name: flow.account_id, profile_dir: `profiles/${flow.account_id}` });
          }
          flow.schedule = {
            ...(flow.schedule || {}),
            enabled: document.getElementById("edit-ops-schedule-enabled").checked,
            interval_minutes: Number(document.getElementById("edit-ops-schedule-minutes").value || 1440),
            next_run_at: (flow.schedule && flow.schedule.next_run_at) || new Date().toISOString().replace("T", " ").substring(0, 19)
          };
          modal.style.display = "none";
          renderOpsTable();
          persistOpsStateQuietly();
          cleanup();
        };

        const cancelHandler = () => {
          modal.style.display = "none";
          cleanup();
        };

        function cleanup() {
          btnSave.removeEventListener("click", saveHandler);
          btnCancel.removeEventListener("click", cancelHandler);
        }

        btnSave.addEventListener("click", saveHandler);
        btnCancel.addEventListener("click", cancelHandler);
      });

      tr.querySelector(".btn-ops-logs").addEventListener("click", async () => {
        const logModal = document.getElementById("log-modal");
        const logTitle = document.getElementById("log-modal-title");
        const logContent = document.getElementById("log-modal-content");

        logTitle.textContent = `📝 RPA 运行日志明细: ${flow.name}`;
        if (!flow.latest_run_id) {
          logContent.textContent = `流程 “${flow.name}” 还没有真实运行日志。\n请先点击“运行”或“修复”。\n\n当前运行命令：${flow.command || "未配置"}`;
        } else {
          try {
            const response = await fetch(`/api/ops/runs/${encodeURIComponent(flow.latest_run_id)}/log`, { cache: "no-store" });
            logContent.textContent = await response.text();
          } catch (err) {
            logContent.textContent = `读取真实日志失败：${err.message}`;
          }
        }
        logModal.style.display = "flex";

        const btnClose = document.getElementById("btn-close-log-modal");
        const closeHandler = () => {
          logModal.style.display = "none";
          btnClose.removeEventListener("click", closeHandler);
        };
        btnClose.addEventListener("click", closeHandler);
      });

      tr.querySelector(".btn-ops-toggle").addEventListener("click", async () => {
        const disabling = flow.status !== "已停用";
        const previousStatus = flow.status;
        const previousQueue = opsQueue.map((task) => ({ ...task }));
        flow.status = disabling ? "已停用" : "正常";
        if (disabling) cancelQueuedOpsTasksForFlow(flow);
        renderOpsTable();
        try {
          await saveOpsState();
          showOpsToast(disabling ? `已停用：${flow.name}` : `已启用：${flow.name}`, "success");
        } catch (err) {
          flow.status = previousStatus;
          opsQueue = previousQueue;
          renderOpsTable();
          showOpsToast(`状态保存失败：${err.message || err}`, "error");
        }
      });

      opsTableBody.appendChild(tr);
    });

    statTotal.textContent = total;
    statActive.textContent = active;
    statFailed.textContent = failed;
    statHealed.textContent = healed;
    updateOpsBackboneStatus();
  }

  opsViewTabs.forEach((tab) => {
    tab.addEventListener("click", () => setOpsView(tab.dataset.opsView || "running"));
  });

  setInterval(() => {
    const opsPanel = document.getElementById("rpa-ops");
    if (opsPanel && opsPanel.classList.contains("active-view")) {
      renderOpsWorkspace();
    }
  }, 1000);

  // ==========================================
  // RPA Tickets Center Logic (📝 RPA 工单申请)
  // ==========================================
  let ticketList = [];

  const ticketsContainer = document.getElementById("tickets-list-container");
  const ticketForm = document.getElementById("ticket-form");
  const evalCard = document.getElementById("ticket-evaluation-card");

  function stableId(prefix, text) {
    const base = String(text || "item")
      .trim()
      .toLowerCase()
      .replace(/[^\w\u4e00-\u9fa5]+/g, "-")
      .replace(/^-+|-+$/g, "")
      .slice(0, 40) || "item";
    return `${prefix}-${base}-${Math.random().toString(16).slice(2, 8)}`;
  }

  function ensureOpsFlowIds() {
    opsFlows.forEach((flow) => {
      if (!flow.id) flow.id = stableId("flow", flow.name);
      if (flow.failures === undefined) flow.failures = 0;
      if (flow.retry === undefined) flow.retry = 0;
      if (flow.cwd === undefined) flow.cwd = ".";
    });
  }

  async function saveOpsState() {
    ensureOpsFlowIds();
    return postJson("/api/ops/state", {
      settings: opsSettings,
      flows: opsFlows,
      tickets: ticketList,
      queue: opsQueue,
      versions: opsVersions,
      accounts: opsAccounts
    });
  }

  async function loadOpsState() {
    try {
      const state = await fetchJson("/api/ops/state");
      mergeOpsState(state);
      const feishuInput = document.getElementById("settings-feishu-url");
      if (feishuInput && opsSettings.feishu_webhook_url) feishuInput.value = opsSettings.feishu_webhook_url;
      renderFeishuConnections();
      renderDataBindingPanel();
    } catch (err) {
      console.warn("加载 RPA 运维状态失败，未加载任何本地运维数据:", err);
      ensureOpsFlowIds();
      renderFeishuConnections();
      renderDataBindingPanel();
    }
  }

  async function persistOpsStateQuietly() {
    try {
      await saveOpsState();
    } catch (err) {
      console.warn("保存 RPA 运维状态失败:", err);
    }
  }

  if (btnOpsScheduleTick) {
    btnOpsScheduleTick.addEventListener("click", async () => {
      try {
        showOpsToast("正在扫描到期任务...", "info");
        const result = await postJson("/api/ops/schedule/tick", {});
        if (Array.isArray(result.tasks)) opsQueue.push(...result.tasks);
        await refreshOpsState();
        showOpsToast(`调度扫描完成：新增入队 ${result.queued} 个任务`, "success");
      } catch (err) {
        showOpsToast(`调度扫描失败：${err.message}`, "error");
      }
    });
  }

  if (btnOpsAddControlScript) {
    btnOpsAddControlScript.addEventListener("click", addControlScriptFlow);
  }

  if (btnOpsProcessQueue) {
    btnOpsProcessQueue.addEventListener("click", async () => {
      try {
        showOpsToast("正在运行队列...", "info");
        const result = await postJson("/api/ops/queue/process", { limit: 3 });
        await refreshOpsState();
        const tasks = Array.isArray(result.tasks) ? result.tasks : [];
        const skipped = tasks.filter((task) => String(task.status || "").startsWith("skipped")).length;
        const failed = tasks.filter((task) => task.status === "failed").length;
        const tone = failed ? "error" : "success";
        showOpsToast(`队列执行完成：处理 ${result.processed} 个任务${skipped ? `，跳过 ${skipped} 个停用任务` : ""}${failed ? `，失败 ${failed} 个` : ""}`, tone);
      } catch (err) {
        showOpsToast(`队列执行失败：${err.message}`, "error");
      }
    });
  }

  if (opsWorkerToggle) {
    opsWorkerToggle.addEventListener("change", async () => {
      const shouldRun = opsWorkerToggle.checked;
      opsWorkerToggle.disabled = true;
      try {
        if (shouldRun) {
          showOpsToast("正在启动常驻 Worker...", "info");
          const result = await postJson("/api/ops/worker/start", { interval_seconds: 5, limit_per_tick: 1 });
          activeWorkerId = result.worker.worker_id;
          showOpsToast(`常驻 Worker 已启动：${activeWorkerId}。它会自动扫描到期任务并处理队列。`, "success");
        } else {
          if (!activeWorkerId) {
            showOpsToast("当前页面没有记录到正在运行的 Worker。", "info");
            return;
          }
          showOpsToast("正在停止 Worker...", "info");
          const result = await postJson("/api/ops/worker/stop", { worker_id: activeWorkerId });
          activeWorkerId = "";
          showOpsToast(`Worker 已停止：${result.worker.worker_id || "unknown"}`, "success");
        }
      } catch (err) {
        showOpsToast(`${shouldRun ? "启动" : "停止"} Worker 失败：${err.message}`, "error");
      } finally {
        opsWorkerToggle.disabled = false;
        updateOpsWorkerSwitch();
      }
    });
  }

  if (btnOpsFeishuBaseSync) {
    btnOpsFeishuBaseSync.addEventListener("click", async () => {
      try {
        showOpsToast("正在生成飞书多维表格同步包...", "info");
        const result = await postJson("/api/ops/feishu-base/sync", {});
        showOpsToast(`飞书多维表格同步包已生成：${result.records} 条记录。路径：${result.payload_path}`, "success");
      } catch (err) {
        showOpsToast(`同步包生成失败：${err.message}`, "error");
      }
    });
  }

  function renderTickets() {
    if (!ticketsContainer) return;
    ticketsContainer.innerHTML = "";
    ticketList.forEach((t, idx) => {
      const card = document.createElement("div");
      card.style.background = "#ffffff";
      card.style.border = "1.5px solid #cbd5e1";
      card.style.borderRadius = "10px";
      card.style.padding = "14px";
      card.style.display = "flex";
      card.style.flexDirection = "column";
      card.style.gap = "8px";

      const ticketStatusColor = t.status === "已转运维"
        ? "var(--accent-green)"
        : t.status === "已转录制"
          ? "var(--accent-purple)"
          : "var(--accent-blue)";
      const recordButtonText = t.status === "已转录制" ? "继续录制" : "转录制";
      const opsButtonText = t.status === "已转运维" ? "查看运维" : "转运维";

      card.innerHTML = `
        <div style="display:flex; justify-content:space-between; align-items:center;">
          <strong style="color:var(--text-main); font-size:14.5px;">${t.name}</strong>
          <span style="font-size:11px; padding:2px 8px; border-radius:4px; font-weight:700; background:#f1f5f9; color:var(--text-muted);">${t.id}</span>
        </div>
        <div style="font-size:12.5px; color:var(--text-muted);">
          申请人: ${t.applicant} (${t.dept}) | 提交时间: ${t.date}
        </div>
        <div style="display:flex; justify-content:space-between; align-items:center; margin-top:4px;">
          <div>
            状态: <span style="font-weight:700; color:${ticketStatusColor};">${t.status}</span> |
            优先级: <span style="font-weight:700; color:#d97706;">${t.priority}</span>
          </div>
          <div style="display:flex; gap:6px;">
            <button class="btn-tk-record" style="background:#eef4fb; color:var(--accent-blue); border:none; padding:4px 8px; border-radius:4px; font-size:11px; font-weight:700; cursor:pointer;">${recordButtonText}</button>
            <button class="btn-tk-ops" style="background:#e8f5e9; color:var(--accent-green); border:none; padding:4px 8px; border-radius:4px; font-size:11px; font-weight:700; cursor:pointer;">${opsButtonText}</button>
            <button class="btn-tk-notify" style="background:#fff7ed; color:#c2410c; border:none; padding:4px 8px; border-radius:4px; font-size:11px; font-weight:700; cursor:pointer;">通知人</button>
            <button class="btn-tk-del" style="background:#fef2f2; color:var(--accent-red); border:none; padding:4px 8px; border-radius:4px; font-size:11px; font-weight:700; cursor:pointer;">删除</button>
          </div>
        </div>
      `;

      card.querySelector(".btn-tk-record").addEventListener("click", async () => {
        // Pre-fill target name in Recording Center and switch
        const nameInput = document.getElementById("save-flow-name");
        if (nameInput) nameInput.value = t.name;
        const previousStatus = t.status;
        t.status = "已转录制";
        try {
          await saveOpsState();
        } catch (err) {
          t.status = previousStatus;
          await openNoticeDialog({ title: "转录制失败", message: `工单状态没有保存：${err.message || err}`, tone: "danger" });
          return;
        }
        renderTickets();
        tabs.forEach((tab) => tab.classList.remove("active-tab"));
        panels.forEach((p) => p.classList.remove("active-view"));
        const recTab = document.querySelector(".sidebar button[data-view='rpa-record']");
        if (recTab) recTab.classList.add("active-tab");
        document.getElementById("rpa-record").classList.add("active-view");
      });

      card.querySelector(".btn-tk-ops").addEventListener("click", async () => {
        let createdFlow = null;
        if (!opsFlows.some((flow) => flow.name === t.name)) {
          createdFlow = {
            id: stableId("flow", t.name),
            name: t.name,
            system: t.systems || "待配置系统",
            type: "待配置",
            owner: t.applicant || "待分配",
            freq: t.freq || "手动",
            time: new Date().toISOString().replace("T", " ").substring(0, 16),
            status: "草稿",
            failures: 0,
            autofix: false,
            feishu: false,
            command: "",
            cwd: "",
            retry: 0,
            ticket_id: t.id,
            current_step_name: "待补充总控入口或录制流程"
          };
          opsFlows.unshift(createdFlow);
        }
        const previousStatus = t.status;
        t.status = "已转运维";
        try {
          await saveOpsState();
        } catch (err) {
          t.status = previousStatus;
          if (createdFlow) opsFlows = opsFlows.filter((flow) => flow !== createdFlow);
          await openNoticeDialog({ title: "转运维失败", message: `工单或流程草稿没有保存：${err.message || err}`, tone: "danger" });
          return;
        }
        renderOpsTable();
        renderTickets();
        await openNoticeDialog({ title: "已转入运维中心", message: `工单“${t.name}”已生成流程草稿。补齐真实总控入口或录制流程后，才可以运行或入队。`, tone: "success" });
      });

      card.querySelector(".btn-tk-notify").addEventListener("click", async () => {
        try {
          const response = await postJson("/api/ops/tickets/notify", { ticket: t });
          if (!response.result || !response.result.sent) throw new Error("飞书没有确认发送成功");
          await openNoticeDialog({ title: "飞书回执已发送", message: `已向配置的飞书 Webhook 发送“${t.name}”的当前状态。`, tone: "success" });
        } catch (err) {
          await openNoticeDialog({ title: "通知未发送", message: err.message || String(err), tone: "danger" });
        }
      });

      card.querySelector(".btn-tk-del").addEventListener("click", async () => {
        const accepted = await openConfirmDialog({
          title: "删除工单？",
          message: `只删除工单“${t.name}”，已转出的录制和运维流程不会被删除。`,
          confirmText: "删除工单",
        });
        if (!accepted) return;
        const removed = ticketList.splice(idx, 1)[0];
        try {
          await saveOpsState();
        } catch (err) {
          ticketList.splice(idx, 0, removed);
          await openNoticeDialog({ title: "删除失败", message: `工单没有从本地状态移除：${err.message || err}`, tone: "danger" });
          return;
        }
        renderTickets();
      });

      ticketsContainer.appendChild(card);
    });
  }

  const btnSubmitTicket = document.getElementById("btn-submit-ticket");
  if (btnSubmitTicket) {
    btnSubmitTicket.addEventListener("click", async () => {
      const applicant = document.getElementById("ticket-applicant").value.trim();
      const dept = document.getElementById("ticket-dept").value.trim();
      const name = document.getElementById("ticket-name").value.trim();
      const systems = document.getElementById("ticket-systems").value.trim();
      const steps = document.getElementById("ticket-steps").value.trim();
      const frequency = document.getElementById("ticket-freq").value;
      const savings = parseFloat(document.getElementById("ticket-savings").value || "0");
      const deadline = document.getElementById("ticket-deadline").value;

      if (!applicant || !dept || !name || !systems || !steps) {
        await openNoticeDialog({ title: "信息不完整", message: "请填写申请人、部门、流程名称、涉及系统和当前人工步骤。", tone: "info" });
        return;
      }

      const ticket = {
        id: stableId("ticket", name),
        name: name,
        applicant: applicant,
        dept: dept,
        status: "待评估",
        priority: savings >= 2 ? "高" : "中",
        date: new Date().toISOString().substring(0, 10),
        systems,
        freq: frequency,
        steps,
        savings_hours_per_day: Number.isFinite(savings) ? savings : 0,
        deadline
      };
      ticketList.unshift(ticket);
      try {
        await saveOpsState();
      } catch (err) {
        ticketList = ticketList.filter((item) => item !== ticket);
        await openNoticeDialog({ title: "提交失败", message: `工单没有保存：${err.message || err}`, tone: "danger" });
        return;
      }
      renderTickets();
      if (ticketForm) ticketForm.reset();
      await openNoticeDialog({ title: "工单已提交", message: "工单已保存为“待评估”。平台不会伪造可行性分数；补齐真实流程后可转录制或转运维。", tone: "success" });
    });
  }

  // ==========================================
  // Settings Logic (🛠️ 设置)
  // ==========================================
  const btnTestFeishu = document.getElementById("btn-test-feishu");
  const testFeishuStatus = document.getElementById("test-feishu-status");
  const btnEnvCheckRun = document.getElementById("btn-env-check-run");
  const settingsTabButtons = Array.from(document.querySelectorAll(".settings-tab-btn"));
  const settingsTabPanes = Array.from(document.querySelectorAll(".settings-tab-pane"));
  const feishuConnList = document.getElementById("feishu-conn-list");
  const btnFeishuConnAdd = document.getElementById("btn-feishu-conn-add");

  function normalizeFeishuConnections() {
    if (!Array.isArray(opsSettings.feishu_connections)) opsSettings.feishu_connections = [];
    if (opsSettings.feishu_connections.length && !opsSettings.feishu_connections.some((conn) => conn.isDefault)) {
      opsSettings.feishu_connections[0].isDefault = true;
    }
  }

  function renderRecordFeishuConnectionOptions() {
    normalizeFeishuConnections();
    if (!bindingFeishuConn) return;
    const knownIds = new Set(opsSettings.feishu_connections.map((conn) => conn.id));
    const current = knownIds.has(templateDataBinding.connectionId) ? templateDataBinding.connectionId : "";
    templateDataBinding.connectionId = current;
    const options = ['<option value="">未选择飞书连接</option>'];
    bindingFeishuConn.innerHTML = options.concat(opsSettings.feishu_connections.map((conn) => {
      const label = `${conn.name || "未命名连接"}${conn.isDefault ? "（默认）" : ""}`;
      return `<option value="${escapeHtml(conn.id)}" ${conn.id === current ? "selected" : ""}>${escapeHtml(label)}</option>`;
    })).join("");
    bindingFeishuConn.value = current;
  }

  function renderFeishuConnections() {
    normalizeFeishuConnections();
    if (!feishuConnList) return;
    feishuConnList.innerHTML = "";
    if (!opsSettings.feishu_connections.length) {
      feishuConnList.innerHTML = '<div style="font-size:13px; color:var(--text-muted); text-align:center; padding:24px; background:#f8fafc; border-radius:8px; border:1px dashed #cbd5e1;">暂无已保存的飞书连接。新增后必须通过真实连接检测才可用于数据源。</div>';
      renderRecordFeishuConnectionOptions();
      return;
    }
    opsSettings.feishu_connections.forEach((conn, idx) => {
      const card = document.createElement("div");
      card.style.border = "1.5px solid #e2e8f0";
      card.style.borderRadius = "10px";
      card.style.padding = "12px";
      card.style.background = conn.isDefault ? "#f0fdf4" : "#ffffff";
      card.innerHTML = `
        <div style="display:grid; grid-template-columns: 1fr 1fr; gap: 10px;">
          <div>
            <label style="font-size:12px; font-weight:700;">连接名称</label>
            <input class="feishu-conn-name" value="${escapeHtml(conn.name)}" style="width:100%; padding:7px; border:1.5px solid #cbd5e1; border-radius:6px;">
          </div>
          <div>
            <label style="font-size:12px; font-weight:700;">App ID</label>
            <input class="feishu-conn-appid" value="${escapeHtml(conn.appId)}" style="width:100%; padding:7px; border:1.5px solid #cbd5e1; border-radius:6px;">
          </div>
          <div>
            <label style="font-size:12px; font-weight:700;">App Secret</label>
            <input class="feishu-conn-secret" type="password" value="${escapeHtml(conn.appSecret)}" style="width:100%; padding:7px; border:1.5px solid #cbd5e1; border-radius:6px;">
          </div>
          <div>
            <label style="font-size:12px; font-weight:700;">默认多维表格 App Token</label>
            <input class="feishu-conn-base" value="${escapeHtml(conn.defaultBaseToken)}" style="width:100%; padding:7px; border:1.5px solid #cbd5e1; border-radius:6px;">
          </div>
          <div>
            <label style="font-size:12px; font-weight:700;">默认接收人 / 群 ID</label>
            <input class="feishu-conn-receiver" value="${escapeHtml(conn.defaultReceiver)}" style="width:100%; padding:7px; border:1.5px solid #cbd5e1; border-radius:6px;">
          </div>
          <div>
            <label style="font-size:12px; font-weight:700;">备注</label>
            <input class="feishu-conn-remark" value="${escapeHtml(conn.remark)}" style="width:100%; padding:7px; border:1.5px solid #cbd5e1; border-radius:6px;">
          </div>
        </div>
        <div style="display:flex; align-items:center; gap:8px; margin-top:10px; flex-wrap:wrap;">
          <span style="font-size:12px; font-weight:700; color:${conn.status === "已就绪" ? "var(--accent-green)" : "var(--text-muted)"};">${escapeHtml(conn.status || "未配置")}</span>
          <button class="btn-feishu-save" style="padding:6px 12px; border-radius:7px; border:1px solid #cbd5e1; background:white; cursor:pointer;">保存</button>
          <button class="btn-feishu-test" style="padding:6px 12px; border-radius:7px; border:1px solid #bbf7d0; background:#f0fdf4; color:#16a34a; cursor:pointer;">本地检测</button>
          <button class="btn-feishu-default" style="padding:6px 12px; border-radius:7px; border:1px solid #bfdbfe; background:#eff6ff; color:#2563eb; cursor:pointer;">设为默认</button>
          <button class="btn-feishu-delete" style="padding:6px 12px; border-radius:7px; border:1px solid #fecaca; background:#fef2f2; color:#ef4444; cursor:pointer;" ${opsSettings.feishu_connections.length === 1 ? "disabled" : ""}>删除</button>
        </div>
      `;
      const collect = () => {
        conn.name = card.querySelector(".feishu-conn-name").value.trim() || "未命名连接";
        conn.appId = card.querySelector(".feishu-conn-appid").value.trim();
        conn.appSecret = card.querySelector(".feishu-conn-secret").value.trim();
        conn.defaultBaseToken = card.querySelector(".feishu-conn-base").value.trim();
        conn.defaultReceiver = card.querySelector(".feishu-conn-receiver").value.trim();
        conn.remark = card.querySelector(".feishu-conn-remark").value.trim();
      };
      card.querySelector(".btn-feishu-save").addEventListener("click", async () => {
        const previous = { ...conn };
        collect();
        try {
          await saveOpsState();
        } catch (err) {
          Object.assign(conn, previous);
          renderFeishuConnections();
          await openNoticeDialog({ title: "保存失败", message: `飞书连接没有保存：${err.message || err}`, tone: "danger" });
          return;
        }
        renderRecordFeishuConnectionOptions();
        await openNoticeDialog({ title: "连接已保存", message: "连接配置已写入本机运维状态；尚未代表已连接，请执行“本地检测”。", tone: "success" });
      });
      card.querySelector(".btn-feishu-test").addEventListener("click", async () => {
        collect();
        const previous = { ...conn };
        conn.status = "检测中...";
        renderFeishuConnections();
        try {
          const resp = await postJson("/api/ops/feishu/connection-test", {
            appId: conn.appId,
            appSecret: conn.appSecret,
            defaultBaseToken: conn.defaultBaseToken
          });
          const result = resp.result || {};
          const longConn = result.long_connection || {};
          const tableCount = Number(result.table_count || 0);
          conn.status = `检测通过：多维表 ${tableCount} 个，长连接${longConn.ready ? "可用" : "未配置"}`;
          await saveOpsState();
        } catch (err) {
          Object.assign(conn, previous, { status: `检测失败：${err.message || err}` });
        }
        renderFeishuConnections();
        renderRecordFeishuConnectionOptions();
      });
      card.querySelector(".btn-feishu-default").addEventListener("click", async () => {
        const previous = opsSettings.feishu_connections.map((item) => ({ ...item }));
        collect();
        opsSettings.feishu_connections.forEach((item) => { item.isDefault = false; });
        conn.isDefault = true;
        templateDataBinding.connectionId = conn.id;
        try {
          await saveOpsState();
        } catch (err) {
          opsSettings.feishu_connections = previous;
          renderFeishuConnections();
          await openNoticeDialog({ title: "设置默认失败", message: `默认连接没有保存：${err.message || err}`, tone: "danger" });
          return;
        }
        renderFeishuConnections();
        renderRecordFeishuConnectionOptions();
      });
      card.querySelector(".btn-feishu-delete").addEventListener("click", async () => {
        const removed = opsSettings.feishu_connections.splice(idx, 1)[0];
        normalizeFeishuConnections();
        try {
          await saveOpsState();
        } catch (err) {
          opsSettings.feishu_connections.splice(idx, 0, removed);
          normalizeFeishuConnections();
          renderFeishuConnections();
          await openNoticeDialog({ title: "删除失败", message: `连接没有从本机状态移除：${err.message || err}`, tone: "danger" });
          return;
        }
        renderFeishuConnections();
        renderRecordFeishuConnectionOptions();
      });
      feishuConnList.appendChild(card);
    });
    renderRecordFeishuConnectionOptions();
  }

  settingsTabButtons.forEach((btn) => {
    btn.addEventListener("click", () => {
      const tab = btn.dataset.tab;
      settingsTabButtons.forEach((item) => {
        const active = item === btn;
        item.classList.toggle("active", active);
        item.style.color = active ? "var(--primary-glow)" : "var(--text-muted)";
        item.style.borderBottomColor = active ? "var(--primary-glow)" : "transparent";
        item.style.background = active ? "#ffffff" : "transparent";
      });
      settingsTabPanes.forEach((pane) => {
        pane.style.display = pane.id === `settings-tab-${tab}` ? "block" : "none";
      });
    });
  });

  if (btnFeishuConnAdd) {
    btnFeishuConnAdd.addEventListener("click", async () => {
      normalizeFeishuConnections();
      opsSettings.feishu_connections.push({
        id: stableId("feishu", "connection"),
        name: `飞书连接 ${opsSettings.feishu_connections.length + 1}`,
        appId: "",
        appSecret: "",
        defaultReceiver: "",
        defaultBaseToken: "",
        remark: "项目可在录制中心选择这个连接",
        isDefault: false,
        status: "未配置"
      });
      try {
        await saveOpsState();
      } catch (err) {
        opsSettings.feishu_connections.pop();
        await openNoticeDialog({ title: "新增失败", message: `连接草稿没有保存：${err.message || err}`, tone: "danger" });
        return;
      }
      renderFeishuConnections();
      renderRecordFeishuConnectionOptions();
    });
  }

  if (btnTestFeishu) {
    btnTestFeishu.addEventListener("click", async () => {
      const feishuInput = document.getElementById("settings-feishu-url");
      const webhookUrl = feishuInput ? feishuInput.value.trim() : "";
      const previousWebhook = opsSettings.feishu_webhook_url;
      opsSettings.feishu_webhook_url = webhookUrl;
      try {
        await saveOpsState();
      } catch (err) {
        opsSettings.feishu_webhook_url = previousWebhook;
        testFeishuStatus.style.color = "var(--accent-red)";
        testFeishuStatus.textContent = `保存失败：${err.message || err}`;
        return;
      }
      if (!webhookUrl) {
        testFeishuStatus.style.color = "var(--text-muted)";
        testFeishuStatus.textContent = "未填写 Webhook URL，本次未发送真实消息";
        return;
      }
      testFeishuStatus.style.color = "var(--text-muted)";
      testFeishuStatus.textContent = "正在发送真实测试消息...";
      try {
        await postJson("/api/ops/feishu/test", { webhook_url: webhookUrl });
        testFeishuStatus.style.color = "var(--accent-green)";
        testFeishuStatus.textContent = "发送成功，Webhook 已保存";
      } catch (err) {
        testFeishuStatus.style.color = "var(--accent-red)";
        testFeishuStatus.textContent = `发送失败：${err.message}`;
      }
    });
  }

  if (btnEnvCheckRun) {
    btnEnvCheckRun.addEventListener("click", async () => {
      const pythonSpan = document.getElementById("env-status-python");
      const playwrightSpan = document.getElementById("env-status-playwright");
      const browserSpan = document.getElementById("env-status-browser");
      const writeSpan = document.getElementById("env-status-write");
      const recoverySpan = document.getElementById("env-status-recovery-pack");
      const recoveryDescSpan = document.getElementById("env-status-recovery-desc");
      const ocrPkgSpan = document.getElementById("env-status-ocr-pkg");
      const ocrEngineSpan = document.getElementById("env-status-ocr-engine");
      const ocrModelSpan = document.getElementById("env-status-ocr-model");
      const ocrTotalSpan = document.getElementById("env-status-ocr-total");
      const ocrDescSpan = document.getElementById("env-status-ocr-desc");

      [pythonSpan, playwrightSpan, browserSpan, writeSpan, recoverySpan].forEach(span => {
        if (span) { span.textContent = "检测中..."; span.style.background = "#eab308"; }
      });
      [ocrPkgSpan, ocrEngineSpan, ocrModelSpan, ocrTotalSpan].forEach(span => {
        if (span) { span.textContent = "检测中..."; span.style.background = "#eab308"; }
      });

      try {
        const env = await fetchJson("/api/env-check");
        const envChecks = env.checks || {};
        const envColor = (status) => status === "ok" ? "var(--accent-green)" : "var(--accent-red)";
        const setEnvStatus = (span, key) => {
          if (!span) return;
          const item = envChecks[key] || {};
          span.textContent = item.label || item.status || "未知";
          span.title = item.detail || "";
          span.style.background = envColor(item.status);
        };
        setEnvStatus(pythonSpan, "python");
        setEnvStatus(playwrightSpan, "playwright_python");
        setEnvStatus(browserSpan, "playwright_browser");
        setEnvStatus(writeSpan, "workspace_write");
        setEnvStatus(recoverySpan, "environment_recovery_pack");
        if (recoveryDescSpan && envChecks.environment_recovery_pack) {
          recoveryDescSpan.textContent = envChecks.environment_recovery_pack.detail || "D:\\新电脑环境恢复包";
        }
      } catch (err) {
        [pythonSpan, playwrightSpan, browserSpan, writeSpan, recoverySpan].forEach(span => {
          if (span) { span.textContent = "检测失败"; span.style.background = "var(--accent-red)"; span.title = err.message; }
        });
      }

      // OCR check via real backend endpoint
      try {
        const ocr = await fetchJson("/api/ocr-check");
        const colorMap = { ok: "var(--accent-green)", missing: "var(--accent-red)" };
        const labelMap = { ok: "已安装", missing: "未安装" };
        if (ocrPkgSpan) {
          ocrPkgSpan.textContent = labelMap[ocr.paddleocr_pkg] || ocr.paddleocr_pkg;
          ocrPkgSpan.style.background = colorMap[ocr.paddleocr_pkg] || "#94a3b8";
        }
        if (ocrEngineSpan) {
          ocrEngineSpan.textContent = labelMap[ocr.paddlepaddle_engine] || ocr.paddlepaddle_engine;
          ocrEngineSpan.style.background = colorMap[ocr.paddlepaddle_engine] || "#94a3b8";
        }
        if (ocrModelSpan) {
          ocrModelSpan.textContent = labelMap[ocr.ocr_model_cache] || ocr.ocr_model_cache;
          ocrModelSpan.style.background = colorMap[ocr.ocr_model_cache] || "#94a3b8";
        }
        if (ocrTotalSpan) {
          const totalColors = { READY: "var(--accent-green)", WARN: "#f59e0b", FAIL: "#94a3b8" };
          ocrTotalSpan.textContent = ocr.ocr_total;
          ocrTotalSpan.style.background = totalColors[ocr.ocr_total] || "#94a3b8";
        }
        if (ocrDescSpan) ocrDescSpan.textContent = ocr.ocr_desc || "";
        // Also update left-panel OCR status indicator
        const ocrCheckStatus = document.getElementById("ocr-check-status");
        if (ocrCheckStatus) {
          const totalColors = { READY: "var(--accent-green)", WARN: "#f59e0b", FAIL: "#94a3b8" };
          ocrCheckStatus.textContent = `OCR 状态: ${ocr.ocr_total}`;
          ocrCheckStatus.style.color = totalColors[ocr.ocr_total] || "#94a3b8";
        }
      } catch (err) {
        [ocrPkgSpan, ocrEngineSpan, ocrModelSpan, ocrTotalSpan].forEach(span => {
          if (span) { span.textContent = "检测失败"; span.style.background = "#94a3b8"; }
        });
      }
    });
  }

  // OCR 检测按钮（设置页左侧）
  const btnOcrCheck = document.getElementById("btn-ocr-check");
  const btnOcrInstallCmd = document.getElementById("btn-ocr-install-cmd");
  const ocrCheckStatus = document.getElementById("ocr-check-status");
  const ocrInstallCmdBlock = document.getElementById("ocr-install-cmd-block");

  if (btnOcrCheck) {
    btnOcrCheck.addEventListener("click", async () => {
      if (ocrCheckStatus) { ocrCheckStatus.textContent = "检测中..."; ocrCheckStatus.style.color = "#f59e0b"; }
      try {
        const ocr = await fetchJson("/api/ocr-check");
        const totalColors = { READY: "var(--accent-green)", WARN: "#f59e0b", FAIL: "#94a3b8" };
        if (ocrCheckStatus) {
          ocrCheckStatus.textContent = `OCR 状态: ${ocr.ocr_total} — ${ocr.ocr_desc}`;
          ocrCheckStatus.style.color = totalColors[ocr.ocr_total] || "#94a3b8";
        }
        // Also sync the right-panel spans
        const sync = { "env-status-ocr-pkg": ocr.paddleocr_pkg, "env-status-ocr-engine": ocr.paddlepaddle_engine, "env-status-ocr-model": ocr.ocr_model_cache };
        const labelMap = { ok: "已安装", missing: "未安装" };
        const colorMap = { ok: "var(--accent-green)", missing: "var(--accent-red)" };
        Object.entries(sync).forEach(([id, val]) => {
          const el = document.getElementById(id);
          if (el) { el.textContent = labelMap[val] || val; el.style.background = colorMap[val] || "#94a3b8"; }
        });
        const totalEl = document.getElementById("env-status-ocr-total");
        if (totalEl) { totalEl.textContent = ocr.ocr_total; totalEl.style.background = totalColors[ocr.ocr_total] || "#94a3b8"; }
        const descEl = document.getElementById("env-status-ocr-desc");
        if (descEl) descEl.textContent = ocr.ocr_desc || "";
      } catch (err) {
        if (ocrCheckStatus) { ocrCheckStatus.textContent = `检测失败: ${err.message}`; ocrCheckStatus.style.color = "var(--accent-red)"; }
      }
    });
  }

  if (btnOcrInstallCmd) {
    btnOcrInstallCmd.addEventListener("click", () => {
      if (!ocrInstallCmdBlock) return;
      ocrInstallCmdBlock.style.display = "block";
      ocrInstallCmdBlock.textContent = `# 方式一：在线安装（需联网）
pip install paddlepaddle paddleocr opencv-python-headless Pillow numpy

# 方式二：使用迁移恢复包（离线）
# 1. 把 D:\\新电脑环境恢复包\\OCR_Runtime\\ 拷贝到新电脑
# 2. 运行：.\\install_ocr.ps1
# 3. 运行：.\\restore_ocr_models.ps1
# 4. 验证：python test_ocr.py

# 方式三：从本机导出模型缓存
# 运行：.\\export_ocr_models.ps1`;
    });
  }


  loadWebTaskTemplates().catch((err) => {
    if (bindingTaskTemplateHint) bindingTaskTemplateHint.textContent = `任务模板加载失败：${err.message || err}`;
  });

  // Initial runs
  renderRecordSteps();
  generatePlaywrightScript();
  await loadOpsState();
  renderOpsTable();
  renderTickets();

})();
