/**
 * Webhook demo frontend: updates the sidebar widget from Host/extension events.
 *
 * Uses the CVCounter Extension JS SDK (window.CVCounterExtensions).
 */
(() => {
    "use strict";

    const sdk = window.CVCounterExtensions;
    if (!sdk) return;

    const ext = sdk.forExtension("webhook_demo");
    const widget = () => document.querySelector("[data-webhook-demo-status]");
    if (!widget()) return;

    const render = (status, summary) => {
        const root = widget();
        if (!root) return;
        const state = root.querySelector("[data-webhook-demo-state]");
        const text = root.querySelector("[data-webhook-demo-summary]");
        if (state) {
            state.textContent = status;
            state.className = `badge ${status === "failed" ? "text-bg-danger" : "text-bg-success"}`;
        }
        if (text) text.textContent = summary;
    };

    ext.on("extension.webhook_demo.status", (event) => {
        const payload = event.payload || {};
        const delivered = Number(payload.delivered || 0);
        const failed = Number(payload.failed || 0);
        render(
            String(payload.status || "idle"),
            `${payload.event_name || "event"}: delivered ${delivered}, failed ${failed}`,
        );
    });

    ext.onCore("counter:saved", () => {
        render("queued", "Waiting for webhook delivery");
    });
})();
