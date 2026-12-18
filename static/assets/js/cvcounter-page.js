/**
 * Computer Vision Counter (CVCounter)
 * Single counter page UI (video / text views).
 *
 * Developed by: Aleksandr Kireev
 * Website: https://bespredel.name
 */
const CounterPage = {
    /**
     * Last committed count payload from the server.
     *
     * @type {{total: number, current: number, defect: number, correct: number, by_class: Array<object>}}
     */
    _baseCounts: {
        total: 0,
        current: 0,
        defect: 0,
        correct: 0,
        by_class: [],
    },

    /**
     * Debounce timer for pending-count sync.
     *
     * @type {number|null}
     */
    _pendingSyncTimer: null,

    /**
     * Page bootstrap options rendered from the server.
     *
     * @returns {object|null}
     */
    options() {
        return window.COUNTER_PAGE_OPTIONS || null;
    },

    /**
     * Read numeric value from a counter input.
     *
     * @param {string} selector - Input selector
     * @returns {number}
     */
    counterInputValue(selector) {
        return parseInt(document.querySelector(selector)?.value, 10) || 0;
    },

    /**
     * Set input values without triggering a server sync.
     *
     * @param {string} selector - Input selector
     * @param {number|string} value - Value to set
     * @returns {void}
     */
    _setInputValueSilently(selector, value) {
        document.querySelectorAll(selector).forEach((el) => {
            el.value = value;
        });
    },

    /**
     * Set the same value on all matching counter inputs.
     *
     * @param {string} selector - Input selector
     * @param {number|string} value - Value to set
     * @returns {void}
     */
    setCounterInputValue(selector, value) {
        this._setInputValueSilently(selector, value);
        this.refreshDisplays();
    },

    /**
     * Update a counter display element by id.
     *
     * @param {string} id - Element id
     * @param {number|string} value - Display value
     * @returns {void}
     */
    setCounterDisplay(id, value) {
        const el = document.getElementById(id);
        if (el) {
            el.textContent = value;
        }
    },

    /**
     * Persist pending keyboard values on the server.
     *
     * @returns {Promise<void>}
     */
    syncPendingCounts() {
        const url = this.options()?.urls?.pending;
        if (!url) {
            return Promise.resolve();
        }

        return fetch(url, {
            method: "POST",
            headers: {"Content-Type": "application/x-www-form-urlencoded"},
            body: new URLSearchParams({
                defect_count: this.counterInputValue("#defect_keyboard input"),
                correct_count: this.counterInputValue("#correct_keyboard input"),
            }),
        })
            .then((r) => r.json())
            .then((data) => {
                this.applyCounts(data);
            })
            .catch(() => {
            });
    },

    /**
     * Debounce pending-count sync to the server.
     *
     * @returns {void}
     */
    schedulePendingSync() {
        clearTimeout(this._pendingSyncTimer);

        this._pendingSyncTimer = setTimeout(() => {
            this.syncPendingCounts();
        }, 250);
    },

    /**
     * Save defect / correct counts and custom fields.
     *
     * @param {string} url - Save endpoint
     * @returns {void}
     */
    saveCount(url) {
        const customFields = {};

        document.querySelectorAll(".custom_field").forEach((el) => {
            customFields[el.name] = el.value;
        });

        this.syncPendingCounts().then(() => fetch(url, {
            method: "POST",
            headers: {
                "Content-Type": "application/x-www-form-urlencoded",
                "X-Requested-With": "XMLHttpRequest",
            },
            body: new URLSearchParams({
                correct_count: this.counterInputValue("#correct_keyboard input"),
                defect_count: this.counterInputValue("#defect_keyboard input"),
                custom_fields: JSON.stringify(customFields),
            }),
        }))
            .then((r) => {
                if (!r.ok) throw new Error(`HTTP ${r.status}`);
                return r.json();
            })
            .then((data) => {
                this.applyCounts(data);
                document.dispatchEvent(new CustomEvent("counter:saved"));
            })
            .catch((err) => {
                console.error("saveCount failed:", err);
            });
    },

    /**
     * Reset all counts and custom fields.
     *
     * @param {string} url - Reset endpoint
     * @returns {void}
     */
    resetCount(url) {
        fetch(url, {headers: {"X-Requested-With": "XMLHttpRequest"}})
            .then((r) => {
                if (!r.ok) throw new Error(`HTTP ${r.status}`);
                return r.json();
            })
            .then((data) => {
                this.applyCounts(data);

                document.querySelectorAll(".custom_field").forEach((el) => {
                    if (el.matches('input[type="checkbox"], input[type="radio"]')) {
                        el.checked = false;
                    } else if (el.matches("input, textarea")) {
                        el.value = "";
                    } else if (el.tagName === "SELECT") {
                        el.selectedIndex = 0;
                    }
                });
                document.dispatchEvent(new CustomEvent("counter:reset"));
            })
            .catch((err) => {
                console.error("resetCount failed:", err);
            });
    },

    /**
     * Reset the current batch count.
     *
     * @param {string} url - Reset current endpoint
     * @returns {void}
     */
    resetCountCurrent(url) {
        this.syncPendingCounts().then(() => fetch(url, {
            method: "POST",
            headers: {
                "Content-Type": "application/x-www-form-urlencoded",
                "X-Requested-With": "XMLHttpRequest",
            },
            body: new URLSearchParams({
                correct_count: this.counterInputValue("#correct_keyboard input"),
                defect_count: this.counterInputValue("#defect_keyboard input"),
            }),
        }))
            .then((r) => {
                if (!r.ok) throw new Error(`HTTP ${r.status}`);
                return r.json();
            })
            .then((data) => {
                this.applyCounts(data);
                document.dispatchEvent(new CustomEvent("counter:new-batch"));
            })
            .catch((err) => {
                console.error("resetCountCurrent failed:", err);
            });
    },

    /**
     * Toggle pause overlay and transport button styles.
     *
     * @param {boolean} paused - Whether counting is paused
     * @returns {void}
     */
    setPauseUI(paused) {
        const btnPause = document.getElementById("btn_pause");
        const btnStart = document.getElementById("btn_start");
        const pauseDisplay = document.getElementById("pause_display");
        if (!btnPause || !btnStart || !pauseDisplay) {
            return;
        }

        if (paused) {
            btnPause.classList.remove("btn-outline-secondary");
            btnPause.classList.add("btn-warning");
            btnStart.classList.remove("btn-outline-secondary");
            btnStart.classList.add("btn-info");
            pauseDisplay.classList.remove("d-none");
            pauseDisplay.classList.add("d-flex");
        } else {
            btnPause.classList.remove("btn-warning");
            btnPause.classList.add("btn-outline-secondary");
            btnStart.classList.remove("btn-info");
            btnStart.classList.add("btn-outline-secondary");
            pauseDisplay.classList.remove("d-flex");
            pauseDisplay.classList.add("d-none");
        }
    },

    /**
     * Resume counting.
     *
     * @param {string} url - Start endpoint
     * @returns {void}
     */
    startCount(url) {
        fetch(url, {headers: {"X-Requested-With": "XMLHttpRequest"}})
            .then((r) => {
                if (!r.ok) throw new Error(`HTTP ${r.status}`);
                this.setPauseUI(false);
            })
            .catch((err) => console.error("startCount failed:", err));
    },

    /**
     * Pause counting.
     *
     * @param {string} url - Pause endpoint
     * @returns {void}
     */
    pauseCount(url) {
        fetch(url, {headers: {"X-Requested-With": "XMLHttpRequest"}})
            .then((r) => {
                if (!r.ok) throw new Error(`HTTP ${r.status}`);
                this.setPauseUI(true);
            })
            .catch((err) => console.error("pauseCount failed:", err));
    },

    /**
     * Save a video frame capture to disk.
     *
     * @param {string} url - Capture endpoint
     * @returns {void}
     */
    saveCapture(url) {
        const btn = document.getElementById("save-capture");
        if (btn) {
            btn.disabled = true;
        }

        const notify = (msg, type = "primary") => {
            if (typeof window.showToast === "function") {
                window.showToast(msg, type);
            } else if (typeof showToast === "function") {
                showToast(msg, type);
            }
        };

        const t = (key, params) => {
            if (typeof window.trans === "function") {
                return window.trans(key, params);
            }
            return key;
        };

        fetch(url, {
            headers: {
                "X-Requested-With": "XMLHttpRequest",
                "Accept": "application/json",
            },
        })
            .then(async (r) => {
                const data = await r.json().catch(() => null);
                if (!r.ok || data?.status !== "saved") {
                    throw new Error(data?.message || t("Failed to capture frame"));
                }
                return data;
            })
            .then((data) => {
                if (btn) {
                    btn.classList.add("btn-success");
                    setTimeout(() => btn.classList.remove("btn-success"), 1200);
                }
                const filename = data?.filename || "";
                const msg = filename
                    ? `${t("Saved frame")}: ${filename}`
                    : t("Saved frame");
                notify(msg, "success");
            })
            .catch((err) => {
                if (btn) {
                    btn.classList.add("btn-danger");
                    setTimeout(() => btn.classList.remove("btn-danger"), 1200);
                }
                notify(err?.message || t("Failed to capture frame"), "danger");
            })
            .finally(() => {
                if (btn) {
                    btn.disabled = false;
                }
            });
    },

    /**
     * Toggle the indicator display mode (circle vs box).
     *
     * @param {string} url - Toggle endpoint URL
     * @returns {void}
     */
    toggleIndicatorMode(url) {
        if (!url) {
            return;
        }

        const btn = document.getElementById("btn-toggle-indicator");
        if (btn) {
            btn.disabled = true;
        }

        const notify = (msg, type = "primary") => {
            if (typeof window.showToast === "function") {
                window.showToast(msg, type);
            } else if (typeof showToast === "function") {
                showToast(msg, type);
            }
        };

        const t = (key, params) => {
            if (typeof window.trans === "function") {
                return window.trans(key, params);
            }
            return key;
        };

        fetch(url, {
            method: "POST",
            headers: {
                "X-Requested-With": "XMLHttpRequest",
                "Accept": "application/json",
                "Content-Type": "application/json",
            },
        })
            .then(async (r) => {
                const data = await r.json().catch(() => null);
                if (!r.ok || data?.status !== "success") {
                    throw new Error(data?.message || t("Failed to switch indicator mode"));
                }
                return data;
            })
            .then((data) => {
                const mode = data?.indicator_mode || "circle";
                const isBox = mode === "box";
                if (btn) {
                    btn.dataset.mode = mode;
                    const icon = btn.querySelector("#indicator-icon");
                    if (icon) {
                        icon.innerHTML = isBox
                            ? '<svg xmlns="http://www.w3.org/2000/svg" width="16" height="16" fill="currentColor" class="bi bi-bounding-box" viewBox="0 0 16 16"><path d="M5 2V0H0v5h2v6H0v5h5v-2h6v2h5v-5h-2V5h2V0h-5v2H5zm6 1v2h2v6h-2v2H5v-2H3V5h2V3h6zm1-2h3v3h-3V1zm3 11v3h-3v-3h3zM4 15H1v-3h3v3zM1 4V1h3v3H1z"/></svg>'
                            : '<svg xmlns="http://www.w3.org/2000/svg" width="16" height="16" fill="currentColor" class="bi bi-record-circle" viewBox="0 0 16 16"><path d="M8 15A7 7 0 1 1 8 1a7 7 0 0 1 0 14zm0 1A8 8 0 1 0 8 0a8 8 0 0 0 0 16z"/><path d="M11 8a3 3 0 1 1-6 0 3 3 0 0 1 6 0z"/></svg>';
                    }
                    const label = btn.querySelector("#indicator-label");
                    if (label) {
                        label.textContent = isBox
                            ? (btn.dataset.textBox || t("Bounding box"))
                            : (btn.dataset.textDot || t("Dot"));
                    }
                }
                notify(data?.message || (isBox ? t("Bounding box") : t("Dot")), "success");
            })
            .catch((err) => {
                notify(err?.message || t("Failed to switch indicator mode"), "danger");
            })
            .finally(() => {
                if (btn) {
                    btn.disabled = false;
                }
            });
    },

    /**
     * Refresh displayed totals using server counts and keyboard inputs.
     *
     * @returns {void}
     */
    refreshDisplays() {
        const data = this._baseCounts;
        const defectCount = Math.max(this.counterInputValue("#defect_keyboard input"), 0);
        const correctCount = this.counterInputValue("#correct_keyboard input");
        const updateCount = (id, count) => {
            this.setCounterDisplay(id, Math.max(count - defectCount + correctCount, 0));
        };

        updateCount("total_count", data.total || 0);
        updateCount("current_count", data.current || 0);

        const defectEl = document.getElementById("defect_count");
        const correctEl = document.getElementById("correct_count");
        if (defectEl) {
            defectEl.textContent = defectCount + (data.defect || 0);
        }

        if (correctEl) {
            correctEl.textContent = correctCount + (data.correct || 0);
        }

        this.renderByClass(data.by_class || []);
    },

    /**
     * Render per-class breakdown list in the sidebar.
     *
     * @param {Array<{name?: string, current?: number, total?: number}>} items - Class counts
     * @returns {void}
     */
    renderByClass(items) {
        const listEl = document.getElementById("by_class_list");
        const emptyEl = document.getElementById("by_class_empty");
        if (!listEl) {
            return;
        }

        const rows = Array.isArray(items) ? items : [];
        listEl.replaceChildren();

        rows.forEach((item) => {
            const li = document.createElement("li");
            li.className = "class-count-item d-flex justify-content-between align-items-baseline gap-2";

            const name = document.createElement("span");
            name.className = "class-count-name text-truncate";
            name.textContent = item.name || "";
            name.title = item.name || "";

            const values = document.createElement("span");
            values.className = "class-count-values text-nowrap";

            const current = document.createElement("span");
            current.className = "class-count-current";
            current.textContent = String(item.current || 0);

            const sep = document.createElement("span");
            sep.className = "class-count-sep opacity-75";
            sep.textContent = " / ";

            const total = document.createElement("span");
            total.className = "class-count-total opacity-75";
            total.textContent = String(item.total || 0);

            values.append(current, sep, total);
            li.append(name, values);
            listEl.append(li);
        });

        if (emptyEl) {
            emptyEl.classList.toggle("d-none", rows.length > 0);
        }
    },

    /**
     * Apply live count payload to the page.
     *
     * @param {object} data - Count payload
     * @returns {void}
     */
    applyCounts(data) {
        if (!data) {
            return;
        }

        this._baseCounts = {
            total: data.total || 0,
            current: data.current || 0,
            defect: data.defect || 0,
            correct: data.correct || 0,
            by_class: data.by_class || [],
        };

        this._setInputValueSilently("#defect_keyboard input", data.pending_defect ?? 0);
        this._setInputValueSilently("#correct_keyboard input", data.pending_correct ?? 0);
        this.refreshDisplays();
    },

    /**
     * Update displays when defect / correct keyboard values change.
     *
     * @returns {void}
     */
    bindInputListeners() {
        const onPendingChange = () => {
            CounterPage.refreshDisplays();
            CounterPage.schedulePendingSync();
        };
        const schedulePendingChange = () => setTimeout(onPendingChange, 0);

        document.querySelector("#defect_keyboard input")?.addEventListener("input", onPendingChange);
        document.querySelector("#correct_keyboard input")?.addEventListener("input", onPendingChange);
        document.querySelector(".sidebar-right")?.addEventListener("click", (e) => {
            if (e.target.closest("#defect_keyboard, #correct_keyboard, .keyboard, #defect_clear, #correct_clear")) {
                schedulePendingChange();
            }
        });

        document.getElementById("defect_clear")?.addEventListener("click", schedulePendingChange);
        document.getElementById("correct_clear")?.addEventListener("click", schedulePendingChange);
        document.addEventListener("keydown", (e) => {
            if (e.code.startsWith("Numpad") && document.querySelector('input[name="correct_count"]')) {
                schedulePendingChange();
            }
        });
    },

    /**
     * Bind Socket.IO count and status events for this counter.
     *
     * @param {string} location - Counter location key
     * @returns {void}
     */
    bindSocket(location) {
        if (!window.socket) {
            return;
        }

        window.socket.on(`${location}_count`, (data) => {
            CounterPage.applyCounts(data);
        });

        window.socket.on(`${location}_notification`, (data) => {
            if (data?.message?.length > 0) {
                showToast(data.message, data.type);
            }
        });

        window.socket.on("counter_status_event", (payload) => {
            if (payload?.data?.location !== location) {
                return;
            }

            if (payload.data.status === "paused") {
                CounterPage.setPauseUI(true);
            } else if (payload.data.status === "started") {
                CounterPage.setPauseUI(false);
            }
        });
    },

    /**
     * Stop the video feed when leaving the page.
     *
     * @returns {void}
     */
    bindVideoFeedRelease() {
        const releaseVideoFeed = () => {
            const img = document.getElementById("video_feed");
            if (img) {
                img.removeAttribute("src");
            }
        };

        window.addEventListener("pagehide", releaseVideoFeed);

        document.addEventListener("click", (e) => {
            const link = e.target.closest('a[href]:not([target="_blank"])');
            if (link) {
                releaseVideoFeed();
            }
        });
    },

    /**
     * Bind sidebar transport and save buttons.
     *
     * @param {object} urls - Action endpoints
     * @returns {void}
     */
    bindSidebarButtons(urls) {
        document.getElementById("btn_save")?.addEventListener("click", () => {
            this.saveCount(urls.save);
        });

        document.getElementById("btn_reset")?.addEventListener("click", () => {
            this.resetCount(urls.reset);
        });

        document.getElementById("btn_reset_current")?.addEventListener("click", () => {
            this.resetCountCurrent(urls.resetCurrent);
        });

        document.getElementById("btn_start")?.addEventListener("click", () => {
            this.startCount(urls.start);
        });

        document.getElementById("btn_pause")?.addEventListener("click", () => {
            this.pauseCount(urls.pause);
        });

        document.getElementById("save-capture")?.addEventListener("click", () => {
            this.saveCapture(urls.capture);
        });

        const btnToggleIndicator = document.getElementById("btn-toggle-indicator");
        if (btnToggleIndicator && urls.indicatorMode) {
            btnToggleIndicator.addEventListener("click", () => {
                this.toggleIndicatorMode(urls.indicatorMode);
            });
        }
    },

    /**
     * Bind global keyboard shortcuts on the counter page.
     *
     * @param {object} urls - Endpoint URLs
     * @returns {void}
     */
    bindKeyboardShortcuts(urls) {
        document.addEventListener("keydown", (e) => {
            const target = e.target;
            const tag = target?.tagName?.toLowerCase();
            const isEditing = tag === "input" || tag === "textarea" || tag === "select" || target?.isContentEditable;

            // Do not capture if typing in form fields or modal is open
            if (isEditing || document.querySelector(".modal.show")) {
                return;
            }

            // Space: Toggle Pause / Start
            if (e.code === "Space" || e.key === " " || e.key === "Spacebar") {
                e.preventDefault();
                e.stopPropagation();
                document.activeElement?.blur();

                const btnPause = document.getElementById("btn_pause");
                const pauseDisplay = document.getElementById("pause_display");
                const isPaused = (btnPause && btnPause.classList.contains("btn-warning")) ||
                                 (pauseDisplay && !pauseDisplay.classList.contains("d-none"));

                if (isPaused) {
                    this.startCount(urls.start);
                } else {
                    this.pauseCount(urls.pause);
                }
                return;
            }

            // Enter: Save count session
            if (e.code === "Enter" || e.key === "Enter") {
                e.preventDefault();
                document.getElementById("btn_save")?.click();
                return;
            }

            // + / = : Increment defect count
            if (e.key === "+" || e.key === "=") {
                e.preventDefault();
                const defectPlus = document.querySelector("#defect_keyboard .input-plus") ||
                                   document.querySelector("#correct_keyboard .input-plus");
                defectPlus?.click();
                return;
            }

            // - : Decrement defect count
            if (e.key === "-" || e.key === "_") {
                e.preventDefault();
                const defectMinus = document.querySelector("#defect_keyboard .input-minus") ||
                                    document.querySelector("#correct_keyboard .input-minus");
                defectMinus?.click();
                return;
            }
        });
    },

    initialize() {
        const options = this.options();
        if (!options?.location || !options?.urls) {
            return;
        }

        document.addEventListener("contextmenu", (e) => e.preventDefault());

        this.bindSidebarButtons(options.urls);
        this.bindKeyboardShortcuts(options.urls);
        this.applyCounts(options.counts);
        this.bindInputListeners();
        this.bindSocket(options.location);

        if (options.video) {
            this.bindVideoFeedRelease();
        }

        if (options.isPaused) {
            this.setPauseUI(true);
        }
    },
};

document.addEventListener("DOMContentLoaded", () => {
    CounterPage.initialize();
});
