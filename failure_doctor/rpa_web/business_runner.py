from __future__ import annotations

from pathlib import Path
from typing import Any

from .datasource.excel_csv import write_result_table
from .failure_handoff import apply_repair_proposal, build_failure_package
from .playwright_runner import PlaywrightRealRunner
from .runner import batch_dry_run, dry_run_task, normalize_console_step
from .tasks import WebRpaTaskQueue
from .templates import get_web_template, list_web_templates


class RecordedDraftRunner:
    """Keeps recorded steps as draft material instead of treating them as the production core."""

    runner_type = "recorded_draft"

    def compile_steps(self, steps: list[dict[str, Any]]) -> list[dict[str, Any]]:
        return [normalize_console_step(step) for step in steps]

    def dry_run(
        self,
        row: dict[str, Any],
        steps: list[dict[str, Any]],
        *,
        key_field: str = "",
        evidence_root: str | Path | None = None,
    ) -> dict[str, Any]:
        result = dry_run_task(
            row,
            steps,
            source="recorded_draft",
            key_field=key_field,
            evidence_root=evidence_root,
            allow_business_mutation=False,
        )
        result["runner"] = self.runner_type
        result["production_recommended"] = False
        result["note"] = "录制步骤仅作为草稿/辅助，生产批量执行建议切换到 Playwright 模板。"
        return result


class PlaywrightTemplateRunner:
    """Production-oriented Web runner: data row -> Playwright template -> dry-run/evidence/writeback."""

    runner_type = "playwright_template"

    def list_templates(self) -> list[dict[str, Any]]:
        return list_web_templates()

    def compile_template(self, template_id: str, overrides: list[dict[str, Any]] | None = None) -> dict[str, Any]:
        template = get_web_template(template_id)
        if overrides:
            template["steps"] = overrides
        template["runner"] = self.runner_type
        template["dry_run_default"] = True
        template["business_mutation_default"] = "blocked"
        template["final_submit_default"] = "blocked"
        return template

    def build_failure_package(
        self,
        result: dict[str, Any],
        *,
        row: dict[str, Any] | None = None,
        template_id: str = "",
        steps_override: list[dict[str, Any]] | None = None,
        datasource_config: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        template = self.compile_template(template_id or str(result.get("template_id") or "web_form_fill"), steps_override)
        return build_failure_package(
            result,
            row=row,
            template=template,
            steps=steps_override or template.get("steps", []),
            datasource_config=datasource_config,
        )

    def attach_failure_package(
        self,
        result: dict[str, Any],
        *,
        row: dict[str, Any] | None = None,
        template_id: str = "",
        steps_override: list[dict[str, Any]] | None = None,
        datasource_config: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        if result.get("ok"):
            return result
        enriched = dict(result)
        enriched["failure_package"] = self.build_failure_package(
            enriched,
            row=row,
            template_id=template_id,
            steps_override=steps_override,
            datasource_config=datasource_config,
        )
        return enriched

    def apply_repair_proposal(self, steps: list[dict[str, Any]], proposal: dict[str, Any]) -> list[dict[str, Any]]:
        return apply_repair_proposal(steps, proposal)

    def run_real_row_with_repair_proposal(
        self,
        template_id: str,
        row: dict[str, Any],
        proposal: dict[str, Any],
        *,
        steps_override: list[dict[str, Any]] | None = None,
        key_field: str = "",
        evidence_root: str | Path | None = None,
        base_url: str = "",
        headless: bool = True,
        allow_business_mutation: bool = False,
        allow_final_submit: bool = False,
        datasource_config: dict[str, Any] | None = None,
        storage_state_path: str | Path | None = None,
    ) -> dict[str, Any]:
        base_steps = steps_override or self.compile_template(template_id).get("steps", [])
        patched_steps = self.apply_repair_proposal(base_steps, proposal)
        result = self.run_real_row(
            template_id,
            row,
            steps_override=patched_steps,
            key_field=key_field,
            evidence_root=evidence_root,
            base_url=base_url,
            headless=headless,
            allow_business_mutation=allow_business_mutation,
            allow_final_submit=allow_final_submit,
            storage_state_path=storage_state_path,
            datasource_config=datasource_config,
        )
        result["repair_proposal_applied"] = True
        return result

    def dry_run_row(
        self,
        template_id: str,
        row: dict[str, Any],
        *,
        steps_override: list[dict[str, Any]] | None = None,
        key_field: str = "",
        evidence_root: str | Path | None = None,
        allow_business_mutation: bool = False,
    ) -> dict[str, Any]:
        template = self.compile_template(template_id, steps_override)
        result = dry_run_task(
            row,
            template["steps"],
            source=f"template:{template_id}",
            key_field=key_field,
            evidence_root=evidence_root,
            allow_business_mutation=allow_business_mutation,
            template=template,
        )
        result["runner"] = self.runner_type
        result["template_id"] = template_id
        result["template_name"] = template["name"]
        result["production_recommended"] = True
        return result

    def dry_run_batch(
        self,
        template_id: str,
        rows: list[dict[str, Any]],
        *,
        steps_override: list[dict[str, Any]] | None = None,
        key_field: str = "",
        evidence_root: str | Path | None = None,
    ) -> dict[str, Any]:
        template = self.compile_template(template_id, steps_override)
        result = batch_dry_run(
            rows,
            template["steps"],
            source=f"template:{template_id}",
            key_field=key_field,
            evidence_root=evidence_root,
            template=template,
        )
        result["runner"] = self.runner_type
        result["template_id"] = template_id
        result["template_name"] = template["name"]
        return result

    def run_real_row(
        self,
        template_id: str,
        row: dict[str, Any],
        *,
        steps_override: list[dict[str, Any]] | None = None,
        key_field: str = "",
        evidence_root: str | Path | None = None,
        base_url: str = "",
        headless: bool = True,
        allow_business_mutation: bool = False,
        allow_final_submit: bool = False,
        datasource_config: dict[str, Any] | None = None,
        storage_state_path: str | Path | None = None,
    ) -> dict[str, Any]:
        result = PlaywrightRealRunner().run_row(
            template_id,
            row,
            steps_override=steps_override,
            key_field=key_field,
            evidence_root=evidence_root,
            base_url=base_url,
            headless=headless,
            allow_business_mutation=allow_business_mutation,
            allow_final_submit=allow_final_submit,
            storage_state_path=storage_state_path,
        )
        return self.attach_failure_package(
            result,
            row=row,
            template_id=template_id,
            steps_override=steps_override,
            datasource_config=datasource_config,
        )

    def run_real_batch(
        self,
        template_id: str,
        rows: list[dict[str, Any]],
        *,
        steps_override: list[dict[str, Any]] | None = None,
        key_field: str = "",
        evidence_root: str | Path | None = None,
        base_url: str = "",
        headless: bool = True,
        allow_business_mutation: bool = False,
        allow_final_submit: bool = False,
        result_source_path: str | Path | None = None,
        result_output_dir: str | Path | None = None,
        datasource_config: dict[str, Any] | None = None,
        storage_state_path: str | Path | None = None,
    ) -> dict[str, Any]:
        results = [
            self.run_real_row(
                template_id,
                row,
                steps_override=steps_override,
                key_field=key_field,
                evidence_root=evidence_root,
                base_url=base_url,
                headless=headless,
                allow_business_mutation=allow_business_mutation,
                allow_final_submit=allow_final_submit,
                datasource_config=datasource_config,
                storage_state_path=storage_state_path,
            )
            for row in rows
        ]
        payload: dict[str, Any] = {
            "status": "ok",
            "runner": "playwright_real_template",
            "template_id": template_id,
            "total": len(results),
            "success": sum(1 for item in results if item.get("ok")),
            "manual_review": sum(1 for item in results if item.get("task_status") == "manual_review"),
            "results": results,
        }
        if result_source_path and result_output_dir:
            payload["result_table"] = write_result_table(result_source_path, results, result_output_dir)
        return payload

    def run_data_source_queue(
        self,
        template_id: str,
        datasource_config: dict[str, Any],
        *,
        steps_override: list[dict[str, Any]] | None = None,
        key_field: str = "",
        evidence_root: str | Path | None = None,
        base_url: str = "",
        headless: bool = True,
        allow_business_mutation: bool = False,
        allow_final_submit: bool = False,
        checkpoint_path: str | Path | None = None,
        limit: int | None = None,
        storage_state_path: str | Path | None = None,
    ) -> dict[str, Any]:
        queue = WebRpaTaskQueue(datasource_config, checkpoint_path=checkpoint_path)

        def runner(row: dict[str, Any]) -> dict[str, Any]:
            return self.run_real_row(
                template_id,
                row,
                steps_override=steps_override,
                key_field=key_field or datasource_config.get("unique_key_field", ""),
                evidence_root=evidence_root,
                base_url=base_url,
                headless=headless,
                allow_business_mutation=allow_business_mutation,
                allow_final_submit=allow_final_submit,
                datasource_config=datasource_config,
                storage_state_path=storage_state_path,
            )

        result = queue.run(runner, limit=limit)
        result["runner"] = self.runner_type
        result["template_id"] = template_id
        return result


WebBusinessRunner = PlaywrightTemplateRunner
