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

    const MAX_RECENT = 3;
    const previousValues = Object.create(null);
    const recentValues = Object.create(null);

    const lockGroup = (field) => field.closest(".license-plate-field");
    const lockButton = (field) => lockGroup(field)?.querySelector("[data-license-plate-lock]");
    const recentContainer = (field) => lockGroup(field)?.parentElement?.querySelector("[data-license-plate-recent]");
    const isLocked = (field) => field.dataset.extensionLocked === "true";

    const syncRecentActive = (field) => {
        const container = recentContainer(field);
        if (!container) return;
        const value = String(field.value || "");
        container.querySelectorAll(".license-plate-recent__item").forEach((item) => {
            item.classList.toggle("active", item.dataset.plate === value);
        });
    };

    const clearRecent = (field) => {
        const key = field.dataset.extensionField;
        delete recentValues[key];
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
        container.replaceChildren();
        if (values.length === 0) {
            container.hidden = true;
            return;
        }

        container.hidden = false;
        values.forEach((plate) => {
            const item = document.createElement("button");
            item.type = "button";
            item.className = "btn btn-sm btn-outline-secondary license-plate-recent__item";
            item.dataset.plate = plate;
            item.textContent = plate;
            item.addEventListener("click", () => selectRecentPlate(field, plate));
            container.append(item);
        });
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
