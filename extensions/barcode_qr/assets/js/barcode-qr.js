/**
 * CVCounter Barcode & QR Scanner extension script.
 * - On settings pages: adds clickable multi-select chips for Barcode formats
 *   while keeping manual comma-separated entry.
 * - On counter pages: displays recent scans and updates live via Socket.IO.
 */
(() => {
    "use strict";

    const initFormatSelector = () => {
        const inputs = Array.from(
            document.querySelectorAll("input[id='extensions-barcode_qr-settings-formats'][data-extension-text-options]")
        );
        inputs.forEach((input) => {
            if (input.dataset.barcodeFormatChipsBound === "true") return;
            input.dataset.barcodeFormatChipsBound = "true";

            const options = (input.dataset.extensionTextOptions || "")
                .split(",")
                .map((item) => item.trim())
                .filter(Boolean);
            if (options.length === 0) return;

            const parseSelected = () =>
                input.value
                    .split(",")
                    .map((item) => item.trim())
                    .filter(Boolean);

            const container = document.createElement("div");
            container.className = "barcode-qr-format-chips";

            const buttons = options.map((format) => {
                const btn = document.createElement("button");
                btn.type = "button";
                btn.className = "btn btn-sm btn-outline-secondary barcode-qr-format-chip";
                btn.dataset.format = format;
                btn.textContent = format;
                btn.addEventListener("click", () => {
                    const current = parseSelected();
                    const lower = format.toLowerCase();
                    const idx = current.findIndex((v) => v.toLowerCase() === lower);
                    if (idx >= 0) {
                        current.splice(idx, 1);
                    } else {
                        current.push(format);
                    }
                    input.value = current.join(",");
                    input.dispatchEvent(new Event("input", {bubbles: true}));
                    input.dispatchEvent(new Event("change", {bubbles: true}));
                    syncActive();
                });
                container.append(btn);
                return btn;
            });

            const syncActive = () => {
                const active = new Set(parseSelected().map((v) => v.toLowerCase()));
                buttons.forEach((btn) => {
                    const isActive = active.has(btn.dataset.format.toLowerCase());
                    btn.classList.toggle("active", isActive);
                    btn.classList.toggle("btn-primary", isActive);
                    btn.classList.toggle("btn-outline-secondary", !isActive);
                    btn.setAttribute("aria-pressed", isActive ? "true" : "false");
                });
            };

            input.addEventListener("input", syncActive);
            input.after(container);
            syncActive();
        });
    };

    if (document.readyState === "loading") {
        document.addEventListener("DOMContentLoaded", initFormatSelector, {once: true});
    } else {
        initFormatSelector();
    }

    const widgets = Array.from(document.querySelectorAll("[data-barcode-qr-widget]"));
    if (widgets.length === 0) return;

    const MAX_ITEMS = 8;

    widgets.forEach((widget) => {
        const cameraId = widget.dataset.cameraId || window.COUNTER_PAGE_OPTIONS?.location || "";
        const emptyText = widget.dataset.emptyText || "No scans in current batch yet.";
        const listEl = widget.querySelector("[data-barcode-qr-list]");
        const countsEl = widget.querySelector("[data-barcode-qr-counts]");
        if (!cameraId || !listEl) return;

        const seen = new Set();
        let totalCount = 0;

        const showEmpty = () => {
            listEl.replaceChildren();
            const empty = document.createElement("li");
            empty.className = "class-count-empty small text-muted";
            empty.dataset.barcodeQrEmpty = "";
            empty.textContent = emptyText;
            listEl.append(empty);
        };

        const updateCounts = () => {
            if (countsEl) {
                countsEl.textContent = `${seen.size} / ${totalCount}`;
            }
        };

        const renderRow = (item, prepend = true) => {
            const empty = listEl.querySelector("[data-barcode-qr-empty]");
            if (empty) empty.remove();

            const li = document.createElement("li");
            li.className = "barcode-qr-widget__item";

            const codeSpan = document.createElement("span");
            codeSpan.className = "barcode-qr-widget__code";
            codeSpan.textContent = String(item.code || "");
            codeSpan.title = String(item.code || "");

            const metaSpan = document.createElement("span");
            metaSpan.className = "badge bg-light text-dark border flex-shrink-0";
            metaSpan.textContent = String(item.symbology || "");

            li.append(codeSpan, metaSpan);
            if (prepend) {
                listEl.prepend(li);
            } else {
                listEl.append(li);
            }
            while (listEl.children.length > MAX_ITEMS) {
                listEl.lastElementChild?.remove();
            }
        };

        const loadRecent = async () => {
            try {
                const resp = await fetch(
                    `/extensions/barcode_qr/scans?camera_id=${encodeURIComponent(cameraId)}&unlinked=1&limit=${MAX_ITEMS}`
                );
                if (!resp.ok) return;
                const payload = await resp.json();
                if (!payload.success || !Array.isArray(payload.data)) return;
                totalCount = payload.meta?.total || 0;
                listEl.replaceChildren();
                if (payload.data.length === 0) {
                    showEmpty();
                } else {
                    payload.data.forEach((item) => {
                        seen.add(item.code);
                        renderRow(item, false);
                    });
                }
                updateCounts();
            } catch (_err) {
                // Keep widget silent on transient network errors.
            }
        };

        loadRecent();

        const bindSocket = () => {
            const socket = window.socket;
            if (!socket) return;
            socket.on("extension_event", (event) => {
                if (!event || event.name !== "extension.barcode_qr.barcode_scanned") return;
                const payload = event.payload || {};
                if (payload.camera_id !== cameraId) return;
                totalCount += 1;
                seen.add(payload.code);
                renderRow(payload, true);
                updateCounts();
            });
        };

        document.addEventListener("counter:saved", () => {
            seen.clear();
            totalCount = 0;
            showEmpty();
            updateCounts();
        });

        if (document.readyState === "complete") {
            bindSocket();
        } else {
            document.addEventListener("DOMContentLoaded", bindSocket, {once: true});
        }
    });
})();
