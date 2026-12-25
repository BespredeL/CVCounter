# -*- coding: utf-8 -*-
# ! python3

# Developed by: Aleksandr Kireev
# Website: https://bespredel.name

"""Process-isolated motion heatmap extension for CVCounter."""
from __future__ import annotations

import logging
import queue
import time
from collections.abc import Callable, Mapping
from typing import Any

from extensions.heatmap.engine import (
    CameraHeatmapState,
    live_paths,
)
from system.extensions.contracts import (
    ExtensionContext,
    FramePacket,
    ack_frame_packet,
    attach_frame_packet,
)

logger = logging.getLogger(__name__)


class HeatmapExtension:
    """Accumulate per-camera motion activity heatmaps from FrameBroker frames."""

    def __init__(self, *, clock: Callable[[], float] = time.monotonic) -> None:
        """
        Initialize the heatmap extension.

        Args:
            clock: Clock function.
        """
        self.context: ExtensionContext | None = None
        self._clock = clock
        self._states: dict[str, CameraHeatmapState] = {}
        self._last_processed_mono: dict[str, float] = {}
        self._global_cfg: dict[str, Any] = {}
        self._camera_cfg: dict[str, dict[str, Any]] = {}
        self._persist_interval = 15.0
        self._snapshot_interval = 0.0
        self._emit_interval = 3.0

    def initialize(self, context: ExtensionContext) -> None:
        """
        Configure the extension worker from startup context.

        Args:
            context: Startup context.
        """
        self.context = context
        self._apply_settings(context.config, context.camera_settings)
        self._states.clear()
        self._last_processed_mono.clear()

    def _apply_settings(
        self,
        global_config: Mapping[str, Any] | None,
        camera_settings: Mapping[str, Any] | None,
    ) -> None:
        """
        Apply settings to the extension.

        Args:
            global_config: Global configuration.
            camera_settings: Camera settings.

        Returns:
            None
        """
        self._global_cfg = dict(global_config or {})
        self._persist_interval = max(5.0, min(300.0, float(self._global_cfg.get("persist_interval_sec", 15))))
        self._snapshot_interval = max(0.0, float(self._global_cfg.get("snapshot_interval_sec", 0)))

        parsed_cameras: dict[str, dict[str, Any]] = {}
        for cam_id, raw in (camera_settings or {}).items():
            if not isinstance(raw, Mapping):
                continue
            parsed_cameras[str(cam_id)] = dict(raw)
        self._camera_cfg = parsed_cameras

        for cam_id, state in list(self._states.items()):
            cfg = self._camera_effective_cfg(cam_id)
            state.configure(
                width=int(cfg["grid_width"]),
                height=int(cfg["grid_height"]),
                motion_threshold=int(cfg["motion_threshold"]),
                decay_per_minute=float(cfg["decay_per_minute"]),
                zone=cfg.get("zone"),
            )

    def _camera_effective_cfg(self, camera_id: str) -> dict[str, Any]:
        """
        Get the effective configuration for a camera.

        Args:
            camera_id: Camera ID.

        Returns:
            Effective configuration for a camera.
        """
        cam = self._camera_cfg.get(camera_id, {})

        def _pick(key: str, default: Any) -> Any:
            """
            Return camera override value or fall back to global/default config.

            Args:
                key: Configuration key name.
                default: Fallback value when neither camera nor global config sets it.

            Returns:
                Resolved configuration value.
            """
            val = cam.get(key)
            if val is None or val == "":
                return self._global_cfg.get(key, default)
            return val

        return {
            "enabled": bool(cam.get("enabled", False)),
            "grid_width": int(_pick("grid_width", 160)),
            "grid_height": int(_pick("grid_height", 90)),
            "motion_threshold": int(_pick("motion_threshold", 25)),
            "decay_per_minute": float(_pick("decay_per_minute", 0.0)),
            "process_fps": max(0.5, min(15.0, float(_pick("process_fps", 2.0)))),
            "zone": cam.get("zone"),
        }

    def _get_or_create_state(self, camera_id: str) -> CameraHeatmapState:
        """
        Get or create the state for a camera.

        Args:
            camera_id: Camera ID.

        Returns:
            State for a camera.
        """
        state = self._states.get(camera_id)
        if state is not None:
            return state
        cfg = self._camera_effective_cfg(camera_id)
        state = CameraHeatmapState(
            camera_id,
            width=cfg["grid_width"],
            height=cfg["grid_height"],
            motion_threshold=cfg["motion_threshold"],
            decay_per_minute=cfg["decay_per_minute"],
            zone=cfg.get("zone"),
        )
        if self.context is not None:
            state.load_from_disk(self.context.data_dir)
        state._last_persist_mono = self._clock()
        state._last_emit_mono = self._clock()
        state._last_snapshot_mono = self._clock()
        self._states[camera_id] = state
        return state

    def _check_reset_marker(self, camera_id: str, emit: Callable[[dict[str, Any]], None]) -> None:
        """
        Check for a reset marker and reset the state if found.

        Args:
            camera_id: Camera ID.
            emit: Event emitter.

        Returns:
            None
        """
        if self.context is None:
            return
        marker = live_paths(self.context.data_dir, camera_id)["reset_marker"]
        if marker.is_file():
            try:
                marker.unlink()
            except OSError:
                pass
            state = self._states.get(camera_id)
            if state is not None:
                state.reset()
                state.persist(self.context.data_dir, force=True)
            emit({"type": "reset", "camera_id": camera_id})

    def _handle_host_events(self, emit: Callable[[dict[str, Any]], None]) -> None:
        """
        Handle host events.

        Args:
            emit: Event emitter.

        Returns:
            None
        """
        if self.context is None or self.context.host is None:
            return
        try:
            events = self.context.host.poll_events(limit=50)
        except Exception:
            return
        for event in events:
            name = str(event.get("name") or "")
            payload = event.get("payload") if isinstance(event.get("payload"), Mapping) else {}
            if name == "settings.changed":
                try:
                    fresh = self.context.host.get_config()
                    self._apply_settings(fresh.get("config"), fresh.get("camera_settings"))
                except Exception as exc:
                    logger.debug("[heatmap] Failed to reload config: %s", exc)
            elif name == "counter.reset":
                cam_id = str(payload.get("camera_id") or payload.get("location") or "").strip()
                if cam_id and cam_id in self._states:
                    cam_cfg = self._camera_cfg.get(cam_id, {})
                    if cam_cfg.get("auto_reset_on_save", self._global_cfg.get("auto_reset_on_save", False)):
                        self._states[cam_id].reset()
                        self._states[cam_id].persist(self.context.data_dir, force=True)
                        emit({"type": "reset", "camera_id": cam_id})

    def run(self, stop_event: Any, emit: Callable[[dict[str, Any]], None]) -> None:
        """
        Main worker loop consuming frames and maintaining live heatmaps.

        Args:
            stop_event: Stop event.
            emit: Event emitter.

        Returns:
            None
        """
        if self.context is None:
            return

        if self.context.host is not None:
            try:
                self.context.host.subscribe("settings.changed", "counter.reset", "counter.saved")
            except Exception as exc:
                logger.warning("[heatmap] Host subscribe failed: %s", exc)

        emit({
            "type": "ready",
            "cameras": sorted(cid for cid, cfg in self._camera_cfg.items() if cfg.get("enabled", False)),
        })

        frames = self.context.frames
        while not stop_event.is_set():
            self._handle_host_events(emit)

            # Check reset markers even when no frames arrive.
            for cam_id in list(self._states.keys()):
                self._check_reset_marker(cam_id, emit)

            if frames is None:
                stop_event.wait(0.25)
                continue

            try:
                packet = frames.get(timeout=0.25)
            except queue.Empty:
                self._flush_due_states(emit)
                continue

            try:
                self._process_packet(packet, emit)
            except Exception as exc:
                logger.debug("[heatmap] Frame processing error: %s", exc)
                emit({"type": "processing_error", "error": str(exc)})
            finally:
                ack_frame_packet(packet)

            self._flush_due_states(emit)

        # Final flush on graceful stop.
        self._flush_all()

    def _process_packet(self, packet: FramePacket | Any, emit: Callable[[dict[str, Any]], None]) -> None:
        """
        Process a frame packet and emit events.

        Args:
            packet: Frame packet.
            emit: Event emitter.

        Returns:
            None
        """
        if self.context is None:
            return
        camera_id = str(packet.camera_id)
        cfg = self._camera_effective_cfg(camera_id)
        if not cfg["enabled"]:
            return

        self._check_reset_marker(camera_id, emit)

        now = self._clock()
        min_interval = 1.0 / cfg["process_fps"]
        last_ts = self._last_processed_mono.get(camera_id)
        if last_ts is not None and (now - last_ts) < min_interval:
            return

        attached_frame, closer = attach_frame_packet(packet)
        try:
            if attached_frame is None:
                return

            state = self._get_or_create_state(camera_id)
            meta = state.process_frame(attached_frame, now_mono=now)
            self._last_processed_mono[camera_id] = now

            if (
                state.frames_processed in (1, 4, 8)
                or (now - state._last_persist_mono) >= self._persist_interval
            ):
                state.persist(self.context.data_dir, force=True)

            if (
                state.frames_processed in (1, 4)
                or (now - state._last_emit_mono) >= self._emit_interval
            ):
                state._last_emit_mono = now
                emit({
                    "type": "updated",
                    **meta,
                })

            if self._snapshot_interval > 0 and (now - state._last_snapshot_mono) >= self._snapshot_interval:
                state._last_snapshot_mono = now
                state.persist(self.context.data_dir, force=True)
                emit({
                    "type": "snapshot_requested",
                    "camera_id": camera_id,
                    "trigger": "periodic",
                })
        finally:
            try:
                closer()
            except Exception:
                pass

    def _flush_due_states(self, emit: Callable[[dict[str, Any]], None]) -> None:
        """
        Flush due states.

        Args:
            emit: Event emitter.

        Returns:
            None
        """
        if self.context is None:
            return
        now = self._clock()
        for cam_id, state in list(self._states.items()):
            if state._dirty and (now - state._last_persist_mono) >= self._persist_interval:
                state.persist(self.context.data_dir, force=True)
            if self._snapshot_interval > 0 and state.frames_processed > 3:
                if (now - state._last_snapshot_mono) >= self._snapshot_interval:
                    state._last_snapshot_mono = now
                    state.persist(self.context.data_dir, force=True)
                    emit({
                        "type": "snapshot_requested",
                        "camera_id": cam_id,
                        "trigger": "periodic",
                    })

    def _flush_all(self) -> None:
        """
        Flush all states.

        Returns:
            None
        """
        if self.context is None:
            return
        for state in list(self._states.values()):
            try:
                state.persist(self.context.data_dir, force=True)
            except Exception:
                pass

    def stop(self) -> None:
        """
        Stop the extension.

        Returns:
            None
        """
        self._flush_all()

    def shutdown(self) -> None:
        """
        Shutdown the extension.

        Returns:
            None
        """
        self._flush_all()
