"""Keep the bundled Python dependency set for a local Laya checkpoint."""

from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys
import threading
import weakref


def _stop(process):
    if process.poll() is None:
        process.kill()
    process.wait()
    process.stdin.close()
    process.stdout.close()


class IsolatedLayaRouter:
    """The client's single inference thread owns the request/response stream."""

    def __init__(self, local_model_path):
        self._path = str(local_model_path)
        self._process = None
        self._cleanup = None
        self._lifecycle = threading.Lock()
        self._closed = False
        self.device = ""

    def load(self, model):
        with self._lifecycle:
            if self._closed:
                raise RuntimeError("Laya worker closed")
            if self._process is not None and self._process.poll() is None:
                return self
            if self._cleanup is not None:
                self._cleanup()
            self._process = subprocess.Popen(
                [sys.executable, "-I", "-B", "-X", "utf8", str(Path(__file__).resolve())],
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                encoding="utf-8", creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                env={**os.environ, "HF_HUB_OFFLINE": "1", "TRANSFORMERS_OFFLINE": "1"},
            )
            # A checkpoint switch can retire this router before plugin shutdown.
            self._cleanup = weakref.finalize(self, _stop, self._process)
        try:
            self.device = self._request({"path": self._path, "model": model})
        except Exception:
            self._cleanup()
            raise
        return self

    def _request(self, data):
        process = self._process
        process.stdin.write(json.dumps(data, ensure_ascii=False) + "\n")
        process.stdin.flush()
        line = process.stdout.readline()
        if not line:
            raise RuntimeError("Laya worker exited")
        reply = json.loads(line)
        if "error" in reply:
            raise RuntimeError("Laya worker: " + reply["error"])
        return reply["result"]

    def predict(self, state, questions, *, model):
        return self._request({"state": state, "questions": questions})

    def close(self):
        with self._lifecycle:
            self._closed = True
            if self._cleanup is not None:
                self._cleanup()


def _serve():
    # stdout is used only for the local JSON protocol, including during imports.
    output = sys.stdout
    sys.stdout = sys.stderr
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from astrbot_host import laya_client

    path = None
    for line in sys.stdin:
        try:
            request = json.loads(line)
            if path is None:
                if request["model"] != laya_client.DEFAULT_MODEL:
                    raise ValueError("Unknown checkpoint")
                path = request["path"]
                result = laya_client._load_local_model(path)
            else:
                # The parent has already rendered the input format.
                result = laya_client._local_predict(
                    request["state"], request["questions"], local_model_path=path, raw_state=True,
                )
            response = json.dumps({"result": result}, ensure_ascii=False)
        except Exception as error:
            response = json.dumps({"error": type(error).__name__})
        print(response, file=output, flush=True)


if __name__ == "__main__":
    _serve()
