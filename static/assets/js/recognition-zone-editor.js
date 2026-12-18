/**
 * Computer Vision Counter (CVCounter) - License Plate Recognition Zone Editor
 *
 * Draws and edits a single normalized polygon that limits where the
 * license_plate extension recognizes plates for one counter.
 *
 * Developed by: Aleksandr Kireev
 * Website: https://bespredel.name
 */
(() => {
    "use strict";

    const RZ_HIT_RADIUS_SCREEN = 14;
    const RZ_EDGE_THRESHOLD_SCREEN = 10;
    const RZ_MIN_POINTS = 3;
    const RZ_COLOR = "#43d3ff";
    const RZ_FILL = "rgba(67, 211, 255, 0.28)";
    const RZ_FILL_HOVER = "rgba(67, 211, 255, 0.42)";

    const t = (key, params) => (typeof window.trans === "function" ? window.trans(key, params) : key);

    const Geometry = {
        distance(a, b) {
            return Math.hypot(b.x - a.x, b.y - a.y);
        },

        closestPointOnSegment(p, a, b) {
            const dx = b.x - a.x;
            const dy = b.y - a.y;
            const lenSq = dx * dx + dy * dy;
            if (lenSq === 0) {
                return {point: {x: a.x, y: a.y}, t: 0, dist: this.distance(p, a)};
            }
            let factor = ((p.x - a.x) * dx + (p.y - a.y) * dy) / lenSq;
            factor = Math.max(0, Math.min(1, factor));
            const point = {
                x: Math.round(a.x + factor * dx),
                y: Math.round(a.y + factor * dy),
            };
            return {point, t: factor, dist: this.distance(p, point)};
        },

        polygonArea(points) {
            if (!points || points.length < 3) return 0;
            let area = 0;
            const count = points.length;
            for (let i = 0; i < count; i++) {
                const j = (i + 1) % count;
                area += points[i].x * points[j].y - points[j].x * points[i].y;
            }
            return Math.abs(area) / 2;
        },

        pointInPolygon(p, points) {
            if (!points || points.length < 3) return false;
            let inside = false;
            for (let i = 0, j = points.length - 1; i < points.length; j = i++) {
                const xi = points[i].x;
                const yi = points[i].y;
                const xj = points[j].x;
                const yj = points[j].y;
                const intersects = ((yi > p.y) !== (yj > p.y))
                    && (p.x < (xj - xi) * (p.y - yi) / (yj - yi) + xi);
                if (intersects) inside = !inside;
            }
            return inside;
        },
    };

    class RecognitionZoneEditor {
        constructor(root) {
            this.root = root;
            this.location = root.dataset.location;
            this.dataUrl = root.dataset.dataUrl;
            this.snapshotUrl = root.dataset.snapshotUrl;
            this.saveUrl = root.dataset.saveUrl;
            this.videoUrl = root.dataset.videoUrl;

            this.wrap = document.getElementById("rz-canvas-wrap");
            this.viewport = document.getElementById("rz-viewport");
            this.img = document.getElementById("rz-frame");
            this.canvas = document.getElementById("rz-canvas");
            this.ctx = this.canvas.getContext("2d");
            this.loadingEl = document.getElementById("rz-loading");
            this.statusEl = document.getElementById("rz-status");
            this.frameResBadge = document.getElementById("rz-frame-res-badge");
            this.cursorCoordsEl = document.getElementById("rz-cursor-coords");
            this.zoomLabelEl = document.getElementById("rz-zoom-label");
            this.hudModeText = document.getElementById("rz-hud-mode-text");
            this.hudHintText = document.getElementById("rz-hud-hint-text");
            this.stateBadge = document.getElementById("rz-zone-state-badge");
            this.pointsCountEl = document.getElementById("rz-points-count");
            this.areaValueEl = document.getElementById("rz-area-value");
            this.btnUndo = document.getElementById("rz-btn-undo");
            this.btnRedo = document.getElementById("rz-btn-redo");

            this.frameWidth = 0;
            this.frameHeight = 0;
            this.scale = 1.0;
            this.fitScale = 1.0;
            this.panX = 0;
            this.panY = 0;
            this.minScale = 0.1;
            this.maxScale = 8.0;

            this.toolMode = "edit";
            this.points = [];
            this.pendingNormalized = [];
            this.pointsInitialized = false;

            this.dragMode = null;
            this.dragVertexIndex = -1;
            this.dragStartNative = null;
            this.dragStartClient = null;
            this.polygonOriginalPoints = null;
            this.rectStartNative = null;
            this.hoverVertexIndex = -1;
            this.hoverEdge = null;
            this.mouseNative = {x: 0, y: 0};
            this.isSpacePressed = false;
            this.isAltPressed = false;

            this.historyStack = [];
            this.redoStack = [];

            this.init();
        }

        init() {
            this.bindEvents();
            this.syncUI();
            this.load();
        }

        setLoading(show) {
            if (!this.loadingEl) return;
            this.loadingEl.classList.toggle("d-none", !show);
        }

        setStatus(text) {
            if (this.statusEl) this.statusEl.textContent = text;
        }

        pushState() {
            this.historyStack.push(this.points.map((p) => ({x: p.x, y: p.y})));
            if (this.historyStack.length > 50) this.historyStack.shift();
            this.redoStack = [];
            this.syncHistoryButtons();
        }

        undo() {
            if (this.historyStack.length === 0) return;
            this.redoStack.push(this.points.map((p) => ({x: p.x, y: p.y})));
            this.points = this.historyStack.pop().map((p) => ({x: p.x, y: p.y}));
            this.hoverVertexIndex = -1;
            this.hoverEdge = null;
            this.syncUI();
            this.redraw();
        }

        redo() {
            if (this.redoStack.length === 0) return;
            this.historyStack.push(this.points.map((p) => ({x: p.x, y: p.y})));
            this.points = this.redoStack.pop().map((p) => ({x: p.x, y: p.y}));
            this.hoverVertexIndex = -1;
            this.hoverEdge = null;
            this.syncUI();
            this.redraw();
        }

        syncHistoryButtons() {
            if (this.btnUndo) this.btnUndo.disabled = this.historyStack.length === 0;
            if (this.btnRedo) this.btnRedo.disabled = this.redoStack.length === 0;
        }

        syncUI() {
            const count = this.points.length;
            if (this.stateBadge) {
                if (count === 0) {
                    this.stateBadge.textContent = t("Entire frame");
                    this.stateBadge.className = "badge bg-secondary-subtle text-secondary-emphasis border border-secondary-subtle";
                } else if (count < RZ_MIN_POINTS) {
                    this.stateBadge.textContent = t("Incomplete polygon");
                    this.stateBadge.className = "badge bg-warning-subtle text-warning-emphasis border border-warning-subtle";
                } else {
                    this.stateBadge.textContent = t("Polygon zone");
                    this.stateBadge.className = "badge bg-primary-subtle text-primary-emphasis border border-primary-subtle";
                }
            }
            if (this.pointsCountEl) this.pointsCountEl.textContent = String(count);
            if (this.areaValueEl) {
                const area = this.frameWidth && this.frameHeight
                    ? (Geometry.polygonArea(this.points) / (this.frameWidth * this.frameHeight)) * 100
                    : 0;
                this.areaValueEl.textContent = `${area.toFixed(1)}%`;
            }
            this.syncHistoryButtons();
        }

        applyNormalizedPoints(points) {
            if (!Array.isArray(points)) {
                this.points = [];
                return;
            }
            this.points = points
                .filter((point) => Array.isArray(point) && point.length === 2)
                .map((point) => ({
                    x: Math.max(0, Math.min(this.frameWidth, Math.round(Number(point[0]) * this.frameWidth))),
                    y: Math.max(0, Math.min(this.frameHeight, Math.round(Number(point[1]) * this.frameHeight))),
                }))
                .filter((point) => Number.isFinite(point.x) && Number.isFinite(point.y));
            if (this.points.length < RZ_MIN_POINTS) {
                this.points = [];
            }
        }

        async load() {
            this.setLoading(true);
            try {
                const response = await fetch(this.dataUrl, {credentials: "same-origin"});
                if (!response.ok) throw new Error(response.statusText || t("Load failed"));
                const data = await response.json();
                this.pendingNormalized = Array.isArray(data.recognition_zone)
                    ? data.recognition_zone
                    : (Array.isArray(data.points) ? data.points : []);
                await this.loadSnapshot(false);
            } catch (err) {
                const message = err.message || t("Load failed");
                this.setStatus(message);
                showToast(message, "danger");
            } finally {
                this.setLoading(false);
            }
        }

        loadSnapshot(bustCache) {
            return new Promise((resolve, reject) => {
                const url = this.snapshotUrl + (bustCache ? `?t=${Date.now()}` : "");
                const previousWidth = this.frameWidth;
                const previousHeight = this.frameHeight;

                this.img.onload = () => {
                    const width = parseInt(this.img.naturalWidth || this.img.width, 10);
                    const height = parseInt(this.img.naturalHeight || this.img.height, 10);
                    if (!width || !height) {
                        reject(new Error(t("Failed to load snapshot frame")));
                        return;
                    }
                    this.frameWidth = width;
                    this.frameHeight = height;
                    this.img.hidden = false;

                    this.canvas.width = width;
                    this.canvas.height = height;
                    this.canvas.style.width = `${width}px`;
                    this.canvas.style.height = `${height}px`;
                    this.img.style.width = `${width}px`;
                    this.img.style.height = `${height}px`;

                    if (this.frameResBadge) {
                        this.frameResBadge.textContent = `${width} × ${height}`;
                    }

                    if (!this.pointsInitialized) {
                        this.applyNormalizedPoints(this.pendingNormalized);
                        this.pointsInitialized = true;
                    } else if (previousWidth && previousHeight && (previousWidth !== width || previousHeight !== height)) {
                        const sx = width / previousWidth;
                        const sy = height / previousHeight;
                        this.points = this.points.map((p) => ({
                            x: Math.max(0, Math.min(width, Math.round(p.x * sx))),
                            y: Math.max(0, Math.min(height, Math.round(p.y * sy))),
                        }));
                    }

                    this.fitToView();
                    this.syncUI();
                    this.redraw();
                    resolve();
                };

                this.img.onerror = () => reject(new Error(t("Failed to load snapshot frame")));
                this.img.src = url;
            });
        }

        bindEvents() {
            document.querySelectorAll("input[name='rz-tool-mode']").forEach((radio) => {
                radio.addEventListener("change", (event) => this.setToolMode(event.target.value));
            });

            this.btnUndo?.addEventListener("click", () => this.undo());
            this.btnRedo?.addEventListener("click", () => this.redo());

            document.getElementById("rz-btn-refresh")?.addEventListener("click", () => {
                this.setLoading(true);
                this.loadSnapshot(true)
                    .catch((err) => showToast(err.message || t("Failed to load snapshot frame"), "danger"))
                    .finally(() => this.setLoading(false));
            });
            document.getElementById("rz-btn-save")?.addEventListener("click", () => this.save());

            document.getElementById("rz-btn-rect-preset")?.addEventListener("click", () => this.applyRectPreset());
            document.getElementById("rz-btn-center-preset")?.addEventListener("click", () => this.applyCenterPreset());
            document.getElementById("rz-btn-full-preset")?.addEventListener("click", () => this.applyFullFramePreset());
            document.getElementById("rz-btn-clear")?.addEventListener("click", () => this.clearZone());

            document.getElementById("rz-zoom-in")?.addEventListener("click", () => this.zoomStep(1.25));
            document.getElementById("rz-zoom-out")?.addEventListener("click", () => this.zoomStep(1 / 1.25));
            document.getElementById("rz-zoom-label")?.addEventListener("click", () => this.resetZoomTo100());
            document.getElementById("rz-zoom-fit")?.addEventListener("click", () => this.fitToView());

            window.addEventListener("resize", () => this.fitToView(false));
            window.addEventListener("keydown", (event) => this.onKeyDown(event));
            window.addEventListener("keyup", (event) => this.onKeyUp(event));
            window.addEventListener("blur", () => {
                this.isSpacePressed = false;
                this.isAltPressed = false;
                this.canvas.classList.remove("cursor-grab", "cursor-grabbing", "cursor-move");
            });

            this.canvas.addEventListener("pointerdown", (event) => this.onPointerDown(event));
            window.addEventListener("pointermove", (event) => this.onPointerMove(event));
            window.addEventListener("pointerup", (event) => this.onPointerUp(event));
            window.addEventListener("pointercancel", (event) => this.onPointerUp(event));
            this.canvas.addEventListener("dblclick", (event) => this.onDoubleClick(event));
            this.wrap.addEventListener("wheel", (event) => this.onWheel(event), {passive: false});
            this.wrap.addEventListener("contextmenu", (event) => {
                if (event.button === 2) event.preventDefault();
            });
        }

        setToolMode(mode) {
            this.toolMode = mode;
            const radio = document.getElementById(`rz-tool-${mode}`);
            if (radio) radio.checked = true;

            if (mode === "edit") {
                if (this.hudModeText) this.hudModeText.textContent = t("Select & Edit");
                if (this.hudHintText) this.hudHintText.textContent = t("Edit mode hint");
            } else if (mode === "draw") {
                if (this.hudModeText) this.hudModeText.textContent = t("Draw polygon");
                if (this.hudHintText) this.hudHintText.textContent = t("Draw mode hint");
            } else {
                if (this.hudModeText) this.hudModeText.textContent = t("Draw rectangle");
                if (this.hudHintText) this.hudHintText.textContent = t("Rect mode hint");
            }
            this.canvas.className = "counting-area-canvas";
            this.dragMode = null;
            this.hoverEdge = null;
            this.redraw();
        }

        clientToNative(clientX, clientY) {
            if (!this.frameWidth || !this.frameHeight) return {x: 0, y: 0};
            const rect = this.canvas.getBoundingClientRect();
            if (rect.width === 0 || rect.height === 0) return {x: 0, y: 0};
            const normX = (clientX - rect.left) / rect.width;
            const normY = (clientY - rect.top) / rect.height;
            return {
                x: Math.max(0, Math.min(this.frameWidth, Math.round(normX * this.frameWidth))),
                y: Math.max(0, Math.min(this.frameHeight, Math.round(normY * this.frameHeight))),
            };
        }

        hitTestVertex(nx, ny) {
            const threshold = RZ_HIT_RADIUS_SCREEN / this.scale;
            for (let i = 0; i < this.points.length; i++) {
                if (Geometry.distance({x: nx, y: ny}, this.points[i]) <= threshold) {
                    return i;
                }
            }
            return -1;
        }

        hitTestEdge(nx, ny) {
            if (this.points.length < 2) return null;
            const threshold = RZ_EDGE_THRESHOLD_SCREEN / this.scale;
            const p = {x: nx, y: ny};
            const segmentCount = this.points.length >= 3 ? this.points.length : this.points.length - 1;
            for (let i = 0; i < segmentCount; i++) {
                const nextIndex = (i + 1) % this.points.length;
                const projection = Geometry.closestPointOnSegment(p, this.points[i], this.points[nextIndex]);
                if (projection.dist <= threshold && projection.t > 0.08 && projection.t < 0.92) {
                    return {index: i, point: projection.point};
                }
            }
            return null;
        }

        onPointerDown(event) {
            if (!this.frameWidth) return;

            if (this.isSpacePressed || event.button === 1 || event.button === 2) {
                this.dragMode = "pan";
                this.dragStartClient = {x: event.clientX, y: event.clientY};
                this.canvas.classList.add("cursor-grabbing");
                event.preventDefault();
                return;
            }
            if (event.button !== 0) return;
            this.canvas.setPointerCapture(event.pointerId);

            const pt = this.clientToNative(event.clientX, event.clientY);
            this.mouseNative = pt;

            if (this.toolMode === "draw") {
                if (this.points.length >= RZ_MIN_POINTS) {
                    const firstHit = Geometry.distance(pt, this.points[0]) <= (RZ_HIT_RADIUS_SCREEN / this.scale);
                    if (firstHit) {
                        this.setToolMode("edit");
                        return;
                    }
                }
                this.pushState();
                this.points.push(pt);
                this.syncUI();
                this.redraw();
                return;
            }

            if (this.toolMode === "rect") {
                this.pushState();
                this.dragMode = "rect";
                this.rectStartNative = pt;
                this.points = [
                    {x: pt.x, y: pt.y},
                    {x: pt.x, y: pt.y},
                    {x: pt.x, y: pt.y},
                    {x: pt.x, y: pt.y},
                ];
                this.redraw();
                return;
            }

            const vertexHit = this.hitTestVertex(pt.x, pt.y);
            if (vertexHit >= 0) {
                this.pushState();
                this.dragMode = "vertex";
                this.dragVertexIndex = vertexHit;
                this.canvas.classList.add("cursor-grabbing");
                return;
            }

            const edgeHit = this.hitTestEdge(pt.x, pt.y);
            if (edgeHit) {
                this.pushState();
                this.points.splice(edgeHit.index + 1, 0, edgeHit.point);
                this.dragMode = "vertex";
                this.dragVertexIndex = edgeHit.index + 1;
                this.hoverEdge = null;
                this.syncUI();
                this.redraw();
                return;
            }

            if (Geometry.pointInPolygon(pt, this.points) || this.isAltPressed) {
                this.pushState();
                this.dragMode = "polygon";
                this.dragStartNative = pt;
                this.polygonOriginalPoints = this.points.map((p) => ({...p}));
                this.canvas.classList.add("cursor-move");
            }
        }

        onPointerMove(event) {
            if (!this.frameWidth) return;

            if (this.dragMode === "pan") {
                const dx = event.clientX - this.dragStartClient.x;
                const dy = event.clientY - this.dragStartClient.y;
                this.panX += dx;
                this.panY += dy;
                this.dragStartClient = {x: event.clientX, y: event.clientY};
                this.updateViewportTransform();
                return;
            }

            const pt = this.clientToNative(event.clientX, event.clientY);
            this.mouseNative = pt;
            if (this.cursorCoordsEl) {
                this.cursorCoordsEl.textContent = `X: ${pt.x}  Y: ${pt.y}`;
            }

            if (this.dragMode === "vertex" && this.dragVertexIndex >= 0) {
                this.points[this.dragVertexIndex] = pt;
                this.syncUI();
                this.redraw();
                return;
            }

            if (this.dragMode === "polygon" && this.dragStartNative && this.polygonOriginalPoints) {
                let dx = pt.x - this.dragStartNative.x;
                let dy = pt.y - this.dragStartNative.y;
                this.polygonOriginalPoints.forEach((p) => {
                    if (p.x + dx < 0) dx = -p.x;
                    if (p.x + dx > this.frameWidth) dx = this.frameWidth - p.x;
                    if (p.y + dy < 0) dy = -p.y;
                    if (p.y + dy > this.frameHeight) dy = this.frameHeight - p.y;
                });
                this.points = this.polygonOriginalPoints.map((p) => ({
                    x: p.x + dx,
                    y: p.y + dy,
                }));
                this.redraw();
                return;
            }

            if (this.dragMode === "rect" && this.rectStartNative) {
                const x1 = Math.min(this.rectStartNative.x, pt.x);
                const y1 = Math.min(this.rectStartNative.y, pt.y);
                const x2 = Math.max(this.rectStartNative.x, pt.x);
                const y2 = Math.max(this.rectStartNative.y, pt.y);
                this.points = [
                    {x: x1, y: y1},
                    {x: x2, y: y1},
                    {x: x2, y: y2},
                    {x: x1, y: y2},
                ];
                this.syncUI();
                this.redraw();
                return;
            }

            if (this.toolMode === "edit") {
                const vertexHit = this.hitTestVertex(pt.x, pt.y);
                if (vertexHit !== this.hoverVertexIndex) {
                    this.hoverVertexIndex = vertexHit;
                    this.canvas.className = vertexHit >= 0
                        ? "counting-area-canvas cursor-pointer"
                        : "counting-area-canvas";
                    this.redraw();
                }
                if (vertexHit < 0) {
                    const edgeHit = this.hitTestEdge(pt.x, pt.y);
                    const changed = (!this.hoverEdge && edgeHit)
                        || (this.hoverEdge && !edgeHit)
                        || (this.hoverEdge && edgeHit && this.hoverEdge.index !== edgeHit.index);
                    if (changed) {
                        this.hoverEdge = edgeHit;
                        this.redraw();
                    }
                } else if (this.hoverEdge) {
                    this.hoverEdge = null;
                    this.redraw();
                }
            } else if (this.toolMode === "draw") {
                this.redraw();
            }
        }

        onPointerUp(event) {
            if (this.dragMode === "rect") {
                this.dragMode = null;
                this.rectStartNative = null;
                this.setToolMode("edit");
                return;
            }
            if (this.dragMode === "pan") {
                this.dragMode = null;
                this.dragStartClient = null;
                this.canvas.classList.remove("cursor-grabbing");
                return;
            }
            if (this.dragMode === "vertex" || this.dragMode === "polygon") {
                this.dragMode = null;
                this.dragVertexIndex = -1;
                this.polygonOriginalPoints = null;
                this.canvas.classList.remove("cursor-grabbing", "cursor-move");
                this.syncUI();
                this.redraw();
            }
            try {
                if (event.pointerId !== undefined && this.canvas.hasPointerCapture(event.pointerId)) {
                    this.canvas.releasePointerCapture(event.pointerId);
                }
            } catch (ignored) {
                // Pointer capture may already be released.
            }
        }

        onDoubleClick(event) {
            if (this.toolMode !== "edit") return;
            const pt = this.clientToNative(event.clientX, event.clientY);
            const vertexHit = this.hitTestVertex(pt.x, pt.y);
            if (vertexHit < 0) return;
            if (this.points.length > RZ_MIN_POINTS) {
                this.pushState();
                this.points.splice(vertexHit, 1);
                this.hoverVertexIndex = -1;
                this.syncUI();
                this.redraw();
            } else {
                showToast(t("Need at least 3 points"), "warning");
            }
        }

        onWheel(event) {
            event.preventDefault();
            const factor = event.deltaY < 0 ? 1.15 : (1 / 1.15);
            this.zoomAt(factor, event.clientX, event.clientY);
        }

        zoomAt(factor, clientX, clientY) {
            const rect = this.wrap.getBoundingClientRect();
            const mouseX = clientX - rect.left;
            const mouseY = clientY - rect.top;
            const newScale = Math.max(this.minScale, Math.min(this.maxScale, this.scale * factor));
            const actualFactor = newScale / this.scale;
            this.scale = newScale;
            this.panX = mouseX - (mouseX - this.panX) * actualFactor;
            this.panY = mouseY - (mouseY - this.panY) * actualFactor;
            this.updateViewportTransform();
            this.updateZoomLabel();
            this.redraw();
        }

        zoomStep(factor) {
            const rect = this.wrap.getBoundingClientRect();
            this.zoomAt(factor, rect.left + rect.width / 2, rect.top + rect.height / 2);
        }

        resetZoomTo100() {
            const rect = this.wrap.getBoundingClientRect();
            this.scale = 1.0;
            this.panX = Math.round(rect.width / 2 - this.frameWidth / 2);
            this.panY = Math.round(rect.height / 2 - this.frameHeight / 2);
            this.updateViewportTransform();
            this.updateZoomLabel();
            this.redraw();
        }

        fitToView() {
            if (!this.frameWidth || !this.frameHeight) return;
            const wrapW = this.wrap.clientWidth;
            const wrapH = this.wrap.clientHeight;
            if (!wrapW || !wrapH) return;
            const padding = 24;
            const availW = Math.max(100, wrapW - padding * 2);
            const availH = Math.max(100, wrapH - padding * 2);
            this.fitScale = Math.min(availW / this.frameWidth, availH / this.frameHeight);
            this.scale = this.fitScale;
            this.panX = Math.round((wrapW - this.frameWidth * this.scale) / 2);
            this.panY = Math.round((wrapH - this.frameHeight * this.scale) / 2);
            this.updateViewportTransform();
            this.updateZoomLabel();
            this.redraw();
        }

        updateViewportTransform() {
            if (!this.viewport) return;
            this.viewport.style.transform = `translate3d(${Math.round(this.panX)}px, ${Math.round(this.panY)}px, 0) scale(${this.scale})`;
        }

        updateZoomLabel() {
            if (!this.zoomLabelEl) return;
            const pct = this.fitScale ? Math.round((this.scale / this.fitScale) * 100) : 100;
            this.zoomLabelEl.textContent = `${pct}%`;
        }

        onKeyDown(event) {
            if (event.target && event.target.matches
                && event.target.matches("input[type='text'], input[type='search'], input[type='number'], input[type='password'], textarea, select")) {
                return;
            }

            if ((event.ctrlKey || event.metaKey) && event.code === "KeyZ" && !event.shiftKey) {
                event.preventDefault();
                this.undo();
                return;
            }
            if ((event.ctrlKey || event.metaKey) && (event.code === "KeyY" || (event.shiftKey && event.code === "KeyZ"))) {
                event.preventDefault();
                this.redo();
                return;
            }
            if ((event.ctrlKey || event.metaKey) && event.code === "KeyS") {
                event.preventDefault();
                this.save();
                return;
            }
            if (event.code === "Space" && !this.isSpacePressed) {
                this.isSpacePressed = true;
                if (event.target && typeof event.target.blur === "function") event.target.blur();
                this.canvas.classList.add("cursor-grab");
                event.preventDefault();
                return;
            }
            if (event.key === "Alt" || event.code === "AltLeft" || event.code === "AltRight") {
                this.isAltPressed = true;
            }

            if (event.code === "KeyV" || event.code === "Digit1" || event.code === "Numpad1") {
                this.setToolMode("edit");
            } else if (event.code === "KeyP" || event.code === "Digit2" || event.code === "Numpad2") {
                this.setToolMode("draw");
            } else if (event.code === "KeyR" || event.code === "Digit3" || event.code === "Numpad3") {
                this.setToolMode("rect");
            } else if (event.code === "KeyF") {
                this.fitToView();
            } else if (event.key === "+" || event.key === "=" || event.code === "NumpadAdd") {
                this.zoomStep(1.25);
            } else if (event.key === "-" || event.key === "_" || event.code === "NumpadSubtract") {
                this.zoomStep(1 / 1.25);
            } else if (event.code === "Digit0" || event.code === "Numpad0") {
                this.resetZoomTo100();
            } else if (event.key === "Escape") {
                if (this.toolMode !== "edit") this.setToolMode("edit");
            } else if (event.key === "Delete" || event.key === "Backspace") {
                if (this.hoverVertexIndex >= 0) {
                    event.preventDefault();
                    if (this.points.length > RZ_MIN_POINTS) {
                        this.pushState();
                        this.points.splice(this.hoverVertexIndex, 1);
                        this.hoverVertexIndex = -1;
                        this.syncUI();
                        this.redraw();
                    } else {
                        showToast(t("Need at least 3 points"), "warning");
                    }
                } else if (this.points.length > 0) {
                    event.preventDefault();
                    this.clearZone();
                }
            }
        }

        onKeyUp(event) {
            if (event.code === "Space") {
                this.isSpacePressed = false;
                this.canvas.classList.remove("cursor-grab", "cursor-grabbing");
            }
            if (event.key === "Alt" || event.code === "AltLeft" || event.code === "AltRight") {
                this.isAltPressed = false;
            }
        }

        applyFullFramePreset() {
            if (!this.frameWidth || !this.frameHeight) return;
            this.pushState();
            this.points = [
                {x: 0, y: 0},
                {x: this.frameWidth, y: 0},
                {x: this.frameWidth, y: this.frameHeight},
                {x: 0, y: this.frameHeight},
            ];
            this.syncUI();
            this.redraw();
        }

        applyRectPreset() {
            if (!this.frameWidth || !this.frameHeight) return;
            this.pushState();
            const width = Math.round(this.frameWidth * 0.5);
            const height = Math.round(this.frameHeight * 0.5);
            const x1 = Math.round((this.frameWidth - width) / 2);
            const y1 = Math.round((this.frameHeight - height) / 2);
            this.points = [
                {x: x1, y: y1},
                {x: x1 + width, y: y1},
                {x: x1 + width, y: y1 + height},
                {x: x1, y: y1 + height},
            ];
            this.syncUI();
            this.redraw();
        }

        applyCenterPreset() {
            if (!this.frameWidth || !this.frameHeight) return;
            this.pushState();
            const cx = Math.round(this.frameWidth / 2);
            const cy = Math.round(this.frameHeight / 2);
            const rx = Math.round(this.frameWidth * 0.2);
            const ry = Math.round(this.frameHeight * 0.2);
            this.points = [
                {x: cx - rx, y: cy - ry},
                {x: cx + rx, y: cy - ry},
                {x: cx + rx, y: cy + ry},
                {x: cx - rx, y: cy + ry},
            ];
            this.syncUI();
            this.redraw();
        }

        clearZone() {
            if (this.points.length === 0) return;
            this.pushState();
            this.points = [];
            this.hoverVertexIndex = -1;
            this.hoverEdge = null;
            this.syncUI();
            this.redraw();
            showToast(t("Zone cleared"), "secondary");
        }

        redraw() {
            if (!this.ctx || !this.frameWidth) return;
            this.ctx.clearRect(0, 0, this.frameWidth, this.frameHeight);

            const points = this.points;
            if (points.length >= 3) {
                this.ctx.beginPath();
                this.ctx.moveTo(points[0].x, points[0].y);
                for (let i = 1; i < points.length; i++) {
                    this.ctx.lineTo(points[i].x, points[i].y);
                }
                this.ctx.closePath();
                this.ctx.fillStyle = RZ_FILL;
                this.ctx.fill();
                this.ctx.strokeStyle = RZ_COLOR;
                this.ctx.lineWidth = 3 / this.scale;
                this.ctx.stroke();
            } else if (points.length === 2) {
                this.ctx.beginPath();
                this.ctx.moveTo(points[0].x, points[0].y);
                this.ctx.lineTo(points[1].x, points[1].y);
                this.ctx.strokeStyle = RZ_COLOR;
                this.ctx.lineWidth = 3 / this.scale;
                this.ctx.stroke();
            }

            if (this.toolMode === "draw" && points.length > 0) {
                const last = points[points.length - 1];
                this.ctx.beginPath();
                this.ctx.moveTo(last.x, last.y);
                this.ctx.lineTo(this.mouseNative.x, this.mouseNative.y);
                this.ctx.strokeStyle = "rgba(67, 211, 255, 0.85)";
                this.ctx.lineWidth = 2 / this.scale;
                this.ctx.setLineDash([6 / this.scale, 4 / this.scale]);
                this.ctx.stroke();
                this.ctx.setLineDash([]);

                if (points.length >= RZ_MIN_POINTS) {
                    const distToFirst = Geometry.distance(this.mouseNative, points[0]);
                    if (distToFirst <= (RZ_HIT_RADIUS_SCREEN / this.scale)) {
                        this.ctx.beginPath();
                        this.ctx.arc(points[0].x, points[0].y, 12 / this.scale, 0, Math.PI * 2);
                        this.ctx.fillStyle = "rgba(0, 230, 118, 0.4)";
                        this.ctx.fill();
                        this.ctx.strokeStyle = "#00e676";
                        this.ctx.lineWidth = 2.5 / this.scale;
                        this.ctx.stroke();
                    }
                }
            }

            if (this.toolMode === "edit" && this.hoverEdge) {
                const ep = this.hoverEdge.point;
                this.ctx.beginPath();
                this.ctx.arc(ep.x, ep.y, 6 / this.scale, 0, Math.PI * 2);
                this.ctx.fillStyle = "#ffffff";
                this.ctx.fill();
                this.ctx.strokeStyle = "#00e676";
                this.ctx.lineWidth = 2 / this.scale;
                this.ctx.stroke();
                const arm = 3 / this.scale;
                this.ctx.beginPath();
                this.ctx.moveTo(ep.x - arm, ep.y);
                this.ctx.lineTo(ep.x + arm, ep.y);
                this.ctx.moveTo(ep.x, ep.y - arm);
                this.ctx.lineTo(ep.x, ep.y + arm);
                this.ctx.strokeStyle = "#000000";
                this.ctx.lineWidth = 1.5 / this.scale;
                this.ctx.stroke();
            }

            points.forEach((pt, index) => {
                const hovered = index === this.hoverVertexIndex;
                const dragged = index === this.dragVertexIndex;
                const radius = (hovered || dragged ? 8.5 : 6) / this.scale;
                this.ctx.beginPath();
                this.ctx.arc(pt.x, pt.y, radius + (2 / this.scale), 0, Math.PI * 2);
                this.ctx.fillStyle = hovered || dragged ? "rgba(255, 255, 255, 0.5)" : "rgba(0, 0, 0, 0.45)";
                this.ctx.fill();

                this.ctx.beginPath();
                this.ctx.arc(pt.x, pt.y, radius, 0, Math.PI * 2);
                this.ctx.fillStyle = hovered || dragged ? "#ffffff" : RZ_COLOR;
                this.ctx.fill();
                this.ctx.strokeStyle = hovered || dragged ? RZ_COLOR : "#ffffff";
                this.ctx.lineWidth = 2 / this.scale;
                this.ctx.stroke();

                if (this.scale >= 0.6) {
                    const fontSize = Math.max(9, Math.min(13, Math.round(11 / this.scale)));
                    this.ctx.font = `600 ${fontSize}px sans-serif`;
                    this.ctx.fillStyle = "#ffffff";
                    this.ctx.shadowColor = "rgba(0,0,0,0.8)";
                    this.ctx.shadowBlur = 4;
                    this.ctx.fillText(String(index + 1), pt.x + radius + (3 / this.scale), pt.y - (3 / this.scale));
                    this.ctx.shadowBlur = 0;
                }
            });

            const count = points.length;
            if (count === 0) {
                this.setStatus(`${t("Entire frame")} — ${t("No recognition zone set")}`);
            } else if (count < RZ_MIN_POINTS) {
                this.setStatus(`${count} ${t("Points").toLowerCase()} — ${t("Need at least 3 points")}`);
            } else {
                const area = ((Geometry.polygonArea(points) / (this.frameWidth * this.frameHeight)) * 100).toFixed(1);
                this.setStatus(`${t("Polygon zone")}: ${count} ${t("Points").toLowerCase()} (${area}%)`);
            }
        }

        async save() {
            if (!this.frameWidth || !this.frameHeight) {
                showToast(t("Failed to load snapshot frame"), "danger");
                return;
            }
            const count = this.points.length;
            if (count > 0 && count < RZ_MIN_POINTS) {
                showToast(t("At least 3 points required"), "warning");
                return;
            }
            if (count >= RZ_MIN_POINTS && Geometry.polygonArea(this.points) <= 1e-6) {
                showToast(t("Polygon area must be greater than zero"), "warning");
                return;
            }

            const normalized = this.points.map((point) => [
                Math.min(1, Math.max(0, Number((point.x / this.frameWidth).toFixed(6)))),
                Math.min(1, Math.max(0, Number((point.y / this.frameHeight).toFixed(6)))),
            ]);

            const saveBtn = document.getElementById("rz-btn-save");
            if (saveBtn) saveBtn.disabled = true;
            try {
                const response = await fetch(this.saveUrl, {
                    method: "POST",
                    credentials: "same-origin",
                    headers: {
                        "Content-Type": "application/json",
                        "X-Requested-With": "XMLHttpRequest",
                    },
                    body: JSON.stringify({recognition_zone: normalized}),
                });
                const data = await response.json().catch(() => ({}));
                if (!response.ok) {
                    throw new Error(data.message || data.error || response.statusText || t("Save failed"));
                }
                showToast(t("Recognition zone saved"), "success");
                if (data.restarted) {
                    showToast(t("Extension restarted to apply the recognition zone"), "info");
                } else if (data.restart_error) {
                    showToast(data.restart_error, "warning");
                }
            } catch (err) {
                showToast(err.message || t("Save failed"), "danger");
            } finally {
                if (saveBtn) saveBtn.disabled = false;
            }
        }
    }

    document.addEventListener("DOMContentLoaded", () => {
        const root = document.getElementById("recognition-zone-app");
        if (root) {
            window.recognitionZoneEditor = new RecognitionZoneEditor(root);
        }
    });
})();
