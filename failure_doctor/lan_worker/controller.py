from __future__ import annotations

import base64
import hashlib
import json
import os
import secrets
import threading
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable


STATE_SCHEMA = "failure_doctor_lan_worker/v1"
MAX_CHUNK_BYTES = 1024 * 1024
MAX_EVIDENCE_BYTES = 256 * 1024 * 1024


class WorkerProtocolError(ValueError):
    def __init__(self, message: str, *, status: int = 400) -> None:
        super().__init__(message)
        self.status = status


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _parse_time(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(timezone.utc)
    except ValueError:
        return None


def _hash_secret(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _safe_name(value: str, *, label: str) -> str:
    name = Path(str(value or "")).name
    if not name or name in {".", ".."} or name != value:
        raise WorkerProtocolError(f"Invalid {label}")
    safe = "".join(ch if ch.isalnum() or ch in "._-" else "_" for ch in name)[:120]
    if not safe:
        raise WorkerProtocolError(f"Invalid {label}")
    return safe


def _default_state() -> dict[str, Any]:
    return {
        "schema_version": STATE_SCHEMA,
        "next_fence_token": 1,
        "pairing_codes": {},
        "workers": {},
        "tasks": {},
        "leases": {},
    }


class LanWorkerController:
    """Persistent controller for pairing, leases, logs, evidence, and resume state."""

    def __init__(
        self,
        workspace: str | Path,
        *,
        clock: Callable[[], datetime] | None = None,
        heartbeat_timeout_seconds: int = 45,
    ) -> None:
        self.workspace = Path(workspace).expanduser().resolve()
        self.root = self.workspace / "lan_worker"
        self.state_path = self.root / "state.json"
        self.logs_dir = self.root / "logs"
        self.evidence_dir = self.root / "evidence"
        self._clock = clock or _utc_now
        self.heartbeat_timeout_seconds = max(5, int(heartbeat_timeout_seconds))
        self._lock = threading.RLock()
        self.root.mkdir(parents=True, exist_ok=True)
        self.logs_dir.mkdir(exist_ok=True)
        self.evidence_dir.mkdir(exist_ok=True)
        if not self.state_path.exists():
            self._save(_default_state())

    def _now(self) -> datetime:
        value = self._clock()
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)

    def _load(self) -> dict[str, Any]:
        try:
            state = json.loads(self.state_path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            state = _default_state()
        except json.JSONDecodeError as exc:
            raise WorkerProtocolError("LAN Worker state is corrupted", status=500) from exc
        except OSError as exc:
            raise WorkerProtocolError("LAN Worker state cannot be read", status=500) from exc
        if state.get("schema_version") != STATE_SCHEMA:
            raise WorkerProtocolError("Unsupported LAN Worker state schema", status=409)
        default = _default_state()
        for key, value in default.items():
            state.setdefault(key, value)
        return state

    def _save(self, state: dict[str, Any]) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        temp = self.state_path.with_suffix(f".{uuid.uuid4().hex}.tmp")
        temp.write_text(json.dumps(state, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        try:
            os.chmod(temp, 0o600)
        except OSError:
            pass
        temp.replace(self.state_path)

    def _authenticate(self, state: dict[str, Any], token: str) -> tuple[str, dict[str, Any]]:
        token_hash = _hash_secret(str(token or ""))
        for worker_id, worker in state["workers"].items():
            if secrets.compare_digest(str(worker.get("token_hash") or ""), token_hash):
                if worker.get("revoked_at"):
                    raise WorkerProtocolError("Worker credential has been revoked", status=403)
                return worker_id, worker
        raise WorkerProtocolError("Invalid worker credential", status=403)

    def _active_lease(
        self,
        state: dict[str, Any],
        lease_id: str,
        worker_id: str,
        fence_token: int | None = None,
    ) -> dict[str, Any]:
        lease = state["leases"].get(lease_id)
        if not lease or lease.get("worker_id") != worker_id:
            raise WorkerProtocolError("Lease not found", status=404)
        if lease.get("status") != "active":
            raise WorkerProtocolError("Lease is no longer active", status=409)
        if fence_token is not None and int(lease.get("fence_token") or 0) != int(fence_token):
            raise WorkerProtocolError("Stale fencing token", status=409)
        expires_at = _parse_time(lease.get("expires_at"))
        if not expires_at or expires_at <= self._now():
            raise WorkerProtocolError("Lease has expired", status=409)
        return lease

    def _worker_view(self, worker_id: str, worker: dict[str, Any]) -> dict[str, Any]:
        last_seen = _parse_time(worker.get("last_seen_at"))
        online = bool(last_seen and (self._now() - last_seen).total_seconds() <= self.heartbeat_timeout_seconds)
        return {
            "worker_id": worker_id,
            "name": worker.get("name", ""),
            "status": "revoked" if worker.get("revoked_at") else ("online" if online else "offline"),
            "registered_at": worker.get("registered_at", ""),
            "last_seen_at": worker.get("last_seen_at", ""),
            "capabilities": worker.get("capabilities", {}),
            "runtime": worker.get("runtime", {}),
            "active_lease_id": worker.get("active_lease_id", ""),
            "revoked_at": worker.get("revoked_at", ""),
        }

    def create_pairing_code(self, *, ttl_seconds: int = 300, label: str = "") -> dict[str, Any]:
        with self._lock:
            state = self._load()
            now = self._now()
            code = secrets.token_urlsafe(16)
            expires_at = now + timedelta(seconds=max(30, min(int(ttl_seconds), 1800)))
            state["pairing_codes"][_hash_secret(code)] = {
                "created_at": _iso(now),
                "expires_at": _iso(expires_at),
                "label": str(label or "")[:120],
                "used_at": "",
            }
            self._save(state)
            return {"pairing_code": code, "expires_at": _iso(expires_at), "label": str(label or "")[:120]}

    def register_worker(self, pairing_code: str, payload: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            state = self._load()
            record = state["pairing_codes"].get(_hash_secret(str(pairing_code or "")))
            now = self._now()
            if not record or record.get("used_at"):
                raise WorkerProtocolError("Pairing code is invalid or already used", status=403)
            if (_parse_time(record.get("expires_at")) or now) <= now:
                raise WorkerProtocolError("Pairing code has expired", status=403)
            name = str(payload.get("name") or "").strip()
            if not name:
                raise WorkerProtocolError("Worker name is required")
            worker_id = f"worker-{uuid.uuid4().hex[:12]}"
            token = secrets.token_urlsafe(32)
            capabilities = payload.get("capabilities") if isinstance(payload.get("capabilities"), dict) else {}
            state["workers"][worker_id] = {
                "name": name[:120],
                "token_hash": _hash_secret(token),
                "registered_at": _iso(now),
                "last_seen_at": _iso(now),
                "capabilities": capabilities,
                "runtime": payload.get("runtime") if isinstance(payload.get("runtime"), dict) else {},
                "active_lease_id": "",
                "revoked_at": "",
            }
            record["used_at"] = _iso(now)
            record["worker_id"] = worker_id
            self._save(state)
            return {"worker_id": worker_id, "worker_token": token, "registered_at": _iso(now)}

    def heartbeat(self, token: str, payload: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            state = self._load()
            self._reap_expired_locked(state)
            worker_id, worker = self._authenticate(state, token)
            worker["last_seen_at"] = _iso(self._now())
            if isinstance(payload.get("capabilities"), dict):
                worker["capabilities"] = payload["capabilities"]
            if isinstance(payload.get("runtime"), dict):
                worker["runtime"] = payload["runtime"]
            state["workers"][worker_id] = worker
            self._save(state)
            return self._worker_view(worker_id, worker)

    def list_workers(self) -> list[dict[str, Any]]:
        with self._lock:
            state = self._load()
            self._reap_expired_locked(state)
            self._save(state)
            return [self._worker_view(worker_id, worker) for worker_id, worker in state["workers"].items()]

    def revoke_worker(self, worker_id: str) -> dict[str, Any]:
        with self._lock:
            state = self._load()
            worker = state["workers"].get(worker_id)
            if not worker:
                raise WorkerProtocolError("Worker not found", status=404)
            worker["revoked_at"] = _iso(self._now())
            active_id = str(worker.get("active_lease_id") or "")
            if active_id and active_id in state["leases"]:
                self._expire_lease_locked(state, state["leases"][active_id], reason="worker_revoked")
            worker["active_lease_id"] = ""
            self._save(state)
            return self._worker_view(worker_id, worker)

    def enqueue_task(self, payload: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            state = self._load()
            task_type = str(payload.get("task_type") or "").strip()
            if not task_type or any(ch not in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789._-" for ch in task_type):
                raise WorkerProtocolError("A safe task_type is required")
            idempotency_key = str(payload.get("idempotency_key") or "").strip()
            if not idempotency_key:
                raise WorkerProtocolError("idempotency_key is required")
            task_payload = payload.get("payload") if isinstance(payload.get("payload"), dict) else {}
            required = payload.get("required_capabilities")
            if not isinstance(required, list):
                required = []
            request_hash = hashlib.sha256(json.dumps({
                "task_type": task_type,
                "payload": task_payload,
                "required_capabilities": required,
            }, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()
            for task in state["tasks"].values():
                if task.get("idempotency_key") == idempotency_key:
                    if task.get("request_hash") and task.get("request_hash") != request_hash:
                        raise WorkerProtocolError(
                            "Idempotency key is already used by a different task request",
                            status=409,
                        )
                    return dict(task)
            now = self._now()
            task_id = f"task-{uuid.uuid4().hex[:16]}"
            task = {
                "task_id": task_id,
                "task_type": task_type,
                "payload": task_payload,
                "required_capabilities": [str(item) for item in required if str(item)],
                "idempotency_key": idempotency_key[:200],
                "request_hash": request_hash,
                "priority": int(payload.get("priority") or 0),
                "status": "queued",
                "created_at": _iso(now),
                "updated_at": _iso(now),
                "attempt": 0,
                "max_attempts": max(1, min(int(payload.get("max_attempts") or 3), 20)),
                "requires_evidence": bool(payload.get("requires_evidence", True)),
                "checkpoint": {},
                "lease_id": "",
                "result": {},
                "error": "",
            }
            state["tasks"][task_id] = task
            self._save(state)
            return dict(task)

    def _supports(self, worker: dict[str, Any], required: list[str]) -> bool:
        capabilities = worker.get("capabilities") if isinstance(worker.get("capabilities"), dict) else {}
        return all(bool(capabilities.get(name)) for name in required)

    def _reap_expired_locked(self, state: dict[str, Any]) -> list[str]:
        now = self._now()
        expired: list[str] = []
        for lease in list(state["leases"].values()):
            expiry = _parse_time(lease.get("expires_at"))
            if lease.get("status") == "active" and expiry and expiry <= now:
                expired.append(str(lease.get("lease_id") or ""))
                self._expire_lease_locked(state, lease, reason="lease_expired")
        return expired

    def _expire_lease_locked(self, state: dict[str, Any], lease: dict[str, Any], *, reason: str) -> None:
        lease["status"] = "expired"
        lease["expired_at"] = _iso(self._now())
        lease["error"] = reason
        task = state["tasks"].get(str(lease.get("task_id") or ""), {})
        if task:
            task["lease_id"] = ""
            task["updated_at"] = _iso(self._now())
            if int(task.get("attempt") or 0) < int(task.get("max_attempts") or 1):
                task["status"] = "queued"
            else:
                task["status"] = "failed"
                task["error"] = "Lease expired and retry limit was reached"
        worker = state["workers"].get(str(lease.get("worker_id") or ""), {})
        if worker and worker.get("active_lease_id") == lease.get("lease_id"):
            worker["active_lease_id"] = ""

    def acquire_lease(self, token: str, *, ttl_seconds: int = 30) -> dict[str, Any]:
        with self._lock:
            state = self._load()
            self._reap_expired_locked(state)
            worker_id, worker = self._authenticate(state, token)
            active_id = str(worker.get("active_lease_id") or "")
            if active_id:
                lease = state["leases"].get(active_id)
                if lease and lease.get("status") == "active":
                    task = state["tasks"][lease["task_id"]]
                    self._save(state)
                    return {"lease": dict(lease), "task": dict(task), "resumed": True}
            candidates = [
                task for task in state["tasks"].values()
                if task.get("status") == "queued" and self._supports(worker, task.get("required_capabilities") or [])
            ]
            if not candidates:
                worker["last_seen_at"] = _iso(self._now())
                self._save(state)
                return {"lease": None, "task": None, "resumed": False}
            candidates.sort(key=lambda item: (-int(item.get("priority") or 0), item.get("created_at", "")))
            task = candidates[0]
            now = self._now()
            ttl = max(1, min(int(ttl_seconds), 300))
            fence = int(state.get("next_fence_token") or 1)
            state["next_fence_token"] = fence + 1
            lease_id = f"lease-{uuid.uuid4().hex[:16]}"
            lease = {
                "lease_id": lease_id,
                "task_id": task["task_id"],
                "worker_id": worker_id,
                "fence_token": fence,
                "status": "active",
                "acquired_at": _iso(now),
                "renewed_at": _iso(now),
                "expires_at": _iso(now + timedelta(seconds=ttl)),
                "ttl_seconds": ttl,
                "last_log_seq": 0,
                "evidence": {},
            }
            task["status"] = "leased"
            task["attempt"] = int(task.get("attempt") or 0) + 1
            task["lease_id"] = lease_id
            task["last_worker_id"] = worker_id
            task["updated_at"] = _iso(now)
            worker["active_lease_id"] = lease_id
            worker["last_seen_at"] = _iso(now)
            state["leases"][lease_id] = lease
            self._save(state)
            return {"lease": dict(lease), "task": dict(task), "resumed": bool(task.get("checkpoint"))}

    def renew_lease(self, token: str, lease_id: str, fence_token: int, *, ttl_seconds: int | None = None) -> dict[str, Any]:
        with self._lock:
            state = self._load()
            worker_id, worker = self._authenticate(state, token)
            lease = self._active_lease(state, lease_id, worker_id, fence_token)
            ttl = max(1, min(int(ttl_seconds or lease.get("ttl_seconds") or 30), 300))
            now = self._now()
            lease["renewed_at"] = _iso(now)
            lease["expires_at"] = _iso(now + timedelta(seconds=ttl))
            lease["ttl_seconds"] = ttl
            worker["last_seen_at"] = _iso(now)
            self._save(state)
            return dict(lease)

    def append_logs(self, token: str, lease_id: str, fence_token: int, entries: list[dict[str, Any]]) -> dict[str, Any]:
        with self._lock:
            state = self._load()
            worker_id, _worker = self._authenticate(state, token)
            lease = self._active_lease(state, lease_id, worker_id, fence_token)
            last_seq = int(lease.get("last_log_seq") or 0)
            accepted: list[dict[str, Any]] = []
            for entry in entries:
                seq = int(entry.get("seq") or 0)
                if seq <= last_seq:
                    continue
                if seq != last_seq + 1:
                    raise WorkerProtocolError(f"Log sequence gap: expected {last_seq + 1}, got {seq}", status=409)
                accepted.append({
                    "seq": seq,
                    "time": str(entry.get("time") or _iso(self._now())),
                    "level": str(entry.get("level") or "info")[:20],
                    "step_id": str(entry.get("step_id") or "")[:120],
                    "message": str(entry.get("message") or "")[:8000],
                })
                last_seq = seq
            if accepted:
                log_path = self.logs_dir / f"{_safe_name(lease_id, label='lease id')}.jsonl"
                with log_path.open("a", encoding="utf-8") as handle:
                    for entry in accepted:
                        handle.write(json.dumps(entry, ensure_ascii=False) + "\n")
            lease["last_log_seq"] = last_seq
            self._save(state)
            return {"accepted": len(accepted), "last_log_seq": last_seq}

    def save_checkpoint(self, token: str, lease_id: str, fence_token: int, checkpoint: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            state = self._load()
            worker_id, _worker = self._authenticate(state, token)
            lease = self._active_lease(state, lease_id, worker_id, fence_token)
            task = state["tasks"][lease["task_id"]]
            cursor = int(checkpoint.get("cursor") or 0)
            previous = int((task.get("checkpoint") or {}).get("cursor") or 0)
            if cursor < previous:
                raise WorkerProtocolError("Checkpoint cursor cannot move backwards", status=409)
            completed_steps = checkpoint.get("completed_steps")
            if not isinstance(completed_steps, list):
                completed_steps = []
            safe_checkpoint = {
                "cursor": cursor,
                "step_id": str(checkpoint.get("step_id") or "")[:120],
                "completed_steps": [str(item)[:120] for item in completed_steps][-1000:],
                "resume_data": checkpoint.get("resume_data") if isinstance(checkpoint.get("resume_data"), dict) else {},
                "saved_at": _iso(self._now()),
                "fence_token": int(fence_token),
            }
            task["checkpoint"] = safe_checkpoint
            task["updated_at"] = _iso(self._now())
            self._save(state)
            return dict(safe_checkpoint)

    def declare_evidence(self, token: str, lease_id: str, fence_token: int, files: list[dict[str, Any]]) -> dict[str, Any]:
        with self._lock:
            state = self._load()
            worker_id, _worker = self._authenticate(state, token)
            lease = self._active_lease(state, lease_id, worker_id, fence_token)
            declared: dict[str, Any] = {}
            for item in files:
                name = _safe_name(str(item.get("name") or ""), label="evidence name")
                size = int(item.get("size") or 0)
                digest = str(item.get("sha256") or "").lower()
                total_chunks = int(item.get("total_chunks") or 0)
                if size < 0 or size > MAX_EVIDENCE_BYTES:
                    raise WorkerProtocolError("Evidence file size is outside the allowed range")
                if len(digest) != 64 or any(ch not in "0123456789abcdef" for ch in digest):
                    raise WorkerProtocolError("Evidence sha256 is invalid")
                if total_chunks < 1 or total_chunks > 4096:
                    raise WorkerProtocolError("Evidence total_chunks is invalid")
                declared[name] = {
                    "name": name,
                    "size": size,
                    "sha256": digest,
                    "total_chunks": total_chunks,
                    "received_chunks": [],
                    "complete": False,
                    "path": "",
                }
            lease["evidence"] = declared
            self._save(state)
            return {"files": list(declared.values())}

    def upload_evidence_chunk(
        self,
        token: str,
        lease_id: str,
        fence_token: int,
        *,
        name: str,
        chunk_index: int,
        data_base64: str,
        chunk_sha256: str,
    ) -> dict[str, Any]:
        with self._lock:
            state = self._load()
            worker_id, _worker = self._authenticate(state, token)
            lease = self._active_lease(state, lease_id, worker_id, fence_token)
            safe_name = _safe_name(name, label="evidence name")
            record = (lease.get("evidence") or {}).get(safe_name)
            if not record:
                raise WorkerProtocolError("Evidence file was not declared", status=404)
            index = int(chunk_index)
            if index < 0 or index >= int(record["total_chunks"]):
                raise WorkerProtocolError("Evidence chunk index is invalid")
            try:
                data = base64.b64decode(data_base64, validate=True)
            except Exception as exc:
                raise WorkerProtocolError("Evidence chunk is not valid base64") from exc
            if len(data) > MAX_CHUNK_BYTES:
                raise WorkerProtocolError("Evidence chunk exceeds 1 MiB")
            digest = hashlib.sha256(data).hexdigest()
            if not secrets.compare_digest(digest, str(chunk_sha256 or "").lower()):
                raise WorkerProtocolError("Evidence chunk sha256 mismatch", status=409)
            task_dir = (
                self.evidence_dir
                / _safe_name(str(lease["task_id"]), label="task id")
                / _safe_name(lease_id, label="lease id")
                / safe_name
            )
            task_dir.mkdir(parents=True, exist_ok=True)
            chunk_path = task_dir / f"chunk-{index:06d}.part"
            if chunk_path.exists() and hashlib.sha256(chunk_path.read_bytes()).hexdigest() != digest:
                raise WorkerProtocolError("Evidence chunk conflicts with an existing upload", status=409)
            chunk_path.write_bytes(data)
            received = sorted(set([*record.get("received_chunks", []), index]))
            record["received_chunks"] = received
            if len(received) == int(record["total_chunks"]):
                final_temp = task_dir / "assembled.tmp"
                with final_temp.open("wb") as output:
                    for part_index in range(int(record["total_chunks"])):
                        part = task_dir / f"chunk-{part_index:06d}.part"
                        if not part.exists():
                            raise WorkerProtocolError("Evidence upload is incomplete", status=409)
                        output.write(part.read_bytes())
                final_digest = hashlib.sha256(final_temp.read_bytes()).hexdigest()
                if final_temp.stat().st_size != int(record["size"]) or not secrets.compare_digest(final_digest, record["sha256"]):
                    final_temp.unlink(missing_ok=True)
                    raise WorkerProtocolError("Assembled evidence hash or size mismatch", status=409)
                final_path = task_dir / safe_name
                final_temp.replace(final_path)
                record["complete"] = True
                record["path"] = str(final_path)
            lease["evidence"][safe_name] = record
            self._save(state)
            return {"name": safe_name, "received_chunks": received, "complete": bool(record.get("complete"))}

    def complete_lease(
        self,
        token: str,
        lease_id: str,
        fence_token: int,
        payload: dict[str, Any],
    ) -> dict[str, Any]:
        with self._lock:
            state = self._load()
            worker_id, worker = self._authenticate(state, token)
            lease = self._active_lease(state, lease_id, worker_id, fence_token)
            task = state["tasks"][lease["task_id"]]
            outcome = str(payload.get("outcome") or "").lower()
            if outcome not in {"success", "failure", "manual_review"}:
                raise WorkerProtocolError("outcome must be success, failure, or manual_review")
            contract = payload.get("success_contract") if isinstance(payload.get("success_contract"), dict) else {}
            if outcome == "success" and contract.get("passed") is not True:
                raise WorkerProtocolError("Successful completion requires a passed success contract", status=409)
            evidence_records = list((lease.get("evidence") or {}).values())
            if outcome == "success" and task.get("requires_evidence"):
                if not evidence_records or any(not item.get("complete") for item in evidence_records):
                    raise WorkerProtocolError("Successful completion requires complete declared evidence", status=409)
            retryable = outcome == "failure" and bool(payload.get("retryable"))
            if retryable and int(task.get("attempt") or 0) < int(task.get("max_attempts") or 1):
                task["status"] = "queued"
                task["lease_id"] = ""
            else:
                task["status"] = {"success": "succeeded", "failure": "failed", "manual_review": "manual_review"}[outcome]
                task["lease_id"] = ""
                task["finished_at"] = _iso(self._now())
            task["updated_at"] = _iso(self._now())
            task["result"] = payload.get("result") if isinstance(payload.get("result"), dict) else {}
            task["success_contract"] = contract
            task["error"] = str(payload.get("error") or "")[:8000]
            task["evidence"] = evidence_records
            lease["status"] = "completed"
            lease["completed_at"] = _iso(self._now())
            lease["outcome"] = outcome
            worker["active_lease_id"] = ""
            worker["last_seen_at"] = _iso(self._now())
            self._save(state)
            return dict(task)

    def get_task(self, task_id: str) -> dict[str, Any]:
        with self._lock:
            state = self._load()
            self._reap_expired_locked(state)
            task = state["tasks"].get(task_id)
            if not task:
                raise WorkerProtocolError("Task not found", status=404)
            self._save(state)
            return dict(task)

    def list_tasks(self, *, limit: int = 100) -> list[dict[str, Any]]:
        with self._lock:
            state = self._load()
            self._reap_expired_locked(state)
            self._save(state)
            tasks = list(state["tasks"].values())
            tasks.sort(key=lambda item: item.get("created_at", ""), reverse=True)
            return [dict(item) for item in tasks[: max(1, min(int(limit), 500))]]

    def read_task_logs(self, task_id: str, *, limit: int = 1000) -> list[dict[str, Any]]:
        with self._lock:
            state = self._load()
            if task_id not in state["tasks"]:
                raise WorkerProtocolError("Task not found", status=404)
            lease_ids = [
                lease_id for lease_id, lease in state["leases"].items()
                if lease.get("task_id") == task_id
            ]
            entries: list[dict[str, Any]] = []
            for lease_id in lease_ids:
                path = self.logs_dir / f"{_safe_name(lease_id, label='lease id')}.jsonl"
                if not path.exists():
                    continue
                for line in path.read_text(encoding="utf-8").splitlines():
                    try:
                        entry = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    entry["lease_id"] = lease_id
                    entries.append(entry)
            return entries[-max(1, min(int(limit), 5000)):]
