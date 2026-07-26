from __future__ import annotations

import json
from pathlib import Path
from typing import Any
from urllib import error, parse, request

from .base import DataSourceConfig, DataSourceRecord, coerce_status, resolve_source_path
from .status_writer import bump_retry_count


OPEN_FEISHU_API = "https://open.feishu.cn/open-apis"


class FeishuApiError(RuntimeError):
    """Raised for Feishu API failures with secret-safe messages."""


class FeishuHttpClient:
    def __init__(self, timeout: int = 12):
        self.timeout = timeout

    def _request_json(
        self,
        method: str,
        url: str,
        payload: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        body = json.dumps(payload or {}, ensure_ascii=False).encode("utf-8") if payload is not None else None
        req = request.Request(url, data=body, headers=headers or {}, method=method)
        if body is not None:
            req.add_header("Content-Type", "application/json; charset=utf-8")
        try:
            with request.urlopen(req, timeout=self.timeout) as response:  # noqa: S310 - official Feishu API endpoint
                raw = response.read().decode("utf-8", errors="replace")
        except error.HTTPError as exc:
            raw = exc.read().decode("utf-8", errors="replace")
            try:
                data = json.loads(raw)
                message = data.get("msg") or data.get("message") or raw[:200]
            except json.JSONDecodeError:
                message = raw[:200] or str(exc)
            raise FeishuApiError(f"Feishu HTTP {exc.code}: {message}") from exc
        except error.URLError as exc:
            raise FeishuApiError(f"Feishu network error: {exc.reason}") from exc
        try:
            return json.loads(raw)
        except json.JSONDecodeError as exc:
            raise FeishuApiError("Feishu returned non-JSON response") from exc

    def post_json(self, url: str, payload: dict[str, Any], headers: dict[str, str] | None = None) -> dict[str, Any]:
        return self._request_json("POST", url, payload, headers)

    def get_json(self, url: str, headers: dict[str, str] | None = None) -> dict[str, Any]:
        return self._request_json("GET", url, None, headers)

    def put_json(self, url: str, payload: dict[str, Any], headers: dict[str, str] | None = None) -> dict[str, Any]:
        return self._request_json("PUT", url, payload, headers)


class FeishuBitableAdapter:
    """Feishu-compatible datasource adapter.

    The default mode is local mock JSON so tests and first-run demos never need
    real App Secret values. A future network client can reuse the same record
    shape: {"record_id": "...", "fields": {...}}.
    """

    def __init__(self, config: DataSourceConfig, http_client: Any | None = None):
        self.config = config
        self.http_client = http_client or FeishuHttpClient()
        self._tenant_token: str = ""
        self._resolved_table_id: str = ""
        local_path = config.path or config.extra.get("mock_path") or ""
        self.local_path = resolve_source_path(local_path) if local_path else Path()

    def _cfg(self, key: str) -> str:
        value = getattr(self.config, key, "") or self.config.extra.get(key) or ""
        return str(value).strip()

    def _real_mode(self) -> bool:
        return bool(self._cfg("app_id") and self._cfg("app_secret") and self.config.app_token)

    @staticmethod
    def _require_ok(data: dict[str, Any], action: str) -> dict[str, Any]:
        code = data.get("code", 0)
        if code not in (0, "0", None):
            message = data.get("msg") or data.get("message") or "unknown error"
            raise FeishuApiError(f"Feishu {action} failed: code={code}, msg={message}")
        return data

    def _tenant_access_token(self) -> str:
        if self._tenant_token:
            return self._tenant_token
        payload = {"app_id": self._cfg("app_id"), "app_secret": self._cfg("app_secret")}
        data = self._require_ok(
            self.http_client.post_json(f"{OPEN_FEISHU_API}/auth/v3/tenant_access_token/internal", payload),
            "tenant token",
        )
        token = str(data.get("tenant_access_token") or "")
        if not token:
            raise FeishuApiError("Feishu tenant token missing in response")
        self._tenant_token = token
        return token

    def _auth_headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self._tenant_access_token()}"}

    def _bitable_url(self, path: str, params: dict[str, Any] | None = None) -> str:
        base = f"{OPEN_FEISHU_API}/bitable/v1/apps/{parse.quote(self.config.app_token, safe='')}{path}"
        clean_params = {key: value for key, value in (params or {}).items() if value not in ("", None)}
        if clean_params:
            base += "?" + parse.urlencode(clean_params)
        return base

    def _list_tables(self) -> list[dict[str, Any]]:
        data = self._require_ok(self.http_client.get_json(self._bitable_url("/tables"), self._auth_headers()), "list tables")
        payload = data.get("data") if isinstance(data.get("data"), dict) else {}
        items = payload.get("items") if isinstance(payload, dict) else []
        return [item for item in items if isinstance(item, dict)]

    def _table_id(self) -> str:
        if self._resolved_table_id:
            return self._resolved_table_id
        if self.config.table_id:
            self._resolved_table_id = self.config.table_id
            return self._resolved_table_id
        tables = self._list_tables()
        if not tables:
            raise FeishuApiError("Feishu base has no tables or current app cannot read tables")
        self._resolved_table_id = str(tables[0].get("table_id") or "")
        if not self._resolved_table_id:
            raise FeishuApiError("Feishu table_id missing in table list")
        return self._resolved_table_id

    def _list_api_records(self, limit: int | None = None) -> list[DataSourceRecord]:
        table_id = parse.quote(self._table_id(), safe="")
        records: list[DataSourceRecord] = []
        page_token = ""
        while True:
            page_size = min(500, max(1, int(limit or 100)))
            params = {"page_size": page_size, "page_token": page_token, "view_id": self.config.view_id}
            data = self._require_ok(
                self.http_client.get_json(self._bitable_url(f"/tables/{table_id}/records", params), self._auth_headers()),
                "list records",
            )
            payload = data.get("data") if isinstance(data.get("data"), dict) else {}
            items = payload.get("items") if isinstance(payload, dict) else []
            for idx, item in enumerate(items):
                if isinstance(item, dict):
                    records.append(self.normalize_record(item, len(records) + idx + 1))
                    if limit and len(records) >= limit:
                        return records
            if not isinstance(payload, dict) or not payload.get("has_more"):
                return records
            page_token = str(payload.get("page_token") or "")
            if not page_token:
                return records

    def _update_api_record(self, record_id: str, fields: dict[str, Any]) -> None:
        table_id = parse.quote(self._table_id(), safe="")
        safe_record_id = parse.quote(str(record_id), safe="")
        payload = {"fields": dict(fields)}
        self._require_ok(
            self.http_client.put_json(
                self._bitable_url(f"/tables/{table_id}/records/{safe_record_id}"),
                payload,
                self._auth_headers(),
            ),
            "update record",
        )

    @staticmethod
    def normalize_record(item: dict[str, Any], index: int = 0) -> DataSourceRecord:
        fields = item.get("fields") if isinstance(item.get("fields"), dict) else item
        record_id = str(item.get("record_id") or item.get("id") or fields.get("record_id") or f"rec_mock_{index:03d}")
        return DataSourceRecord(record_id=record_id, fields=dict(fields))

    def _load_records(self) -> list[DataSourceRecord]:
        if not self.local_path or not self.local_path.exists():
            return []
        data = json.loads(self.local_path.read_text(encoding="utf-8-sig"))
        if isinstance(data, dict):
            items = data.get("items") or data.get("records") or []
        else:
            items = data
        return [self.normalize_record(item, idx + 1) for idx, item in enumerate(items)]

    def _write_records(self, records: list[DataSourceRecord]) -> None:
        if not self.local_path:
            raise ValueError("Feishu local mock path is required for writeback in local mode")
        self.local_path.parent.mkdir(parents=True, exist_ok=True)
        payload = {"items": [{"record_id": item.record_id, "fields": item.fields} for item in records]}
        self.local_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    def test_connection(self) -> dict[str, Any]:
        if self._real_mode():
            tables = self._list_tables()
            table_id = self._table_id() if tables or self.config.table_id else ""
            return {
                "ok": True,
                "type": "feishu_bitable_api",
                "app_token": self.config.safe_dict().get("app_token"),
                "table_id": table_id,
                "table_count": len(tables),
                "tables": [
                    {"table_id": item.get("table_id"), "name": item.get("name")}
                    for item in tables[:20]
                ],
            }
        records = self._load_records()
        return {
            "ok": True,
            "type": "feishu_bitable_mock",
            "app_token": self.config.safe_dict().get("app_token"),
            "table_id": self.config.table_id,
            "row_count": len(records),
        }

    def preview_fields(self) -> list[str]:
        fields: list[str] = []
        source_records = self._list_api_records(limit=20) if self._real_mode() else self._load_records()[:20]
        for record in source_records:
            for key in record.fields:
                if key not in fields:
                    fields.append(key)
        return fields

    def fetch_pending(self, limit: int | None = None) -> list[DataSourceRecord]:
        records: list[DataSourceRecord] = []
        source_records = self._list_api_records(limit=limit or 500) if self._real_mode() else self._load_records()
        for record in source_records:
            status = coerce_status(record.fields.get(self.config.status_field))
            retry_count = int(float(record.fields.get(self.config.retry_count_field) or 0))
            if status and status != self.config.pending_value:
                continue
            if retry_count > self.config.max_retries:
                continue
            records.append(record)
            if limit and len(records) >= limit:
                break
        return records

    def writeback(self, record_id: str, fields: dict[str, Any]) -> None:
        if self._real_mode():
            self._update_api_record(record_id, fields)
            return
        records = self._load_records()
        for record in records:
            if record.record_id == str(record_id):
                record.fields.update(fields)
                if fields.get(self.config.status_field) in {self.config.failure_value, self.config.manual_review_value}:
                    record.fields[self.config.retry_count_field] = bump_retry_count(record.fields, self.config)
                break
        self._write_records(records)


def build_feishu_bitable_url(app_token: str, table_id: str = "") -> str:
    if not app_token:
        return ""
    url = f"https://feishu.cn/base/{app_token}"
    if table_id:
        url += f"?table={table_id}"
    return url
