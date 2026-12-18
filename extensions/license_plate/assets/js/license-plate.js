/**
 * CVCounter License Plate Recognition extension.
 * Handles recognition events and fills the declared report fields.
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

    const previousValues = Object.create(null);

    fields.forEach((field) => {
        if (field.dataset.extensionEditBound === "true") return;
        field.dataset.extensionEditBound = "true";
        field.addEventListener("input", () => {
            if (field.dataset.extensionAutofilling === "true") return;
            if (String(field.value || "") === "") {
                delete field.dataset.extensionUserEdited;
                delete field.dataset.autofilled;
            } else {
                field.dataset.extensionUserEdited = "true";
            }
        });
        if (field.form && field.form.dataset.extensionResetBound !== "true") {
            field.form.dataset.extensionResetBound = "true";
            field.form.addEventListener("reset", () => {
                fields.forEach((item) => {
                    delete item.dataset.extensionUserEdited;
                    delete item.dataset.autofilled;
                    delete previousValues[item.dataset.extensionField];
                });
            });
        }
    });

    const applyExtensionEvent = (event) => {
        if (!event || typeof event !== "object") return;
        const payload = event.payload || {};
        if (payload.camera_id !== location) return;

        fields.forEach((field) => {
            if (field.dataset.extensionEvent !== event.name) return;
            if (field.dataset.extensionUserEdited === "true") return;

            const source = field.dataset.extensionSource;
            const value = payload.field_values?.[source] ?? payload[source];
            if (value === undefined || value === null || String(value) === "") return;

            const key = field.dataset.extensionField;
            const current = String(field.value || "");
            const previous = previousValues[key];
            if (current && current !== previous) return;

            field.dataset.extensionAutofilling = "true";
            field.value = String(value);
            previousValues[key] = String(value);
            field.dataset.autofilled = "true";
            field.dispatchEvent(new Event("input", {bubbles: true}));
            field.dispatchEvent(new Event("change", {bubbles: true}));
            delete field.dataset.extensionAutofilling;
        });
    };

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
