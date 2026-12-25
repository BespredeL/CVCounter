/**
 * CVCounter — Extensions Runtime Monitor.
 *
 * Extension status, live diagnostics (/extensions/<id>/status),
 * filtering, and worker controls for the system information page.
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
    const refreshIcon = document.getElementById('btn-refresh-extensions-icon');
    const updatedLabel = document.getElementById('extensions-last-updated');
    const livePill = document.getElementById('extensions-live-pill');
    const liveLabel = document.getElementById('extensions-live-label');
    const filterHint = document.getElementById('extensions-filter-hint');
    const filterButtons = Array.from(card.querySelectorAll('[data-extension-filter]'));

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
    let activeFilter = 'all';
    let lastExtensions = [];

    // Persisted UI state across auto-refresh cycles
    const expandedStatusIds = new Set();
    const expandedRawIds = new Set();
    const expandedDepsIds = new Set();
    const statusCache = new Map(); // id -> { data, error, loading, updatedAt }
    const depsJobCache = new Map();
    const depsPollTimers = new Map();

    const ICONS = {
        check: '<svg xmlns="http://www.w3.org/2000/svg" width="13" height="13" fill="currentColor" viewBox="0 0 16 16" aria-hidden="true"><path d="M16 8A8 8 0 1 1 0 8a8 8 0 0 1 16 0m-3.97-3.03a.75.75 0 0 0-1.08.022L7.477 9.417 5.384 7.323a.75.75 0 0 0-1.06 1.06L6.97 11.03a.75.75 0 0 0 1.079-.02l3.992-4.99a.75.75 0 0 0-.01-1.05z"/></svg>',
        stop: '<svg xmlns="http://www.w3.org/2000/svg" width="13" height="13" fill="currentColor" viewBox="0 0 16 16" aria-hidden="true"><path d="M8 15A7 7 0 1 1 8 1a7 7 0 0 1 0 14m0 1A8 8 0 1 0 8 0a8 8 0 0 0 0 16"/><path d="M5 6.5A1.5 1.5 0 0 1 6.5 5h3A1.5 1.5 0 0 1 11 6.5v3A1.5 1.5 0 0 1 9.5 11h-3A1.5 1.5 0 0 1 5 9.5z"/></svg>',
        slash: '<svg xmlns="http://www.w3.org/2000/svg" width="13" height="13" fill="currentColor" viewBox="0 0 16 16" aria-hidden="true"><path d="M8 15A7 7 0 1 1 8 1a7 7 0 0 1 0 14m0 1A8 8 0 1 0 8 0a8 8 0 0 0 0 16"/><path d="M11.354 4.646a.5.5 0 0 0-.708 0l-6 6a.5.5 0 0 0 .708.708l6-6a.5.5 0 0 0 0-.708"/></svg>',
        search: '<svg xmlns="http://www.w3.org/2000/svg" width="13" height="13" fill="currentColor" viewBox="0 0 16 16" aria-hidden="true"><path d="M11.742 10.344a6.5 6.5 0 1 0-1.397 1.398h-.001q.044.06.098.115l3.85 3.85a1 1 0 0 0 1.415-1.414l-3.85-3.85a1 1 0 0 0-.115-.1zM12 6.5a5.5 5.5 0 1 1-11 0 5.5 5.5 0 0 1 11 0"/></svg>',
        spin: '<svg xmlns="http://www.w3.org/2000/svg" width="13" height="13" fill="currentColor" class="ext-spin" viewBox="0 0 16 16" aria-hidden="true"><path fill-rule="evenodd" d="M8 3a5 5 0 1 0 4.546 2.914.5.5 0 0 1 .908-.417A6 6 0 1 1 8 2z"/><path d="M8 4.466V.534a.25.25 0 0 1 .41-.192l2.36 1.966c.12.1.12.284 0 .384L8.41 4.658A.25.25 0 0 1 8 4.466"/></svg>',
        alert: '<svg xmlns="http://www.w3.org/2000/svg" width="13" height="13" fill="currentColor" viewBox="0 0 16 16" aria-hidden="true"><path d="M8.982 1.566a1.13 1.13 0 0 0-1.96 0L.165 13.233c-.457.778.091 1.767.98 1.767h13.713c.889 0 1.438-.99.98-1.767zM8 5c.535 0 .954.462.9.995l-.35 3.507a.552.552 0 0 1-1.1 0L7.1 5.995A.905.905 0 0 1 8 5m.002 6a1 1 0 1 1 0 2 1 1 0 0 1 0-2"/></svg>',
        chevron: '<svg xmlns="http://www.w3.org/2000/svg" width="13" height="13" fill="currentColor" class="ext-chevron" viewBox="0 0 16 16" aria-hidden="true"><path fill-rule="evenodd" d="M1.646 4.646a.5.5 0 0 1 .708 0L8 10.293l5.646-5.647a.5.5 0 0 1 .708.708l-6 6a.5.5 0 0 1-.708 0l-6-6a.5.5 0 0 1 0-.708"/></svg>',
        refresh: '<svg xmlns="http://www.w3.org/2000/svg" width="13" height="13" fill="currentColor" viewBox="0 0 16 16" aria-hidden="true"><path fill-rule="evenodd" d="M8 3a5 5 0 1 0 4.546 2.914.5.5 0 0 1 .908-.417A6 6 0 1 1 8 2z"/><path d="M8 4.466V.534a.25.25 0 0 1 .41-.192l2.36 1.966c.12.1.12.284 0 .384L8.41 4.658A.25.25 0 0 1 8 4.466"/></svg>',
        copy: '<svg xmlns="http://www.w3.org/2000/svg" width="13" height="13" fill="currentColor" viewBox="0 0 16 16" aria-hidden="true"><path fill-rule="evenodd" d="M4 2a2 2 0 0 1 2-2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2zm2-1a1 1 0 0 0-1 1v8a1 1 0 0 0 1 1h8a1 1 0 0 0 1-1V2a1 1 0 0 0-1-1zM2 5a1 1 0 0 0-1 1v8a1 1 0 0 0 1 1h8a1 1 0 0 0 1-1v-1h1v1a2 2 0 0 1-2 2H2a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2h1v1z"/></svg>',
        play: '<svg xmlns="http://www.w3.org/2000/svg" width="13" height="13" fill="currentColor" viewBox="0 0 16 16" aria-hidden="true"><path d="m11.596 8.697-6.363 3.692c-.54.313-1.233-.066-1.233-.697V4.308c0-.63.692-1.01 1.233-.696l6.363 3.692a.802.802 0 0 1 0 1.393"/></svg>',
        puzzle: '<svg xmlns="http://www.w3.org/2000/svg" width="28" height="28" fill="currentColor" viewBox="0 0 16 16" aria-hidden="true"><path d="M3.112 3.645A1.5 1.5 0 0 1 4.605 2H7a.5.5 0 0 1 .5.5v.382c0 .696-.497 1.182-.872 1.469a.5.5 0 0 0-.115.118l-.012.025L6.5 4.5v.003l.003.01q.005.015.036.053a.9.9 0 0 0 .27.194C7.09 4.9 7.51 5 8 5c.492 0 .912-.1 1.19-.24a.9.9 0 0 0 .271-.194.2.2 0 0 0 .036-.054l.003-.01v-.008l-.012-.025a.5.5 0 0 0-.115-.118c-.375-.287-.872-.773-.872-1.469V2.5A.5.5 0 0 1 9 2h2.395a1.5 1.5 0 0 1 1.493 1.645L12.645 6.5h.237c.195 0 .42-.147.675-.48.21-.274.528-.52.943-.52.568 0 .947.447 1.154.862C15.877 6.807 16 7.387 16 8s-.123 1.193-.346 1.638c-.207.415-.586.862-1.154.862-.415 0-.733-.246-.943-.52-.255-.333-.48-.48-.675-.48h-.237l.243 2.855A1.5 1.5 0 0 1 11.395 14H9a.5.5 0 0 1-.5-.5v-.382c0-.696.497-1.182.872-1.469a.5.5 0 0 0 .115-.118l.012-.025.001-.006v-.003l-.003-.01a.2.2 0 0 0-.036-.053.9.9 0 0 0-.27-.194C8.91 11.1 8.49 11 8 11s-.912.1-1.19.24a.9.9 0 0 0-.271.194.2.2 0 0 0-.036.054l-.003.01v.002l.001.006.012.025c.016.027.05.068.115.118.375.287.872.773.872 1.469v.382a.5.5 0 0 1-.5.5H4.605a1.5 1.5 0 0 1-1.493-1.645L3.356 9.5h-.238c-.195 0-.42.147-.675.48-.21.274-.528.52-.943.52-.568 0-.947-.447-1.154-.862C.123 9.193 0 8.613 0 8s.123-1.193.346-1.638C.553 5.947.932 5.5 1.5 5.5c.415 0 .733.246.943.52.255.333.48.48.675.48h.238z"/></svg>',
        activity: '<svg xmlns="http://www.w3.org/2000/svg" width="13" height="13" fill="currentColor" viewBox="0 0 16 16" aria-hidden="true"><path fill-rule="evenodd" d="M6 2a.5.5 0 0 1 .47.33L10 12.036l1.53-4.208A.5.5 0 0 1 12 7.5h3.5a.5.5 0 0 1 0 1h-3.15l-1.88 5.17a.5.5 0 0 1-.94 0L6 3.964 4.47 8.171A.5.5 0 0 1 4 8.5H.5a.5.5 0 0 1 0-1h3.15l1.88-5.17A.5.5 0 0 1 6 2"/></svg>'
    };

    const STATUS = {
        running: {
            label: 'Running',
            badge: 'bg-success-subtle text-success border-success-subtle',
            icon: ICONS.check
        },
        stopped: {
            label: 'Stopped',
            badge: 'bg-secondary-subtle text-secondary border-secondary-subtle',
            icon: ICONS.stop
        },
        disabled: {
            label: 'Disabled',
            badge: 'bg-secondary-subtle text-secondary border-secondary-subtle',
            icon: ICONS.slash
        },
        discovered: {
            label: 'Discovered',
            badge: 'bg-info-subtle text-info border-info-subtle',
            icon: ICONS.search
        },
        starting: {
            label: 'Starting',
            badge: 'bg-warning-subtle text-warning border-warning-subtle',
            icon: ICONS.spin
        },
        stopping: {
            label: 'Stopping',
            badge: 'bg-warning-subtle text-warning border-warning-subtle',
            icon: ICONS.spin
        },
        failed: {
            label: 'Failed',
            badge: 'bg-danger-subtle text-danger border-danger-subtle',
            icon: ICONS.alert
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

    function matchesFilter(extension, filter) {
        if (filter === 'all') return true;
        const status = extension.status || 'discovered';
        if (filter === 'stopped') {
            return status === 'stopped' || status === 'disabled';
        }
        return status === filter;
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

    function updateFilterButtons() {
        filterButtons.forEach(btn => {
            const isActive = btn.getAttribute('data-extension-filter') === activeFilter;
            btn.classList.toggle('is-active', isActive);
            btn.setAttribute('aria-pressed', isActive ? 'true' : 'false');
        });
    }

    function formatWorkers(extension) {
        const policy = extension.workers ?? 'single';
        const policyLabel = translate(String(policy));
        const active = Number(extension.active_workers || 0);
        if (active > 0) {
            return `${active} (${policyLabel})`;
        }
        return policyLabel;
    }

    function formatNumber(value) {
        const num = Number(value);
        if (!Number.isFinite(num)) return '—';
        return num.toLocaleString();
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

    function renderFrameMetricsStrip(frameStats) {
        if (!frameStats || typeof frameStats !== 'object') {
            return '';
        }
        const delivered = Number(frameStats.delivered || 0);
        const dropped = Number(frameStats.dropped || 0);
        const total = delivered + dropped;
        const dropPct = total > 0 ? ((dropped / total) * 100).toFixed(1) : '0.0';
        const transport = String(frameStats.transport || 'queue').toUpperCase();
        const dropClass = dropped > 0 && Number(dropPct) >= 10 ? 'text-warning' : 'text-body';

        return `
            <span class="ext-meta-item">
                ${escapeHtml(translate('Transport'))}:
                <strong class="font-monospace">${escapeHtml(transport)}</strong>
            </span>
            <span class="ext-meta-item">
                ${escapeHtml(translate('Frames'))}:
                <strong>${escapeHtml(formatNumber(delivered))}</strong>
                <span class="${dropClass}">(${escapeHtml(translate('dropped'))}: ${escapeHtml(formatNumber(dropped))})</span>
            </span>
        `;
    }

    function renderDetails(extension) {
        const description = extension.description
            ? `<p class="small text-body-secondary mb-2">${escapeHtml(translate(extension.description))}</p>`
            : '';
        const author = extension.author
            ? `<span class="ext-meta-item">${escapeHtml(translate('Author'))}: <strong>${escapeHtml(extension.author)}</strong></span>`
            : '';
        const problems = [extension.error, extension.settings_error, extension.route_error]
            .filter(Boolean)
            .filter((value, index, all) => all.indexOf(value) === index);

        const problemHtml = problems.length
            ? `<div class="alert alert-danger small mt-3 mb-0 d-flex align-items-start gap-2" role="alert">
                    <span class="flex-shrink-0 mt-1">${ICONS.alert}</span>
                    <span>${escapeHtml(problems.join(' '))}</span>
               </div>`
            : '';

        return `
            ${description}
            <div class="border-top mt-3 pt-2 ext-meta-strip">
                <span class="ext-meta-item">
                    ${escapeHtml(translate('Execution'))}:
                    <strong>${escapeHtml(translate(extension.execution || '—'))}</strong>
                </span>
                <span class="ext-meta-item">
                    ${escapeHtml(translate('Frame delivery'))}:
                    <strong>${escapeHtml(translate(extension.frame_delivery || '—'))}</strong>
                </span>
                <span class="ext-meta-item">
                    ${escapeHtml(translate('Workers'))}:
                    <strong>${escapeHtml(formatWorkers(extension))}</strong>
                </span>
                ${renderFrameMetricsStrip(extension.frame_stats)}
                ${author}
            </div>
            ${problemHtml}
        `;
    }

    function renderStatusPanelBody(extension) {
        const id = extension.id || '';
        const cache = statusCache.get(id);
        const statusUrl = extension.status_url;

        if (!statusUrl) {
            return `<div class="small text-body-secondary">${escapeHtml(translate('This extension does not expose a custom /status endpoint.'))}</div>`;
        }

        if (!extension.enabled) {
            return `
                <div class="small text-body-secondary d-flex align-items-center gap-2">
                    ${ICONS.slash}
                    <span>${escapeHtml(translate('Enable this extension in Settings to query'))} <code>${escapeHtml(statusUrl)}</code>.</span>
                </div>
            `;
        }

        if (!cache || (cache.loading && !cache.data)) {
            return `
                <div class="d-flex align-items-center gap-2 small text-body-secondary py-2">
                    <div class="spinner-border spinner-border-sm" role="status"></div>
                    <span>${escapeHtml(translate('Loading status from'))} <code>${escapeHtml(statusUrl)}</code>…</span>
                </div>
            `;
        }

        if (cache.error && !cache.data) {
            return `
                <div class="alert alert-warning small mb-0 d-flex align-items-center justify-content-between gap-2" role="alert">
                    <span class="d-inline-flex align-items-center gap-2">${ICONS.alert}<span>${escapeHtml(cache.error)}</span></span>
                    <button type="button" class="btn btn-sm btn-outline-warning" data-extension-status-refresh="${escapeHtml(id)}" data-status-url="${escapeHtml(statusUrl)}">
                        ${escapeHtml(translate('Retry'))}
                    </button>
                </div>
            `;
        }

        const data = cache.data || {};
        const frameStats = data.frame_stats || extension.frame_stats || null;
        const cameras = Array.isArray(data.cameras) ? data.cameras : [];
        const fallbacks = data.fallback_cameras && typeof data.fallback_cameras === 'object' ? data.fallback_cameras : {};
        const rawJson = JSON.stringify(data, null, 2);
        const rawOpen = expandedRawIds.has(id);

        let metricsHtml = '';
        if (frameStats && typeof frameStats === 'object') {
            const delivered = Number(frameStats.delivered || 0);
            const dropped = Number(frameStats.dropped || 0);
            const total = delivered + dropped;
            const dropRate = total > 0 ? `${((dropped / total) * 100).toFixed(1)}%` : '0%';
            const maxFps = frameStats.max_fps != null ? Number(frameStats.max_fps).toFixed(1).replace(/\.0$/, '') : '—';
            const workers = frameStats.workers != null ? String(frameStats.workers) : '1';
            const transport = String(frameStats.transport || 'queue').toUpperCase();

            metricsHtml = `
                <div class="row g-2 mb-3">
                    <div class="col-6 col-sm-4 col-lg-2">
                        <div class="ext-metric-tile">
                            <div class="ext-metric-tile__label">${escapeHtml(translate('Transport'))}</div>
                            <div class="ext-metric-tile__value font-monospace">${escapeHtml(transport)}</div>
                        </div>
                    </div>
                    <div class="col-6 col-sm-4 col-lg-2">
                        <div class="ext-metric-tile">
                            <div class="ext-metric-tile__label">${escapeHtml(translate('Delivered'))}</div>
                            <div class="ext-metric-tile__value text-success">${escapeHtml(formatNumber(delivered))}</div>
                        </div>
                    </div>
                    <div class="col-6 col-sm-4 col-lg-2">
                        <div class="ext-metric-tile">
                            <div class="ext-metric-tile__label">${escapeHtml(translate('Dropped'))}</div>
                            <div class="ext-metric-tile__value ${dropped > 0 ? 'text-warning' : ''}">${escapeHtml(formatNumber(dropped))}</div>
                        </div>
                    </div>
                    <div class="col-6 col-sm-4 col-lg-2">
                        <div class="ext-metric-tile">
                            <div class="ext-metric-tile__label">${escapeHtml(translate('Drop rate'))}</div>
                            <div class="ext-metric-tile__value">${escapeHtml(dropRate)}</div>
                        </div>
                    </div>
                    <div class="col-6 col-sm-4 col-lg-2">
                        <div class="ext-metric-tile">
                            <div class="ext-metric-tile__label">${escapeHtml(translate('Max FPS'))}</div>
                            <div class="ext-metric-tile__value">${escapeHtml(maxFps)}</div>
                        </div>
                    </div>
                    <div class="col-6 col-sm-4 col-lg-2">
                        <div class="ext-metric-tile">
                            <div class="ext-metric-tile__label">${escapeHtml(translate('Workers'))}</div>
                            <div class="ext-metric-tile__value">${escapeHtml(workers)}</div>
                        </div>
                    </div>
                </div>
            `;
        }

        let camerasHtml = '';
        if (cameras.length > 0 || Object.keys(fallbacks).length > 0) {
            const deliveredByCam = (frameStats && frameStats.delivered_by_camera) || {};
            const droppedByCam = (frameStats && frameStats.dropped_by_camera) || {};
            const fpsByCam = (frameStats && frameStats.max_fps_by_camera) || {};
            const rows = cameras.map(camId => {
                const fb = fallbacks[camId] ? `<code class="small text-body-secondary">${escapeHtml(fallbacks[camId])}</code>` : '<span class="text-body-secondary">—</span>';
                const d = deliveredByCam[camId] != null ? formatNumber(deliveredByCam[camId]) : '—';
                const dr = droppedByCam[camId] != null ? formatNumber(droppedByCam[camId]) : '—';
                const fps = fpsByCam[camId] != null ? String(fpsByCam[camId]) : '—';
                return `
                    <tr>
                        <td><span class="ext-camera-chip font-monospace">${escapeHtml(camId)}</span></td>
                        <td>${fb}</td>
                        <td class="text-end font-monospace">${escapeHtml(fps)}</td>
                        <td class="text-end font-monospace">${escapeHtml(d)}</td>
                        <td class="text-end font-monospace">${escapeHtml(dr)}</td>
                    </tr>
                `;
            }).join('');

            camerasHtml = `
                <div class="table-responsive mb-3">
                    <table class="table table-sm table-hover align-middle mb-0 small">
                        <thead>
                            <tr class="text-body-secondary">
                                <th>${escapeHtml(translate('Camera'))}</th>
                                <th>${escapeHtml(translate('Fallback source'))}</th>
                                <th class="text-end">${escapeHtml(translate('FPS'))}</th>
                                <th class="text-end">${escapeHtml(translate('Delivered'))}</th>
                                <th class="text-end">${escapeHtml(translate('Dropped'))}</th>
                            </tr>
                        </thead>
                        <tbody>${rows}</tbody>
                    </table>
                </div>
            `;
        }

        return `
            <div class="d-flex flex-wrap align-items-center justify-content-between gap-2 mb-2">
                <div class="small text-body-secondary d-flex flex-wrap align-items-center gap-2">
                    <code class="px-1 rounded bg-body border">${escapeHtml(statusUrl)}</code>
                    ${cache.updatedAt ? `<span>· ${escapeHtml(cache.updatedAt)}</span>` : ''}
                    ${cache.error ? `<span class="text-warning">· ${escapeHtml(cache.error)}</span>` : ''}
                </div>
                <div class="d-flex flex-wrap align-items-center gap-2">
                    <button type="button" class="btn btn-sm btn-outline-secondary d-inline-flex align-items-center gap-1"
                            data-extension-raw-toggle="${escapeHtml(id)}">
                        <span>${escapeHtml(translate('JSON'))}</span>
                        ${rawOpen ? ICONS.chevron.replace('ext-chevron', 'ext-chevron is-open') : ICONS.chevron}
                    </button>
                    <button type="button" class="btn btn-sm btn-outline-secondary d-inline-flex align-items-center gap-1"
                            data-extension-copy-json="${escapeHtml(id)}"
                            title="${escapeHtml(translate('Copy JSON'))}">
                        ${ICONS.copy}
                        <span>${escapeHtml(translate('Copy'))}</span>
                    </button>
                    <button type="button" class="btn btn-sm btn-outline-secondary d-inline-flex align-items-center gap-1"
                            data-extension-status-refresh="${escapeHtml(id)}"
                            data-status-url="${escapeHtml(statusUrl)}"
                            ${cache.loading ? 'disabled' : ''}>
                        ${cache.loading ? ICONS.spin : ICONS.refresh}
                        <span>${escapeHtml(translate('Refresh'))}</span>
                    </button>
                </div>
            </div>
            ${metricsHtml}
            ${camerasHtml}
            ${rawOpen ? `<pre class="ext-json-pre font-monospace">${escapeHtml(rawJson)}</pre>` : ''}
        `;
    }

    function renderActionsAndStatus(extension) {
        const id = extension.id || '';
        const status = extension.status || 'discovered';
        const busy = status === 'starting' || status === 'stopping';
        const running = status === 'running' || status === 'starting';
        const controlButtons = [];

        if (canControl) {
            if (extension.enabled) {
                if (!running && !busy) {
                    controlButtons.push(`
                        <button type="button" class="btn btn-sm btn-success d-inline-flex align-items-center gap-1"
                                data-extension-action="start" data-extension-id="${escapeHtml(id)}">
                            ${ICONS.play}
                            <span>${escapeHtml(translate('Start'))}</span>
                        </button>
                    `);
                }
                if (running) {
                    controlButtons.push(`
                        <button type="button" class="btn btn-sm btn-outline-danger d-inline-flex align-items-center gap-1"
                                data-extension-action="stop" data-extension-id="${escapeHtml(id)}" ${busy ? 'disabled' : ''}>
                            ${ICONS.stop}
                            <span>${escapeHtml(translate('Stop'))}</span>
                        </button>
                    `);
                }
                if (status === 'running' || status === 'failed' || status === 'stopped') {
                    controlButtons.push(`
                        <button type="button" class="btn btn-sm btn-outline-secondary d-inline-flex align-items-center gap-1"
                                data-extension-action="restart" data-extension-id="${escapeHtml(id)}">
                            ${ICONS.refresh}
                            <span>${escapeHtml(translate('Restart'))}</span>
                        </button>
                    `);
                }
            }
        }

        const statusUrl = extension.status_url || '';
        const isExpanded = expandedStatusIds.has(id);
        const statusButton = statusUrl ? `
            <button type="button"
                    class="btn btn-sm ${isExpanded ? 'btn-info' : 'btn-outline-info'} d-inline-flex align-items-center gap-1"
                    data-extension-status-toggle="${escapeHtml(id)}"
                    data-status-url="${escapeHtml(statusUrl)}"
                    aria-expanded="${isExpanded ? 'true' : 'false'}">
                ${ICONS.activity}
                <span>${escapeHtml(translate('Status details'))}</span>
                ${isExpanded ? ICONS.chevron.replace('ext-chevron', 'ext-chevron is-open') : ICONS.chevron}
            </button>
        ` : '';

        const disabledHint = (canControl && !extension.enabled) ? `
            <span class="small text-body-secondary">
                ${escapeHtml(translate('This extension is off. Turn it on in Settings to start its worker.'))}
            </span>
        ` : '';

        if (!controlButtons.length && !statusButton && !disabledHint) {
            return '';
        }

        return `
            <div class="d-flex flex-wrap align-items-center justify-content-between gap-2 mt-3">
                <div class="d-flex flex-wrap align-items-center gap-2">
                    ${controlButtons.join('')}
                    ${disabledHint}
                </div>
                <div class="d-flex flex-wrap align-items-center gap-2">
                    ${statusButton}
                </div>
            </div>
            ${isExpanded ? `<div class="ext-status-panel" data-extension-status-panel="${escapeHtml(id)}">${renderStatusPanelBody(extension)}</div>` : ''}
        `;
    }

    function renderExtension(extension) {
        const status = extension.status || 'discovered';
        const statusInfo = getStatus(status);
        const name = extension.name || extension.id || 'Unknown extension';
        const version = extension.version ? `v${extension.version}` : '';
        const enabledLabel = extension.enabled ? translate('Enabled') : translate('Disabled');

        return `
            <div class="p-3 mb-2 extension-status-item" data-status="${escapeHtml(status)}" data-extension-item="${escapeHtml(extension.id || '')}">
                <div class="d-flex flex-wrap align-items-start justify-content-between gap-2">
                    <div class="flex-grow-1 min-width-0">
                        <div class="d-flex flex-wrap align-items-center gap-2 mb-1">
                            <span class="fw-semibold text-body">${escapeHtml(name)}</span>
                            ${version ? `<span class="badge bg-body-tertiary border text-body-secondary fw-normal">${escapeHtml(version)}</span>` : ''}
                            <code class="small text-body-secondary">${escapeHtml(extension.id || '')}</code>
                        </div>
                        ${renderCapabilities(extension.capabilities)}
                    </div>

                    <div class="d-flex flex-column align-items-end gap-1 flex-shrink-0">
                        <span class="badge border d-inline-flex align-items-center gap-1 ${statusInfo.badge}">
                            ${statusInfo.icon}
                            <span>${escapeHtml(translate(statusInfo.label))}</span>
                        </span>
                        <span class="small text-body-secondary">${escapeHtml(enabledLabel)}</span>
                    </div>
                </div>

                ${renderDetails(extension)}
                ${renderDependencies(extension)}
                ${renderActionsAndStatus(extension)}
            </div>
        `;
    }

    function renderDependencies(extension) {
        const deps = extension.dependencies;
        if (!deps || !deps.has_requirements) return '';
        const id = extension.id || '';
        const job = depsJobCache.get(id);
        const missing = Array.isArray(deps.missing) ? deps.missing : [];
        const packages = Array.isArray(deps.packages) ? deps.packages : [];
        const isInstalling = job && job.status === 'running';
        const isDone = job && job.status === 'done';
        const isError = job && job.status === 'error';
        const isExpanded = expandedDepsIds.has(id);

        const badge = isInstalling
            ? `<span class="badge bg-info-subtle text-info border border-info-subtle">${escapeHtml(translate('Installing dependencies...'))}</span>`
            : missing.length > 0
                ? `<span class="badge bg-warning-subtle text-warning border border-warning-subtle">${escapeHtml(translate('Missing packages'))}: ${escapeHtml(missing.join(', '))}</span>`
                : `<span class="badge bg-success-subtle text-success border border-success-subtle">${escapeHtml(translate('Dependencies installed'))}</span>`;

        const toggleBtn = packages.length > 0 ? `
            <button type="button"
                    class="btn btn-sm btn-outline-secondary d-inline-flex align-items-center gap-1 py-0 px-2"
                    data-extension-deps-toggle="${escapeHtml(id)}"
                    aria-expanded="${isExpanded ? 'true' : 'false'}">
                <span>${escapeHtml(translate('Dependencies ({count})', {count: packages.length}))}</span>
                ${isExpanded ? ICONS.chevron.replace('ext-chevron', 'ext-chevron is-open') : ICONS.chevron}
            </button>
        ` : '';

        const pkgListHtml = isExpanded ? `
            <div class="d-flex flex-wrap gap-2 mt-2">
                ${packages.map(pkg => {
                    const ver = pkg.installed && pkg.version ? ` (${pkg.version})` : '';
                    const badgeCls = pkg.installed
                        ? 'bg-success-subtle text-success border-success-subtle'
                        : 'bg-warning-subtle text-warning border-warning-subtle';
                    return `<span class="badge border fw-normal font-monospace ${badgeCls}">${escapeHtml(pkg.name + ver)}</span>`;
                }).join('')}
            </div>
        ` : '';

        const isReinstall = missing.length === 0;
        const installBtn = (canControl && !isInstalling) ? `
            <button type="button"
                    class="btn btn-sm ${isReinstall ? 'btn-outline-secondary' : 'btn-warning'} d-inline-flex align-items-center gap-1"
                    data-extension-deps-install="${escapeHtml(id)}"
                    data-extension-deps-reinstall="${isReinstall ? '1' : '0'}">
                <span>${escapeHtml(translate(isReinstall ? 'Reinstall dependencies' : 'Install dependencies'))}</span>
            </button>
        ` : '';

        const logBlock = (job && Array.isArray(job.logs) && job.logs.length > 0 && (isInstalling || isError || isExpanded)) ? `
            <pre class="ext-json-pre font-monospace mt-2 mb-0">${escapeHtml(job.logs.join('\n'))}</pre>
        ` : '';

        const resultNote = isError && job.error
            ? `<div class="small text-danger mt-1">${escapeHtml(job.error)}</div>`
            : isDone
                ? `<div class="small text-success mt-1">${escapeHtml(translate('Dependencies installed. Restart the extension to apply.'))}</div>`
                : '';

        return `
            <div class="mt-2 pt-2 border-top border-secondary-subtle">
                <div class="d-flex flex-wrap align-items-center justify-content-between gap-2">
                    <div class="d-flex flex-wrap align-items-center gap-2">
                        ${badge}
                        ${toggleBtn}
                    </div>
                    ${installBtn}
                </div>
                ${resultNote}
                ${pkgListHtml}
                ${logBlock}
            </div>
        `;
    }

    async function pollDependenciesJob(extensionId) {
        try {
            const response = await fetch(`/settings/api/extensions/${encodeURIComponent(extensionId)}/dependencies/status`, {
                headers: {'Accept': 'application/json'},
                credentials: 'same-origin'
            });
            const payload = await response.json().catch(() => ({}));
            if (!response.ok || !payload.success) return;
            const job = payload.data?.job;
            const deps = payload.data?.dependencies;
            if (job) depsJobCache.set(extensionId, job);
            if (deps) {
                const target = lastExtensions.find(item => item.id === extensionId);
                if (target) target.dependencies = deps;
            }
            renderExtensions(lastExtensions);
            if (job && job.status === 'running') {
                const timer = window.setTimeout(() => pollDependenciesJob(extensionId), 1500);
                depsPollTimers.set(extensionId, timer);
            } else {
                depsPollTimers.delete(extensionId);
            }
        } catch (_err) {
            depsPollTimers.delete(extensionId);
        }
    }

    async function installDependencies(extensionId, button) {
        const item = button.closest('.extension-status-item');
        const name = item ? item.querySelector('.fw-semibold')?.textContent?.trim() : extensionId;
        const isReinstall = button.getAttribute('data-extension-deps-reinstall') === '1';
        const copy = {
            title: translate(isReinstall ? 'Reinstall extension dependencies' : 'Install extension dependencies'),
            message: translate(
                isReinstall
                    ? 'Reinstall Python dependencies for {name}?'
                    : 'Install Python dependencies for {name}?',
                {name: name || extensionId}
            ),
            confirmText: translate(isReinstall ? 'Reinstall dependencies' : 'Install dependencies'),
            tone: isReinstall ? 'warning' : 'primary'
        };
        const confirmed = typeof window.appConfirm === 'function'
            ? await window.appConfirm(copy)
            : window.confirm(copy.message);
        if (!confirmed) return;

        button.disabled = true;
        try {
            const response = await fetch(`/settings/api/extensions/${encodeURIComponent(extensionId)}/dependencies/install`, {
                method: 'POST',
                headers: {
                    'Accept': 'application/json',
                    'Content-Type': 'application/json',
                    'X-Requested-With': 'XMLHttpRequest'
                },
                body: '{}',
                credentials: 'same-origin'
            });
            const payload = await response.json().catch(() => ({}));
            if (!response.ok || payload.success === false) {
                throw new Error(payload.error?.message || translate('Could not start dependency installation.'));
            }
            if (payload.data?.job) {
                depsJobCache.set(extensionId, payload.data.job);
            }
            renderExtensions(lastExtensions);
            const oldTimer = depsPollTimers.get(extensionId);
            if (oldTimer) window.clearTimeout(oldTimer);
            const timer = window.setTimeout(() => pollDependenciesJob(extensionId), 1000);
            depsPollTimers.set(extensionId, timer);
        } catch (error) {
            window.alert(error.message || translate('Could not start dependency installation.'));
            button.disabled = false;
        }
    }

    function renderExtensions(extensions) {
        lastExtensions = Array.isArray(extensions) ? extensions : [];
        updateSummary(lastExtensions);
        updateFilterButtons();

        if (lastExtensions.length === 0) {
            list.innerHTML = `
                <div class="text-center text-body-secondary py-4">
                    <div class="mb-2 opacity-75">${ICONS.puzzle}</div>
                    <span>${escapeHtml(translate('No extensions discovered.'))}</span>
                </div>
            `;
            if (filterHint) filterHint.hidden = true;
            return;
        }

        const filtered = lastExtensions.filter(ext => matchesFilter(ext, activeFilter));
        if (filterHint) {
            if (activeFilter === 'all') {
                filterHint.hidden = true;
            } else {
                filterHint.hidden = false;
                filterHint.textContent = `${translate('Showing')} ${filtered.length} / ${lastExtensions.length}`;
            }
        }

        if (filtered.length === 0) {
            list.innerHTML = `
                <div class="text-center text-body-secondary py-4">
                    <div class="mb-2 opacity-75">${ICONS.search}</div>
                    <span>${escapeHtml(translate('No extensions match the selected filter.'))}</span>
                    <div class="mt-2">
                        <button type="button" class="btn btn-sm btn-outline-secondary" data-extension-reset-filter>
                            ${escapeHtml(translate('Show all'))}
                        </button>
                    </div>
                </div>
            `;
            return;
        }

        list.innerHTML = filtered.map(renderExtension).join('');
    }

    async function fetchExtensionStatus(extensionId, statusUrl) {
        const prev = statusCache.get(extensionId) || {};
        statusCache.set(extensionId, {...prev, loading: true, error: null});
        rerenderPanel(extensionId);

        try {
            const response = await fetch(statusUrl, {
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
            const data = await response.json();
            statusCache.set(extensionId, {
                data,
                error: null,
                loading: false,
                updatedAt: new Date().toLocaleTimeString()
            });
        } catch (error) {
            statusCache.set(extensionId, {
                ...prev,
                error: `${translate('Failed to load status')} (${error.message || 'error'})`,
                loading: false,
                updatedAt: prev.updatedAt || null
            });
        }
        rerenderPanel(extensionId);
    }

    function rerenderPanel(extensionId) {
        const panel = list.querySelector(`[data-extension-status-panel="${CSS.escape(extensionId)}"]`);
        if (!panel) return;
        const extension = lastExtensions.find(item => item.id === extensionId);
        if (!extension) return;
        panel.innerHTML = renderStatusPanelBody(extension);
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
            <div class="alert alert-danger small mb-0 d-flex align-items-center gap-2" role="alert">
                ${ICONS.alert}
                <span>${escapeHtml(message)}</span>
            </div>
        `;

        if (!hasLoadedData) {
            list.innerHTML = errorHtml;
        } else {
            let existing = list.querySelector('[data-extension-refresh-error]');
            if (!existing) {
                existing = document.createElement('div');
                existing.setAttribute('data-extension-refresh-error', '1');
                existing.className = 'mb-2';
                list.prepend(existing);
            }
            existing.innerHTML = errorHtml;
        }
    }

    async function loadExtensions() {
        if (isLoading) return;
        isLoading = true;

        if (refreshButton) refreshButton.disabled = true;
        if (refreshIcon) refreshIcon.classList.add('ext-spin');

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
            if (errorElement) errorElement.remove();

            hasLoadedData = true;
            if (updatedLabel) {
                updatedLabel.textContent = new Date().toLocaleTimeString();
            }

            // Refresh any currently expanded /status panels in the background.
            result.data.extensions.forEach(ext => {
                if (expandedStatusIds.has(ext.id) && ext.enabled && ext.status_url) {
                    const cached = statusCache.get(ext.id);
                    if (!cached || !cached.loading) {
                        fetchExtensionStatus(ext.id, ext.status_url);
                    }
                }
            });
        } catch (error) {
            console.error('[Extensions Monitor]', error);
            showError(translate('Failed to load extension statuses.'));
        } finally {
            isLoading = false;
            if (refreshButton) refreshButton.disabled = false;
            if (refreshIcon) refreshIcon.classList.remove('ext-spin');
        }
    }

    function setLiveState(isActive) {
        if (livePill) livePill.classList.toggle('is-paused', !isActive);
        if (liveLabel) {
            liveLabel.textContent = isActive
                ? translate('Live · 5s')
                : translate('Paused');
        }
    }

    function startAutoRefresh() {
        stopAutoRefresh();
        setLiveState(true);
        refreshTimer = window.setInterval(loadExtensions, refreshInterval);
    }

    function stopAutoRefresh() {
        if (refreshTimer !== null) {
            window.clearInterval(refreshTimer);
            refreshTimer = null;
        }
        setLiveState(false);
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
        if (!confirmed) return;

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

    async function copyJson(extensionId, button) {
        const cache = statusCache.get(extensionId);
        if (!cache || !cache.data) return;
        const text = JSON.stringify(cache.data, null, 2);
        try {
            await navigator.clipboard.writeText(text);
            const original = button.innerHTML;
            button.innerHTML = `${ICONS.check}<span>${escapeHtml(translate('Copied'))}</span>`;
            window.setTimeout(() => {
                button.innerHTML = original;
            }, 1400);
        } catch (error) {
            console.error('[Extensions Monitor] Copy failed', error);
        }
    }

    if (refreshButton) {
        refreshButton.addEventListener('click', loadExtensions);
    }

    filterButtons.forEach(btn => {
        btn.addEventListener('click', () => {
            activeFilter = btn.getAttribute('data-extension-filter') || 'all';
            renderExtensions(lastExtensions);
        });
    });

    list.addEventListener('click', function (event) {
        const depsToggleBtn = event.target.closest('[data-extension-deps-toggle]');
        if (depsToggleBtn) {
            const extId = depsToggleBtn.getAttribute('data-extension-deps-toggle');
            if (!extId) return;
            if (expandedDepsIds.has(extId)) {
                expandedDepsIds.delete(extId);
            } else {
                expandedDepsIds.add(extId);
            }
            renderExtensions(lastExtensions);
            return;
        }

        const depsInstallBtn = event.target.closest('[data-extension-deps-install]');
        if (depsInstallBtn) {
            const extId = depsInstallBtn.getAttribute('data-extension-deps-install');
            if (extId) installDependencies(extId, depsInstallBtn);
            return;
        }

        const resetFilterBtn = event.target.closest('[data-extension-reset-filter]');
        if (resetFilterBtn) {
            activeFilter = 'all';
            renderExtensions(lastExtensions);
            return;
        }

        const toggleBtn = event.target.closest('[data-extension-status-toggle]');
        if (toggleBtn) {
            const extId = toggleBtn.getAttribute('data-extension-status-toggle');
            const statusUrl = toggleBtn.getAttribute('data-status-url');
            if (!extId) return;
            if (expandedStatusIds.has(extId)) {
                expandedStatusIds.delete(extId);
                renderExtensions(lastExtensions);
            } else {
                expandedStatusIds.add(extId);
                renderExtensions(lastExtensions);
                const ext = lastExtensions.find(item => item.id === extId);
                if (ext && ext.enabled && statusUrl) {
                    fetchExtensionStatus(extId, statusUrl);
                }
            }
            return;
        }

        const statusRefreshBtn = event.target.closest('[data-extension-status-refresh]');
        if (statusRefreshBtn) {
            const extId = statusRefreshBtn.getAttribute('data-extension-status-refresh');
            const statusUrl = statusRefreshBtn.getAttribute('data-status-url');
            if (extId && statusUrl) {
                fetchExtensionStatus(extId, statusUrl);
            }
            return;
        }

        const rawToggleBtn = event.target.closest('[data-extension-raw-toggle]');
        if (rawToggleBtn) {
            const extId = rawToggleBtn.getAttribute('data-extension-raw-toggle');
            if (!extId) return;
            if (expandedRawIds.has(extId)) {
                expandedRawIds.delete(extId);
            } else {
                expandedRawIds.add(extId);
            }
            rerenderPanel(extId);
            return;
        }

        const copyBtn = event.target.closest('[data-extension-copy-json]');
        if (copyBtn) {
            const extId = copyBtn.getAttribute('data-extension-copy-json');
            if (extId) copyJson(extId, copyBtn);
            return;
        }

        const actionBtn = event.target.closest('[data-extension-action]');
        if (actionBtn && canControl) {
            const action = actionBtn.getAttribute('data-extension-action');
            const extensionId = actionBtn.getAttribute('data-extension-id');
            if (action && extensionId) {
                runAction(action, extensionId, actionBtn);
            }
        }
    });

    document.addEventListener('visibilitychange', function () {
        if (document.hidden) {
            stopAutoRefresh();
        } else {
            loadExtensions();
            startAutoRefresh();
        }
    });

    loadExtensions();
    startAutoRefresh();

    window.addEventListener('pagehide', stopAutoRefresh);
})();
