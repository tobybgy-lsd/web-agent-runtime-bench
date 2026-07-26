"""Local Web RPA production helpers used by the console."""

from .models import Step, StepTarget, Task, TaskResult
from .business_runner import PlaywrightTemplateRunner, RecordedDraftRunner, WebBusinessRunner
from .browser_backends import BrowserBackendStatus, browser_backend_status_payload, detect_browser_backends
from .browseract_adapter import (
    BrowserActAdapter,
    BrowserActCapabilityReport,
    BrowserActCommandResult,
    BrowserActError,
    BrowserActUnavailableError,
)
from .playwright_runner import PlaywrightRealRunner
from .templates import get_web_template, list_web_templates
from .tasks import WebRpaTaskQueue
from .variables import resolve_variables, suggest_variable_bindings

__all__ = [
    "PlaywrightTemplateRunner",
    "PlaywrightRealRunner",
    "RecordedDraftRunner",
    "Step",
    "StepTarget",
    "Task",
    "TaskResult",
    "WebRpaTaskQueue",
    "WebBusinessRunner",
    "BrowserBackendStatus",
    "BrowserActAdapter",
    "BrowserActCapabilityReport",
    "BrowserActCommandResult",
    "BrowserActError",
    "BrowserActUnavailableError",
    "browser_backend_status_payload",
    "detect_browser_backends",
    "get_web_template",
    "list_web_templates",
    "resolve_variables",
    "suggest_variable_bindings",
]
