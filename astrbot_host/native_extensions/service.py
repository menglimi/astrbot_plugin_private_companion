"""Host helpers for internal services, without independent plugin registration."""

from __future__ import annotations

import json
import os
from pathlib import Path
import threading
import time
from uuid import uuid4

from companion_v2.foundation.async_work import run_sync_work_shielded

_KV_LOCKS_GUARD = threading.Lock()
_KV_LOCKS: dict[Path, threading.Lock] = {}


def _kv_lock_for(path: Path) -> threading.Lock:
    resolved = path.resolve(strict=False)
    with _KV_LOCKS_GUARD:
        lock = _KV_LOCKS.get(resolved)
        if lock is None:
            lock = threading.Lock()
            _KV_LOCKS[resolved] = lock
        return lock


class NativeService:
    async def get_kv_data(self, key, default=None):
        path = self.data_dir / "host-state.json"

        def _read_kv():
            with _kv_lock_for(path):
                try:
                    values = json.loads(path.read_text(encoding="utf-8"))
                except FileNotFoundError:
                    values = {}
                return values.get(key, default)

        return await run_sync_work_shielded(_read_kv)

    async def put_kv_data(self, key, value):
        path = self.data_dir / "host-state.json"

        def _write_kv():
            with _kv_lock_for(path):
                path.parent.mkdir(parents=True, exist_ok=True)
                try:
                    values = json.loads(path.read_text(encoding="utf-8"))
                except FileNotFoundError:
                    values = {}
                values[key] = value
                temporary = path.with_name(f".{path.name}.{uuid4().hex}.tmp")
                payload = json.dumps(values, ensure_ascii=False, indent=2) + "\n"
                try:
                    with temporary.open("w", encoding="utf-8", newline="\n") as handle:
                        handle.write(payload)
                        handle.flush()
                        os.fsync(handle.fileno())
                    for attempt in range(6):
                        try:
                            os.replace(temporary, path)
                            break
                        except PermissionError:
                            if attempt == 5:
                                raise
                            time.sleep(0.015 * (attempt + 1))
                finally:
                    try:
                        temporary.unlink(missing_ok=True)
                    except OSError:
                        pass

        await run_sync_work_shielded(_write_kv)

    def v2_api(self):
        from ..integration_registry import UnifiedCompanionExtensionAPI
        if not hasattr(self, "_v2_api"):
            canonical = getattr(self.controller, "_canonical_extension_api", None)
            if (
                self.controller is not None
                and isinstance(canonical, UnifiedCompanionExtensionAPI)
                and canonical.controller is self.controller
            ):
                self._v2_api = canonical
            else:
                self._v2_api = UnifiedCompanionExtensionAPI(self.controller, claim=False)
        return self._v2_api

    def v2_host_api(self):
        """Return the V2-owned host facade for this native extension.

        Native modules are assembled by the V2 controller.  Keeping this
        lookup on the shared service base makes that ownership explicit and
        avoids the old private-companion plugin bridge terminology.
        """
        return self.v2_api()

    def native_extension(self, extension_id):
        """Resolve another bundled V2 module through the active registry."""
        registry = getattr(self.controller, "native_extensions", None)
        getter = getattr(registry, "active_service", None)
        return getter(extension_id) if callable(getter) else None
