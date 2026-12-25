/**
 * CVCounter Extension JS SDK.
 *
 * Small browser-side helper for extension assets and UI templates. It gives
 * extensions a stable way to subscribe to Socket.IO extension events, listen
 * for core counter UI events, locate extension counter fields, and call their
 * own HTTP routes mounted under /extensions/<id>.
 *
 * Exposed as:
 *   window.CVCounterExtensions
 *   window.CVCounter.extensions
 *
 * Developed by: Aleksandr Kireev
 * Website: https://bespredel.name
 */
(() => {
    "use strict";

    const VERSION = "1.0.0";

    /** @type {Map<string, Set<{handler: Function, cameraId: string|null}>>} */
    const eventListeners = new Map();
    let boundSocket = null;

    const getOptions = () => {
        const options = window.COUNTER_PAGE_OPTIONS;
        return options && typeof options === "object" ? options : {};
    };

    const getSocket = () => {
        if (window.socket) return window.socket;
        if (typeof window.io !== "function") return null;
        const socketOptions = window.SOCKETIO_OPTIONS || {
            path: "/socket.io",
            transports: ["polling", "websocket"],
            upgrade: true,
            reconnection: true,
        };
        window.socket = window.io(socketOptions);
        return window.socket;
    };

    const patternToRegExp = (pattern) => {
        const escaped = String(pattern)
            .split("*")
            .map((part) => part.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"))
            .join(".*");
        return new RegExp(`^${escaped}$`);
    };

    const matchesPattern = (pattern, name) => {
        if (pattern === name) return true;
        if (!pattern.includes("*")) return false;
        return patternToRegExp(pattern).test(name);
    };

    const dispatchExtensionEvent = (event) => {
        if (!event || typeof event !== "object" || typeof event.name !== "string") return;
        const payload = event.payload && typeof event.payload === "object" ? event.payload : {};
        const cameraId = payload.camera_id === undefined || payload.camera_id === null
            ? null
            : String(payload.camera_id);

        eventListeners.forEach((entries, pattern) => {
            if (!matchesPattern(pattern, event.name)) return;
            entries.forEach((entry) => {
                if (entry.cameraId !== null && cameraId !== entry.cameraId) return;
                try {
                    entry.handler(event);
                } catch (error) {
                    console.error(`[CVCounterExtensions] Handler for '${pattern}' failed`, error);
                }
            });
        });
    };

    const bindSocket = () => {
        const socket = getSocket();
        if (!socket || typeof socket.on !== "function") return null;
        if (boundSocket !== socket) {
            socket.on("extension_event", dispatchExtensionEvent);
            boundSocket = socket;
        }
        return socket;
    };

    /**
     * Subscribe to Socket.IO extension events.
     *
     * @param {string} eventName Exact name or pattern with `*` (for example `counter.*`).
     * @param {Function} handler Callback receiving the event object.
     * @param {{cameraId?: string, once?: boolean}} [options] Optional camera filter / one-shot flag.
     * @returns {Function} Unsubscribe function.
     */
    const on = (eventName, handler, options = {}) => {
        if (typeof eventName !== "string" || !eventName || typeof handler !== "function") {
            throw new TypeError("on(eventName, handler) requires an event name and a function");
        }
        const cameraId = options.cameraId === undefined || options.cameraId === null || options.cameraId === ""
            ? null
            : String(options.cameraId);
        const entry = {handler, cameraId};
        if (!eventListeners.has(eventName)) {
            eventListeners.set(eventName, new Set());
        }
        const entries = eventListeners.get(eventName);
        entries.add(entry);
        bindSocket();

        return () => {
            entries.delete(entry);
            if (entries.size === 0 && eventListeners.get(eventName) === entries) {
                eventListeners.delete(eventName);
            }
        };
    };

    /**
     * Subscribe to one extension event and unsubscribe automatically.
     *
     * @param {string} eventName Event name or pattern.
     * @param {Function} handler Callback.
     * @param {{cameraId?: string}} [options] Optional camera filter.
     * @returns {Function} Unsubscribe function.
     */
    const once = (eventName, handler, options = {}) => {
        let unsubscribe = () => {};
        unsubscribe = on(eventName, (event) => {
            unsubscribe();
            handler(event);
        }, options);
        return unsubscribe;
    };

    /**
     * Remove a previously registered extension event handler.
     *
     * @param {string} eventName Event name or pattern.
     * @param {Function} handler Registered callback.
     * @returns {void}
     */
    const off = (eventName, handler) => {
        const entries = eventListeners.get(eventName);
        if (!entries) return;
        entries.forEach((entry) => {
            if (entry.handler === handler) entries.delete(entry);
        });
        if (entries.size === 0) eventListeners.delete(eventName);
    };

    /**
     * Listen to a core counter page DOM event (`counter:saved`, `counter:reset`, `counter:new-batch`).
     *
     * @param {string} name DOM event name.
     * @param {Function} handler Event listener.
     * @param {{once?: boolean}} [options] Optional one-shot flag.
     * @returns {Function} Unsubscribe function.
     */
    const onCore = (name, handler, options = {}) => {
        if (typeof name !== "string" || !name || typeof handler !== "function") {
            throw new TypeError("onCore(name, handler) requires an event name and a function");
        }
        const listener = (event) => handler(event);
        document.addEventListener(name, listener, {once: options.once === true});
        return () => document.removeEventListener(name, listener);
    };

    /**
     * Dispatch a core-style DOM event on document.
     *
     * @param {string} name Event name.
     * @param {*} [detail] Optional CustomEvent detail.
     * @returns {boolean} Result of dispatchEvent.
     */
    const emitCore = (name, detail) => document.dispatchEvent(
        new CustomEvent(String(name), {detail, bubbles: false})
    );

    /**
     * Return counter form fields belonging to one extension.
     *
     * @param {string} extensionId Extension ID.
     * @returns {HTMLElement[]} Matching form controls.
     */
    const fields = (extensionId) => {
        const prefix = `${String(extensionId)}.`;
        return Array.from(document.querySelectorAll("[data-extension-field]"))
            .filter((element) => String(element.dataset.extensionField || "").startsWith(prefix));
    };

    /**
     * Find one counter form field declared by an extension.
     *
     * @param {string} extensionId Extension ID.
     * @param {string} key Counter field key.
     * @returns {HTMLElement|null} Matching field.
     */
    const field = (extensionId, key) => {
        const expected = `${String(extensionId)}.${String(key)}`;
        return Array.from(document.querySelectorAll("[data-extension-field]"))
            .find((element) => element.dataset.extensionField === expected) || null;
    };

    /**
     * Set a field value through DOM events so extension/counter scripts notice it.
     *
     * @param {HTMLElement|string} target Field element or selector.
     * @param {*} value New value.
     * @param {{dispatch?: boolean}} [options] Set dispatch=false to skip input/change events.
     * @returns {boolean} True when the field was updated.
     */
    const setFieldValue = (target, value, options = {}) => {
        const element = typeof target === "string" ? document.querySelector(target) : target;
        if (!(element instanceof HTMLElement)) return false;
        element.value = String(value ?? "");
        if (options.dispatch !== false) {
            element.dispatchEvent(new Event("input", {bubbles: true}));
            element.dispatchEvent(new Event("change", {bubbles: true}));
        }
        return true;
    };

    /**
     * Show a Bootstrap toast using the application helper when available.
     *
     * @param {string} message Message text.
     * @param {string} [type="primary"] Bootstrap color suffix.
     * @returns {void}
     */
    const toast = (message, type = "primary") => {
        if (typeof window.showToast === "function") {
            window.showToast(message, type);
            return;
        }
        console.log(`[CVCounterExtensions] ${message}`);
    };

    /**
     * Run a callback once the DOM is ready.
     *
     * @param {Function} callback Callback.
     * @returns {void}
     */
    const ready = (callback) => {
        if (typeof callback !== "function") return;
        if (document.readyState === "loading") {
            document.addEventListener("DOMContentLoaded", () => callback(), {once: true});
        } else {
            window.setTimeout(callback, 0);
        }
    };

    /**
     * Fetch JSON from an extension route or any same-origin endpoint.
     *
     * @param {string} input URL.
     * @param {RequestInit} [options] Fetch options; plain-object bodies are serialized as JSON.
     * @returns {Promise<*>} Parsed JSON response (or null for empty responses).
     */
    const fetchJson = async (input, options = {}) => {
        const init = {...options};
        init.headers = new Headers(options.headers || {});
        if (!init.headers.has("Accept")) init.headers.set("Accept", "application/json");
        const body = options.body;
        if (body !== undefined && body !== null && typeof body === "object"
            && !(body instanceof FormData) && !(body instanceof Blob)
            && !(body instanceof URLSearchParams) && !(body instanceof ArrayBuffer)) {
            init.body = JSON.stringify(body);
            if (!init.headers.has("Content-Type")) init.headers.set("Content-Type", "application/json");
        }
        const response = await fetch(input, init);
        const text = await response.text();
        let payload = null;
        if (text) {
            try {
                payload = JSON.parse(text);
            } catch (error) {
                if (response.ok) throw error;
                payload = null;
            }
        }
        if (!response.ok) {
            const message = payload && (payload.error?.message || payload.message)
                ? (payload.error?.message || payload.message)
                : `Request failed with HTTP ${response.status}`;
            const error = new Error(message);
            error.status = response.status;
            error.payload = payload;
            throw error;
        }
        return payload;
    };

    const confirm = (options = {}) => {
        const opts = typeof options === "string" ? {message: options} : (options || {});
        if (typeof window.appConfirm === "function") {
            return window.appConfirm(opts);
        }
        return Promise.resolve(window.confirm(String(opts.message ?? "")));
    };

    const alert = (options = {}) => {
        const opts = typeof options === "string" ? {message: options} : (options || {});
        if (typeof window.appAlert === "function") {
            return window.appAlert(opts);
        }
        window.alert(String(opts.message ?? ""));
        return Promise.resolve();
    };

    /**
     * Build an extension-scoped helper bound to one extension ID.
     *
     * @param {string} extensionId Extension ID.
     * @returns {object} Extension-scoped helper API.
     */
    const forExtension = (extensionId) => {
        const id = String(extensionId || "");
        if (!id) throw new TypeError("forExtension(extensionId) requires an extension ID");
        const base = `/extensions/${encodeURIComponent(id)}`;
        const resolveUrl = (path = "") => {
            if (!path) return base;
            return `${base}${String(path).startsWith("/") ? "" : "/"}${path}`;
        };
        return {
            id,
            fields: () => fields(id),
            field: (key) => field(id, key),
            setFieldValue,
            on: (name, handler, options) => on(name, handler, options),
            once: (name, handler, options) => once(name, handler, options),
            off,
            onCore,
            toast,
            confirm,
            alert,
            ready,
            url: resolveUrl,
            fetchJson: (path = "", options = {}) => fetchJson(resolveUrl(path), options),
        };
    };

    const sdk = {
        VERSION,
        version: VERSION,
        get options() {
            return getOptions();
        },
        get location() {
            return getOptions().location || null;
        },
        socket: getSocket,
        on,
        once,
        off,
        onCore,
        emitCore,
        fields,
        field,
        setFieldValue,
        toast,
        confirm,
        alert,
        ready,
        fetchJson,
        forExtension,
    };

    window.CVCounterExtensions = sdk;
    window.CVCounter = window.CVCounter || {};
    window.CVCounter.extensions = sdk;
})();
