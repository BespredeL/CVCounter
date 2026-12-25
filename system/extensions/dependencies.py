# -*- coding: utf-8 -*-
# ! python3

# Developed by: Aleksandr Kireev
# Website: https://bespredel.name

"""Inspect and install Python dependencies declared by local extensions."""
from __future__ import annotations

import os
import re
import subprocess
import sys
import threading
import time
from collections import deque
from collections.abc import Mapping
from importlib import metadata
from typing import Any

_PKG_NAME_RE = re.compile(r"^\s*([A-Za-z0-9][A-Za-z0-9._-]*)")
_DEPS_CACHE_TTL_SECONDS = 60.0
_deps_cache_lock = threading.Lock()
_deps_cache: dict[str, tuple[float, float, dict[str, Any]]] = {}


def invalidate_dependencies_cache(extension_id: str | None = None) -> None:
    """Clear cached dependency inspection results after pip install/uninstall."""
    with _deps_cache_lock:
        if extension_id is None:
            _deps_cache.clear()
        else:
            _deps_cache.pop(extension_id, None)


def _normalize_pkg_name(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def _resolve_requirements_path(location: str, rel_path: Any) -> str | None:
    """Resolve a manifest ``dependencies.python`` path safely inside the extension dir."""
    if not location or not isinstance(rel_path, str):
        return None
    cleaned = rel_path.strip()
    if not cleaned or cleaned.startswith("/") or "\\" in cleaned:
        return None
    parts = cleaned.split("/")
    if any(part in {"", ".", ".."} for part in parts):
        return None
    root = os.path.realpath(location)
    candidate = os.path.realpath(os.path.join(root, cleaned))
    if os.path.commonpath([root, candidate]) != root:
        return None
    return candidate if os.path.isfile(candidate) else None


def _parse_requirements(file_path: str) -> list[str]:
    """Extract requirement specifier lines from a requirements.txt file."""
    specs: list[str] = []
    try:
        with open(file_path, "r", encoding="utf-8") as stream:
            for raw_line in stream:
                line = raw_line.split("#", 1)[0].strip()
                if not line or line.startswith("-"):
                    continue
                specs.append(line)
    except OSError:
        return []
    return specs


def inspect_dependencies(descriptor: Any) -> dict[str, Any]:
    """
    Check installed status of packages declared in ``manifest.dependencies.python``.

    Returns a compact JSON-serializable summary safe for status endpoints.
    """
    deps = getattr(descriptor.manifest, "dependencies", None)
    if not isinstance(deps, Mapping):
        deps = {}
    req_rel = deps.get("python")
    optional = bool(deps.get("optional", False))
    req_path = _resolve_requirements_path(getattr(descriptor, "location", ""), req_rel)
    if not req_path:
        return {
            "has_requirements": False,
            "file": str(req_rel) if isinstance(req_rel, str) else None,
            "optional": optional,
            "packages": [],
            "missing": [],
            "all_installed": True,
        }

    ext_id = str(getattr(descriptor.manifest, "id", "") or req_path)
    try:
        req_mtime = os.path.getmtime(req_path)
    except OSError:
        req_mtime = 0.0
    now = time.monotonic()
    with _deps_cache_lock:
        cached = _deps_cache.get(ext_id)
        if cached is not None and cached[0] == req_mtime and (now - cached[1]) < _DEPS_CACHE_TTL_SECONDS:
            return cached[2]

    packages: list[dict[str, Any]] = []
    missing: list[str] = []
    for spec in _parse_requirements(req_path):
        # Strip environment markers like "; python_version >= '3.10'"
        base_spec = spec.split(";", 1)[0].strip()
        match = _PKG_NAME_RE.match(base_spec)
        if not match:
            continue
        pkg_name = match.group(1)
        installed_version: str | None = None
        installed = False
        for candidate in (pkg_name, _normalize_pkg_name(pkg_name), pkg_name.replace("-", "_")):
            try:
                installed_version = metadata.version(candidate)
                installed = True
                break
            except metadata.PackageNotFoundError:
                continue
        if not installed:
            missing.append(pkg_name)
        packages.append({
            "spec": spec,
            "name": pkg_name,
            "installed": installed,
            "version": installed_version,
        })

    result = {
        "has_requirements": bool(packages),
        "file": str(req_rel),
        "optional": optional,
        "packages": packages,
        "missing": missing,
        "all_installed": len(missing) == 0,
    }
    with _deps_cache_lock:
        _deps_cache[ext_id] = (req_mtime, now, result)
    return result


class ExtensionDependencyInstaller:
    """Runs ``pip install -r <requirements.txt>`` asynchronously per extension."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._jobs: dict[str, dict[str, Any]] = {}

    def status(self, extension_id: str) -> dict[str, Any]:
        """Return the current or last install job status for one extension."""
        with self._lock:
            job = self._jobs.get(extension_id)
            if job is None:
                return {"status": "idle", "logs": [], "error": None, "returncode": None}
            return {
                "status": job["status"],
                "logs": list(job["logs"]),
                "error": job["error"],
                "returncode": job["returncode"],
                "started_at": job["started_at"],
                "finished_at": job["finished_at"],
            }

    def start_install(self, extension_id: str, descriptor: Any) -> tuple[bool, str | None]:
        """Start background pip install for an extension's requirements.txt."""
        deps = getattr(descriptor.manifest, "dependencies", None)
        req_rel = deps.get("python") if isinstance(deps, Mapping) else None
        req_path = _resolve_requirements_path(getattr(descriptor, "location", ""), req_rel)
        if not req_path:
            return False, "Extension has no valid requirements.txt file."

        with self._lock:
            existing = self._jobs.get(extension_id)
            if existing is not None and existing["status"] == "running":
                return False, "Dependency installation is already running for this extension."
            logs: deque[str] = deque(maxlen=200)
            job: dict[str, Any] = {
                "status": "running",
                "logs": logs,
                "error": None,
                "returncode": None,
                "started_at": time.time(),
                "finished_at": None,
            }
            self._jobs[extension_id] = job

        thread = threading.Thread(
            target=self._run_pip,
            args=(extension_id, req_path, job),
            name=f"ext-deps-install-{extension_id}",
            daemon=True,
        )
        thread.start()
        return True, None

    def _prepare_requirements(self, req_path: str) -> tuple[str, str | None]:
        """
        Avoid clobbering an installed ``onnxruntime-gpu`` with CPU ``onnxruntime``.

        When ``onnxruntime-gpu`` is already installed and a requirements file asks
        for ``fast-alpr[onnx]``, pip tries to install CPU ``onnxruntime`` into
        the exact same ``onnxruntime/`` package folder, which can corrupt DLLs
        (especially on Windows while the app is running).
        """
        import tempfile

        try:
            metadata.version("onnxruntime-gpu")
            has_ort_gpu = True
        except metadata.PackageNotFoundError:
            has_ort_gpu = False

        if not has_ort_gpu:
            return req_path, None

        try:
            raw = open(req_path, "r", encoding="utf-8").read()
        except OSError:
            return req_path, None

        if "fast-alpr[onnx]" not in raw:
            return req_path, None

        patched = raw.replace("fast-alpr[onnx]", "fast-alpr[onnx-gpu]")
        fd, temp_path = tempfile.mkstemp(prefix="cv_ext_req_", suffix=".txt")
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            stream.write(patched)
        return temp_path, temp_path

    def _run_pip(self, extension_id: str, req_path: str, job: dict[str, Any]) -> None:
        effective_req, temp_path = self._prepare_requirements(req_path)
        cmd = [sys.executable, "-m", "pip", "install", "--disable-pip-version-check", "-r", effective_req]
        with self._lock:
            if temp_path is not None:
                job["logs"].append("INFO: onnxruntime-gpu detected, using fast-alpr[onnx-gpu] to avoid overwriting GPU runtime.")
            job["logs"].append(f"$ {' '.join(cmd)}")
        try:
            proc = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                bufsize=1,
            )
            assert proc.stdout is not None
            for line in proc.stdout:
                text = line.rstrip()
                if text:
                    with self._lock:
                        job["logs"].append(text)
            returncode = proc.wait(timeout=600)
            with self._lock:
                job["returncode"] = returncode
                job["finished_at"] = time.time()
                if returncode == 0:
                    job["status"] = "done"
                else:
                    job["status"] = "error"
                    job["error"] = f"pip exited with code {returncode}"
            invalidate_dependencies_cache(extension_id)
        except Exception as exc:
            with self._lock:
                job["status"] = "error"
                job["error"] = str(exc)
                job["finished_at"] = time.time()
                job["logs"].append(f"ERROR: {exc}")
        finally:
            if temp_path is not None:
                try:
                    os.unlink(temp_path)
                except OSError:
                    pass


dependency_installer = ExtensionDependencyInstaller()
