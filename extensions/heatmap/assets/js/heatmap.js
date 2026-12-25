/**
 * CVCounter Heatmap extension.
 * Handles heatmap visualization, live preview, snapshot management,
 * and download.
 *
 * Developed by: Aleksandr Kireev
 * Website: https://bespredel.name
 */

(function () {
    "use strict";

    const sdk = window.CVCounterExtensions;
    if (!sdk || typeof sdk.forExtension !== "function") {
        return;
    }
    const ext = sdk.forExtension("heatmap");

    function buildImageUrl(cameraId, opts) {
        const params = new URLSearchParams();
        if (opts.colormap) params.set("colormap", opts.colormap);
        if (opts.alpha !== undefined) params.set("alpha", String(opts.alpha));
        if (opts.blur !== undefined) params.set("blur", String(opts.blur));
        params.set("bg", opts.bg ? "1" : "0");
        if (opts.download) params.set("download", "1");
        params.set("_t", String(Date.now()));
        return `/extensions/heatmap/image/${encodeURIComponent(cameraId)}.png?${params.toString()}`;
    }

    function initWidget(root) {
        if (!root || root.dataset.heatmapInit === "1") return;
        root.dataset.heatmapInit = "1";

        const cameraId = root.dataset.cameraId || "";
        const img = root.querySelector("[data-heatmap-widget-img]");
        const framesBadge = root.querySelector("[data-heatmap-widget-frames]");
        const resetBtn = root.querySelector("[data-heatmap-widget-reset]");
        const collapseEl = root.querySelector("#collapseHeatmapWidget");

        function refreshPreview() {
            if (!cameraId || !img) return;
            img.src = buildImageUrl(cameraId, { bg: true });
        }

        if (cameraId) {
            ext.on("extension.heatmap.updated", (event) => {
                const payload = (event && event.payload) || {};
                if (String(payload.camera_id || "") !== cameraId) return;
                if (framesBadge) {
                    framesBadge.textContent = String(payload.frames_processed || 0);
                }
                if (collapseEl && collapseEl.classList.contains("show")) {
                    refreshPreview();
                }
            });

            ext.on("extension.heatmap.reset", (event) => {
                const payload = (event && event.payload) || {};
                if (String(payload.camera_id || "") !== cameraId) return;
                if (framesBadge) framesBadge.textContent = "0";
                refreshPreview();
            });
        }

        if (collapseEl) {
            collapseEl.addEventListener("shown.bs.collapse", refreshPreview);
        }

        if (resetBtn && cameraId) {
            resetBtn.addEventListener("click", async () => {
                const confirmText = root.dataset.confirmReset || "Reset heatmap?";
                const confirmed = await ext.confirm({
                    title: resetBtn.textContent.trim() || "Reset",
                    message: confirmText,
                    confirmText: resetBtn.textContent.trim() || "Reset",
                    tone: "danger",
                });
                if (!confirmed) return;
                try {
                    await ext.fetchJson(`/reset/${encodeURIComponent(cameraId)}`, { method: "POST" });
                    if (framesBadge) framesBadge.textContent = "0";
                    refreshPreview();
                    ext.toast(root.dataset.resetMsg || "Heatmap reset", "success");
                } catch (err) {
                    ext.toast(String(err.message || err), "danger");
                }
            });
        }
    }

    function initViewer(root) {
        if (!root || root.dataset.heatmapViewerInit === "1") return;
        root.dataset.heatmapViewerInit = "1";

        const cameraSelect = root.querySelector("#heatmapCameraSelect");
        const colormapSelect = root.querySelector("#heatmapColormapSelect");
        const alphaRange = root.querySelector("#heatmapAlphaRange");
        const blurRange = root.querySelector("#heatmapBlurRange");
        const alphaVal = root.querySelector("[data-heatmap-alpha-val]");
        const blurVal = root.querySelector("[data-heatmap-blur-val]");
        const bgToggle = root.querySelector("#heatmapBgToggle");
        const autoToggle = root.querySelector("#heatmapAutoRefresh");
        const liveImg = root.querySelector("#heatmapLiveImage");
        const downloadLink = root.querySelector("[data-heatmap-download]");
        const refreshBtn = root.querySelector("[data-heatmap-refresh]");
        const saveBtn = root.querySelector("[data-heatmap-save-snapshot]");
        const resetBtn = root.querySelector("[data-heatmap-reset]");

        const statFrames = root.querySelector("[data-heatmap-stat-frames]");
        const statActive = root.querySelector("[data-heatmap-stat-active]");
        const statMotion = root.querySelector("[data-heatmap-stat-motion]");
        const statPeak = root.querySelector("[data-heatmap-stat-peak]");
        const statUpdated = root.querySelector("[data-heatmap-stat-updated]");
        const snapGrid = root.querySelector("[data-heatmap-snapshot-grid]");
        const snapCount = root.querySelector("[data-heatmap-snapshot-count]");

        const cameraId = root.dataset.cameraId || "";

        function currentOptions() {
            return {
                colormap: colormapSelect ? colormapSelect.value : "inferno",
                alpha: alphaRange ? parseFloat(alphaRange.value) : 0.65,
                blur: blurRange ? parseFloat(blurRange.value) : 3.0,
                bg: bgToggle ? bgToggle.checked : true,
            };
        }

        function updateDownloadLink() {
            if (!downloadLink || !cameraId) return;
            downloadLink.href = buildImageUrl(cameraId, { ...currentOptions(), download: true });
        }

        function refreshImage() {
            if (!liveImg || !cameraId) return;
            liveImg.src = buildImageUrl(cameraId, currentOptions());
            updateDownloadLink();
        }

        function applyStats(meta) {
            if (!meta) return;
            if (statFrames && meta.frames_processed !== undefined) {
                statFrames.textContent = String(meta.frames_processed);
            }
            if (statActive && meta.active_frames !== undefined) {
                statActive.textContent = String(meta.active_frames);
            }
            if (statMotion && meta.motion_ratio !== undefined) {
                statMotion.textContent = `${(Number(meta.motion_ratio) * 100).toFixed(1)}%`;
            }
            if (statPeak && meta.peak_value !== undefined) {
                statPeak.textContent = Number(meta.peak_value).toFixed(1);
            }
            if (statUpdated) {
                statUpdated.textContent = meta.updated_at || "—";
            }
        }

        async function refreshMeta() {
            if (!cameraId) return;
            try {
                const meta = await ext.fetchJson(`/meta/${encodeURIComponent(cameraId)}`);
                applyStats(meta);
            } catch (_) {
                /* ignore transient polling failures */
            }
        }

        if (cameraSelect) {
            cameraSelect.addEventListener("change", () => {
                const nextCam = cameraSelect.value;
                const url = new URL(window.location.href);
                if (nextCam) {
                    url.searchParams.set("camera_id", nextCam);
                } else {
                    url.searchParams.delete("camera_id");
                }
                window.location.href = url.toString();
            });
        }

        if (colormapSelect) colormapSelect.addEventListener("change", refreshImage);
        if (bgToggle) bgToggle.addEventListener("change", refreshImage);
        if (alphaRange) {
            alphaRange.addEventListener("input", () => {
                if (alphaVal) alphaVal.textContent = parseFloat(alphaRange.value).toFixed(2);
            });
            alphaRange.addEventListener("change", refreshImage);
        }
        if (blurRange) {
            blurRange.addEventListener("input", () => {
                if (blurVal) blurVal.textContent = parseFloat(blurRange.value).toFixed(1);
            });
            blurRange.addEventListener("change", refreshImage);
        }

        if (refreshBtn) {
            refreshBtn.addEventListener("click", () => {
                refreshImage();
                refreshMeta();
            });
        }

        if (saveBtn && cameraId) {
            saveBtn.addEventListener("click", async () => {
                saveBtn.disabled = true;
                try {
                    const res = await ext.fetchJson(`/snapshot/${encodeURIComponent(cameraId)}`, {
                        method: "POST",
                        headers: { "Content-Type": "application/json" },
                        body: JSON.stringify(currentOptions()),
                    });
                    if (res && res.success) {
                        ext.toast(root.dataset.msgSnapshotSaved || "Snapshot saved", "success");
                        window.location.reload();
                    }
                } catch (err) {
                    ext.toast(String(err.message || err), "danger");
                } finally {
                    saveBtn.disabled = false;
                }
            });
        }

        if (resetBtn && cameraId) {
            resetBtn.addEventListener("click", async () => {
                const confirmed = await ext.confirm({
                    title: resetBtn.textContent.trim() || "Reset",
                    message: root.dataset.confirmReset || "Reset heatmap?",
                    confirmText: resetBtn.textContent.trim() || "Reset",
                    tone: "danger",
                });
                if (!confirmed) return;
                try {
                    await ext.fetchJson(`/reset/${encodeURIComponent(cameraId)}`, { method: "POST" });
                    applyStats({ frames_processed: 0, active_frames: 0, motion_ratio: 0, peak_value: 0, updated_at: "—" });
                    refreshImage();
                    ext.toast(root.dataset.msgReset || "Heatmap reset", "success");
                } catch (err) {
                    ext.toast(String(err.message || err), "danger");
                }
            });
        }

        async function deleteSnapshotById(id) {
            const confirmed = await ext.confirm({
                title: (typeof window.trans === "function" ? window.trans("Delete") : "Delete"),
                message: root.dataset.confirmDelete || "Delete snapshot?",
                confirmText: (typeof window.trans === "function" ? window.trans("Delete") : "Delete"),
                tone: "danger",
            });
            if (!confirmed) return false;
            try {
                await ext.fetchJson(`/snapshots/${id}`, { method: "DELETE" });
                const card = snapGrid ? snapGrid.querySelector(`[data-snapshot-card="${id}"]`) : null;
                if (card) card.remove();
                if (snapCount && snapGrid) {
                    const remaining = snapGrid.querySelectorAll("[data-snapshot-card]").length;
                    snapCount.textContent = String(remaining);
                }
                ext.toast(root.dataset.msgDeleted || "Snapshot deleted", "success");
                return true;
            } catch (err) {
                ext.toast(String(err.message || err), "danger");
                return false;
            }
        }

        if (liveImg && cameraId) {
            liveImg.addEventListener("click", () => {
                if (!window.CVCounterMediaLightbox) return;
                const opts = currentOptions();
                window.CVCounterMediaLightbox.open({
                    modalId: "heatmapMediaModal",
                    items: [{
                        url: buildImageUrl(cameraId, opts),
                        downloadUrl: buildImageUrl(cameraId, { ...opts, download: true }),
                        title: cameraId,
                        meta: statUpdated ? statUpdated.textContent : "",
                        deletable: false,
                    }],
                    index: 0,
                });
            });
        }

        if (snapGrid) {
            snapGrid.addEventListener("click", async (ev) => {
                const openLink = ev.target.closest("[data-heatmap-open-snapshot]");
                if (openLink && window.CVCounterMediaLightbox) {
                    ev.preventDefault();
                    const links = Array.from(snapGrid.querySelectorAll("[data-heatmap-open-snapshot]"));
                    const idx = links.indexOf(openLink);
                    const items = links.map((el) => ({
                        id: el.dataset.heatmapOpenSnapshot,
                        url: el.dataset.snapshotUrl || el.href,
                        downloadUrl: el.dataset.snapshotDownload || el.href,
                        title: el.dataset.snapshotTitle || "",
                        meta: el.dataset.snapshotMeta || "",
                        deletable: true,
                    }));
                    window.CVCounterMediaLightbox.open({
                        modalId: "heatmapMediaModal",
                        items,
                        index: Math.max(0, idx),
                        onDelete: (item) => deleteSnapshotById(item.id),
                    });
                    return;
                }

                const btn = ev.target.closest("[data-heatmap-delete-snapshot]");
                if (!btn) return;
                const id = btn.dataset.heatmapDeleteSnapshot;
                if (!id) return;
                await deleteSnapshotById(id);
            });
        }

        if (cameraId) {
            ext.on("extension.heatmap.updated", (event) => {
                const payload = (event && event.payload) || {};
                if (String(payload.camera_id || "") !== cameraId) return;
                applyStats(payload);
                if (autoToggle && autoToggle.checked) {
                    refreshImage();
                }
            });

            ext.on("extension.heatmap.reset", (event) => {
                const payload = (event && event.payload) || {};
                if (String(payload.camera_id || "") !== cameraId) return;
                applyStats({ frames_processed: 0, active_frames: 0, motion_ratio: 0, peak_value: 0, updated_at: "—" });
                refreshImage();
            });

            updateDownloadLink();
        }
    }

    sdk.ready(() => {
        document.querySelectorAll("[data-heatmap-widget]").forEach(initWidget);
        document.querySelectorAll("[data-heatmap-viewer]").forEach(initViewer);
    });
})();
