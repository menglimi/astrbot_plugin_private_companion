"""Cross-platform runtime helpers for companion_v2 and host integration."""

from __future__ import annotations

from .windows_job_object import (
    DEFAULT_JOB_LIMIT_FLAGS,
    JOB_OBJECT_LIMIT_BREAKAWAY_OK,
    JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE,
    WindowsJobObject,
    attach_process_to_host_job,
    close_host_job_object,
    get_host_job_object,
    run_subprocess_in_host_job,
)

__all__ = (
    "DEFAULT_JOB_LIMIT_FLAGS",
    "JOB_OBJECT_LIMIT_BREAKAWAY_OK",
    "JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE",
    "WindowsJobObject",
    "attach_process_to_host_job",
    "close_host_job_object",
    "get_host_job_object",
    "run_subprocess_in_host_job",
)
