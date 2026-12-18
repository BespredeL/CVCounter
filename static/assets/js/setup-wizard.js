/**
 * Computer Vision Counter (CVCounter)
 * Setup wizard
 *
 * Developed by: Aleksandr Kireev
 * Website: https://bespredel.name
 */

(function () {
    'use strict';

    const root = document.getElementById('setup-wizard-root');
    if (!root) return;

    const TOTAL_STEPS = 5;
    const STEP_NAMES = ['Start', 'Goal', 'Software', 'Camera', 'Finish'];
    const RESTART_STEP_KEY = 'cv_setup_wizard_step';
    const MODEL_BLURBS = {
        'yolo11n.pt': 'Setup blurb yolo11n',
        'yolo11s.pt': 'Setup blurb yolo11s',
        'yolo11m.pt': 'Setup blurb yolo11m',
        'yolov8n.pt': 'Setup blurb yolov8n',
        'yolov8s.pt': 'Setup blurb yolov8s',
        'yolov8m.pt': 'Setup blurb yolov8m',
    };

    let step = 1;
    let scenario = root.querySelector('.setup-scenario.is-selected')?.dataset?.scenario || null;
    let engine = (root.dataset.modelType || '').trim();
    let engineTouched = Boolean(engine);
    let pendingBundles = [];
    let installing = false;
    let restartPending = false;
    let installPolling = null;
    let downloadPolling = null;
    let exportPolling = null;
    let catalog = [];
    let lastCriticalCount = 0;
    const isAdmin = root.dataset.isAdmin === 'true';

    if (engine === 'auto') engine = 'own';

    const progress = document.getElementById('setup-wizard-progress');
    const stepLabel = document.getElementById('setup-wizard-step-label');
    const btnPrev = document.getElementById('setup-wizard-prev');
    const btnNext = document.getElementById('setup-wizard-next');
    const btnSkip = document.getElementById('setup-wizard-skip');
    const btnComplete = document.getElementById('setup-wizard-complete');
    const btnCompleteBottom = document.getElementById('setup-wizard-complete-bottom');
    const bundlesBox = document.getElementById('setup-wizard-bundles');
    const preflightBox = document.getElementById('setup-wizard-preflight');
    const modelSelect = document.getElementById('setup-model-select');
    const weightsInput = document.getElementById('setup-weights-path');
    const panel = document.getElementById('setup-install-panel');
    const btnInstall = document.getElementById('setup-install-start');
    const btnCancel = document.getElementById('setup-install-cancel');
    const btnRestart = document.getElementById('setup-install-restart');
    const installBar = document.getElementById('setup-install-bar');
    const installStatus = document.getElementById('setup-install-status');
    const installLog = document.getElementById('setup-install-log');
    const installCount = document.getElementById('setup-install-count');
    const downloadStatus = document.getElementById('setup-model-download-status');
    const btnConvert = document.getElementById('setup-convert-onnx');
    const convertHelp = document.getElementById('setup-convert-help');
    const allowRestart = !(panel && panel.dataset.allowRestart === '0');

    function t(key, params) {
        if (typeof window.trans === 'function') return window.trans(key, params);
        let text = String(key);
        if (params) {
            Object.keys(params).forEach((name) => {
                text = text.replace(`{${name}}`, String(params[name]));
            });
        }
        return text;
    }

    function statusClass(status) {
        if (status === 'ok') return 'setup-check--ok';
        if (status === 'warning') return 'setup-check--warning';
        if (status === 'error') return 'setup-check--error';
        return 'setup-check--info';
    }

    function escapeHtml(value) {
        return String(value || '').replace(/[&<>"']/g, (ch) => ({
            '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
        }[ch]));
    }

    function loadingHtml() {
        return `<div class="text-body-secondary small">${t('Loading')}…</div>`;
    }

    function fileName(value) {
        const parts = String(value || '').split(/[/\\]/);
        return parts[parts.length - 1];
    }

    function checkCard(status, title, details) {
        return `
            <div class="setup-check ${statusClass(status)}">
                <span class="setup-check__mark" aria-hidden="true"></span>
                <div class="min-w-0">
                    <div class="setup-check__title">${escapeHtml(title)}</div>
                    ${details ? `<div class="setup-check__details">${escapeHtml(details)}</div>` : ''}
                </div>
            </div>
        `;
    }

    function renderChecks(container, checks) {
        if (!container) return;
        if (!checks || !checks.length) {
            container.innerHTML = checkCard('info', t('All checks passed'));
            return;
        }
        container.innerHTML = checks.map((c) => checkCard(
            c.status,
            t(c.title || c.status),
            c.details ? t(c.details) : '',
        )).join('');
    }

    function showStep(n) {
        step = Math.max(1, Math.min(TOTAL_STEPS, n));
        root.querySelectorAll('.setup-wizard-step').forEach((el) => {
            el.classList.toggle('d-none', Number(el.dataset.step) !== step);
        });
        root.querySelectorAll('.setup-stepper__item').forEach((el) => {
            const idx = Number(el.dataset.goto);
            el.classList.toggle('is-active', idx === step);
            el.classList.toggle('is-done', idx < step);
            el.setAttribute('aria-selected', idx === step ? 'true' : 'false');
        });
        progress.style.width = `${(step / TOTAL_STEPS) * 100}%`;
        stepLabel.textContent = `${t('Step')} ${step} / ${TOTAL_STEPS} — ${t(STEP_NAMES[step - 1])}`;
        const onFinish = step >= TOTAL_STEPS;
        btnNext.classList.toggle('d-none', onFinish);
        btnNext.textContent = step === 1 ? t('Start setup') : t('Continue');
        if (btnCompleteBottom) btnCompleteBottom.classList.toggle('d-none', !onFinish);
        btnPrev.disabled = installing || step <= 1;
        showInstallPanel();
        if (step === 1) refreshReadiness();
        if (step === 3) {
            ensureEngine();
            applyEngine();
            loadCatalog();
            refreshComponents();
        }
        if (step === 5) refreshComponents();
    }

    async function postJson(url, body) {
        const res = await fetch(url, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(body || {}),
        });
        return res.json();
    }

    function currentWeights() {
        if (engine === 'none') return '';
        return weightsInput?.value?.trim() || '';
    }

    function wizardFields() {
        const weights = currentWeights();
        let modelType = 'auto';
        if (!weights || engine === 'none') modelType = 'none';
        else if (weights.toLowerCase().endsWith('.onnx')) modelType = 'onnx';
        else if (engine === 'ultralytics') modelType = 'ultralytics';
        return {
            video_path: document.getElementById('setup-video-path')?.value?.trim() || '',
            weights_path: weights,
            label: document.getElementById('setup-camera-name')?.value?.trim() || '',
            model_type: modelType,
        };
    }

    function installProbePayload() {
        const fields = wizardFields();
        if (scenario === 'train') {
            return {
                video_path: fields.video_path,
                weights_path: fields.weights_path,
                model_type: 'ultralytics',
                inference_intent: 'train',
                scenario: scenario,
            };
        }
        if (engine === 'none' || (engine === 'own' && !fields.weights_path)) {
            return {
                video_path: fields.video_path,
                weights_path: '',
                model_type: 'none',
                inference_intent: 'collection',
                scenario: scenario,
            };
        }
        if (engine === 'onnx') {
            const weights = fields.weights_path && fields.weights_path.toLowerCase().endsWith('.onnx')
                ? fields.weights_path
                : 'pending.onnx';
            return {
                video_path: fields.video_path,
                weights_path: weights,
                model_type: 'onnx',
                inference_intent: 'inference',
                scenario: scenario,
                prepare_export: !fields.weights_path.toLowerCase().endsWith('.onnx'),
            };
        }
        return {
            video_path: fields.video_path,
            weights_path: fields.weights_path || 'pending.pt',
            model_type: engine === 'ultralytics' ? 'ultralytics' : 'auto',
            inference_intent: 'inference',
            scenario: scenario,
        };
    }

    function finishPayload() {
        const fields = wizardFields();
        if (scenario === 'train') {
            return { ...fields, model_type: 'ultralytics', inference_intent: 'train', scenario: scenario };
        }
        if (!fields.weights_path) {
            return { ...fields, weights_path: '', model_type: 'none', inference_intent: 'collection', scenario: scenario };
        }
        return { ...fields, inference_intent: 'inference', scenario: scenario };
    }

    async function saveWizardFields() {
        try {
            await postJson('/settings/api/onboarding/fields', wizardFields());
        } catch (error) {
            // A lost draft only costs a re-typed path; the wizard keeps working without it.
        }
    }

    function notifyError(message) {
        const errMsg = message || t('Request failed');
        if (typeof window.appAlert === 'function') {
            window.appAlert(errMsg, { title: t('Error'), tone: 'danger' });
        } else if (typeof window.showToast === 'function') {
            window.showToast(errMsg, 'danger');
        }
    }

    async function onboardingAction(action) {
        const body = { action };
        if (action === 'complete') Object.assign(body, wizardFields());
        const busyButtons = action === 'complete' ? [btnComplete, btnCompleteBottom] : [];
        busyButtons.forEach((btn) => {
            if (!btn) return;
            btn.disabled = true;
            btn.textContent = `${t('Loading')}…`;
        });
        if (action === 'skip' && btnSkip) btnSkip.disabled = true;
        try {
            const data = await postJson('/settings/api/onboarding/complete', body);
            if (!data.ok) {
                notifyError(data.error);
                if (btnSkip) btnSkip.disabled = false;
                restoreCompleteButtons();
                return;
            }
            if (action === 'skip' || action === 'complete') window.location.href = '/?stay=1';
        } catch (err) {
            notifyError(err.message);
            if (btnSkip) btnSkip.disabled = false;
            restoreCompleteButtons();
        }
    }

    function restoreCompleteButtons() {
        if (btnComplete) {
            btnComplete.disabled = false;
            btnComplete.textContent = t('Complete setup and go to Dashboard');
        }
        if (btnCompleteBottom) {
            btnCompleteBottom.disabled = false;
            btnCompleteBottom.textContent = t('Complete setup');
        }
    }

    async function refreshReadiness() {
        const box = document.getElementById('setup-wizard-readiness');
        if (!box) return;
        box.innerHTML = loadingHtml();
        const q = scenario ? `?scenario=${encodeURIComponent(scenario)}` : '';
        try {
            const res = await fetch(`/settings/api/onboarding/readiness${q}`);
            const data = await res.json();
            if (!data.ok) {
                box.textContent = data.error || t('Request failed');
                return;
            }
            renderChecks(box, data.system_checks || []);
        } catch (e) {
            box.textContent = t('Request failed');
        }
    }

    function bundleCard(item) {
        const lines = [`<div class="setup-check__details">${escapeHtml(t('Not installed'))}</div>`];
        if (item.description) lines.push(`<div class="setup-check__details">${escapeHtml(t(item.description))}</div>`);
        (item.warnings || []).forEach((warning) => {
            lines.push(`<div class="setup-check__details text-warning">${escapeHtml(t(warning))}</div>`);
        });
        return `
            <div class="setup-check setup-check--warning">
                <span class="setup-check__mark" aria-hidden="true"></span>
                <div class="min-w-0">
                    <div class="setup-check__title d-flex flex-wrap align-items-center gap-2">
                        <span>${escapeHtml(item.name || item.key)}</span>
                        ${item.license ? `<span class="badge bg-body-tertiary border text-body-secondary font-monospace">${escapeHtml(item.license)}</span>` : ''}
                    </div>
                    ${lines.join('')}
                </div>
            </div>
        `;
    }

    function blockedCard(item) {
        const reason = (item.reasons || []).map((text) => t(text)).join('; ') || t('Not available');
        return checkCard('error', `${item.name || item.key} — ${t('Cannot be installed here')}`, reason);
    }

    function renderBundles(bundles) {
        pendingBundles = (bundles.items || []).filter((item) => !item.installed);
        const blocked = bundles.blocked || [];
        if (bundlesBox) {
            bundlesBox.innerHTML = (pendingBundles.length || blocked.length)
                ? [...pendingBundles.map(bundleCard), ...blocked.map(blockedCard)].join('')
                : checkCard('ok', t('Software is ready'), t('All required components installed'));
        }
        showInstallPanel();
    }

    function showInstallPanel() {
        if (!panel) return;
        const onInstallStep = step === 3 || step === 5;
        const visible = isAdmin && (installing || restartPending || (pendingBundles.length > 0 && onInstallStep));
        panel.classList.toggle('d-none', !visible);
        if (btnInstall) btnInstall.disabled = installing || !pendingBundles.length;
        if (btnCancel) btnCancel.disabled = !installing;
        if (installCount) {
            installCount.textContent = pendingBundles.length > 1
                ? t('{count} components to install', { count: pendingBundles.length })
                : '';
        }
    }

    function setInstallStatus(text, failed) {
        if (!installStatus) return;
        installStatus.textContent = text || '';
        installStatus.classList.toggle('text-danger', !!failed);
    }

    function setInstallLog(lines) {
        if (!installLog) return;
        if (!lines || !lines.length) {
            installLog.classList.add('d-none');
            return;
        }
        installLog.classList.remove('d-none');
        installLog.textContent = lines.join('\n');
        installLog.scrollTop = installLog.scrollHeight;
    }

    function setInstallProgress(index, total) {
        if (installBar) installBar.style.width = total ? `${Math.min(100, Math.round((index / total) * 100))}%` : '0%';
    }

    function setInstalling(active) {
        installing = active;
        if (active) {
            restartPending = false;
            if (btnRestart) btnRestart.classList.add('d-none');
        }
        btnPrev.disabled = active || step <= 1;
        btnNext.disabled = active;
        if (btnSkip) btnSkip.disabled = active;
        if (btnComplete) btnComplete.disabled = active;
        root.querySelectorAll('.setup-stepper__item').forEach((el) => {
            el.disabled = active;
        });
        showInstallPanel();
    }

    function pollInstallJob() {
        return new Promise((resolve) => {
            if (installPolling) clearInterval(installPolling);
            installPolling = setInterval(async () => {
                try {
                    const res = await fetch('/settings/api/runtimes/install/status');
                    const data = await res.json();
                    const job = data.job || {};
                    setInstallProgress(Number(job.step_index) || 0, Number(job.step_total) || 0);
                    setInstallLog(job.logs || []);
                    if (job.status && job.status !== 'running' && job.status !== 'idle') {
                        clearInterval(installPolling);
                        installPolling = null;
                        resolve(job);
                    }
                } catch (error) {
                    clearInterval(installPolling);
                    installPolling = null;
                    resolve({ status: 'error', error: error.message });
                }
            }, 1500);
        });
    }

    function finishJob(job) {
        if (job.status === 'success') {
            if (!job.restart_required) {
                setInstallStatus(t('Installation finished'));
                return;
            }
            restartPending = true;
            setInstallStatus(allowRestart
                ? t('The packages were installed into the running environment. Restart the server so the new modules are loaded.')
                : t('Server control via web interface is disabled in configuration. Restart the server manually.'));
            if (allowRestart && btnRestart) btnRestart.classList.remove('d-none');
            return;
        }
        if (job.status === 'cancelled') {
            setInstallStatus(t('Installation cancelled.'), true);
            return;
        }
        setInstallStatus(job.error || t('Installation failed'), true);
    }

    async function installMissing() {
        if (!isAdmin || installing || !pendingBundles.length) return;
        const queue = pendingBundles.slice();
        await saveWizardFields();
        setInstalling(true);
        setInstallProgress(0, 0);
        let restartRequired = false;
        let failed = false;
        for (let index = 0; index < queue.length; index += 1) {
            const item = queue[index];
            setInstallStatus(`${t('Installing {name}', { name: item.name || item.key })} (${index + 1}/${queue.length})`);
            let started;
            try {
                started = await postJson('/settings/api/runtimes/install', { bundle: item.key });
            } catch (error) {
                finishJob({ status: 'error', error: error.message });
                failed = true;
                break;
            }
            if (!started.ok) {
                finishJob({ status: 'error', error: started.error });
                failed = true;
                break;
            }
            const job = await pollInstallJob();
            restartRequired = restartRequired || !!job.restart_required;
            if (job.status !== 'success') {
                finishJob(job);
                failed = true;
                break;
            }
        }
        setInstalling(false);
        if (!failed && restartRequired) finishJob({ status: 'success', restart_required: true });
        await refreshComponents();
    }

    async function resumeRunningJob() {
        if (installing) return;
        let job;
        try {
            const res = await fetch('/settings/api/runtimes/install/status');
            job = (await res.json()).job || {};
        } catch (error) {
            return;
        }
        if (job.status !== 'running') return;
        setInstalling(true);
        setInstallStatus(job.current_step || t('Installation in progress...'));
        setInstallLog(job.logs || []);
        setInstallProgress(Number(job.step_index) || 0, Number(job.step_total) || 0);
        const finished = await pollInstallJob();
        setInstalling(false);
        finishJob(finished);
        await refreshComponents();
    }

    async function refreshComponents() {
        if (installing) return;
        if (bundlesBox && step === 3) bundlesBox.innerHTML = loadingHtml();
        if (preflightBox && step === 5) preflightBox.innerHTML = loadingHtml();
        let bundles = {};
        let readiness = {};
        try {
            const probe = await postJson('/settings/api/onboarding/draft', installProbePayload());
            if (!probe.ok) throw new Error(probe.error || t('Request failed'));
            bundles = (probe.readiness || {}).bundles || {};
            if (step === 5) {
                const finish = await postJson('/settings/api/onboarding/draft', finishPayload());
                if (!finish.ok) throw new Error(finish.error || t('Request failed'));
                readiness = finish.readiness || {};
            }
        } catch (error) {
            if (bundlesBox && step === 3) bundlesBox.textContent = error.message;
            if (preflightBox && step === 5) preflightBox.textContent = error.message;
            return;
        }
        renderBundles(bundles);
        lastCriticalCount = readiness.critical_count || 0;
        if (preflightBox && step === 5) renderChecks(preflightBox, readiness.checks || []);
        const summaryBox = document.getElementById('setup-preflight-summary');
        if (summaryBox && step === 5) {
            summaryBox.innerHTML = lastCriticalCount > 0
                ? `<div class="alert alert-warning mb-0"><strong>${escapeHtml(t('Some items need attention'))}</strong><div class="small">${escapeHtml(t('Setup finish can continue'))}</div></div>`
                : `<div class="alert alert-success mb-0"><strong>${escapeHtml(t('Ready to start!'))}</strong><div class="small">${escapeHtml(t('Setup finish ready detail'))}</div></div>`;
        }
        if (step === 5) updateStep7Summary();
        await resumeRunningJob();
    }

    function setWeights(path) {
        if (weightsInput && path) weightsInput.value = path;
        const selectedName = fileName(path);
        root.querySelectorAll('[data-model-name]').forEach((card) => {
            card.classList.toggle('is-selected', card.dataset.modelName === selectedName);
        });
        updateConvertVisibility();
    }

    function modelCard(model) {
        const selected = fileName(currentWeights()) === model.name;
        const action = model.installed ? t('Use this model') : t('Download');
        const size = model.size_mb ? ` · ${model.size_mb} MB` : '';
        return `
            <div class="setup-download${selected ? ' is-selected' : ''}" data-model-name="${escapeHtml(model.name)}">
                <div class="min-w-0">
                    <div class="fw-semibold d-flex flex-wrap align-items-center gap-2">
                        <span>${escapeHtml(model.display_name || model.name)}</span>
                        ${model.recommended ? `<span class="badge text-bg-primary">${escapeHtml(t('Recommended'))}</span>` : ''}
                        ${model.installed ? `<span class="badge text-bg-success">${escapeHtml(t('Downloaded'))}</span>` : ''}
                    </div>
                    <div class="small text-body-secondary">${escapeHtml(t(MODEL_BLURBS[model.name] || model.name))}${escapeHtml(size)}</div>
                </div>
                <button type="button" class="btn btn-sm ${model.installed ? 'btn-outline-primary' : 'btn-primary'} flex-shrink-0" data-download="${escapeHtml(model.name)}">${escapeHtml(action)}</button>
            </div>
        `;
    }

    function renderCatalog() {
        const primary = document.getElementById('setup-model-primary');
        const extra = document.getElementById('setup-model-extra');
        const more = document.getElementById('setup-model-more');
        if (!primary) return;
        const recommended = catalog.find((model) => model.recommended) || catalog[0];
        const rest = catalog.filter((model) => model !== recommended);
        primary.innerHTML = recommended ? modelCard(recommended) : `<div class="small text-body-secondary">${escapeHtml(t('Request failed'))}</div>`;
        if (extra) extra.innerHTML = rest.map(modelCard).join('');
        if (more) more.classList.toggle('d-none', !rest.length);
    }

    async function loadCatalog() {
        try {
            const res = await fetch('/settings/api/onboarding/models');
            const data = await res.json();
            catalog = data.ok ? (data.models || []) : [];
        } catch (error) {
            catalog = [];
        }
        renderCatalog();
        const active = downloadStatus?.dataset?.model;
        if (active) pollDownload(active);
    }

    function setDownloadStatus(text, failed) {
        if (!downloadStatus) return;
        downloadStatus.textContent = text || '';
        downloadStatus.classList.toggle('text-danger', !!failed);
    }

    function pollDownload(modelName) {
        if (downloadPolling) clearInterval(downloadPolling);
        downloadStatus.dataset.model = modelName;
        downloadPolling = setInterval(async () => {
            try {
                const res = await fetch(`/settings/api/onboarding/models/download/status?model=${encodeURIComponent(modelName)}`);
                const data = await res.json();
                if (data.status === 'running') {
                    setDownloadStatus(t('Downloading {name}', { name: modelName }) + (data.percent ? ` — ${data.percent}%` : ''));
                    return;
                }
                clearInterval(downloadPolling);
                downloadPolling = null;
                delete downloadStatus.dataset.model;
                if (data.status === 'done' && data.path) {
                    setWeights(data.path);
                    setDownloadStatus(t('Downloaded'));
                    await loadCatalog();
                    await refreshComponents();
                    return;
                }
                if (data.status === 'error') {
                    setDownloadStatus(`${t('Download failed')}${data.message ? `: ${data.message}` : ''}`, true);
                }
            } catch (error) {
                clearInterval(downloadPolling);
                downloadPolling = null;
                setDownloadStatus(t('Download failed'), true);
            }
        }, 1000);
    }

    async function downloadModel(modelName) {
        const known = catalog.find((model) => model.name === modelName);
        if (known && known.installed && known.path) {
            setWeights(known.path);
            setDownloadStatus(t('Downloaded'));
            return;
        }
        setDownloadStatus(t('Downloading {name}', { name: modelName }));
        let started;
        try {
            started = await postJson('/settings/api/onboarding/models/download', { model: modelName });
        } catch (error) {
            setDownloadStatus(t('Download failed'), true);
            return;
        }
        if (!started.ok) {
            setDownloadStatus(started.error || t('Download failed'), true);
            return;
        }
        if (started.status === 'done' && started.path) {
            setWeights(started.path);
            setDownloadStatus(t('Downloaded'));
            await loadCatalog();
            return;
        }
        pollDownload(modelName);
    }

    function updateConvertVisibility() {
        const show = engine === 'onnx';
        const weights = currentWeights().toLowerCase();
        const needsConvert = show && weights.endsWith('.pt');
        if (btnConvert) btnConvert.classList.toggle('d-none', !needsConvert);
        if (convertHelp) convertHelp.classList.toggle('d-none', !show);
        if (show && weights.endsWith('.onnx') && downloadStatus) setDownloadStatus(t('ONNX file is ready'));
    }

    function pollExport() {
        if (exportPolling) clearInterval(exportPolling);
        exportPolling = setInterval(async () => {
            try {
                const res = await fetch('/settings/api/models/export/status');
                const data = await res.json();
                const job = data.export || {};
                if (job.status === 'running') {
                    setDownloadStatus(t('Converting to ONNX…'));
                    return;
                }
                clearInterval(exportPolling);
                exportPolling = null;
                if (btnConvert) btnConvert.disabled = false;
                if (job.status === 'completed' && job.result_path) {
                    setWeights(job.result_path);
                    setDownloadStatus(t('ONNX file is ready'));
                    await refreshComponents();
                    return;
                }
                setDownloadStatus(job.error || t('Download failed'), true);
            } catch (error) {
                clearInterval(exportPolling);
                exportPolling = null;
                if (btnConvert) btnConvert.disabled = false;
                setDownloadStatus(t('Download failed'), true);
            }
        }, 1500);
    }

    async function convertToOnnx() {
        const weights = currentWeights();
        if (!weights || !btnConvert) return;
        btnConvert.disabled = true;
        setDownloadStatus(t('Converting to ONNX…'));
        let started;
        try {
            started = await postJson('/settings/api/models/export', { weights, format: 'onnx' });
        } catch (error) {
            btnConvert.disabled = false;
            setDownloadStatus(t('Download failed'), true);
            return;
        }
        if (!started.ok) {
            btnConvert.disabled = false;
            setDownloadStatus(started.error || t('Setup convert needs software'), true);
            return;
        }
        pollExport();
    }

    function ensureEngine() {
        if (engine) return;
        if (scenario === 'count_objects' || scenario === 'train') engine = 'ultralytics';
        else if (scenario) engine = 'none';
    }

    function applyEngine() {
        ensureEngine();
        root.querySelectorAll('[data-engine]').forEach((btn) => {
            btn.classList.toggle('is-selected', btn.dataset.engine === engine);
        });
        const showModels = engine === 'ultralytics' || engine === 'onnx' || scenario === 'train';
        document.getElementById('setup-yolo-block')?.classList.toggle('d-none', !showModels);
        document.getElementById('setup-own-model')?.classList.toggle('d-none', engine !== 'own');
        document.getElementById('setup-none-note')?.classList.toggle('d-none', engine !== 'none');
        const help = document.getElementById('setup-software-help');
        if (help) {
            if (scenario === 'train') help.textContent = t('Setup train software help');
            else if (engine === 'onnx') help.textContent = t('Setup onnx software help');
            else if (engine === 'none') help.textContent = t('Setup none software help');
            else if (engine === 'own') help.textContent = t('Setup own software help');
            else help.textContent = t('Setup yolo software help');
        }
        updateConvertVisibility();
    }

    function updateStep7Summary() {
        const fields = wizardFields();
        const scenarioNames = {
            count_objects: 'Count objects with a model',
            test_camera: 'Test camera / video',
            collect_dataset: 'Collect dataset images',
            train: 'Train a model',
            explore: 'Explore the app',
        };
        const scenarioEl = document.getElementById('summary-scenario');
        const cameraEl = document.getElementById('summary-camera-name');
        const videoEl = document.getElementById('summary-video-path');
        const modelEl = document.getElementById('summary-model');
        const readinessEl = document.getElementById('summary-readiness');
        if (scenarioEl) scenarioEl.textContent = scenario ? t(scenarioNames[scenario] || scenario) : t('Not specified');
        if (cameraEl) cameraEl.textContent = fields.label || t('Not specified');
        if (videoEl) videoEl.textContent = fields.video_path || t('Not configured (can be configured later)');
        if (modelEl) {
            modelEl.textContent = fields.weights_path || t('Without model (data collection mode)');
        }
        if (readinessEl) {
            readinessEl.innerHTML = lastCriticalCount === 0
                ? `<span class="badge bg-success-subtle text-success border border-success-subtle px-2 py-1">${escapeHtml(t('Ready to start!'))}</span>`
                : `<span class="badge bg-warning-subtle text-warning-emphasis border border-warning-subtle px-2 py-1">${escapeHtml(t('Some items need attention'))}</span>`;
        }
    }

    root.querySelectorAll('[data-scenario]').forEach((btn) => {
        btn.addEventListener('click', async () => {
            scenario = btn.dataset.scenario;
            root.querySelectorAll('[data-scenario]').forEach((item) => item.classList.remove('is-selected'));
            btn.classList.add('is-selected');
            if (!engineTouched) {
                engine = (scenario === 'count_objects' || scenario === 'train') ? 'ultralytics' : 'none';
            }
            await postJson('/settings/api/onboarding/scenario', { scenario_id: scenario });
        });
    });

    root.querySelectorAll('[data-engine]').forEach((btn) => {
        btn.addEventListener('click', async () => {
            engine = btn.dataset.engine;
            engineTouched = true;
            applyEngine();
            await saveWizardFields();
            await refreshComponents();
        });
    });

    document.getElementById('setup-model-primary')?.addEventListener('click', (event) => {
        const button = event.target.closest('[data-download]');
        if (button) downloadModel(button.dataset.download);
    });
    document.getElementById('setup-model-extra')?.addEventListener('click', (event) => {
        const button = event.target.closest('[data-download]');
        if (button) downloadModel(button.dataset.download);
    });
    document.getElementById('setup-model-more')?.addEventListener('click', () => {
        document.getElementById('setup-model-extra')?.classList.toggle('d-none');
    });
    btnConvert?.addEventListener('click', convertToOnnx);

    modelSelect?.addEventListener('change', () => {
        if (modelSelect.value) setWeights(modelSelect.value);
    });
    weightsInput?.addEventListener('input', () => {
        updateConvertVisibility();
    });

    document.getElementById('setup-source-chips')?.addEventListener('click', (event) => {
        const chip = event.target.closest('[data-fill]');
        if (!chip) return;
        const input = document.getElementById('setup-video-path');
        if (input) {
            input.value = chip.dataset.fill;
            input.focus();
        }
    });

    root.querySelectorAll('.setup-stepper__item').forEach((btn) => {
        btn.addEventListener('click', () => showStep(Number(btn.dataset.goto)));
    });

    document.getElementById('setup-wizard-refresh-readiness')?.addEventListener('click', refreshReadiness);
    document.getElementById('setup-wizard-refresh-bundles')?.addEventListener('click', refreshComponents);
    btnPrev?.addEventListener('click', () => showStep(step - 1));
    btnNext?.addEventListener('click', async () => {
        if (step === 2 && !scenario) {
            notifyError(t('Choose what you want to do first'));
            return;
        }
        await saveWizardFields();
        showStep(step + 1);
    });
    btnSkip?.addEventListener('click', () => onboardingAction('skip'));
    btnComplete?.addEventListener('click', () => onboardingAction('complete'));
    btnCompleteBottom?.addEventListener('click', () => onboardingAction('complete'));
    btnInstall?.addEventListener('click', installMissing);
    btnCancel?.addEventListener('click', async () => {
        btnCancel.disabled = true;
        setInstallStatus(t('Cancelling...'));
        try {
            await postJson('/settings/api/runtimes/install/cancel', {});
        } catch (error) {
            btnCancel.disabled = false;
            setInstallStatus(error.message || t('Request failed'), true);
        }
    });
    btnRestart?.addEventListener('click', async () => {
        btnRestart.disabled = true;
        await saveWizardFields();
        try {
            const res = await fetch('/settings/api/restart', { method: 'POST' });
            const data = await res.json();
            if (!data.ok) {
                btnRestart.disabled = false;
                setInstallStatus(data.error || t('Request failed'), true);
                return;
            }
            window.localStorage.setItem(RESTART_STEP_KEY, String(step));
            setInstallStatus(t('Restarting server...'));
            setTimeout(() => window.location.reload(), 6000);
        } catch (error) {
            btnRestart.disabled = false;
            setInstallStatus(error.message || t('Request failed'), true);
        }
    });

    function restoredStep() {
        let saved = null;
        try {
            saved = window.localStorage.getItem(RESTART_STEP_KEY);
            if (saved !== null) window.localStorage.removeItem(RESTART_STEP_KEY);
        } catch (error) {
            return 1;
        }
        const value = Number(saved);
        if (value >= 6) return 3;
        return value > 1 && value <= TOTAL_STEPS ? value : 1;
    }

    showStep(restoredStep());
})();
