/**
 * CVCounter License Plate Recognition extension.
 * Handles recognition events, fills the declared report fields, keeps the
 * recent recognized plates and locks the plate field until Save, Reset,
 * New batch or manual unlock.
 *
 * Developed by: Aleksandr Kireev
 * Website: https://bespredel.name
 */
(() => {
    "use strict";

    const options = window.COUNTER_PAGE_OPTIONS || {};
    const fields = Array.from(document.querySelectorAll("[data-extension-field^='license_plate.']"));
    const location = options.location;

    if (!location || fields.length === 0) return;

    const MAX_VISIBLE_RECENT = 3;
    const MAX_EXTRA_RECENT = 10;
    const MAX_RECENT = MAX_VISIBLE_RECENT + MAX_EXTRA_RECENT;
    const HOVER_CLOSE_DELAY_MS = 150;
    const previousValues = Object.create(null);
    const recentValues = Object.create(null);
    const dropdownState = Object.create(null);

    const STORAGE_PREFIX = "license_plate.recent.";

    const lockGroup = (field) => field.closest(".license-plate-field");
    const lockButton = (field) => lockGroup(field)?.querySelector("[data-license-plate-lock]");
    const recentContainer = (field) => lockGroup(field)?.parentElement?.querySelector("[data-license-plate-recent]");
    const isLocked = (field) => field.dataset.extensionLocked === "true";
    const storageKey = (field) => `${STORAGE_PREFIX}${location}.${field.dataset.extensionField}`;

    const loadRecent = (field) => {
        try {
            const raw = window.localStorage.getItem(storageKey(field));
            if (!raw) return [];
            const parsed = JSON.parse(raw);
            if (!Array.isArray(parsed)) return [];
            const unique = [];
            for (const item of parsed) {
                const plate = typeof item === "string" ? item : String(item ?? "");
                if (!plate || unique.includes(plate)) continue;
                unique.push(plate);
                if (unique.length >= MAX_RECENT) break;
            }
            return unique;
        } catch (err) {
            return [];
        }
    };

    const saveRecent = (field, list) => {
        try {
            if (!list || list.length === 0) {
                window.localStorage.removeItem(storageKey(field));
            } else {
                window.localStorage.setItem(storageKey(field), JSON.stringify(list));
            }
        } catch (err) {
            // Ignore storage quota or privacy-mode errors.
        }
    };

    const getDropdownState = (field) => {
        const key = field.dataset.extensionField;
        return dropdownState[key] || (dropdownState[key] = {
            open: false,
            pinned: false,
            closeTimer: null,
        });
    };

    const clearCloseTimer = (state) => {
        if (state.closeTimer) {
            clearTimeout(state.closeTimer);
            state.closeTimer = null;
        }
    };

    const setDropdownOpen = (field, open, {pinned = undefined} = {}) => {
        const state = getDropdownState(field);
        clearCloseTimer(state);
        state.open = open;
        if (pinned !== undefined) {
            state.pinned = pinned;
        } else if (!open) {
            state.pinned = false;
        }

        const container = recentContainer(field);
        if (!container) return;
        const button = container.querySelector(".license-plate-recent__more-btn");
        const menu = container.querySelector(".license-plate-recent__menu");
        if (button) {
            button.setAttribute("aria-expanded", open ? "true" : "false");
        }
        if (menu) {
            menu.hidden = !open;
        }
    };

    const syncRecentActive = (field) => {
        const container = recentContainer(field);
        if (!container) return;
        const value = String(field.value || "");
        let activeInMenu = false;
        container.querySelectorAll(".license-plate-recent__item").forEach((item) => {
            const isActive = item.dataset.plate === value;
            item.classList.toggle("active", isActive);
            if (isActive && item.closest(".license-plate-recent__menu")) {
                activeInMenu = true;
            }
        });
        const moreBtn = container.querySelector(".license-plate-recent__more-btn");
        if (moreBtn) {
            moreBtn.classList.toggle("active", activeInMenu);
        }
    };

    const clearRecent = (field) => {
        const key = field.dataset.extensionField;
        delete recentValues[key];
        saveRecent(field, []);
        setDropdownOpen(field, false, {pinned: false});
        const container = recentContainer(field);
        if (container) {
            container.replaceChildren();
            container.hidden = true;
        }
    };

    const renderRecent = (field) => {
        const container = recentContainer(field);
        if (!container) return;

        const values = recentValues[field.dataset.extensionField] || [];
        const state = getDropdownState(field);
        const keepOpen = state.open && values.length > MAX_VISIBLE_RECENT;
        clearCloseTimer(state);
        container.replaceChildren();
        if (values.length === 0) {
            state.open = false;
            state.pinned = false;
            container.hidden = true;
            return;
        }

        container.hidden = false;
        const visibleValues = values.slice(0, MAX_VISIBLE_RECENT);
        const extraValues = values.slice(MAX_VISIBLE_RECENT);

        visibleValues.forEach((plate) => {
            const item = document.createElement("button");
            item.type = "button";
            item.className = "btn btn-sm btn-outline-secondary license-plate-recent__item";
            item.dataset.plate = plate;
            item.textContent = plate;
            item.addEventListener("click", () => selectRecentPlate(field, plate));
            container.append(item);
        });

        if (extraValues.length > 0) {
            const moreWrapper = document.createElement("div");
            moreWrapper.className = "license-plate-recent__more";

            const moreLabel = container.dataset.labelMore || "Show more recent plates";
            const moreButton = document.createElement("button");
            moreButton.type = "button";
            moreButton.className = "btn btn-sm btn-outline-secondary license-plate-recent__more-btn";
            moreButton.setAttribute("aria-haspopup", "menu");
            moreButton.setAttribute("aria-expanded", keepOpen ? "true" : "false");
            moreButton.setAttribute("aria-label", `${moreLabel} (${extraValues.length})`);
            moreButton.title = `${moreLabel} (${extraValues.length})`;

            const countSpan = document.createElement("span");
            countSpan.textContent = `+${extraValues.length}`;
            moreButton.append(countSpan);

            const chevronSvg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
            chevronSvg.setAttribute("class", "license-plate-recent__chevron");
            chevronSvg.setAttribute("width", "10");
            chevronSvg.setAttribute("height", "10");
            chevronSvg.setAttribute("viewBox", "0 0 16 16");
            chevronSvg.setAttribute("fill", "currentColor");
            chevronSvg.setAttribute("aria-hidden", "true");
            const chevronPath = document.createElementNS("http://www.w3.org/2000/svg", "path");
            chevronPath.setAttribute("fill-rule", "evenodd");
            chevronPath.setAttribute("d", "M1.646 4.646a.5.5 0 0 1 .708 0L8 10.293l5.646-5.647a.5.5 0 0 1 .708.708l-6 6a.5.5 0 0 1-.708 0l-6-6a.5.5 0 0 1 0-.708");
            chevronSvg.append(chevronPath);
            moreButton.append(chevronSvg);

            const menu = document.createElement("div");
            menu.className = "license-plate-recent__menu";
            menu.setAttribute("role", "menu");
            menu.hidden = !keepOpen;

            extraValues.forEach((plate) => {
                const item = document.createElement("button");
                item.type = "button";
                item.className = "license-plate-recent__item license-plate-recent__menu-item";
                item.setAttribute("role", "menuitem");
                item.dataset.plate = plate;
                item.textContent = plate;
                item.addEventListener("click", () => {
                    selectRecentPlate(field, plate);
                    setDropdownOpen(field, false, {pinned: false});
                });
                menu.append(item);
            });

            moreButton.addEventListener("click", (event) => {
                event.stopPropagation();
                if (state.open && state.pinned) {
                    setDropdownOpen(field, false, {pinned: false});
                } else {
                    setDropdownOpen(field, true, {pinned: true});
                }
            });

            moreWrapper.addEventListener("mouseenter", () => {
                clearCloseTimer(state);
                if (!state.open) {
                    setDropdownOpen(field, true);
                }
            });

            moreWrapper.addEventListener("mouseleave", () => {
                if (state.pinned) return;
                clearCloseTimer(state);
                state.closeTimer = setTimeout(() => {
                    state.closeTimer = null;
                    if (!state.pinned) {
                        setDropdownOpen(field, false);
                    }
                }, HOVER_CLOSE_DELAY_MS);
            });

            moreWrapper.addEventListener("keydown", (event) => {
                if (event.key === "Escape" && state.open) {
                    event.stopPropagation();
                    setDropdownOpen(field, false, {pinned: false});
                    moreButton.focus();
                }
            });

            moreWrapper.append(moreButton, menu);
            container.append(moreWrapper);
        } else {
            state.open = false;
            state.pinned = false;
        }

        syncRecentActive(field);
    };

    const pushRecent = (field, value) => {
        const plate = String(value);
        const key = field.dataset.extensionField;
        const list = recentValues[key] || (recentValues[key] = []);
        const index = list.indexOf(plate);
        if (index === 0) {
            return;
        }
        if (index > 0) {
            list.splice(index, 1);
        }
        list.unshift(plate);
        if (list.length > MAX_RECENT) {
            list.length = MAX_RECENT;
        }
        saveRecent(field, list);
        renderRecent(field);
    };

    const setFieldValue = (field, value, {userEdited = false, autofilled = false, lock = false} = {}) => {
        const key = field.dataset.extensionField;
        field.dataset.extensionAutofilling = "true";
        field.value = String(value);
        previousValues[key] = String(value);
        if (autofilled) {
            field.dataset.autofilled = "true";
        } else {
            delete field.dataset.autofilled;
        }
        if (userEdited) {
            field.dataset.extensionUserEdited = "true";
        }
        field.dispatchEvent(new Event("input", {bubbles: true}));
        field.dispatchEvent(new Event("change", {bubbles: true}));
        delete field.dataset.extensionAutofilling;
        if (lock) {
            lockField(field);
        }
        syncRecentActive(field);
    };

    const selectRecentPlate = (field, plate) => {
        setFieldValue(field, plate, {userEdited: true, lock: true});
        field.focus();
    };

    const updateLockUI = (field) => {
        const locked = isLocked(field);
        const group = lockGroup(field);
        if (group) {
            group.dataset.extensionLocked = locked ? "true" : "false";
        }

        const button = lockButton(field);
        if (!button) return;

        const label = locked
            ? (button.dataset.labelUnlock || "Unlock plate field")
            : (button.dataset.labelLock || "Lock plate field");
        button.setAttribute("aria-pressed", locked ? "true" : "false");
        button.setAttribute("aria-label", label);
        button.title = label;
    };

    const lockField = (field) => {
        field.dataset.extensionLocked = "true";
        updateLockUI(field);
    };

    const unlockField = (field) => {
        const key = field.dataset.extensionField;
        previousValues[key] = String(field.value || "");
        delete field.dataset.extensionUserEdited;
        delete field.dataset.autofilled;
        field.dataset.extensionLocked = "false";
        updateLockUI(field);
    };

    const resetFieldState = (field, {clearValue = false} = {}) => {
        const key = field.dataset.extensionField;
        delete field.dataset.extensionUserEdited;
        delete field.dataset.autofilled;
        field.dataset.extensionLocked = "false";
        if (clearValue) {
            field.value = "";
            delete previousValues[key];
        } else {
            previousValues[key] = String(field.value || "");
        }
        updateLockUI(field);
        syncRecentActive(field);
    };

    fields.forEach((field) => {
        if (field.dataset.extensionEditBound === "true") return;
        field.dataset.extensionEditBound = "true";

        updateLockUI(field);

        const stored = loadRecent(field);
        if (stored.length > 0) {
            recentValues[field.dataset.extensionField] = stored;
            renderRecent(field);
        }

        field.addEventListener("input", () => {
            if (field.dataset.extensionAutofilling === "true") return;
            if (String(field.value || "") === "") {
                resetFieldState(field, {clearValue: true});
            } else {
                field.dataset.extensionUserEdited = "true";
                lockField(field);
            }
            syncRecentActive(field);
        });

        const button = lockButton(field);
        if (button) {
            button.addEventListener("click", () => {
                if (isLocked(field)) {
                    unlockField(field);
                    field.focus();
                } else {
                    field.dataset.extensionUserEdited = "true";
                    lockField(field);
                }
            });
        }
    });

    const applyExtensionEvent = (event) => {
        if (!event || typeof event !== "object") return;
        const payload = event.payload || {};
        if (payload.camera_id !== location) return;

        fields.forEach((field) => {
            if (field.dataset.extensionEvent !== event.name) return;

            const source = field.dataset.extensionSource;
            const value = payload.field_values?.[source] ?? payload[source];
            if (value === undefined || value === null || String(value) === "") return;

            // Keep the recent recognized list fresh even while the field is locked.
            pushRecent(field, value);

            if (isLocked(field)) return;
            if (field.dataset.extensionUserEdited === "true") return;

            const key = field.dataset.extensionField;
            const current = String(field.value || "");
            const previous = previousValues[key];
            if (current && current !== previous) return;

            setFieldValue(field, value, {autofilled: true, lock: true});
        });
    };

    document.addEventListener("click", (event) => {
        fields.forEach((field) => {
            const state = getDropdownState(field);
            if (!state.open) return;
            const container = recentContainer(field);
            const moreWrapper = container?.querySelector(".license-plate-recent__more");
            if (moreWrapper && !moreWrapper.contains(event.target)) {
                setDropdownOpen(field, false, {pinned: false});
            }
        });
    });

    document.addEventListener("counter:saved", () => {
        fields.forEach((field) => {
            clearRecent(field);
            unlockField(field);
        });
    });

    document.addEventListener("counter:reset", () => {
        fields.forEach((field) => {
            clearRecent(field);
            resetFieldState(field, {clearValue: true});
        });
    });

    document.addEventListener("counter:new-batch", () => {
        fields.forEach((field) => {
            clearRecent(field);
            resetFieldState(field);
        });
    });

    document.addEventListener("reset", (event) => {
        const form = event.target;
        if (!(form instanceof HTMLFormElement)) return;
        fields.forEach((field) => {
            if (field.form === form) {
                clearRecent(field);
                resetFieldState(field, {clearValue: true});
            }
        });
    }, true);

    const bindSocket = () => {
        const socket = window.socket || (
            window.io && window.SOCKETIO_OPTIONS
                ? (window.socket = window.io(window.SOCKETIO_OPTIONS))
                : null
        );
        if (!socket) {
            console.warn("[license_plate] Socket.IO is not available");
            return;
        }

        socket.on("extension_event", applyExtensionEvent);
    };

    if (document.readyState === "complete") {
        bindSocket();
    } else {
        document.addEventListener("DOMContentLoaded", bindSocket, {once: true});
    }
})();
