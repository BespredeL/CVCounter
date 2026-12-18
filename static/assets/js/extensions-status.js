/**
 * CVCounter — Extensions Runtime Monitor.
 *
 * Extension status and worker controls for the system information page.
 *
 * Developed by: Aleksandr Kireev
 * Website: https://bespredel.name
 */

(function () {
    'use strict';

    const card = document.getElementById('extensions-status-card');

    if (!card) return;

    const list = document.getElementById('extensions-status-list');
    const refreshButton = document.getElementById('btn-refresh-extensions');
    const updatedLabel = document.getElementById('extensions-last-updated');

    const summary = {
        total: card.querySelector('[data-extension-count="total"]'),
        running: card.querySelector('[data-extension-count="running"]'),
        stopped: card.querySelector('[data-extension-count="stopped"]'),
        failed: card.querySelector('[data-extension-count="failed"]')
    };

    const endpoint = '/settings/api/extensions/status';
    const canControl = card.dataset.canControl === '1';
    const refreshInterval = 5000;

    let isLoading = false;
    let refreshTimer = null;
    let hasLoadedData = false;

    const STATUS = {
        running: {
            label: 'Running',
            badge: 'bg-success-subtle text-success border-success-subtle',
            icon: 'bi-check-circle-fill',
            color: 'text-success'
        },
        stopped: {
            label: 'Stopped',
            badge: 'bg-secondary-subtle text-secondary border-secondary-subtle',
            icon: 'bi-stop-circle',
            color: 'text-secondary'
        },
        disabled: {
            label: 'Disabled',
            badge: 'bg-secondary-subtle text-secondary border-secondary-subtle',
            icon: 'bi-slash-circle',
            color: 'text-secondary'
        },
        discovered: {
            label: 'Discovered',
            badge: 'bg-info-subtle text-info border-info-subtle',
            icon: 'bi-search',
            color: 'text-info'
        },
        starting: {
            label: 'Starting',
            badge: 'bg-warning-subtle text-warning border-warning-subtle',
            icon: 'bi-arrow-repeat',
            color: 'text-warning'
        },
        stopping: {
            label: 'Stopping',
            badge: 'bg-warning-subtle text-warning border-warning-subtle',
            icon: 'bi-arrow-repeat',
            color: 'text-warning'
        },
        failed: {
            label: 'Failed',
            badge: 'bg-danger-subtle text-danger border-danger-subtle',
            icon: 'bi-exclamation-triangle-fill',
            color: 'text-danger'
        }
    };

    function translate(key, params) {
        return typeof window.trans === 'function'
            ? window.trans(key, params)
            : key;
    }

    function escapeHtml(value) {
        return String(value ?? '')
            .replace(/&/g, '&amp;')
            .replace(/</g, '&lt;')
            .replace(/>/g, '&gt;')
            .replace(/"/g, '&quot;')
            .replace(/'/g, '&#039;');
    }

    function getStatus(status) {
        return STATUS[status] || STATUS.discovered;
    }

    function updateSummary(extensions) {
        const counts = {
            total: extensions.length,
            running: 0,
            stopped: 0,
            failed: 0
        };

        extensions.forEach(extension => {
            const status = extension.status || 'discovered';

            if (status === 'running') {
                counts.running++;
            } else if (status === 'failed') {
                counts.failed++;
            } else if (status === 'stopped' || status === 'disabled') {
                counts.stopped++;
            }
        });

        Object.entries(counts).forEach(([key, value]) => {
            if (summary[key]) {
                summary[key].textContent = String(value);
            }
        });
    }

    function renderCapabilities(capabilities) {
        if (!Array.isArray(capabilities) || capabilities.length === 0) {
            return '';
        }

        return `
            <div class="d-flex flex-wrap gap-1 mt-2">
                ${capabilities.map(capability => `
                    <span class="badge bg-body-tertiary border text-body-secondary fw-normal">
                        ${escapeHtml(capability)}
                    </span>
                `).join('')}
            </div>
        `;
    }

    function renderDetails(extension) {
        const description = extension.description
            ? `<p class="small text-body-secondary mb-2">${escapeHtml(extension.description)}</p>`
            : '';
        const author = extension.author
            ? `<span>${escapeHtml(translate('Author'))}: <strong class="text-body">${escapeHtml(extension.author)}</strong></span>`
            : '';
        const problems = [extension.error, extension.settings_error, extension.route_error]
            .filter(Boolean)
            .filter((value, index, all) => all.indexOf(value) === index);

        const problemHtml = problems.length
            ? `<div class="alert alert-danger small mt-3 mb-0" role="alert">${escapeHtml(problems.join(' '))}</div>`
            : '';

        return `
            ${description}
            <div class="border-top mt-3 pt-2 d-flex flex-wrap gap-3 small text-body-secondary">
                <span>
                    ${escapeHtml(translate('Execution'))}:
                    <strong class="text-body">${escapeHtml(extension.execution || '—')}</strong>
                </span>
                <span>
                    ${escapeHtml(translate('Frame delivery'))}:
                    <strong class="text-body">${escapeHtml(extension.frame_delivery || '—')}</strong>
                </span>
                <span>
                    API:
                    <strong class="text-body">${escapeHtml(extension.api_version ?? '—')}</strong>
                </span>
                ${author}
            </div>
            ${problemHtml}
        `;
    }

    function renderActions(extension) {
        if (!canControl) {
            return '';
        }

        const id = extension.id || '';
        const status = extension.status || 'discovered';
        const busy = status === 'starting' || status === 'stopping';
        const running = status === 'running' || status === 'starting';
        const buttons = [];

        if (!extension.enabled) {
            return `
                <p class="small text-body-secondary mb-0 mt-3">
                    ${escapeHtml(translate('This extension is off. Turn it on in Settings to start its worker.'))}
                </p>
            `;
        }

        if (!running && !busy) {
            buttons.push(`
                <button type="button" class="btn btn-sm btn-success" data-extension-action="start" data-extension-id="${escapeHtml(id)}">
                    ${escapeHtml(translate('Start'))}
                </button>
            `);
        }

        if (running) {
            buttons.push(`
                <button type="button" class="btn btn-sm btn-outline-danger" data-extension-action="stop" data-extension-id="${escapeHtml(id)}" ${busy ? 'disabled' : ''}>
                    ${escapeHtml(translate('Stop'))}
                </button>
            `);
        }

        if (status === 'running' || status === 'failed' || status === 'stopped') {
            buttons.push(`
                <button type="button" class="btn btn-sm btn-outline-secondary" data-extension-action="restart" data-extension-id="${escapeHtml(id)}">
                    ${escapeHtml(translate('Restart'))}
                </button>
            `);
        }

        if (!buttons.length) {
            return '';
        }

        return `<div class="d-flex flex-wrap gap-2 mt-3">${buttons.join('')}</div>`;
    }

    function renderExtension(extension) {
        const status = extension.status || 'discovered';
        const statusInfo = getStatus(status);

        const name = extension.name || extension.id || 'Unknown extension';
        const version = extension.version ? `v${extension.version}` : '';

        const enabledLabel = extension.enabled
            ? translate('Enabled')
            : translate('Disabled');

        return `
            <div class="border rounded-3 p-3 mb-2 extension-status-item">
                <div class="d-flex flex-wrap align-items-start justify-content-between gap-2">

                    <div class="flex-grow-1 min-width-0">
                        <div class="d-flex flex-wrap align-items-center gap-2 mb-1">
                            <span class="fw-semibold text-body">
                                ${escapeHtml(name)}
                            </span>

                            ${version ? `
                                <span class="small text-body-secondary">
                                    ${escapeHtml(version)}
                                </span>
                            ` : ''}
                        </div>

                        <div class="small text-body-secondary font-monospace">
                            ${escapeHtml(extension.id || '')}
                        </div>

                        ${renderCapabilities(extension.capabilities)}
                    </div>

                    <div class="d-flex flex-column align-items-end gap-2">
                        <span class="badge border ${statusInfo.badge}">
                            <i class="bi ${statusInfo.icon} me-1"></i>
                            ${escapeHtml(translate(statusInfo.label))}
                        </span>

                        <span class="small text-body-secondary">
                            ${escapeHtml(enabledLabel)}
                        </span>
                    </div>
                </div>

                ${renderDetails(extension)}
                ${renderActions(extension)}
            </div>
        `;
    }

    function renderExtensions(extensions) {
        if (!Array.isArray(extensions) || extensions.length === 0) {
            list.innerHTML = `
                <div class="text-center text-body-secondary py-4">
                    <i class="bi bi-puzzle fs-3 d-block mb-2"></i>
                    <span>${escapeHtml(translate('No extensions discovered.'))}</span>
                </div>
            `;

            updateSummary([]);
            return;
        }

        updateSummary(extensions);

        list.innerHTML = extensions
            .map(renderExtension)
            .join('');
    }

    function showInitialLoading() {
        if (hasLoadedData) return;

        list.innerHTML = `
            <div class="text-center text-body-secondary py-4">
                <div class="spinner-border spinner-border-sm me-2" role="status"></div>
                <span>${escapeHtml(translate('Loading extensions...'))}</span>
            </div>
        `;
    }

    function showError(message) {
        const errorHtml = `
            <div class="alert alert-danger small mb-0" role="alert">
                <i class="bi bi-exclamation-triangle me-2"></i>
                ${escapeHtml(message)}
            </div>
        `;

        if (!hasLoadedData) {
            list.innerHTML = errorHtml;
        } else {
            const existing = list.querySelector('[data-extension-refresh-error]');

            if (!existing) {
                const wrapper = document.createElement('div');
                wrapper.setAttribute('data-extension-refresh-error', '1');
                wrapper.className = 'mb-2';
                wrapper.innerHTML = errorHtml;
                list.prepend(wrapper);
            } else {
                existing.innerHTML = errorHtml;
            }
        }
    }

    async function loadExtensions() {
        if (isLoading) return;

        isLoading = true;

        if (refreshButton) {
            refreshButton.disabled = true;
        }

        showInitialLoading();

        try {
            const response = await fetch(endpoint, {
                method: 'GET',
                headers: {
                    'Accept': 'application/json',
                    'X-Requested-With': 'XMLHttpRequest'
                },
                cache: 'no-store',
                credentials: 'same-origin'
            });

            if (!response.ok) {
                throw new Error(`HTTP ${response.status}`);
            }

            const result = await response.json();

            if (!result.success || !result.data || !Array.isArray(result.data.extensions)) {
                throw new Error(result.error?.message || translate('Invalid server response'));
            }

            renderExtensions(result.data.extensions);

            const errorElement = list.querySelector('[data-extension-refresh-error]');
            if (errorElement) {
                errorElement.remove();
            }

            hasLoadedData = true;

            if (updatedLabel) {
                updatedLabel.textContent = new Date().toLocaleTimeString();
            }

        } catch (error) {
            console.error('[Extensions Monitor]', error);
            showError(translate('Failed to load extension statuses.'));
        } finally {
            isLoading = false;

            if (refreshButton) {
                refreshButton.disabled = false;
            }
        }
    }

    function startAutoRefresh() {
        stopAutoRefresh();

        refreshTimer = window.setInterval(
            loadExtensions,
            refreshInterval
        );
    }

    function stopAutoRefresh() {
        if (refreshTimer !== null) {
            window.clearInterval(refreshTimer);
            refreshTimer = null;
        }
    }

    function actionCopy(action, name) {
        if (action === 'stop') {
            return {
                title: translate('Stop extension'),
                message: translate('Stop {name}? Counting continues. This extension stops processing until you start it again.', {name: name}),
                confirmText: translate('Stop'),
                tone: 'danger'
            };
        }
        if (action === 'restart') {
            return {
                title: translate('Restart extension'),
                message: translate('Restart {name}? Its worker stops and starts again. Counting is not interrupted.', {name: name}),
                confirmText: translate('Restart'),
                tone: 'warning'
            };
        }
        return {
            title: translate('Start extension'),
            message: translate('Start {name}? Its worker will run until you stop it or turn the extension off.', {name: name}),
            confirmText: translate('Start'),
            tone: 'primary'
        };
    }

    async function confirmAction(action, name) {
        const copy = actionCopy(action, name);
        if (typeof window.appConfirm === 'function') {
            return window.appConfirm(copy);
        }
        return window.confirm(copy.message);
    }

    async function runAction(action, extensionId, button) {
        const item = button.closest('.extension-status-item');
        const name = item ? item.querySelector('.fw-semibold')?.textContent?.trim() : extensionId;
        const confirmed = await confirmAction(action, name || extensionId);
        if (!confirmed) {
            return;
        }

        isLoading = true;
        button.disabled = true;

        try {
            const response = await fetch(`/settings/api/extensions/${encodeURIComponent(extensionId)}/${action}`, {
                method: 'POST',
                headers: {
                    'Accept': 'application/json',
                    'Content-Type': 'application/json',
                    'X-Requested-With': 'XMLHttpRequest'
                },
                body: '{}',
                credentials: 'same-origin'
            });
            const result = await response.json().catch(() => ({}));
            if (!response.ok || result.success === false) {
                const message = result.error?.message || result.error || result.message || translate('Extension action failed.');
                throw new Error(message);
            }
        } catch (error) {
            console.error('[Extensions Monitor]', error);
            window.alert(error.message || translate('Extension action failed.'));
        } finally {
            isLoading = false;
            await loadExtensions();
        }
    }

    if (refreshButton) {
        refreshButton.addEventListener('click', loadExtensions);
    }

    list.addEventListener('click', function (event) {
        const button = event.target.closest('[data-extension-action]');
        if (!button || !canControl) {
            return;
        }
        const action = button.getAttribute('data-extension-action');
        const extensionId = button.getAttribute('data-extension-id');
        if (!action || !extensionId) {
            return;
        }
        runAction(action, extensionId, button);
    });

    // Do not keep polling while the page is hidden.
    document.addEventListener('visibilitychange', function () {
        if (document.hidden) {
            stopAutoRefresh();
        } else {
            loadExtensions();
            startAutoRefresh();
        }
    });

    // Initial load.
    loadExtensions();
    startAutoRefresh();

    // Clean up if the page is unloaded.
    window.addEventListener('pagehide', stopAutoRefresh);
})();