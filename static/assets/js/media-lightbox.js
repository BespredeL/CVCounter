/**
 * Reusable lightbox viewer controller for images/videos in CVCounter pages and extensions.
 */
(function () {
    "use strict";

    const instances = new WeakMap();

    function getController(modalEl) {
        if (!modalEl || typeof bootstrap === "undefined") return null;
        if (instances.has(modalEl)) return instances.get(modalEl);

        const modal = bootstrap.Modal.getOrCreateInstance(modalEl);
        const titleEl = modalEl.querySelector(".modal-title");
        const counterEl = modalEl.querySelector("[data-lb-counter]");
        const metaEl = modalEl.querySelector("[data-lb-meta]");
        const loadingEl = modalEl.querySelector("[data-lb-loading]");
        const errorEl = modalEl.querySelector("[data-lb-error]");
        const imgEl = modalEl.querySelector("[data-lb-image]");
        const videoEl = modalEl.querySelector("[data-lb-video]");
        const downloadEl = modalEl.querySelector("[data-lb-download]");
        const deleteBtn = modalEl.querySelector("[data-lb-delete]");
        const btnPrev = modalEl.querySelector("[data-lb-prev]");
        const btnNext = modalEl.querySelector("[data-lb-next]");

        let items = [];
        let index = -1;
        let onDelete = null;

        function setLoading(visible) {
            if (loadingEl) loadingEl.classList.toggle("d-none", !visible);
        }

        function setError(message) {
            if (!errorEl) return;
            errorEl.textContent = message || "";
            errorEl.classList.toggle("d-none", !message);
        }

        function updateNav() {
            const multi = items.length > 1;
            if (btnPrev) {
                btnPrev.classList.toggle("d-none", !multi);
                btnPrev.disabled = index <= 0;
                btnPrev.classList.toggle("opacity-25", index <= 0);
            }
            if (btnNext) {
                btnNext.classList.toggle("d-none", !multi);
                btnNext.disabled = index >= items.length - 1;
                btnNext.classList.toggle("opacity-25", index >= items.length - 1);
            }
            if (counterEl) {
                counterEl.textContent = multi ? `${index + 1} / ${items.length}` : "";
            }
        }

        function renderCurrent() {
            if (index < 0 || index >= items.length) return;
            const item = items[index];
            setError("");
            setLoading(true);

            if (titleEl) titleEl.textContent = item.title || "";
            if (metaEl) metaEl.textContent = item.meta || "";
            if (downloadEl) {
                const dl = item.downloadUrl || item.url;
                if (dl) {
                    downloadEl.href = dl;
                    downloadEl.classList.remove("d-none");
                } else {
                    downloadEl.classList.add("d-none");
                }
            }
            if (deleteBtn) {
                const canDelete = typeof onDelete === "function" && item.deletable !== false;
                deleteBtn.classList.toggle("d-none", !canDelete);
            }
            if (videoEl) {
                videoEl.pause();
                videoEl.classList.add("d-none");
            }
            if (imgEl) {
                imgEl.classList.add("d-none");
                imgEl.onload = () => {
                    setLoading(false);
                    imgEl.classList.remove("d-none");
                };
                imgEl.onerror = () => {
                    setLoading(false);
                    setError(item.errorText || "Failed to load image.");
                };
                imgEl.alt = item.title || "";
                imgEl.src = item.url;
            }
            updateNav();
        }

        if (btnPrev) {
            btnPrev.addEventListener("click", () => {
                if (index > 0) {
                    index -= 1;
                    renderCurrent();
                }
            });
        }
        if (btnNext) {
            btnNext.addEventListener("click", () => {
                if (index < items.length - 1) {
                    index += 1;
                    renderCurrent();
                }
            });
        }
        if (deleteBtn) {
            deleteBtn.addEventListener("click", async () => {
                if (typeof onDelete !== "function" || index < 0 || index >= items.length) return;
                const removed = await onDelete(items[index], index);
                if (removed) {
                    items.splice(index, 1);
                    if (items.length === 0) {
                        modal.hide();
                    } else {
                        index = Math.min(index, items.length - 1);
                        renderCurrent();
                    }
                }
            });
        }

        modalEl.addEventListener("keydown", (ev) => {
            if (ev.key === "ArrowLeft" && index > 0) {
                index -= 1;
                renderCurrent();
            } else if (ev.key === "ArrowRight" && index < items.length - 1) {
                index += 1;
                renderCurrent();
            }
        });

        modalEl.addEventListener("hidden.bs.modal", () => {
            if (imgEl) {
                imgEl.onload = null;
                imgEl.onerror = null;
                imgEl.classList.add("d-none");
                imgEl.removeAttribute("src");
            }
            setLoading(false);
            setError("");
        });

        const controller = {
            open(opts) {
                items = Array.isArray(opts.items) ? opts.items.slice() : [];
                index = Math.max(0, Math.min(items.length - 1, Number(opts.index) || 0));
                onDelete = typeof opts.onDelete === "function" ? opts.onDelete : null;
                if (!items.length) return;
                renderCurrent();
                modal.show();
            },
            close() {
                modal.hide();
            },
        };
        instances.set(modalEl, controller);
        return controller;
    }

    window.CVCounterMediaLightbox = {
        open(options) {
            const opts = options || {};
            const target = typeof opts.modal === "string"
                ? document.getElementById(opts.modal)
                : (opts.modal || document.getElementById(opts.modalId || "reportsMediaModal"));
            const ctrl = getController(target);
            if (ctrl) ctrl.open(opts);
        },
    };
})();
