/**
 * CVCounter — Extensions Runtime Monitor.
 *
 * Read-only extension status monitoring.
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

    function translate(key) {
        return typeof window.trans === 'function'
            ? window.trans(key)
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
                        <strong class="text-body">${escapeHtml(extension.api_version || '—')}</strong>
                    </span>
                </div>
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

    if (refreshButton) {
        refreshButton.addEventListener('click', loadExtensions);
    }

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