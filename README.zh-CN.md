# Agent Failure Doctor 中文文档

[English documentation](README.md)

## 这个项目现在只突出两件事

1. 把 Playwright 的 trace、日志、截图或失败目录整理成有证据的诊断报告。
2. 对一个明确的失效定位器做最小修改，真实重跑同一条测试命令；只有重跑通过才保留修改。

```powershell
failure-doctor diagnose .\test-results\failed-case --out .\report

failure-doctor heal .\test-results\failed-case `
  --project . `
  --target tests\checkout.spec.ts `
  --old-locator "button.old-submit" `
  --new-locator "button[data-testid=submit]" `
  --out .\heal-report `
  --test-command npx playwright test tests\checkout.spec.ts
```

`heal` 会保存原文件、补丁、命令日志和退出码。重跑失败默认自动回滚；定位器
出现在多个文件、目标文件已有未提交修改、错误类型不属于定位器问题时会直接
阻断，不会显示假成功。详见 [修复验证契约](docs/VERIFIED_HEAL.md)。

## v6.3 快速入口

只安装本地诊断与基准核心：

```powershell
python -m pip install agent-failure-doctor
failure-doctor doctor
failure-doctor diagnose .\examples\failed_runs\proxy_network_error --out .\report
failure-doctor heal --help
failure-doctor bench
failure-doctor console
```

默认 CLI 只突出 `diagnose`、`heal`、`bench`、`console`、`doctor` 和 `advanced`
六个入口。原有完整命令没有删除，可通过 `failure-doctor advanced` 查看，
也仍可直接调用原命令。

Web、Android、PaddleOCR 和企业集成按运行机器选装：

```powershell
python -m pip install "agent-failure-doctor[web]"
python -m pip install "agent-failure-doctor[android]"
python -m pip install "agent-failure-doctor[ocr-paddle]"
python -m pip install "agent-failure-doctor[enterprise]"
```

控制台支持 `--mode lite`、`diagnose`、`bench`、`full`。内置
`lite-core` 基准只读取随包发布的脱敏离线故障材料，不访问真实电商或 ERP
平台。验证码场景只做识别与人工接管验证，不提供破解或风控绕过。

Agent Failure Doctor 是一个本地优先的自动化失败诊断工具，面向 AI Browser Agent、Playwright、爬虫脚本、RPA、截图驱动的 Computer Use 运行，以及 OCR / 文档 / 表格密集型自动化失败。

- 当前里程碑：Agent Failure Doctor v6.3 Lite UX & Bench Core Release
- 当前稳定版本：v6.3.1
- 上一稳定版本：v6.2.0 Local RPA Ops & Browser Backend Release
- 更早稳定版本：v6.1.0 Composite Diagnosis Runtime Triage Release
- 上一稳定版本：v6.0.0 Mobile Automation Stable Standardization Release
- 上一稳定版本：v5.2.0 Android APK Production Hardening & Workflow Template Pack
- 上一稳定版本：v5.1.0 Android APK UI Automation Adapter Pack
- 上一稳定版本：v5.0.0 Stable API / Schema / Plugin ABI Standardization Release
- P98 controlled maturity gate：已通过

## 输入

支持本地脱敏材料：

- `trace.zip`
- `error.log`
- `console.txt`
- `network.json`
- `probe_report.json`
- screenshot metadata
- `visual_run/`
- OCR / document evidence
- `user_description.txt`

## 输出

- 失败诊断
- 证据链
- 下一步行动
- 修复建议
- 证据绑定推理
- causal chain / root-cause graph
- GitHub issue 草稿
- Codex / Claude / Cursor 修复提示
- 可分享的脱敏报告包

## 快速开始

```powershell
python -m pip install agent-failure-doctor
git clone https://github.com/tobybgy-lsd/web-agent-runtime-bench.git
cd web-agent-runtime-bench

failure-doctor diagnose .\examples\failed_runs\proxy_network_error --out .\report
failure-doctor plan .\report --out .\fix_plan
failure-doctor collect --project . --preset auto --out .\failure_doctor_auto_report `
  --auto-diagnose --auto-handoff --auto-sanitize
failure-doctor agent-bootstrap --target all --project .
```

## v6.2 本地 RPA 运维控制台与浏览器后端

v6.2 新增公开安全的本地 RPA Ops 控制台、Web Playwright Runner、数据源与队列契约、证据与 SOP、受控恢复，以及真实能力检测的浏览器后端。Playwright 仍是默认执行器；BrowserAct 仅在 CLI 和本地浏览器均真实可用时显示为可运行。真实账号、飞书密钥、浏览器登录态、设备 ID、生产流程、录屏证据和局域网配置不进入公开发布包。

## 开发中：LAN Worker v1

下一阶段已经加入显式开启的局域网 Worker 协议：单次配对码、心跳、能力匹配、持久化任务租约、fencing token、顺序日志、断点续跑、哈希校验证据上传和真实成功契约。Worker 只运行启动时配置的本机 `task_type=module:function` 白名单，控制端不能下发任意 Shell 命令。接入现成 RPA 总控脚本时，只需在运行脚本的局域网电脑上增加一个本地适配函数。完整说明见 [LAN Worker v1](docs/LAN_WORKER_V1.md)。

现有 RPA 总控脚本可按 [LAN Worker Adapter SDK](docs/LAN_WORKER_ADAPTER_GUIDE.md)
接入生命周期、接入前体检、checkpoint 和成功契约。

## v6.1 复合诊断运行时分流

v6.1 新增 Android/APK 复合失败诊断能力，面向“设备离线 + 权限弹窗 + locator drift”这类现实多因子失败。诊断器会排序主因、次因和下游症状，并给出先修设备连接、权限弹窗或 WebView context，再处理 locator 的修复顺序。

```powershell
python -m tools.validation.run_android_composite_runtime_triage_validation
python -m tools.validation.run_p98_master_gate
```

## v5.3 Android 真机矩阵与业务流程运营

```powershell
failure-doctor android-ops farm init --out .\android_farm
failure-doctor android-ops farm discover --farm .\android_farm --out .\device_inventory
failure-doctor android-ops template scaffold --type post_image_text_save_draft --out .\flows\post_image_text.yml
failure-doctor android-ops data bind --flow .\flows\post_image_text.yml --data .\tasks.csv --out .\bound_tasks
failure-doctor android-ops scheduler plan --farm .\android_farm --queue .\bound_tasks --out .\schedule_plan
```

v5.3 新增本地优先的 Android Ops 层：设备池、Appium session 规划、设备锁、恢复策略、业务模板、数据绑定、调度、回放、flaky 检测、兼容性报告、业务变更门禁和运行手册。默认 dry-run、默认先保存草稿、默认阻断最终提交和业务变更；不提供验证码绕过、反风控规避、指纹伪造、APK 修改、hook、root、外部上传或账号/设备/IP 池规避能力。

## v5.2 Android APK Production Hardening

```powershell
failure-doctor android-pro profile init --package com.example.mock --out .\android_profile
failure-doctor android-pro locator-registry build --ui-dump .\ui.xml --out .\registry
failure-doctor android-pro flow scaffold --template post_image_text_dry_run --out .\flow.yml
failure-doctor android-pro flow lint --flow .\flow.yml --profile .\android_profile\android_app_profile.json --out .\lint
failure-doctor android-pro onboarding-check --profile .\android_profile\android_app_profile.json --flow .\flow.yml --out .\onboarding
```

v5.2 新增 Android Pro 生产加固层，用于授权 / mock app 的本地证据工作流。它默认 dry-run，默认阻断最终提交，阻断以绝对坐标作为主定位方式，并且 locator 自愈只输出候选建议，必须人工复核后再采用。

## v5.1 Android APK UI Automation Adapter

```powershell
failure-doctor android doctor --out .\android_doctor
failure-doctor android validate-flow .\examples\android_apk_cases\post_image_text_dry_run\input\flow.yml --out .\android_flow
failure-doctor android dump-ui .\examples\android_apk_cases\ui_tree_basic\input\ui.xml --out .\android_ui
failure-doctor diagnose .\examples\android_apk_cases\permission_dialog_blocked\input --adapter android-apk --out .\android_diag
failure-doctor collect --adapter android-apk --input .\examples\android_apk_cases\permission_dialog_blocked\input --out .\android_pack
```

v5.1 新增本地优先的 Android APK UI 自动化证据适配层，用于授权 / mock app 的 Appium 日志、ADB/uiautomator XML、logcat 摘要、截图元数据和 flow 文件诊断。默认 dry-run，不自动做最终提交；最终提交必须显式审批。公开项目只做诊断、证据归一化、合规建议和安全拦截，不发布本地私有训练解法。

## v4.3 Real User Case Program & Public Benchmark

```powershell
failure-doctor case intake --input .\raw_failure_pack --out .\sanitized_case
failure-doctor case publish-check --case .\sanitized_case
failure-doctor issue-pack create --input .\raw_failure_pack --out .\issue_pack
failure-doctor benchmark run --suite public-safe --out .\benchmark_public
failure-doctor benchmark compare --baseline .\benchmark_public --candidate .\benchmark_public --out .\benchmark_compare
```

v4.3 鎶婄湡瀹炵敤鎴峰け璐ユ潗鏂欐敹闆嗗拰鍏叡 benchmark 鍙樻垚 public-safe 流程：先脱敏，再校验，再生成 issue pack 或 benchmark report。默认本地运行，不上传，不调用外部 API，不发布私有训练解法。

## v5.0 Stable API / Schema / Plugin ABI

```powershell
failure-doctor adapter api diagnose --input .\newman_report.json --out .\api_report
failure-doctor deploy health --workspace .\.failure-doctor-enterprise --out .\health_report
failure-doctor stability check-api --out .\stability_report
```

v5.0 锁定稳定 CLI、schema registry、plugin ABI、benchmark case format、public case manifest 和 enterprise policy baseline。默认本地优先、不上传、不调用外部 API、不发布本地私有训练解法。
## v4.2 Plugin SDK

```powershell
failure-doctor plugin scaffold --type framework-adapter --name toy_adapter --out .\plugins\toy_adapter
failure-doctor plugin validate .\plugins\toy_adapter
failure-doctor plugin install .\plugins\toy_adapter --workspace .\.failure-doctor-plugins
failure-doctor plugin enable toy_adapter --workspace .\.failure-doctor-plugins
failure-doctor plugin run toy_adapter --workspace .\.failure-doctor-plugins --input .\sample_artifacts --out .\plugin_report
```

Plugin SDK 用于在安全边界内扩展：

- framework adapter
- evidence adapter
- diagnosis rule
- industry pack
- Console extension
- CI extension
- KB pattern
- reasoning tool
- report exporter
- validation pack

插件安全边界：

- 默认 disabled
- 必须有 `plugin_manifest.json`
- 必须声明 permissions
- 默认 local-only
- 默认 no upload
- 默认 no network
- 默认 no shell
- 默认 no raw evidence access
- 插件输出只能作为 candidate
- core validator、safety gate、enterprise policy、RBAC、approval、audit 始终生效

## v4.1 企业治理

```powershell
failure-doctor enterprise init --workspace .\.failure-doctor-enterprise
failure-doctor enterprise user add --workspace .\.failure-doctor-enterprise --username alice --role developer
failure-doctor console --enterprise --workspace .\.failure-doctor-enterprise --open
```

v4.1 新增本地企业治理层，用来把诊断、计划、验证、知识库、控制台和 CI 接入同一个安全边界。

默认策略：

- 只绑定本机地址，默认不开放局域网。
- 不上传原始材料，不启用遥测，不调用外部 API。
- 原始证据访问默认阻断，分享导出默认只允许脱敏材料。
- 敏感操作进入审批流。
- 审计日志采用 append-only JSONL，并进行 hash-chain 校验。

## v4.0 证据绑定推理

```powershell
failure-doctor reason --input .\report --out .\report\hybrid_reasoning
failure-doctor root-cause --input .\report --out .\root_cause_report
failure-doctor causal-chain --input .\report --out .\causal_chain_report
```

确定性诊断仍然是主结论。推理层只能解释和组织证据，不能覆盖高置信度安全阻断结论。每一条 claim 都必须引用 evidence id；证据不足时必须降级为 `insufficient_evidence`。

## 安全边界

Agent Failure Doctor 不是：

- CAPTCHA 绕过工具
- 反爬规避工具
- 账号攻击工具
- 真实平台采集器
- 凭据提取器

项目默认只处理本地、脱敏、授权的失败证据。公开仓库和 PyPI 包不包含本地私有训练题、solver、FLAG、hook、VMP、challenge pass、轨迹生成或隐身配方。
