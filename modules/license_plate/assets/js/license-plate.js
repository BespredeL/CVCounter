/**
 * CVCounter License Plate Recognition module.
 * Handles recognition events and fills the declared report fields.
 *
 * Developed by: Aleksandr Kireev
 * Website: https://bespredel.name
 */
(() => {
    "use strict";

    const options = window.COUNTER_PAGE_OPTIONS || {};
    const fields = Array.from(document.querySelectorAll("[data-module-field^='license_plate.']"));
    const url = options.urls?.moduleEvents;
    const location = options.location;

    if (!url || !location || fields.length === 0) return;

    let cursor = null;
    let polling = false;
    let timer = null;
    const previousValues = Object.create(null);

    fields.forEach((field) => {
        if (field.dataset.moduleEditBound === "true") return;
        field.dataset.moduleEditBound = "true";
        field.addEventListener("input", () => {
            if (field.dataset.moduleAutofilling === "true") return;
            if (String(field.value || "") === "") {
                delete field.dataset.moduleUserEdited;
                delete field.dataset.autofilled;
            } else {
                field.dataset.moduleUserEdited = "true";
            }
        });
        if (field.form && field.form.dataset.moduleResetBound !== "true") {
            field.form.dataset.moduleResetBound = "true";
            field.form.addEventListener("reset", () => {
                fields.forEach((item) => {
                    delete item.dataset.moduleUserEdited;
                    delete item.dataset.autofilled;
                    delete previousValues[item.dataset.moduleField];
                });
            });
        }
    });

    const poll = async () => {
        if (polling) return;
        polling = true;
        try {
            const endpoint = new URL(url, window.location.origin);
            if (cursor !== null) endpoint.searchParams.set("after_id", String(cursor));
            const response = await fetch(endpoint.toString(), {
                credentials: "same-origin",
                headers: {"X-Requested-With": "XMLHttpRequest"},
            });
            if (!response.ok) throw new Error("HTTP " + response.status);
            const data = await response.json();
            cursor = Number(data.next_after_id ?? cursor ?? 0);

            (data.events || []).forEach((event) => {
                const payload = event.payload || {};
                if (payload.camera_id !== location) return;
                fields.forEach((field) => {
                    if (field.dataset.moduleEvent !== event.name) return;
                    if (field.dataset.moduleUserEdited === "true") return;

                    const source = field.dataset.moduleSource;
                    const value = payload.field_values?.[source] ?? payload[source];
                    if (value === undefined || value === null || String(value) === "") return;

                    const key = field.dataset.moduleField;
                    const current = String(field.value || "");
                    const previous = previousValues[key];
                    if (current && current !== previous) return;

                    field.dataset.moduleAutofilling = "true";
                    field.value = String(value);
                    previousValues[key] = String(value);
                    field.dataset.autofilled = "true";
                    field.dispatchEvent(new Event("input", {bubbles: true}));
                    field.dispatchEvent(new Event("change", {bubbles: true}));
                    delete field.dataset.moduleAutofilling;
                });
            });
        } catch (error) {
            console.warn("[license_plate] Module event polling failed:", error);
        } finally {
            polling = false;
        }
    };

    poll();
    timer = window.setInterval(poll, 1000);
    window.addEventListener("pagehide", () => {
        if (timer !== null) {
            window.clearInterval(timer);
            timer = null;
        }
    }, {once: true});
})();