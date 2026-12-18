/**
 * Computer Vision Counter (CVCounter) - Shared polygon canvas
 *
 * Viewport, pointer editing, and keyboard shortcuts for one polygon in
 * snapshot pixel coordinates. Callers keep their own storage, history,
 * and sidebar.
 *
 * Developed by: Aleksandr Kireev
 * Website: https://bespredel.name
 */
(() => {
    "use strict";

    const HIT_RADIUS_SCREEN = 14;
    const EDGE_THRESHOLD_SCREEN = 10;
    const MIN_POINTS = 3;

    const ZoneGeometry = {
        distance(p1, p2) {
            return Math.hypot(p2.x - p1.x, p2.y - p1.y);
        },

        closestPointOnSegment(p, a, b) {
            const dx = b.x - a.x;
            const dy = b.y - a.y;
            const lenSq = dx * dx + dy * dy;
            if (lenSq === 0) {
                return {point: {x: a.x, y: a.y}, t: 0, dist: this.distance(p, a)};
            }
            let t = ((p.x - a.x) * dx + (p.y - a.y) * dy) / lenSq;
            t = Math.max(0, Math.min(1, t));
            const closest = {
                x: Math.round(a.x + t * dx),
                y: Math.round(a.y + t * dy),
            };
            return {point: closest, t, dist: this.distance(p, closest)};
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

        polygonCentroid(points) {
            if (!points || points.length === 0) return {x: 0, y: 0};
            let sumX = 0;
            let sumY = 0;
            points.forEach((point) => {
                sumX += point.x;
                sumY += point.y;
            });
            return {
                x: Math.round(sumX / points.length),
                y: Math.round(sumY / points.length),
            };
        },

        pointInPolygon(p, vs) {
            if (!vs || vs.length < 3) return false;
            let inside = false;
            for (let i = 0, j = vs.length - 1; i < vs.length; j = i++) {
                const xi = vs[i].x;
                const yi = vs[i].y;
                const xj = vs[j].x;
                const yj = vs[j].y;
                const intersect = ((yi > p.y) !== (yj > p.y))
                    && (p.x < (xj - xi) * (p.y - yi) / (yj - yi) + xi);
                if (intersect) inside = !inside;
            }
            return inside;
        },
    };

    /**
     * Polygon editor. One class owns the snapshot, gestures, history, and save.
     * Counting zones subclass it. A normalized zone uses options.normalized.
     */
    class ZoneEditor {
        /**
         * @param {HTMLElement} root
         * @param {object} [options]
         */
        constructor(root, options = {}) {
            this.root = root;
            this.options = options;
            this.prefix = options.prefix;
            this.dataUrl = root.dataset.dataUrl;
            this.snapshotUrl = root.dataset.snapshotUrl;
            this.saveUrl = root.dataset.saveUrl;
            this.points = [];
            this.normalized = Boolean(options.normalized);
            this.payloadKey = options.payloadKey || "points";
            this.pendingNormalized = [];
            this.pointsInitialized = false;
            this.historyStack = [];
            this.redoStack = [];
            this.historyLimit = options.historyLimit || 50;
            this.allowEmpty = options.allowEmpty !== false;
            this.fullscreenEnabled = Boolean(options.fullscreen);
            this.doubleClickRequiresEdit = Boolean(options.doubleClickRequiresEdit);
            this.closeToast = options.closeToast || "";
            this.clearToast = options.clearToast || "";
            this.undoToast = options.undoToast || "";
            this.stroke = options.stroke || "#43d3ff";
            this.fill = options.fill || "rgba(67, 211, 255, 0.28)";

            const id = (name) => document.getElementById(`${this.prefix}-${name}`);
            this.wrap = id("canvas-wrap");
            this.viewport = id("viewport");
            this.img = id("frame");
            this.canvas = id("canvas");
            this.ctx = this.canvas.getContext("2d");
            this.loadingEl = id("loading");
            this.statusEl = id("status");
            this.btnUndo = id("btn-undo");
            this.btnRedo = id("btn-redo");
            this.frameResBadge = id("frame-res-badge");
            this.cursorCoordsEl = id("cursor-coords");
            this.zoomLabelEl = id("zoom-label");
            this.hudModeIcon = id("hud-mode-icon");
            this.hudModeText = id("hud-mode-text");
            this.hudHintText = id("hud-hint-text");
            this.stateBadge = id("zone-state-badge");
            this.pointsCountEl = id("points-count");
            this.areaValueEl = id("area-value");

            this.frameWidth = 0;
            this.frameHeight = 0;
            this.scale = 1.0;
            this.fitScale = 1.0;
            this.panX = 0;
            this.panY = 0;
            this.minScale = 0.1;
            this.maxScale = 8.0;

            this.toolMode = "edit";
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
            this.isFullscreen = false;

            this.bindCanvasEvents();
            this.bindDocumentActions();
            if (options.autoload !== false) this.load();
        }

        activePoints() {
            return this.points;
        }

        replacePoints(points) {
            this.points = points.map((point) => ({x: point.x, y: point.y}));
        }

        strokeColor() {
            return this.stroke;
        }

        showActiveHandles() {
            return true;
        }

        notify() {
            this.sync();
        }

        sync() {
            this.updateHistoryButtons();
            if (this.normalized) this.syncNormalizedSummary();
            if (typeof this.options.sync === "function") this.options.sync(this);
        }

        syncNormalizedSummary() {
            const count = this.activePoints().length;
            if (this.stateBadge) {
                if (count === 0) {
                    this.stateBadge.textContent = window.trans("Entire frame");
                    this.stateBadge.className = "badge bg-secondary-subtle text-secondary-emphasis border border-secondary-subtle";
                } else if (count < MIN_POINTS) {
                    this.stateBadge.textContent = window.trans("Incomplete polygon");
                    this.stateBadge.className = "badge bg-warning-subtle text-warning-emphasis border border-warning-subtle";
                } else {
                    this.stateBadge.textContent = window.trans("Polygon zone");
                    this.stateBadge.className = "badge bg-primary-subtle text-primary-emphasis border border-primary-subtle";
                }
            }
            if (this.pointsCountEl) this.pointsCountEl.textContent = String(count);
            if (this.areaValueEl) {
                const area = this.frameWidth && this.frameHeight
                    ? (ZoneGeometry.polygonArea(this.activePoints()) / (this.frameWidth * this.frameHeight)) * 100
                    : 0;
                this.areaValueEl.textContent = `${area.toFixed(1)}%`;
            }
        }

        setLoading(show) {
            if (!this.loadingEl) return;
            this.loadingEl.classList.toggle("d-none", !show);
        }

        loadFrame(url) {
            return new Promise((resolve, reject) => {
                const previousWidth = this.frameWidth;
                const previousHeight = this.frameHeight;
                this.img.onload = () => {
                    const width = parseInt(this.img.naturalWidth || this.img.width, 10);
                    const height = parseInt(this.img.naturalHeight || this.img.height, 10);
                    if (!width || !height) {
                        reject(new Error(window.trans("Failed to load snapshot frame")));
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
                    this.onFrameReady({previousWidth, previousHeight, width, height});
                    this.sync();
                    this.fitToView();
                    resolve();
                };
                this.img.onerror = () => reject(new Error(window.trans("Failed to load snapshot frame")));
                this.img.src = url;
            });
        }

        bindCanvasEvents() {
            document.querySelectorAll(`input[name='${this.prefix}-tool-mode']`).forEach((radio) => {
                radio.addEventListener("change", (event) => this.setToolMode(event.target.value));
            });

            const click = (name, handler) => {
                document.getElementById(`${this.prefix}-${name}`)?.addEventListener("click", handler);
            };
            click("zoom-in", () => this.zoomStep(1.25));
            click("zoom-out", () => this.zoomStep(1 / 1.25));
            click("zoom-label", () => this.resetZoomTo100());
            click("zoom-fit", () => this.fitToView());
            if (this.fullscreenEnabled) {
                click("fullscreen", () => this.toggleFullscreen());
                document.addEventListener("fullscreenchange", () => {
                    this.isFullscreen = Boolean(document.fullscreenElement);
                    this.fitToView();
                });
            }

            window.addEventListener("resize", () => this.fitToView());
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
            const radio = document.getElementById(`${this.prefix}-tool-${mode}`);
            if (radio) radio.checked = true;

            const labels = {
                edit: ["🖱️", "Select & Edit", "Edit mode hint"],
                draw: ["✏️", "Draw polygon", "Draw mode hint"],
                rect: ["🔲", "Draw rectangle", "Rect mode hint"],
            };
            const [icon, text, hint] = labels[mode] || labels.edit;
            if (this.hudModeIcon) this.hudModeIcon.textContent = icon;
            if (this.hudModeText) this.hudModeText.textContent = window.trans(text);
            if (this.hudHintText) this.hudHintText.textContent = window.trans(hint);
            this.canvas.className = "counting-area-canvas";
            this.dragMode = null;
            this.hoverEdge = null;
            this.redraw();
        }

        clientToNative(clientX, clientY) {
            if (!this.frameWidth || !this.frameHeight) return {x: 0, y: 0};
            const rect = this.canvas.getBoundingClientRect();
            if (rect.width === 0 || rect.height === 0) return {x: 0, y: 0};
            return {
                x: Math.max(0, Math.min(this.frameWidth, Math.round(((clientX - rect.left) / rect.width) * this.frameWidth))),
                y: Math.max(0, Math.min(this.frameHeight, Math.round(((clientY - rect.top) / rect.height) * this.frameHeight))),
            };
        }

        hitTestVertex(nx, ny) {
            const points = this.activePoints();
            const threshold = HIT_RADIUS_SCREEN / this.scale;
            for (let i = 0; i < points.length; i++) {
                if (ZoneGeometry.distance({x: nx, y: ny}, points[i]) <= threshold) return i;
            }
            return -1;
        }

        hitTestEdge(nx, ny) {
            const points = this.activePoints();
            if (points.length < 2) return null;
            const threshold = EDGE_THRESHOLD_SCREEN / this.scale;
            const probe = {x: nx, y: ny};
            const segmentCount = points.length >= 3 ? points.length : points.length - 1;
            for (let i = 0; i < segmentCount; i++) {
                const nextIndex = (i + 1) % points.length;
                const projection = ZoneGeometry.closestPointOnSegment(probe, points[i], points[nextIndex]);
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
            const points = this.activePoints();

            if (this.toolMode === "draw") {
                if (points.length >= MIN_POINTS) {
                    const firstHit = ZoneGeometry.distance(pt, points[0]) <= (HIT_RADIUS_SCREEN / this.scale);
                    if (firstHit) {
                        this.setToolMode("edit");
                        if (this.closeToast) showToast(window.trans(this.closeToast), "success");
                        return;
                    }
                }
                this.pushState();
                points.push(pt);
                this.notify();
                this.redraw();
                return;
            }

            if (this.toolMode === "rect") {
                this.pushState();
                this.dragMode = "rect";
                this.rectStartNative = pt;
                this.replacePoints([
                    {x: pt.x, y: pt.y},
                    {x: pt.x, y: pt.y},
                    {x: pt.x, y: pt.y},
                    {x: pt.x, y: pt.y},
                ]);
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
                this.activePoints().splice(edgeHit.index + 1, 0, edgeHit.point);
                this.dragMode = "vertex";
                this.dragVertexIndex = edgeHit.index + 1;
                this.hoverEdge = null;
                this.notify();
                this.redraw();
                return;
            }

            if (ZoneGeometry.pointInPolygon(pt, points) || this.isAltPressed) {
                this.pushState();
                this.dragMode = "polygon";
                this.dragStartNative = pt;
                this.polygonOriginalPoints = points.map((point) => ({x: point.x, y: point.y}));
                this.canvas.classList.add("cursor-move");
                return;
            }

            if (typeof this.selectZoneAt === "function") this.selectZoneAt(pt);
        }

        onPointerMove(event) {
            if (!this.frameWidth) return;

            if (this.dragMode === "pan") {
                this.panX += event.clientX - this.dragStartClient.x;
                this.panY += event.clientY - this.dragStartClient.y;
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
                this.activePoints()[this.dragVertexIndex] = pt;
                this.notify();
                this.redraw();
                return;
            }

            if (this.dragMode === "polygon" && this.dragStartNative && this.polygonOriginalPoints) {
                let dx = pt.x - this.dragStartNative.x;
                let dy = pt.y - this.dragStartNative.y;
                this.polygonOriginalPoints.forEach((point) => {
                    if (point.x + dx < 0) dx = -point.x;
                    if (point.x + dx > this.frameWidth) dx = this.frameWidth - point.x;
                    if (point.y + dy < 0) dy = -point.y;
                    if (point.y + dy > this.frameHeight) dy = this.frameHeight - point.y;
                });
                this.replacePoints(this.polygonOriginalPoints.map((point) => ({
                    x: point.x + dx,
                    y: point.y + dy,
                })));
                this.redraw();
                return;
            }

            if (this.dragMode === "rect" && this.rectStartNative) {
                const x1 = Math.min(this.rectStartNative.x, pt.x);
                const y1 = Math.min(this.rectStartNative.y, pt.y);
                const x2 = Math.max(this.rectStartNative.x, pt.x);
                const y2 = Math.max(this.rectStartNative.y, pt.y);
                this.replacePoints([
                    {x: x1, y: y1},
                    {x: x2, y: y1},
                    {x: x2, y: y2},
                    {x: x1, y: y2},
                ]);
                this.notify();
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
                this.notify();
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
            if (this.doubleClickRequiresEdit && this.toolMode !== "edit") return;
            const pt = this.clientToNative(event.clientX, event.clientY);
            const vertexHit = this.hitTestVertex(pt.x, pt.y);
            if (vertexHit < 0) return;
            this.removeVertex(vertexHit);
        }

        removeVertex(index) {
            const points = this.activePoints();
            if (points.length > MIN_POINTS) {
                this.pushState();
                points.splice(index, 1);
                this.hoverVertexIndex = -1;
                this.notify();
                this.redraw();
                return;
            }
            showToast(window.trans("Need at least 3 points"), "warning");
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

        toggleFullscreen() {
            if (!this.isFullscreen) {
                if (this.wrap.requestFullscreen) {
                    this.wrap.requestFullscreen().catch(() => {
                        this.wrap.classList.add("ca-fullscreen-active");
                        this.isFullscreen = true;
                        this.fitToView();
                    });
                } else {
                    this.wrap.classList.add("ca-fullscreen-active");
                    this.isFullscreen = true;
                    this.fitToView();
                }
                return;
            }
            if (document.exitFullscreen && document.fullscreenElement) {
                document.exitFullscreen().catch(() => {});
            }
            this.wrap.classList.remove("ca-fullscreen-active");
            this.isFullscreen = false;
            this.fitToView();
        }

        updateViewportTransform() {
            if (!this.viewport) return;
            this.viewport.style.transform = `translate3d(${Math.round(this.panX)}px, ${Math.round(this.panY)}px, 0) scale(${this.scale})`;
        }

        updateZoomLabel() {
            if (!this.zoomLabelEl || !this.fitScale) return;
            this.zoomLabelEl.textContent = `${Math.round((this.scale / this.fitScale) * 100)}%`;
        }

        onKeyDown(event) {
            const target = event.target;
            if (target && target.matches && target.matches("input[type='text'], input[type='search'], input[type='number'], input[type='password'], textarea")) {
                return;
            }
            const ctrl = event.ctrlKey || event.metaKey;
            if (ctrl && (event.code === "KeyZ" || event.key === "z" || event.key === "Z" || event.key === "я" || event.key === "Я") && !event.shiftKey) {
                event.preventDefault();
                this.undo();
                return;
            }
            if (ctrl && (
                event.code === "KeyY" || event.key === "y" || event.key === "Y" || event.key === "н" || event.key === "Н"
                || (event.shiftKey && (event.code === "KeyZ" || event.key === "z" || event.key === "Z" || event.key === "я" || event.key === "Я"))
            )) {
                event.preventDefault();
                this.redo();
                return;
            }
            if (ctrl && (event.code === "KeyS" || event.key === "s" || event.key === "S" || event.key === "ы" || event.key === "Ы")) {
                event.preventDefault();
                this.save();
                return;
            }
            if (event.code === "Space" && !this.isSpacePressed) {
                this.isSpacePressed = true;
                if (target && typeof target.blur === "function") target.blur();
                this.canvas.classList.add("cursor-grab");
                event.preventDefault();
                return;
            }
            if (event.key === "Alt" || event.code === "AltLeft" || event.code === "AltRight") {
                this.isAltPressed = true;
            }
            if (event.code === "KeyV" || event.code === "Digit1" || event.code === "Numpad1" || event.key === "v" || event.key === "V" || event.key === "м" || event.key === "М") {
                this.setToolMode("edit");
            } else if (event.code === "KeyP" || event.code === "Digit2" || event.code === "Numpad2" || event.key === "p" || event.key === "P" || event.key === "з" || event.key === "З") {
                this.setToolMode("draw");
            } else if (event.code === "KeyR" || event.code === "Digit3" || event.code === "Numpad3" || event.key === "r" || event.key === "R" || event.key === "к" || event.key === "К") {
                this.setToolMode("rect");
            } else if (event.code === "KeyF" || event.key === "f" || event.key === "F" || event.key === "а" || event.key === "А") {
                this.fitToView();
            } else if (event.key === "+" || event.key === "=" || event.code === "NumpadAdd" || event.code === "Equal") {
                this.zoomStep(1.25);
            } else if (event.key === "-" || event.key === "_" || event.code === "NumpadSubtract" || event.code === "Minus") {
                this.zoomStep(1 / 1.25);
            } else if (event.code === "Digit0" || event.code === "Numpad0" || event.key === "0") {
                this.resetZoomTo100();
            } else if (event.key === "Escape") {
                if (this.toolMode !== "edit") this.setToolMode("edit");
            } else if (event.key === "Delete" || event.key === "Backspace") {
                if (this.hoverVertexIndex >= 0) {
                    event.preventDefault();
                    this.removeVertex(this.hoverVertexIndex);
                } else if (this.activePoints().length > 0) {
                    event.preventDefault();
                    this.clearActivePoints();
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

        fullFramePoints() {
            return [
                {x: 0, y: 0},
                {x: this.frameWidth, y: 0},
                {x: this.frameWidth, y: this.frameHeight},
                {x: 0, y: this.frameHeight},
            ];
        }

        halfFramePoints() {
            const width = Math.round(this.frameWidth * 0.5);
            const height = Math.round(this.frameHeight * 0.5);
            const x1 = Math.round((this.frameWidth - width) / 2);
            const y1 = Math.round((this.frameHeight - height) / 2);
            return [
                {x: x1, y: y1},
                {x: x1 + width, y: y1},
                {x: x1 + width, y: y1 + height},
                {x: x1, y: y1 + height},
            ];
        }

        centerBoxPoints() {
            const cx = Math.round(this.frameWidth / 2);
            const cy = Math.round(this.frameHeight / 2);
            const rx = Math.round(this.frameWidth * 0.2);
            const ry = Math.round(this.frameHeight * 0.2);
            return [
                {x: cx - rx, y: cy - ry},
                {x: cx + rx, y: cy - ry},
                {x: cx + rx, y: cy + ry},
                {x: cx - rx, y: cy + ry},
            ];
        }

        activeStroke() {
            return this.strokeColor();
        }

        capture() {
            return {points: this.points.map((point) => ({x: point.x, y: point.y}))};
        }

        restore(state) {
            this.points = (state.points || []).map((point) => ({x: point.x, y: point.y}));
        }

        pushState() {
            this.historyStack.push(this.capture());
            if (this.historyStack.length > this.historyLimit) this.historyStack.shift();
            this.redoStack = [];
            this.updateHistoryButtons();
        }

        updateHistoryButtons() {
            if (this.btnUndo) this.btnUndo.disabled = this.historyStack.length === 0;
            if (this.btnRedo) this.btnRedo.disabled = this.redoStack.length === 0;
        }

        undo() {
            if (this.historyStack.length === 0) return;
            this.redoStack.push(this.capture());
            this.restore(this.historyStack.pop());
            this.hoverVertexIndex = -1;
            this.hoverEdge = null;
            this.sync();
            this.redraw();
            if (this.undoToast) showToast(window.trans(this.undoToast), "secondary");
        }

        redo() {
            if (this.redoStack.length === 0) return;
            this.historyStack.push(this.capture());
            this.restore(this.redoStack.pop());
            this.hoverVertexIndex = -1;
            this.hoverEdge = null;
            this.sync();
            this.redraw();
        }

        clearActivePoints() {
            if (this.activePoints().length === 0) return;
            this.pushState();
            this.replacePoints([]);
            this.hoverVertexIndex = -1;
            this.hoverEdge = null;
            this.sync();
            this.redraw();
            if (this.clearToast) showToast(window.trans(this.clearToast), "secondary");
        }

        applyPreset(points) {
            if (!this.frameWidth || !this.frameHeight) return;
            this.pushState();
            this.replacePoints(points);
            this.sync();
            this.redraw();
        }

        bindDocumentActions() {
            const click = (name, handler) => {
                document.getElementById(`${this.prefix}-${name}`)?.addEventListener("click", handler);
            };
            click("btn-undo", () => this.undo());
            click("btn-redo", () => this.redo());
            click("btn-refresh", () => {
                this.setLoading(true);
                this.loadFrame(`${this.snapshotUrl}?t=${Date.now()}`)
                    .catch((err) => showToast(err.message || window.trans("Failed to load snapshot frame"), "danger"))
                    .finally(() => this.setLoading(false));
            });
            click("btn-save", () => this.save());
            click("btn-rect-preset", () => this.applyPreset(this.halfFramePoints()));
            click("btn-full", () => this.applyPreset(this.fullFramePoints()));
            click("btn-full-preset", () => this.applyPreset(this.fullFramePoints()));
            click("btn-center", () => this.applyPreset(this.centerBoxPoints()));
            click("btn-center-preset", () => this.applyPreset(this.centerBoxPoints()));
            click("btn-clear", () => this.clearActivePoints());
        }

        applyData(data) {
            if (!this.normalized || !data) return;
            const raw = data[this.payloadKey] ?? data.points ?? data.zone;
            this.pendingNormalized = Array.isArray(raw) ? raw : [];
            this.pointsInitialized = false;
        }

        onFrameReady({previousWidth, previousHeight, width, height}) {
            if (!this.normalized) return;
            if (!this.pointsInitialized) {
                this.points = this.pendingNormalized
                    .filter((point) => Array.isArray(point) && point.length === 2)
                    .map((point) => ({
                        x: Math.max(0, Math.min(width, Math.round(Number(point[0]) * width))),
                        y: Math.max(0, Math.min(height, Math.round(Number(point[1]) * height))),
                    }))
                    .filter((point) => Number.isFinite(point.x) && Number.isFinite(point.y));
                if (this.points.length < MIN_POINTS) this.points = [];
                this.pointsInitialized = true;
                return;
            }
            if (previousWidth && previousHeight && (previousWidth !== width || previousHeight !== height)) {
                const sx = width / previousWidth;
                const sy = height / previousHeight;
                this.points = this.points.map((point) => ({
                    x: Math.max(0, Math.min(width, Math.round(point.x * sx))),
                    y: Math.max(0, Math.min(height, Math.round(point.y * sy))),
                }));
            }
        }

        paintShapes() {
            this.paintClosedPolygon(this.activePoints(), {
                stroke: this.strokeColor(),
                fill: this.fill,
                lineWidth: 3,
            });
        }

        paintStatus() {
            if (!this.statusEl) return;
            const text = typeof this.options.status === "function" ? this.options.status(this) : this.normalizedStatus();
            if (text != null) this.statusEl.textContent = text;
        }

        normalizedStatus() {
            if (!this.normalized || !this.frameWidth || !this.frameHeight) return null;
            const count = this.activePoints().length;
            if (count === 0) return window.trans("Entire frame");
            if (count < MIN_POINTS) {
                return `${count} ${window.trans("Points").toLowerCase()} — ${window.trans("Need at least 3 points")}`;
            }
            const area = ((ZoneGeometry.polygonArea(this.activePoints()) / (this.frameWidth * this.frameHeight)) * 100).toFixed(1);
            return `${window.trans("Polygon zone")}: ${count} ${window.trans("Points").toLowerCase()} (${area}%)`;
        }

        validate() {
            if (!this.frameWidth || !this.frameHeight) return window.trans("Failed to load snapshot frame");
            const points = this.activePoints();
            if (points.length === 0) return this.allowEmpty ? null : window.trans("At least 3 points required");
            if (points.length < MIN_POINTS) return window.trans("At least 3 points required");
            if (ZoneGeometry.polygonArea(points) <= 1e-6) return window.trans("Polygon area must be greater than zero");
            return null;
        }

        buildPayload() {
            const pixels = this.activePoints().map((point) => [point.x, point.y]);
            if (!this.normalized) return {points: pixels};
            const normalized = this.activePoints().map((point) => [
                Math.min(1, Math.max(0, Number((point.x / this.frameWidth).toFixed(6)))),
                Math.min(1, Math.max(0, Number((point.y / this.frameHeight).toFixed(6)))),
            ]);
            return {[this.payloadKey]: normalized};
        }

        onSaved(data) {
            if (typeof this.options.onSaved === "function") {
                this.options.onSaved(this, data);
                return;
            }
            if (this.options.savedToast) showToast(window.trans(this.options.savedToast), "success");
            if (data && data.restarted) {
                showToast(window.trans("Extension restarted to apply the zone"), "info");
            } else if (data && data.restart_error) {
                showToast(data.restart_error, "warning");
            }
        }

        async load() {
            this.setLoading(true);
            try {
                const response = await fetch(this.dataUrl, {credentials: "same-origin"});
                if (!response.ok) throw new Error(response.statusText || window.trans("Load failed"));
                this.applyData(await response.json());
                await this.loadFrame(this.snapshotUrl);
                this.sync();
            } catch (err) {
                const message = err.message || window.trans("Load failed");
                if (this.statusEl) this.statusEl.textContent = message;
                if (this.options.toastOnLoadError) showToast(message, "danger");
            } finally {
                this.setLoading(false);
            }
        }

        async save() {
            const error = this.validate();
            if (error) {
                showToast(error, this.frameWidth ? "warning" : "danger");
                return;
            }
            const saveBtn = document.getElementById(`${this.prefix}-btn-save`);
            if (saveBtn) saveBtn.disabled = true;
            try {
                const response = await fetch(this.saveUrl, {
                    method: "POST",
                    credentials: "same-origin",
                    headers: {
                        "Content-Type": "application/json",
                        "X-Requested-With": "XMLHttpRequest",
                    },
                    body: JSON.stringify(this.buildPayload()),
                });
                const data = await response.json().catch(() => ({}));
                if (!response.ok) {
                    throw new Error(data.message || data.error || response.statusText || window.trans("Save failed"));
                }
                this.onSaved(data);
            } catch (err) {
                showToast(err.message || window.trans("Save failed"), "danger");
            } finally {
                if (saveBtn) saveBtn.disabled = false;
            }
        }

        paintClosedPolygon(points, style) {
            if (!points || points.length < 2) return;
            const stroke = style.stroke || "#43d3ff";
            const lineWidth = (style.lineWidth || 3) / this.scale;
            this.ctx.beginPath();
            this.ctx.moveTo(points[0].x, points[0].y);
            for (let i = 1; i < points.length; i++) {
                this.ctx.lineTo(points[i].x, points[i].y);
            }
            if (points.length >= 3) {
                this.ctx.closePath();
                if (style.fill) {
                    this.ctx.fillStyle = style.fill;
                    this.ctx.fill();
                }
            }
            this.ctx.strokeStyle = stroke;
            this.ctx.lineWidth = lineWidth;
            this.ctx.stroke();
        }

    paintOverlay() {
        if (!this.showActiveHandles()) {
            return;
        }
        const points = this.activePoints();
        const stroke = this.activeStroke();

            if (this.toolMode === "draw" && points.length > 0) {
                const last = points[points.length - 1];
                this.ctx.beginPath();
                this.ctx.moveTo(last.x, last.y);
                this.ctx.lineTo(this.mouseNative.x, this.mouseNative.y);
                this.ctx.strokeStyle = stroke;
                this.ctx.globalAlpha = 0.85;
                this.ctx.lineWidth = 2 / this.scale;
                this.ctx.setLineDash([6 / this.scale, 4 / this.scale]);
                this.ctx.stroke();
                this.ctx.setLineDash([]);
                this.ctx.globalAlpha = 1;
                if (points.length >= MIN_POINTS) {
                    const distToFirst = ZoneGeometry.distance(this.mouseNative, points[0]);
                    if (distToFirst <= (HIT_RADIUS_SCREEN / this.scale)) {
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
                this.ctx.fillStyle = hovered || dragged ? "#ffffff" : stroke;
                this.ctx.fill();
                this.ctx.strokeStyle = hovered || dragged ? stroke : "#ffffff";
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
        }

        redraw() {
            if (!this.ctx || !this.frameWidth) return;
            this.ctx.clearRect(0, 0, this.frameWidth, this.frameHeight);
            this.paintShapes();
            this.paintOverlay();
            this.paintStatus();
        }
    }

    window.ZoneGeometry = ZoneGeometry;
    window.ZoneEditor = ZoneEditor;

    document.addEventListener("DOMContentLoaded", () => {
        document.querySelectorAll("[data-zone-editor='normalized']").forEach((root) => {
            new ZoneEditor(root, {
                prefix: root.dataset.prefix || "zn",
                normalized: true,
                payloadKey: root.dataset.payloadKey || "points",
                allowEmpty: root.dataset.allowEmpty !== "0",
                doubleClickRequiresEdit: true,
                toastOnLoadError: true,
                clearToast: "Zone cleared",
                savedToast: root.dataset.savedToast || "Saved",
                stroke: root.dataset.stroke || "#43d3ff",
                fill: root.dataset.fill || "rgba(67, 211, 255, 0.28)",
            });
        });
    });
})();
