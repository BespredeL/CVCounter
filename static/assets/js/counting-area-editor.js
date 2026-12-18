/**
 * Computer Vision Counter (CVCounter) - Counting Zone Editor
 *
 * Developed by: Aleksandr Kireev
 * Website: https://bespredel.name
 */

/**
 * Minimum number of points required for a valid polygon
 * @type {number}
 */
const COUNTING_AREA_MIN_POINTS = 3;

/**
 * Vibrant BGR color palette for zones
 * @type {number[][]}
 */
const COUNTING_AREA_ZONE_COLORS = [
    [255, 211, 67],  // Cyan/Sky (#43d3ff) in BGR: [B=255, G=211, R=67]
    [118, 230, 0],   // Green (#00e676)
    [82, 82, 255],   // Coral/Red (#ff5252)
    [129, 64, 255],  // Pink (#ff4081)
    [0, 171, 255],   // Amber (#ffab00)
    [255, 138, 68],  // Blue (#448aff)
    [255, 136, 179], // Purple (#b388ff)
    [182, 233, 29],  // Teal (#1de9b6)
];

/**
 * Direction configurations and labels
 * @type {Record<string, {label: string, icon: string, symbol: string}>}
 */
const COUNTING_AREA_DIRECTION_INFO = {
    any: { label: "Any direction", icon: "🔄", symbol: "Any", ux: 0, uy: 0 },
    left_to_right: { label: "Left to right", icon: "➡️", symbol: "L → R", ux: 1, uy: 0 },
    right_to_left: { label: "Right to left", icon: "⬅️", symbol: "R → L", ux: -1, uy: 0 },
    top_to_bottom: { label: "Top to bottom", icon: "⬇️", symbol: "T ↓ B", ux: 0, uy: 1 },
    bottom_to_top: { label: "Bottom to top", icon: "⬆️", symbol: "B ↑ T", ux: 0, uy: -1 },
    top_left_to_bottom_right: { label: "Top-left to bottom-right", icon: "↘️", symbol: "TL ↘ BR", ux: 0.7071, uy: 0.7071 },
    bottom_left_to_top_right: { label: "Bottom-left to top-right", icon: "↗️", symbol: "BL ↗ TR", ux: 0.7071, uy: -0.7071 },
    top_right_to_bottom_left: { label: "Top-right to bottom-left", icon: "↙️", symbol: "TR ↙ BL", ux: -0.7071, uy: 0.7071 },
    bottom_right_to_top_left: { label: "Bottom-right to top-left", icon: "↖️", symbol: "BR ↖ TL", ux: -0.7071, uy: -0.7071 },
};

/**
 * Utility functions for color conversions
 */
const CountingAreaColorUtil = {
    /**
     * Convert BGR array to Hex string (#rrggbb)
     * @param {number} b
     * @param {number} g
     * @param {number} r
     * @returns {string}
     */
    bgrToHex(b, g, r) {
        const h = (n) => Math.max(0, Math.min(255, Math.round(n))).toString(16).padStart(2, "0");
        return `#${h(r)}${h(g)}${h(b)}`;
    },

    /**
     * Convert Hex string (#rrggbb) to BGR array [b, g, r]
     * @param {string} hex
     * @returns {number[]}
     */
    hexToBgr(hex) {
        const clean = hex.replace("#", "");
        const r = parseInt(clean.slice(0, 2), 16) || 0;
        const g = parseInt(clean.slice(2, 4), 16) || 0;
        const b = parseInt(clean.slice(4, 6), 16) || 0;
        return [b, g, r];
    },

    /**
     * Convert BGR to RGBA string
     * @param {number[]} bgr
     * @param {number} alpha
     * @returns {string}
     */
    bgrToRgba(bgr, alpha = 1) {
        const [b, g, r] = bgr || [255, 211, 67];
        return `rgba(${r}, ${g}, ${b}, ${alpha})`;
    },
};

/**
 * Shared polygon geometry from zone-canvas.js.
 */
const CountingAreaGeometry = window.ZoneGeometry;

/**
 * Modern High-Performance Counting Zone Canvas Editor
 */
class CountingAreaEditor extends window.ZoneEditor {
    /**
     * @param {HTMLElement} root
     */
    constructor(root) {
        super(root, {
            prefix: "ca",
            fullscreen: true,
            autoload: false,
            historyLimit: 40,
            closeToast: "Zone saved",
            clearToast: "Points cleared",
            undoToast: "Undo applied",
            savedToast: "Zone saved",
        });
        this.colorInput = document.getElementById("ca-color");
        this.zoneCardsListEl = document.getElementById("ca-zone-cards-list");
        this.zonesCountBadge = document.getElementById("ca-zones-count-badge");
        this.activeZoneTitle = document.getElementById("ca-active-zone-title");
        this.activeZonePtsBadge = document.getElementById("ca-active-zone-pts");
        this.zones = [this.createZone(COUNTING_AREA_ZONE_COLORS[0])];
        this.activeZoneIndex = 0;
        this.bindEvents();
        this.bindPaletteChips();
        this.sync();
        this.load();
    }

    activePoints() {
        return this.activeZone ? this.activeZone.points : [];
    }

    replacePoints(points) {
        this.activeZone.points = points.map((point) => ({x: point.x, y: point.y}));
    }

    strokeColor() {
        const color = this.activeZone && this.activeZone.colorBgr ? this.activeZone.colorBgr : COUNTING_AREA_ZONE_COLORS[0];
        return CountingAreaColorUtil.bgrToHex(color[0], color[1], color[2]);
    }

    showActiveHandles() {
        return !this.activeZone || this.activeZone.visible !== false;
    }

    selectZoneAt(pt) {
        for (let i = 0; i < this.zones.length; i++) {
            if (i !== this.activeZoneIndex && this.zones[i].visible !== false) {
                if (CountingAreaGeometry.pointInPolygon(pt, this.zones[i].points)) {
                    this.selectZone(i);
                    return;
                }
            }
        }
    }

    capture() {
        return {
            activeZoneIndex: this.activeZoneIndex,
            zones: this.zones.map((zone) => ({
                points: zone.points.map((point) => ({x: point.x, y: point.y})),
                colorBgr: [...zone.colorBgr],
                direction: zone.direction || "any",
                visible: zone.visible !== false,
            })),
        };
    }

    restore(state) {
        this.zones = state.zones.map((zone) => {
            const created = this.createZone(zone.colorBgr, zone.points, zone.direction);
            created.visible = zone.visible !== false;
            return created;
        });
        this.activeZoneIndex = Math.min(state.activeZoneIndex, this.zones.length - 1);
    }

    sync() {
        this.syncActiveZoneUI();
        this.renderZoneList();
        this.updateHistoryButtons();
    }

    applyData(data) {
        this.zones = this.zonesFromPayload(data);
        this.activeZoneIndex = 0;
    }

    validate() {
        const incomplete = this.zones.findIndex((zone) => zone.points.length < COUNTING_AREA_MIN_POINTS);
        if (incomplete >= 0) {
            this.selectZone(incomplete);
            return window.trans("At least 3 points required");
        }
        return null;
    }

    buildPayload() {
        return {
            counting_areas: this.zones.map((zone) => ({
                points: zone.points.map((point) => [point.x, point.y]),
                color: zone.colorBgr,
                direction: zone.direction || "any",
            })),
        };
    }

    /**
     * Create a zone object
     * @param {number[]} colorBgr
     * @param {Array<{x: number, y: number}>} [points]
     * @param {string} [direction]
     * @returns {{points: Array<{x: number, y: number}>, colorBgr: number[], direction: string, visible: boolean}}
     */
    createZone(colorBgr, points = [], direction = "any") {
        return {
            points: points ? points.map((p) => ({ x: p.x, y: p.y })) : [],
            colorBgr: [...(colorBgr || COUNTING_AREA_ZONE_COLORS[0])],
            direction: direction || "any",
            visible: true,
        };
    }

    /**
     * Getter for current active zone
     */
    get activeZone() {
        if (!this.zones || this.zones.length === 0) return null;
        if (!this.zones[this.activeZoneIndex]) {
            this.activeZoneIndex = 0;
        }
        return this.zones[this.activeZoneIndex];
    }

    /**
     * Select active zone by index
     * @param {number} index
     */
    selectZone(index) {
        if (index < 0 || index >= this.zones.length) return;
        this.activeZoneIndex = index;
        this.dragMode = null;
        this.hoverEdge = null;
        this.syncActiveZoneUI();
        this.renderZoneList();
        this.redraw();
    }

    /**
     * Add a new zone
     */
    addZone() {
        this.pushState();
        const nextColor = COUNTING_AREA_ZONE_COLORS[this.zones.length % COUNTING_AREA_ZONE_COLORS.length];
        const newZone = this.createZone(nextColor);
        this.zones.push(newZone);
        this.selectZone(this.zones.length - 1);
        this.setToolMode("draw");
        showToast(window.trans("Zone added"), "success");
    }

    /**
     * Duplicate the active zone
     * @param {number} [index]
     */
    duplicateZone(index = this.activeZoneIndex) {
        const source = this.zones[index];
        if (!source) return;

        this.pushState();
        const nextColor = COUNTING_AREA_ZONE_COLORS[this.zones.length % COUNTING_AREA_ZONE_COLORS.length];
        // Shift points slightly by 25px
        const offset = Math.max(15, Math.round(this.frameWidth * 0.025));
        const newPoints = source.points.map((p) => ({
            x: Math.min(this.frameWidth, p.x + offset),
            y: Math.min(this.frameHeight, p.y + offset),
        }));

        const newZone = this.createZone(nextColor, newPoints, source.direction || "any");
        this.zones.push(newZone);
        this.selectZone(this.zones.length - 1);
        showToast(window.trans("Zone duplicated"), "info");
    }

    /**
     * Toggle visibility of a zone
     * @param {number} index
     */
    toggleZoneVisibility(index) {
        const zone = this.zones[index];
        if (!zone) return;
        zone.visible = zone.visible === false ? true : false;
        this.renderZoneList();
        this.redraw();
    }

    /**
     * Delete a zone
     * @param {number} [index]
     */
    deleteZone(index = this.activeZoneIndex) {
        if (this.zones.length <= 1) {
            showToast(window.trans("At least one zone required"), "warning");
            return;
        }

        this.pushState();
        this.zones.splice(index, 1);
        this.activeZoneIndex = Math.max(0, Math.min(this.activeZoneIndex, this.zones.length - 1));
        this.syncActiveZoneUI();
        this.renderZoneList();
        this.redraw();
        showToast(window.trans("Zone deleted"), "secondary");
    }

    /**
     * Sync UI controls with the active zone
     */
    syncActiveZoneUI() {
        const zone = this.activeZone;
        if (!zone) return;

        const hex = CountingAreaColorUtil.bgrToHex(zone.colorBgr[0], zone.colorBgr[1], zone.colorBgr[2]);
        if (this.colorInput) this.colorInput.value = hex;

        // Update active palette chip indicator
        document.querySelectorAll(".ca-color-chip").forEach((chip) => {
            chip.classList.toggle("active", chip.dataset.color.toLowerCase() === hex.toLowerCase());
        });

        // Update active zone info in sidebar
        if (this.activeZoneTitle) {
            this.activeZoneTitle.textContent = window.trans("Zone {index}", { index: this.activeZoneIndex + 1 });
        }
        if (this.activeZonePtsBadge) {
            const count = zone.points.length;
            this.activeZonePtsBadge.textContent = `${count} ${window.trans("Points").toLowerCase()}`;
            this.activeZonePtsBadge.className = `badge ${count >= COUNTING_AREA_MIN_POINTS ? "bg-success-subtle text-success-emphasis border border-success-subtle" : "bg-warning-subtle text-warning-emphasis border border-warning-subtle"}`;
        }

        // Update direction radio and label
        const dir = zone.direction || "any";
        const dirRadio = document.querySelector(`input[name='ca-zone-direction'][value='${dir}']`);
        if (dirRadio) dirRadio.checked = true;

        const dirLabel = document.getElementById("ca-direction-label");
        if (dirLabel) {
            const info = COUNTING_AREA_DIRECTION_INFO[dir] || COUNTING_AREA_DIRECTION_INFO.any;
            dirLabel.textContent = `${info.icon} ${window.trans(info.label)}`;
        }
    }

    /**
     * Render the zone list cards in the sidebar
     */
    renderZoneList() {
        if (!this.zoneCardsListEl) return;
        this.zoneCardsListEl.replaceChildren();

        if (this.zonesCountBadge) {
            this.zonesCountBadge.textContent = this.zones.length;
        }

        this.zones.forEach((zone, idx) => {
            const isActive = idx === this.activeZoneIndex;
            const hex = CountingAreaColorUtil.bgrToHex(zone.colorBgr[0], zone.colorBgr[1], zone.colorBgr[2]);
            const count = zone.points.length;
            const area = this.frameWidth && this.frameHeight
                ? ((CountingAreaGeometry.polygonArea(zone.points) / (this.frameWidth * this.frameHeight)) * 100).toFixed(1)
                : 0;

            const card = document.createElement("div");
            card.className = `ca-zone-card d-flex align-items-center justify-content-between gap-2 ${isActive ? "active" : ""} ${zone.visible === false ? "is-hidden" : ""}`;
            card.style.setProperty("--zone-card-color", hex);

            // Left: Swatch + Title + Stats
            const left = document.createElement("div");
            left.className = "d-flex align-items-center gap-2 flex-grow-1 min-w-0";

            const swatch = document.createElement("span");
            swatch.className = "ca-zone-swatch";
            swatch.style.backgroundColor = hex;
            swatch.title = hex;

            const info = document.createElement("div");
            info.className = "d-flex flex-column min-w-0";

            const name = document.createElement("span");
            name.className = "fw-medium small text-truncate";
            name.textContent = window.trans("Zone {index}", { index: idx + 1 });

            const dir = zone.direction || "any";
            const dirInfo = COUNTING_AREA_DIRECTION_INFO[dir] || COUNTING_AREA_DIRECTION_INFO.any;

            const statsRow = document.createElement("div");
            statsRow.className = "d-flex align-items-center gap-1 flex-wrap";

            const stats = document.createElement("span");
            stats.className = "text-body-secondary font-monospace";
            stats.style.fontSize = "0.72rem";
            stats.textContent = `${count} pts · ${area}%`;

            const dirBadge = document.createElement("span");
            dirBadge.className = `badge rounded-pill ${dir === "any" ? "bg-body-secondary text-body-secondary" : "bg-primary-subtle text-primary border border-primary-subtle"}`;
            dirBadge.style.fontSize = "0.68rem";
            dirBadge.textContent = `${dirInfo.icon} ${window.trans(dirInfo.label)}`;
            dirBadge.title = window.trans(dirInfo.label);

            statsRow.append(stats, dirBadge);
            info.append(name, statsRow);
            left.append(swatch, info);

            // Right: Actions (Visibility, Duplicate, Delete)
            const actions = document.createElement("div");
            actions.className = "d-flex align-items-center gap-2 flex-shrink-0";

            // Visibility button
            const visBtn = document.createElement("button");
            visBtn.type = "button";
            visBtn.className = "btn btn-sm btn-outline-secondary p-1 border-0";
            visBtn.title = zone.visible === false ? window.trans("Show zone") : window.trans("Hide zone");
            visBtn.innerHTML = zone.visible === false
                ? `<svg xmlns="http://www.w3.org/2000/svg" width="13" height="13" fill="currentColor" class="bi bi-eye-slash" viewBox="0 0 16 16"><path d="M13.359 11.238C15.06 9.72 16 8 16 8s-3-5.5-8-5.5a7 7 0 0 0-2.79.588l.77.771A6 6 0 0 1 8 3.5c2.12 0 3.879 1.168 5.168 2.457A13 13 0 0 1 14.828 8q-.086.13-.195.288c-.335.48-.83 1.12-1.465 1.755q-.247.248-.517.486z"/><path d="M11.297 9.176a3.5 3.5 0 0 0-4.474-4.474l.823.823a2.5 2.5 0 0 1 2.829 2.829zm-2.943 1.299.822.822a3.5 3.5 0 0 1-4.474-4.474l.823.823a2.5 2.5 0 0 0 2.829 2.829"/><path d="M3.35 5.47q-.27.24-.518.487A13 13 0 0 0 1.172 8l.195.288c.335.48.83 1.12 1.465 1.755C4.121 11.332 5.881 12.5 8 12.5c.716 0 1.39-.133 2.02-.36l.77.772A7 7 0 0 1 8 13.5C3 13.5 0 8 0 8s.939-1.721 2.641-3.238l.708.709zm10.296 8.884-12-12 .708-.708 12 12z"/></svg>`
                : `<svg xmlns="http://www.w3.org/2000/svg" width="13" height="13" fill="currentColor" class="bi bi-eye" viewBox="0 0 16 16"><path d="M16 8s-3-5.5-8-5.5S0 8 0 8s3 5.5 8 5.5S16 8 16 8M1.173 8a13 13 0 0 1 1.66-2.043C4.12 4.668 5.88 3.5 8 3.5s3.879 1.168 5.168 2.457A13 13 0 0 1 14.828 8q-.086.13-.195.288c-.335.48-.83 1.12-1.465 1.755C11.879 11.332 10.119 12.5 8 12.5s-3.879-1.168-5.168-2.457A13 13 0 0 1 1.172 8z"/><path d="M8 5.5a2.5 2.5 0 1 0 0 5 2.5 2.5 0 0 0 0-5M4.5 8a3.5 3.5 0 1 1 7 0 3.5 3.5 0 0 1-7 0"/></svg>`;
            visBtn.addEventListener("click", (e) => {
                e.stopPropagation();
                this.toggleZoneVisibility(idx);
            });

            // Duplicate button
            const dupBtn = document.createElement("button");
            dupBtn.type = "button";
            dupBtn.className = "btn btn-sm btn-outline-secondary p-1 border-0";
            dupBtn.title = window.trans("Duplicate zone");
            dupBtn.innerHTML = `<svg xmlns="http://www.w3.org/2000/svg" width="13" height="13" fill="currentColor" class="bi bi-copy" viewBox="0 0 16 16"><path fill-rule="evenodd" d="M4 2a2 2 0 0 1 2-2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2zm2-1a1 1 0 0 0-1 1v8a1 1 0 0 0 1 1h8a1 1 0 0 0 1-1V2a1 1 0 0 0-1-1zM2 5a1 1 0 0 0-1 1v8a1 1 0 0 0 1 1h8a1 1 0 0 0 1-1v-1h1v1a2 2 0 0 1-2 2H2a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2h1v1z"/></svg>`;
            dupBtn.addEventListener("click", (e) => {
                e.stopPropagation();
                this.duplicateZone(idx);
            });

            // Delete button
            const delBtn = document.createElement("button");
            delBtn.type = "button";
            delBtn.className = "btn btn-sm btn-outline-danger p-1 border-0";
            delBtn.title = window.trans("Delete zone");
            delBtn.disabled = this.zones.length <= 1;
            delBtn.innerHTML = `<svg xmlns="http://www.w3.org/2000/svg" width="13" height="13" fill="currentColor" class="bi bi-x-lg" viewBox="0 0 16 16"><path d="M2.146 2.854a.5.5 0 1 1 .708-.708L8 7.293l5.146-5.147a.5.5 0 0 1 .708.708L8.707 8l5.147 5.146a.5.5 0 0 1-.708.708L8 8.707l-5.146 5.147a.5.5 0 0 1-.708-.708L7.293 8z"/></svg>`;
            delBtn.addEventListener("click", (e) => {
                e.stopPropagation();
                this.deleteZone(idx);
            });

            actions.append(visBtn, dupBtn, delBtn);

            card.append(left, actions);
            card.addEventListener("click", () => this.selectZone(idx));
            this.zoneCardsListEl.append(card);
        });
    }

    /**
     * Bind palette color chips
     */
    bindPaletteChips() {
        document.querySelectorAll(".ca-color-chip").forEach((chip) => {
            chip.addEventListener("click", () => {
                const hex = chip.dataset.color;
                this.pushState();
                this.activeZone.colorBgr = CountingAreaColorUtil.hexToBgr(hex);
                this.syncActiveZoneUI();
                this.renderZoneList();
                this.redraw();
            });
        });
    }

    /**
     * Bind toolbar, canvas, and keyboard events
     */
    bindEvents() {
        document.getElementById("ca-btn-add-zone")?.addEventListener("click", () => this.addZone());

        // Color input
        this.colorInput?.addEventListener("input", (e) => {
            this.activeZone.colorBgr = CountingAreaColorUtil.hexToBgr(e.target.value);
            this.syncActiveZoneUI();
            this.renderZoneList();
            this.redraw();
        });

        // Direction radio selection
        document.querySelectorAll("input[name='ca-zone-direction']").forEach((radio) => {
            radio.addEventListener("change", (e) => {
                if (this.activeZone) {
                    this.pushState();
                    this.activeZone.direction = e.target.value;
                    this.syncActiveZoneUI();
                    this.renderZoneList();
                    this.redraw();
                }
            });
        });
    }


    /**
     * Paint counting zones. The shared canvas draws vertices and the rubber band.
     */
    paintShapes() {
        this.zones.forEach((zone, index) => {
            if (index !== this.activeZoneIndex && zone.visible !== false) {
                this.drawZoneShape(zone, false, index);
            }
        });
        if (this.activeZone && this.activeZone.visible !== false) {
            this.drawZoneShape(this.activeZone, true, this.activeZoneIndex);
        }
    }

    paintStatus() {
        const ptsCount = this.activePoints().length;
        const area = this.frameWidth && this.frameHeight
            ? ((CountingAreaGeometry.polygonArea(this.activePoints()) / (this.frameWidth * this.frameHeight)) * 100).toFixed(1)
            : "0.0";
        let status = `${window.trans("Zone {index}", { index: this.activeZoneIndex + 1 })}: ${ptsCount} ${window.trans("Points").toLowerCase()} (${area}%)`;
        if (ptsCount < COUNTING_AREA_MIN_POINTS) {
            status += ` — ${window.trans("Need at least 3 points")}`;
        }
        if (this.statusEl) this.statusEl.textContent = status;
    }

    /**
     * Draw a single zone polygon and vertices
     * @param {{points: Array<{x: number, y: number}>, colorBgr: number[]}} zone
     * @param {boolean} isActive
     * @param {number} zoneIndex
     */
    drawZoneShape(zone, isActive, zoneIndex) {
        const points = zone.points || [];
        const colorBgr = zone.colorBgr || COUNTING_AREA_ZONE_COLORS[0];
        const hex = CountingAreaColorUtil.bgrToHex(colorBgr[0], colorBgr[1], colorBgr[2]);

        const fillAlpha = isActive ? 0.35 : 0.16;
        const lineWidth = (isActive ? 3 : 1.8) / this.scale;

        // Draw closed polygon
        if (points.length >= 3) {
            this.ctx.beginPath();
            this.ctx.moveTo(points[0].x, points[0].y);
            for (let i = 1; i < points.length; i++) {
                this.ctx.lineTo(points[i].x, points[i].y);
            }
            this.ctx.closePath();
            this.ctx.fillStyle = CountingAreaColorUtil.bgrToRgba(colorBgr, fillAlpha);
            this.ctx.fill();

            this.ctx.strokeStyle = hex;
            this.ctx.lineWidth = lineWidth;
            this.ctx.stroke();

            // Centroid zone badge
            const centroid = CountingAreaGeometry.polygonCentroid(points);
            const dir = zone.direction || "any";
            const dirInfo = COUNTING_AREA_DIRECTION_INFO[dir] || COUNTING_AREA_DIRECTION_INFO.any;
            const badgeLabel = `${window.trans("Zone {index}", { index: zoneIndex + 1 })}${dir !== "any" ? " " + dirInfo.icon : ""}`;
            this.drawCentroidBadge(centroid.x, centroid.y, badgeLabel, hex, isActive);

            if (dir !== "any") {
                this.drawDirectionArrow(centroid.x, centroid.y, dir, hex, isActive);
            }
        } else if (points.length === 2) {
            this.ctx.beginPath();
            this.ctx.moveTo(points[0].x, points[0].y);
            this.ctx.lineTo(points[1].x, points[1].y);
            this.ctx.strokeStyle = hex;
            this.ctx.lineWidth = lineWidth;
            this.ctx.stroke();
        }
    }

    /**
     * Draw centroid zone label badge
     */
    drawCentroidBadge(cx, cy, label, hex, isActive) {
        const fontSize = Math.max(10, Math.min(15, Math.round(12 / this.scale)));
        this.ctx.font = `600 ${fontSize}px sans-serif`;
        const textWidth = this.ctx.measureText(label).width;

        const padX = 6 / this.scale;
        const padY = 3 / this.scale;
        const bgW = textWidth + padX * 2;
        const bgH = fontSize + padY * 2;

        const bx = cx - bgW / 2;
        const by = cy - bgH / 2;
        const r = 4 / this.scale;

        this.ctx.beginPath();
        this.ctx.roundRect(bx, by, bgW, bgH, r);
        this.ctx.fillStyle = "rgba(10, 12, 16, 0.78)";
        this.ctx.fill();
        this.ctx.strokeStyle = isActive ? hex : "rgba(255, 255, 255, 0.3)";
        this.ctx.lineWidth = 1 / this.scale;
        this.ctx.stroke();

        this.ctx.fillStyle = "#ffffff";
        this.ctx.textAlign = "center";
        this.ctx.textBaseline = "middle";
        this.ctx.fillText(label, cx, cy);
        this.ctx.textAlign = "start";
        this.ctx.textBaseline = "alphabetic";
    }

    /**
     * Draw direction arrow on canvas inside zone
     * @param {number} cx
     * @param {number} cy
     * @param {string} direction
     * @param {string} hex
     * @param {boolean} isActive
     */
    drawDirectionArrow(cx, cy, direction, hex, isActive) {
        const info = COUNTING_AREA_DIRECTION_INFO[direction];
        if (!info || (!info.ux && !info.uy)) return;

        const arrowLen = Math.max(22, Math.min(55, 36 / this.scale));
        const dx = arrowLen * info.ux;
        const dy = arrowLen * info.uy;

        const startX = cx - dx * 0.7;
        const startY = cy - dy * 0.7;
        const endX = cx + dx * 0.7;
        const endY = cy + dy * 0.7;

        const headLen = Math.max(7, arrowLen * 0.35);
        const angle = Math.atan2(endY - startY, endX - startX);

        this.ctx.save();
        this.ctx.strokeStyle = isActive ? "#ffffff" : hex;
        this.ctx.fillStyle = isActive ? "#ffffff" : hex;
        this.ctx.lineWidth = (isActive ? 3.5 : 2.5) / this.scale;
        this.ctx.lineCap = "round";

        this.ctx.shadowColor = "rgba(0,0,0,0.85)";
        this.ctx.shadowBlur = 4;

        this.ctx.beginPath();
        this.ctx.moveTo(startX, startY);
        this.ctx.lineTo(endX, endY);
        this.ctx.stroke();

        this.ctx.beginPath();
        this.ctx.moveTo(endX, endY);
        this.ctx.lineTo(
            endX - headLen * Math.cos(angle - Math.PI / 6),
            endY - headLen * Math.sin(angle - Math.PI / 6)
        );
        this.ctx.lineTo(
            endX - headLen * Math.cos(angle + Math.PI / 6),
            endY - headLen * Math.sin(angle + Math.PI / 6)
        );
        this.ctx.closePath();
        this.ctx.fill();
        this.ctx.stroke();

        this.ctx.restore();
    }


    /**
     * Parse zones from server API response
     */
    zonesFromPayload(data) {
        const areas = Array.isArray(data.counting_areas) ? data.counting_areas : [];
        if (areas.length > 0) {
            return areas.map((area, index) => {
                const color = Array.isArray(area.color) && area.color.length === 3
                    ? area.color
                    : COUNTING_AREA_ZONE_COLORS[index % COUNTING_AREA_ZONE_COLORS.length];
                const direction = typeof area.direction === "string" ? area.direction : "any";
                return this.createZone(color, (area.points || []).map((p) => ({ x: p[0], y: p[1] })), direction);
            });
        }

        const fallbackColor = Array.isArray(data.counting_area_color) && data.counting_area_color.length === 3
            ? data.counting_area_color
            : COUNTING_AREA_ZONE_COLORS[0];
        const fallbackDirection = typeof data.counting_area_direction === "string" ? data.counting_area_direction : "any";

        return [
            this.createZone(fallbackColor, (data.counting_area || []).map((p) => ({ x: p[0], y: p[1] })), fallbackDirection),
        ];
    }


}

/**
 * Page bootstrap
 */
document.addEventListener("DOMContentLoaded", () => {
    const root = document.getElementById("counting-area-app");
    if (root) {
        window.countingAreaEditor = new CountingAreaEditor(root);
    }
});
