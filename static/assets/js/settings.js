/**
 * Computer Vision Counter (CVCounter)
 * Settings Page Scripts (Navigation, Password Toggle, Model Export & Optimizations).
 *
 * Developed by: Aleksandr Kireev
 * Website: https://bespredel.name
 */

(function () {
    'use strict';

    const t = (key, params) => (typeof window.trans === 'function' ? window.trans(key, params) : key);

    const endpoints = Object.assign({
        modelClasses: '/settings/api/model_classes',
        modelsList: '/settings/api/models/list',
        runtimesStatus: '/settings/api/runtimes/status',
        modelExportCapabilities: '/settings/api/models/export/capabilities',
        modelsExport: '/settings/api/models/export',
        modelsExportStatus: '/settings/api/models/export/status'
    }, window.SETTINGS_ENDPOINTS || {});

    // Escape HTML helper
    function escapeHtml(str) {
        if (str === null || str === undefined) return '';
        return String(str)
            .replace(/&/g, '&amp;')
            .replace(/</g, '&lt;')
            .replace(/>/g, '&gt;')
            .replace(/"/g, '&quot;')
            .replace(/'/g, '&#039;');
    }

    // Fast MD5 implementation for client-side camera ID generation
    function md5(string) {
        function rotateLeft(lValue, iShiftBits) {
            return (lValue << iShiftBits) | (lValue >>> (32 - iShiftBits));
        }
        function addUnsigned(lX, lY) {
            var lX4 = lX & 0x40000000;
            var lY4 = lY & 0x40000000;
            var lX8 = lX & 0x80000000;
            var lY8 = lY & 0x80000000;
            var lResult = (lX & 0x3fffffff) + (lY & 0x3fffffff);
            if (lX4 & lY4) return lResult ^ 0x80000000 ^ lX8 ^ lY8;
            if (lX4 | lY4) {
                if (lResult & 0x40000000) return lResult ^ 0xc0000000 ^ lX8 ^ lY8;
                return lResult ^ 0x40000000 ^ lX8 ^ lY8;
            }
            return lResult ^ lX8 ^ lY8;
        }
        function F(x, y, z) { return (x & y) | ((~x) & z); }
        function G(x, y, z) { return (x & z) | (y & (~z)); }
        function H(x, y, z) { return x ^ y ^ z; }
        function I(x, y, z) { return y ^ (x | (~z)); }
        function FF(a, b, c, d, x, s, ac) {
            a = addUnsigned(a, addUnsigned(addUnsigned(F(b, c, d), x), ac));
            return addUnsigned(rotateLeft(a, s), b);
        }
        function GG(a, b, c, d, x, s, ac) {
            a = addUnsigned(a, addUnsigned(addUnsigned(G(b, c, d), x), ac));
            return addUnsigned(rotateLeft(a, s), b);
        }
        function HH(a, b, c, d, x, s, ac) {
            a = addUnsigned(a, addUnsigned(addUnsigned(H(b, c, d), x), ac));
            return addUnsigned(rotateLeft(a, s), b);
        }
        function II(a, b, c, d, x, s, ac) {
            a = addUnsigned(a, addUnsigned(addUnsigned(I(b, c, d), x), ac));
            return addUnsigned(rotateLeft(a, s), b);
        }
        function convertToWordArray(string) {
            var lWordCount;
            var lMessageLength = string.length;
            var lNumberOfWords_temp1 = lMessageLength + 8;
            var lNumberOfWords_temp2 = (lNumberOfWords_temp1 - (lNumberOfWords_temp1 % 64)) / 64;
            var lNumberOfWords = (lNumberOfWords_temp2 + 1) * 16;
            var lWordArray = Array(lNumberOfWords - 1);
            var lBytePosition = 0;
            var lByteCount = 0;
            while (lByteCount < lMessageLength) {
                lWordCount = (lByteCount - (lByteCount % 4)) / 4;
                lBytePosition = (lByteCount % 4) * 8;
                lWordArray[lWordCount] = (lWordArray[lWordCount] | (string.charCodeAt(lByteCount) << lBytePosition));
                lByteCount++;
            }
            lWordCount = (lByteCount - (lByteCount % 4)) / 4;
            lBytePosition = (lByteCount % 4) * 8;
            lWordArray[lWordCount] = lWordArray[lWordCount] | (0x80 << lBytePosition);
            lWordArray[lNumberOfWords - 2] = lMessageLength << 3;
            lWordArray[lNumberOfWords - 1] = lMessageLength >>> 29;
            return lWordArray;
        }
        function wordToHex(lValue) {
            var WordToHexValue = '', WordToHexValue_temp = '', lByte, lCount;
            for (lCount = 0; lCount <= 3; lCount++) {
                lByte = (lValue >>> (lCount * 8)) & 255;
                WordToHexValue_temp = '0' + lByte.toString(16);
                WordToHexValue = WordToHexValue + WordToHexValue_temp.substr(WordToHexValue_temp.length - 2, 2);
            }
            return WordToHexValue;
        }
        function utf8Encode(string) {
            string = (string || '').replace(/\r\n/g, '\n');
            var utftext = '';
            for (var n = 0; n < string.length; n++) {
                var c = string.charCodeAt(n);
                if (c < 128) {
                    utftext += String.fromCharCode(c);
                } else if (c > 127 && c < 2048) {
                    utftext += String.fromCharCode((c >> 6) | 192);
                    utftext += String.fromCharCode((c & 63) | 128);
                } else {
                    utftext += String.fromCharCode((c >> 12) | 224);
                    utftext += String.fromCharCode(((c >> 6) & 63) | 128);
                    utftext += String.fromCharCode((c & 63) | 128);
                }
            }
            return utftext;
        }
        var x = convertToWordArray(utf8Encode(string));
        var k, AA, BB, CC, DD, a, b, c, d;
        var S11 = 7, S12 = 12, S13 = 17, S14 = 22;
        var S21 = 5, S22 = 9, S23 = 14, S24 = 20;
        var S31 = 4, S32 = 11, S33 = 16, S34 = 23;
        var S41 = 6, S42 = 10, S43 = 15, S44 = 21;
        a = 0x67452301; b = 0xefcdab89; c = 0x98badcfe; d = 0x10325476;
        for (k = 0; k < x.length; k += 16) {
            AA = a; BB = b; CC = c; DD = d;
            a = FF(a, b, c, d, x[k + 0], S11, 0xd76aa478);
            d = FF(d, a, b, c, x[k + 1], S12, 0xe8c7b756);
            c = FF(c, d, a, b, x[k + 2], S13, 0x242070db);
            b = FF(b, c, d, a, x[k + 3], S14, 0xc1bdceee);
            a = FF(a, b, c, d, x[k + 4], S11, 0xf57c0faf);
            d = FF(d, a, b, c, x[k + 5], S12, 0x4787c62a);
            c = FF(c, d, a, b, x[k + 6], S13, 0xa8304613);
            b = FF(b, c, d, a, x[k + 7], S14, 0xfd469501);
            a = FF(a, b, c, d, x[k + 8], S11, 0x698098d8);
            d = FF(d, a, b, c, x[k + 9], S12, 0x8b44f7af);
            c = FF(c, d, a, b, x[k + 10], S13, 0xffff5bb1);
            b = FF(b, c, d, a, x[k + 11], S14, 0x895cd7be);
            a = FF(a, b, c, d, x[k + 12], S11, 0x6b901122);
            d = FF(d, a, b, c, x[k + 13], S12, 0xfd987193);
            c = FF(c, d, a, b, x[k + 14], S13, 0xa679438e);
            b = FF(b, c, d, a, x[k + 15], S14, 0x49b40821);
            a = GG(a, b, c, d, x[k + 1], S21, 0xf61e2562);
            d = GG(d, a, b, c, x[k + 6], S22, 0xc040b340);
            c = GG(c, d, a, b, x[k + 11], S23, 0x265e5a51);
            b = GG(b, c, d, a, x[k + 0], S24, 0xe9b6c7aa);
            a = GG(a, b, c, d, x[k + 5], S21, 0xd62f105d);
            d = GG(d, a, b, c, x[k + 10], S22, 0x2441453);
            c = GG(c, d, a, b, x[k + 15], S23, 0xd8a1e681);
            b = GG(b, c, d, a, x[k + 4], S24, 0xe7d3fbc8);
            a = GG(a, b, c, d, x[k + 9], S21, 0x21e1cde6);
            d = GG(d, a, b, c, x[k + 14], S22, 0xc33707d6);
            c = GG(c, d, a, b, x[k + 3], S23, 0xf4d50d87);
            b = GG(b, c, d, a, x[k + 8], S24, 0x455a14ed);
            a = GG(a, b, c, d, x[k + 13], S21, 0xa9e3e905);
            d = GG(d, a, b, c, x[k + 2], S22, 0xfcefa3f8);
            c = GG(c, d, a, b, x[k + 7], S23, 0x676f02d9);
            b = GG(b, c, d, a, x[k + 12], S24, 0x8d2a4c8a);
            a = HH(a, b, c, d, x[k + 5], S31, 0xfffa3942);
            d = HH(d, a, b, c, x[k + 8], S32, 0x8771f681);
            c = HH(c, d, a, b, x[k + 11], S33, 0x6d9d6122);
            b = HH(b, c, d, a, x[k + 14], S34, 0xfde5380c);
            a = HH(a, b, c, d, x[k + 1], S31, 0xa4beea44);
            d = HH(d, a, b, c, x[k + 4], S32, 0x4bdecfa9);
            c = HH(c, d, a, b, x[k + 7], S33, 0xf6bb4b60);
            b = HH(b, c, d, a, x[k + 10], S34, 0xbebfbc70);
            a = HH(a, b, c, d, x[k + 13], S31, 0x289b7ec6);
            d = HH(d, a, b, c, x[k + 0], S32, 0xeaa127fa);
            c = HH(c, d, a, b, x[k + 3], S33, 0xd4ef3085);
            b = HH(b, c, d, a, x[k + 6], S34, 0x4881d05);
            a = HH(a, b, c, d, x[k + 9], S31, 0xd9d4d039);
            d = HH(d, a, b, c, x[k + 12], S32, 0xe6db99e5);
            c = HH(c, d, a, b, x[k + 15], S33, 0x1fa27cf8);
            b = HH(b, c, d, a, x[k + 2], S34, 0xc4ac5665);
            a = II(a, b, c, d, x[k + 0], S41, 0xf4292244);
            d = II(d, a, b, c, x[k + 7], S42, 0x432aff97);
            c = II(c, d, a, b, x[k + 14], S43, 0xab9423a7);
            b = II(b, c, d, a, x[k + 5], S44, 0xfc93a039);
            a = II(a, b, c, d, x[k + 12], S41, 0x655b59c3);
            d = II(d, a, b, c, x[k + 3], S42, 0x8f0ccc92);
            c = II(c, d, a, b, x[k + 10], S43, 0xffeff47d);
            b = II(b, c, d, a, x[k + 1], S44, 0x85845dd1);
            a = II(a, b, c, d, x[k + 8], S41, 0x6fa87e4f);
            d = II(d, a, b, c, x[k + 15], S42, 0xfe2ce6e0);
            c = II(c, d, a, b, x[k + 6], S43, 0xa3014314);
            b = II(b, c, d, a, x[k + 13], S44, 0x4e0811a1);
            a = II(a, b, c, d, x[k + 4], S41, 0xf7537e82);
            d = II(d, a, b, c, x[k + 11], S42, 0xbd3af235);
            c = II(c, d, a, b, x[k + 2], S43, 0x2ad7d2bb);
            b = II(b, c, d, a, x[k + 9], S44, 0xeb86d391);
            a = addUnsigned(a, AA);
            b = addUnsigned(b, BB);
            c = addUnsigned(c, CC);
            d = addUnsigned(d, DD);
        }
        return (wordToHex(a) + wordToHex(b) + wordToHex(c) + wordToHex(d)).toLowerCase();
    }

    function initSettings() {
        var tabButtons = document.querySelectorAll('#pills-tab button[data-bs-toggle="pill"]');
        var activeTabInput = document.getElementById('settings-active-tab');
        var toolbarTitle = document.getElementById('settings-toolbar-section-title');
        var toolbarIcon = document.getElementById('settings-toolbar-section-icon');
        var searchInput = document.getElementById('settings-search-input');

        function syncActiveTabUI(btn) {
            if (!btn) return;
            var key = btn.dataset.sectionKey;
            if (activeTabInput && key) {
                activeTabInput.value = key;
            }
            var textSpan = btn.querySelector('.text-truncate');
            var iconSpan = btn.querySelector('.settings-nav-icon');
            if (toolbarTitle && textSpan) {
                toolbarTitle.textContent = textSpan.textContent.trim();
            }
            if (toolbarIcon && iconSpan) {
                toolbarIcon.innerHTML = iconSpan.innerHTML;
            }
        }

        tabButtons.forEach(function (btn) {
            btn.addEventListener('shown.bs.tab', function (e) {
                var target = e.target;
                var key = target.dataset.sectionKey;
                syncActiveTabUI(target);
                try {
                    target.scrollIntoView({ behavior: 'smooth', block: 'nearest', inline: 'center' });
                } catch (scrollErr) {}
                if (key) {
                    try {
                        history.replaceState(null, '', '#pills-' + key);
                    } catch (err) {
                    }
                }
            });
        });

        // Restore active tab from hash
        var hash = window.location.hash;
        if (hash) {
            var cleanHash = hash.replace(/^#/, '');
            var matchBtn = document.getElementById(cleanHash + '-tab') ||
                document.querySelector('#pills-tab button[data-section-key="' + cleanHash.replace(/^pills-/, '') + '"]');
            if (matchBtn) {
                var tabInst = bootstrap.Tab.getOrCreateInstance(matchBtn);
                tabInst.show();
                syncActiveTabUI(matchBtn);
                try {
                    matchBtn.scrollIntoView({ behavior: 'auto', block: 'nearest', inline: 'center' });
                } catch (scrollErr) {}
            }
        } else {
            var firstActive = document.querySelector('#pills-tab button.active');
            if (firstActive) syncActiveTabUI(firstActive);
        }

        // Password visibility toggle handler
        document.addEventListener('click', function (e) {
            var toggleBtn = e.target.closest('.cv-password-toggle');
            if (!toggleBtn) return;
            e.preventDefault();
            var group = toggleBtn.closest('.input-group');
            if (!group) return;
            var input = group.querySelector('.cv-password-input') || group.querySelector('input');
            if (!input) return;
            var isPass = input.type === 'password';
            input.type = isPass ? 'text' : 'password';
            toggleBtn.setAttribute('title', isPass ? t('Hide password') : t('Show password'));
            toggleBtn.innerHTML = isPass ?
                '<svg xmlns="http://www.w3.org/2000/svg" width="15" height="15" fill="currentColor" class="bi bi-eye-slash" viewBox="0 0 16 16"><path d="M13.359 11.238C15.06 9.72 16 8 16 8s-3-5.5-8-5.5a7 7 0 0 0-2.79.588l.77.771A6 6 0 0 1 8 3.5c2.12 0 3.879 1.168 5.168 2.457A13 13 0 0 1 14.828 8q-.086.13-.195.288c-.335.48-.83 1.12-1.465 1.755q-.247.248-.506.476z"/><path d="M11.297 9.176a3.5 3.5 0 0 0-4.474-4.474l.823.823a2.5 2.5 0 0 1 2.829 2.829zm-2.943 1.299.822.822a3.5 3.5 0 0 1-4.474-4.474l.823.823a2.5 2.5 0 0 0 2.829 2.829"/><path d="M3.35 5.47q-.27.24-.518.487A13 13 0 0 0 1.172 8l.195.288c.335.48.83 1.12 1.465 1.755C4.121 11.332 5.881 12.5 8 12.5c.716 0 1.39-.133 2.02-.36l.77.772A7 7 0 0 1 8 13.5C3 13.5 0 8 0 8s.939-1.721 2.641-3.238l.71.708zm10.296 8.884-12-12 .708-.708 12 12z"/></svg>' :
                '<svg xmlns="http://www.w3.org/2000/svg" width="15" height="15" fill="currentColor" class="bi bi-eye" viewBox="0 0 16 16"><path d="M16 8s-3-5.5-8-5.5S0 8 0 8s3 5.5 8 5.5S16 8 16 8M1.173 8a13 13 0 0 1 1.66-2.043C4.12 4.668 5.88 3.5 8 3.5s3.879 1.168 5.168 2.457A13 13 0 0 1 14.828 8q-.086.13-.195.288c-.335.48-8.3 1.12-1.465 1.755C11.879 11.332 10.119 12.5 8 12.5s-3.879-1.168-5.168-2.457A13 13 0 0 1 1.172 8z"/><path d="M8 5.5a2.5 2.5 0 1 0 0 5 2.5 2.5 0 0 0 0-5M4.5 8a3.5 3.5 0 1 1 7 0 3.5 3.5 0 0 1-7 0"/></svg>';
        });

        // Live rate percentage badges
        document.addEventListener('input', function (e) {
            if (e.target.classList.contains('cv-rate-input')) {
                var group = e.target.closest('.cv-input-group');
                if (!group) return;
                var badge = group.querySelector('.cv-rate-badge');
                if (badge) {
                    var val = parseFloat(e.target.value);
                    if (!isNaN(val)) {
                        badge.textContent = Math.round(val * 100) + '%';
                    }
                }
            }
        });

        // Camera collapse & expand all
        var btnCollapseAll = document.getElementById('btn-collapse-all-cameras');
        var btnExpandAll = document.getElementById('btn-expand-all-cameras');
        if (btnCollapseAll) {
            btnCollapseAll.addEventListener('click', function () {
                document.querySelectorAll('#pills-detections .cv-camera-card__collapse').forEach(function (el) {
                    bootstrap.Collapse.getOrCreateInstance(el, {toggle: false}).hide();
                });
            });
        }
        if (btnExpandAll) {
            btnExpandAll.addEventListener('click', function () {
                document.querySelectorAll('#pills-detections .cv-camera-card__collapse').forEach(function (el) {
                    bootstrap.Collapse.getOrCreateInstance(el, {toggle: false}).show();
                });
            });
        }

        // Camera card header click to expand/collapse (ignoring action buttons/links)
        document.addEventListener('click', function (e) {
            var header = e.target.closest('.cv-camera-card__header');
            if (!header) return;
            // Ignore clicks on buttons, links, inputs, badges with actions
            if (e.target.closest('button, a, input, select, textarea, label')) return;

            var targetSelector = header.getAttribute('data-bs-target');
            var collapseEl = targetSelector ? document.querySelector(targetSelector) : null;
            if (collapseEl && window.bootstrap && window.bootstrap.Collapse) {
                var bsCollapse = window.bootstrap.Collapse.getOrCreateInstance(collapseEl);
                bsCollapse.toggle();
            }
        });

        // Sync aria-expanded and .collapsed state on camera card header
        document.addEventListener('show.bs.collapse', function (e) {
            if (e.target.classList.contains('cv-camera-card__collapse')) {
                var card = e.target.closest('.cv-camera-card');
                var header = card ? card.querySelector('.cv-camera-card__header') : null;
                if (header) {
                    header.setAttribute('aria-expanded', 'true');
                    header.classList.remove('collapsed');
                }
            }
        });
        document.addEventListener('hide.bs.collapse', function (e) {
            if (e.target.classList.contains('cv-camera-card__collapse')) {
                var card = e.target.closest('.cv-camera-card');
                var header = card ? card.querySelector('.cv-camera-card__header') : null;
                if (header) {
                    header.setAttribute('aria-expanded', 'false');
                    header.classList.add('collapsed');
                }
            }
        });

        // Extension hub: collapsible extension cards and runtime start/stop controls
        var extensionStatusMeta = {
            running: { label: 'Running', badge: 'bg-success-subtle text-success-emphasis border-success-subtle' },
            stopped: { label: 'Stopped', badge: 'bg-secondary-subtle text-secondary-emphasis border-secondary-subtle' },
            disabled: { label: 'Disabled', badge: 'bg-secondary-subtle text-secondary-emphasis border-secondary-subtle' },
            discovered: { label: 'Discovered', badge: 'bg-info-subtle text-info-emphasis border-info-subtle' },
            starting: { label: 'Starting', badge: 'bg-warning-subtle text-warning-emphasis border-warning-subtle' },
            stopping: { label: 'Stopping', badge: 'bg-warning-subtle text-warning-emphasis border-warning-subtle' },
            failed: { label: 'Failed', badge: 'bg-danger-subtle text-danger-emphasis border-danger-subtle' }
        };
        var extensionControlIcons = {
            start: '<svg xmlns="http://www.w3.org/2000/svg" width="13" height="13" fill="currentColor" viewBox="0 0 16 16" aria-hidden="true"><path d="m11.596 8.697-6.363 3.692c-.54.313-1.233-.066-1.233-.697V4.308c0-.63.692-1.01 1.233-.696l6.363 3.692a.802.802 0 0 1 0 1.393"/></svg>',
            stop: '<svg xmlns="http://www.w3.org/2000/svg" width="13" height="13" fill="currentColor" viewBox="0 0 16 16" aria-hidden="true"><path d="M8 15A7 7 0 1 1 8 1a7 7 0 0 1 0 14m0 1A8 8 0 1 0 8 0a8 8 0 0 0 0 16"/><path d="M5 6.5A1.5 1.5 0 0 1 6.5 5h3A1.5 1.5 0 0 1 11 6.5v3A1.5 1.5 0 0 1 9.5 11h-3A1.5 1.5 0 0 1 5 9.5z"/></svg>'
        };
        var extensionRefreshTimers = {};

        function extensionStatusInfo(status) {
            return extensionStatusMeta[status] || extensionStatusMeta.discovered;
        }

        function syncExtensionCollapseState(collapseEl, expanded) {
            var card = collapseEl.closest('.cv-extension-hub-card');
            if (!card) return;
            var header = card.querySelector('.cv-extension-hub-card__header');
            var toggle = card.querySelector('[data-extension-collapse-toggle]');
            if (header) {
                header.setAttribute('aria-expanded', expanded ? 'true' : 'false');
                header.classList.toggle('collapsed', !expanded);
            }
            if (toggle) {
                toggle.setAttribute('aria-expanded', expanded ? 'true' : 'false');
            }
        }

        function toggleExtensionCollapse(header) {
            var targetSelector = header.getAttribute('data-bs-target');
            var collapseEl = targetSelector ? document.querySelector(targetSelector) : null;
            if (collapseEl && window.bootstrap && window.bootstrap.Collapse) {
                window.bootstrap.Collapse.getOrCreateInstance(collapseEl, { toggle: false }).toggle();
            }
        }

        document.addEventListener('click', function (e) {
            var toggleBtn = e.target.closest('[data-extension-collapse-toggle]');
            if (toggleBtn) {
                var card = toggleBtn.closest('.cv-extension-hub-card');
                var header = card ? card.querySelector('.cv-extension-hub-card__header') : null;
                if (header) toggleExtensionCollapse(header);
                return;
            }
            var extHeader = e.target.closest('.cv-extension-hub-card__header');
            if (!extHeader) return;
            if (e.target.closest('button, a, input, select, textarea, label')) return;
            toggleExtensionCollapse(extHeader);
        });

        document.addEventListener('show.bs.collapse', function (e) {
            if (e.target.classList.contains('cv-extension-hub-card__collapse')) {
                syncExtensionCollapseState(e.target, true);
            }
        });
        document.addEventListener('hide.bs.collapse', function (e) {
            if (e.target.classList.contains('cv-extension-hub-card__collapse')) {
                syncExtensionCollapseState(e.target, false);
            }
        });

        function renderExtensionActionButton(button, extension) {
            var status = extension.status || 'discovered';
            var enabled = !!extension.enabled;
            var busy = status === 'starting' || status === 'stopping';
            var running = status === 'running' || status === 'starting';
            var action = running ? 'stop' : 'start';
            var disabled = running ? busy : (!enabled || busy);
            var title = '';
            if (!enabled) title = t('Enable extension to start');
            else if (busy) title = t(extensionStatusInfo(status).label);
            else title = t(running ? 'Stop extension' : 'Start extension');

            button.setAttribute('data-settings-extension-action', action);
            button.disabled = disabled;
            button.title = title;
            button.className = 'btn btn-sm d-inline-flex align-items-center gap-1 py-1 px-2 ' +
                (running ? 'btn-outline-danger' : 'btn-success');
            button.innerHTML = extensionControlIcons[action] +
                '<span>' + escapeHtml(t(action === 'stop' ? 'Stop' : 'Start')) + '</span>';
        }

        function applyExtensionRuntimeState(card, extension) {
            if (!card || !extension) return;
            var status = extension.status || 'discovered';
            var info = extensionStatusInfo(status);
            card.setAttribute('data-extension-status', status);
            card.setAttribute('data-extension-enabled', extension.enabled ? '1' : '0');
            var badgeHost = card.querySelector('[data-settings-extension-status]');
            if (badgeHost) {
                badgeHost.innerHTML = '<span class="badge border d-inline-flex align-items-center gap-1 ' +
                    info.badge + '">' + escapeHtml(t(info.label)) + '</span>';
            }
            var actionBtn = card.querySelector('[data-settings-extension-action]');
            if (actionBtn) renderExtensionActionButton(actionBtn, extension);
        }

        function restoreExtensionActionButton(card) {
            if (!card) return;
            var actionBtn = card.querySelector('[data-settings-extension-action]');
            if (!actionBtn) return;
            renderExtensionActionButton(actionBtn, {
                enabled: card.getAttribute('data-extension-enabled') === '1',
                status: card.getAttribute('data-extension-status') || 'discovered'
            });
        }

        function scheduleExtensionStatusRefresh(extensionId, attempt) {
            if (extensionRefreshTimers[extensionId]) {
                window.clearTimeout(extensionRefreshTimers[extensionId]);
                delete extensionRefreshTimers[extensionId];
            }
            if (attempt > 10) return;
            extensionRefreshTimers[extensionId] = window.setTimeout(function () {
                delete extensionRefreshTimers[extensionId];
                refreshExtensionCardStatus(extensionId, attempt);
            }, 1500);
        }

        async function refreshExtensionCardStatus(extensionId, attempt) {
            var cards = document.querySelectorAll('.cv-extension-hub-card');
            var card = null;
            for (var i = 0; i < cards.length; i++) {
                if (cards[i].getAttribute('data-extension-id') === extensionId) {
                    card = cards[i];
                    break;
                }
            }
            if (!card) return;

            try {
                var response = await fetch('/settings/api/extensions/status', {
                    method: 'GET',
                    headers: {
                        'Accept': 'application/json',
                        'X-Requested-With': 'XMLHttpRequest'
                    },
                    cache: 'no-store',
                    credentials: 'same-origin'
                });
                if (!response.ok) {
                    restoreExtensionActionButton(card);
                    return;
                }
                var result = await response.json();
                if (!result.success || !result.data || !Array.isArray(result.data.extensions)) {
                    restoreExtensionActionButton(card);
                    return;
                }
                var extension = null;
                for (var j = 0; j < result.data.extensions.length; j++) {
                    if (result.data.extensions[j].id === extensionId) {
                        extension = result.data.extensions[j];
                        break;
                    }
                }
                if (!extension) {
                    restoreExtensionActionButton(card);
                    return;
                }
                applyExtensionRuntimeState(card, extension);
                var status = extension.status || 'discovered';
                if (status === 'starting' || status === 'stopping') {
                    scheduleExtensionStatusRefresh(extensionId, (attempt || 0) + 1);
                }
            } catch (error) {
                console.warn('[Extensions Settings] Failed to refresh extension status', error);
                restoreExtensionActionButton(card);
            }
        }

        function extensionActionCopy(action, name) {
            if (action === 'stop') {
                return {
                    title: t('Stop extension'),
                    message: t('Stop {name}? Counting continues. This extension stops processing until you start it again.', { name: name }),
                    confirmText: t('Stop'),
                    tone: 'danger'
                };
            }
            return {
                title: t('Start extension'),
                message: t('Start {name}? Its worker will run until you stop it or turn the extension off.', { name: name }),
                confirmText: t('Start'),
                tone: 'primary'
            };
        }

        document.addEventListener('click', async function (e) {
            var btn = e.target.closest('[data-settings-extension-action]');
            if (!btn) return;
            e.preventDefault();
            var card = btn.closest('.cv-extension-hub-card');
            if (!card) return;
            var extensionId = btn.getAttribute('data-extension-id') || card.getAttribute('data-extension-id');
            var action = btn.getAttribute('data-settings-extension-action');
            if (!extensionId || !action || btn.disabled) return;

            var titleEl = card.querySelector('.cv-extension-hub-card__title');
            var name = titleEl ? titleEl.textContent.trim() : extensionId;
            var copy = extensionActionCopy(action, name);
            var confirmed = typeof window.appConfirm === 'function'
                ? await window.appConfirm(copy)
                : window.confirm(copy.message);
            if (!confirmed) return;

            btn.disabled = true;
            try {
                var response = await fetch('/settings/api/extensions/' + encodeURIComponent(extensionId) + '/' + action, {
                    method: 'POST',
                    headers: {
                        'Accept': 'application/json',
                        'Content-Type': 'application/json',
                        'X-Requested-With': 'XMLHttpRequest'
                    },
                    body: '{}',
                    credentials: 'same-origin'
                });
                var result = await response.json().catch(function () { return {}; });
                if (!response.ok || result.success === false) {
                    var message = (result.error && result.error.message) || result.error || result.message || t('Extension action failed.');
                    throw new Error(message);
                }
                if (typeof window.showToast === 'function') {
                    window.showToast(t(action === 'stop' ? 'Extension stopped' : 'Extension started'), 'success');
                }
                if (card) {
                    card.setAttribute('data-extension-status', action === 'stop' ? 'stopped' : 'starting');
                }
                refreshExtensionCardStatus(extensionId, 0);
            } catch (error) {
                console.error('[Extensions Settings]', error);
                var errorMessage = (error && error.message) || t('Extension action failed.');
                if (typeof window.showToast === 'function') {
                    window.showToast(errorMessage, 'danger');
                } else if (typeof window.appAlert === 'function') {
                    window.appAlert(errorMessage, { title: t('Error'), tone: 'danger' });
                } else {
                    window.alert(errorMessage);
                }
                restoreExtensionActionButton(card);
                refreshExtensionCardStatus(extensionId, 0);
            }
        });

        // Add new camera handler
        var formAddCamera = document.getElementById('form-add-camera');
        var modalAddCameraEl = document.getElementById('addCameraModal');
        var errAddCamera = document.getElementById('add-camera-error');
        var btnSubmitAddCamera = document.getElementById('btn-submit-add-camera');
        var spinnerAddCamera = document.getElementById('spinner-add-camera');
        var inputCameraLabel = document.getElementById('new_camera_label');
        var inputCameraLocation = document.getElementById('new_camera_location');
        var btnRegenCameraId = document.getElementById('btn-regen-camera-id');
        var isLocationManuallyEdited = false;

        if (inputCameraLocation) {
            inputCameraLocation.addEventListener('input', function () {
                isLocationManuallyEdited = inputCameraLocation.value.trim().length > 0;
            });
        }

        if (inputCameraLabel && inputCameraLocation) {
            inputCameraLabel.addEventListener('input', function () {
                if (!isLocationManuallyEdited) {
                    var val = inputCameraLabel.value.trim();
                    inputCameraLocation.value = val ? md5(val) : '';
                }
            });
        }

        if (btnRegenCameraId && inputCameraLabel && inputCameraLocation) {
            btnRegenCameraId.addEventListener('click', function () {
                var val = inputCameraLabel.value.trim();
                inputCameraLocation.value = val ? md5(val) : '';
                isLocationManuallyEdited = false;
                inputCameraLocation.focus();
            });
        }

        if (modalAddCameraEl) {
            modalAddCameraEl.addEventListener('show.bs.modal', function () {
                isLocationManuallyEdited = false;
                if (errAddCamera) {
                    errAddCamera.classList.add('d-none');
                    errAddCamera.textContent = '';
                }
                if (formAddCamera) {
                    formAddCamera.reset();
                }
            });
        }

        if (formAddCamera) {
            formAddCamera.addEventListener('submit', function (e) {
                e.preventDefault();
                if (errAddCamera) {
                    errAddCamera.classList.add('d-none');
                    errAddCamera.textContent = '';
                }

                var formData = new FormData(formAddCamera);
                var payload = {
                    location: (formData.get('location') || '').trim(),
                    label: (formData.get('label') || '').trim(),
                    video_path: (formData.get('video_path') || '').trim(),
                    model_type: formData.get('model_type'),
                    weights_path: (formData.get('weights_path') || '').trim(),
                    confidence: formData.get('confidence'),
                    video_fps: formData.get('video_fps')
                };

                if (!payload.location) {
                    if (errAddCamera) {
                        errAddCamera.textContent = t('Camera ID is required');
                        errAddCamera.classList.remove('d-none');
                    }
                    return;
                }

                if (!payload.video_path) {
                    if (errAddCamera) {
                        errAddCamera.textContent = t('Video source is required');
                        errAddCamera.classList.remove('d-none');
                    }
                    return;
                }

                if (btnSubmitAddCamera) btnSubmitAddCamera.disabled = true;
                if (spinnerAddCamera) spinnerAddCamera.classList.remove('d-none');

                fetch('/settings/api/detections/add', {
                    method: 'POST',
                    headers: {
                        'Content-Type': 'application/json',
                        'X-Requested-With': 'XMLHttpRequest'
                    },
                    body: JSON.stringify(payload)
                })
                    .then(function (res) { return res.json(); })
                    .then(function (data) {
                        if (data && data.ok) {
                            showToast(data.message || t('Camera added successfully'), 'success');
                            if (modalAddCameraEl) {
                                var modalInst = bootstrap.Modal.getInstance(modalAddCameraEl);
                                if (modalInst) modalInst.hide();
                            }
                            // Reload settings on detections tab
                            window.location.hash = '#pills-detections';
                            window.location.reload();
                        } else {
                            var msg = (data && data.error) ? data.error : t('Failed to add camera');
                            if (errAddCamera) {
                                errAddCamera.textContent = msg;
                                errAddCamera.classList.remove('d-none');
                            } else {
                                showToast(msg, 'danger');
                            }
                        }
                    })
                    .catch(function (err) {
                        var msg = (err && err.message) ? err.message : t('Failed to add camera');
                        if (errAddCamera) {
                            errAddCamera.textContent = msg;
                            errAddCamera.classList.remove('d-none');
                        } else {
                            showToast(msg, 'danger');
                        }
                    })
                    .finally(function () {
                        if (btnSubmitAddCamera) btnSubmitAddCamera.disabled = false;
                        if (spinnerAddCamera) spinnerAddCamera.classList.add('d-none');
                    });
            });
        }

        // Delete camera handler
        document.addEventListener('click', async function (e) {
            var btnDelete = e.target.closest('.btn-delete-camera');
            if (!btnDelete) return;

            e.preventDefault();
            e.stopPropagation();

            var camId = btnDelete.dataset.cameraId;
            var camLabel = btnDelete.dataset.cameraLabel || camId;
            var confirmMsg = (window.trans ? window.trans('Are you sure you want to delete camera "{name}"?', {name: camLabel}) : null)
                || ('Are you sure you want to delete camera "' + camLabel + '"?');

            var confirmed = typeof window.appConfirm === 'function'
                ? await window.appConfirm({
                    title: window.trans ? window.trans('Delete camera') : 'Delete camera',
                    message: confirmMsg,
                    confirmText: window.trans ? window.trans('Delete') : 'Delete',
                    tone: 'danger',
                })
                : confirm(confirmMsg);

            if (!confirmed) {
                return;
            }

            btnDelete.disabled = true;
            fetch('/settings/api/detections/' + encodeURIComponent(camId) + '/delete', {
                method: 'POST',
                headers: {
                    'Content-Type': 'application/json',
                    'X-Requested-With': 'XMLHttpRequest'
                }
            })
                .then(function (res) { return res.json(); })
                .then(function (data) {
                    if (data && data.ok) {
                        showToast(data.message || t('Camera deleted successfully'), 'success');
                        var card = btnDelete.closest('.cv-camera-card');
                        if (card) {
                            card.style.transition = 'opacity 0.3s ease, transform 0.3s ease';
                            card.style.opacity = '0';
                            card.style.transform = 'scale(0.95)';
                            setTimeout(function () {
                                card.remove();
                            }, 300);
                        } else {
                            window.location.reload();
                        }
                    } else {
                        showToast((data && data.error) ? data.error : t('Failed to delete camera'), 'danger');
                        btnDelete.disabled = false;
                    }
                })
                .catch(function (err) {
                    showToast((err && err.message) ? err.message : t('Failed to delete camera'), 'danger');
                    btnDelete.disabled = false;
                });
        });

        // --- Custom Fields Management (Add / Delete) ---
        var modalAddCustomFieldEl = document.getElementById('addCustomFieldModal');
        var formAddCustomField = document.getElementById('form-add-custom-field');
        var errAddCustomField = document.getElementById('add-custom-field-error');
        var btnSubmitAddCustomField = document.getElementById('btn-submit-add-custom-field');
        var spinnerAddCustomField = document.getElementById('spinner-add-custom-field');
        var selectFieldScope = document.getElementById('new_field_scope');
        var selectFieldType = document.getElementById('new_field_type');
        var rowFieldOptions = document.getElementById('row-field-options');
        var inputFieldLabel = document.getElementById('new_field_label');
        var inputFieldName = document.getElementById('new_field_name');
        var btnRegenFieldId = document.getElementById('btn-regen-field-id');
        var isFieldNameManuallyEdited = false;

        // Transliterate and slugify string into valid identifier (Latin letters, digits, underscores)
        function slugifyIdentifier(text) {
            if (!text) return '';
            var ruMap = {
                'а': 'a', 'б': 'b', 'в': 'v', 'г': 'g', 'д': 'd', 'е': 'e', 'ё': 'e', 'ж': 'zh',
                'з': 'z', 'и': 'i', 'й': 'y', 'к': 'k', 'л': 'l', 'м': 'm', 'н': 'n', 'о': 'o',
                'п': 'p', 'р': 'r', 'с': 's', 'т': 't', 'у': 'u', 'ф': 'f', 'х': 'kh', 'ц': 'ts',
                'ч': 'ch', 'ш': 'sh', 'щ': 'shch', 'ъ': '', 'ы': 'y', 'ь': '', 'э': 'e', 'ю': 'yu', 'я': 'ya'
            };
            var str = String(text).toLowerCase().trim();
            var result = '';
            for (var i = 0; i < str.length; i++) {
                var ch = str[i];
                if (ruMap.hasOwnProperty(ch)) {
                    result += ruMap[ch];
                } else if (/[a-z0-9]/.test(ch)) {
                    result += ch;
                } else if (/[\s\-_.,/\\|:;+*!@#$%^&()\[\]{}<>=~`'"]/.test(ch)) {
                    result += '_';
                }
            }
            result = result.replace(/_+/g, '_').replace(/^_+|_+$/g, '');
            return result;
        }

        // Auto-generate Field ID from Display Label when adding field
        if (inputFieldLabel && inputFieldName) {
            inputFieldLabel.addEventListener('input', function () {
                if (!isFieldNameManuallyEdited) {
                    inputFieldName.value = slugifyIdentifier(inputFieldLabel.value);
                }
            });

            inputFieldName.addEventListener('input', function () {
                isFieldNameManuallyEdited = (inputFieldName.value.trim().length > 0);
            });
        }

        if (btnRegenFieldId && inputFieldLabel && inputFieldName) {
            btnRegenFieldId.addEventListener('click', function () {
                inputFieldName.value = slugifyIdentifier(inputFieldLabel.value);
                isFieldNameManuallyEdited = false;
                inputFieldName.focus();
            });
        }

        // Toggle options visibility based on field type in Add modal
        if (selectFieldType && rowFieldOptions) {
            selectFieldType.addEventListener('change', function () {
                if (selectFieldType.value === 'select') {
                    rowFieldOptions.classList.remove('d-none');
                    var optTextarea = rowFieldOptions.querySelector('textarea');
                    if (optTextarea) optTextarea.focus();
                } else {
                    rowFieldOptions.classList.add('d-none');
                }
            });
        }

        // Toggle options visibility when changing type inside existing custom field cards
        document.addEventListener('change', function (e) {
            var typeSelect = e.target.closest('.cv-custom-field-type-select');
            if (!typeSelect) return;

            var card = typeSelect.closest('.cv-custom-field-card');
            if (!card) return;

            var isSelect = (typeSelect.value === 'select');
            var optionsRow = card.querySelector('.cv-custom-field-options-row');
            var optionsInput = card.querySelector('.cv-custom-field-options-input');
            var typeBadge = card.querySelector('.cv-custom-field-badge-type');
            var iconBox = card.querySelector('.cv-custom-field-card__icon-box');

            if (typeBadge) {
                typeBadge.textContent = typeSelect.value;
            }

            if (iconBox) {
                var ftype = typeSelect.value;
                if (ftype === 'number') {
                    iconBox.innerHTML = '<svg xmlns="http://www.w3.org/2000/svg" width="13" height="13" fill="currentColor" class="bi bi-123 text-success" viewBox="0 0 16 16"><path d="M2.873 11.297V4.142H1.699L0 5.379v1.137l1.64-1.18h.06v5.961zm3.213-5.09v-.063c0-.618.44-1.169 1.196-1.169.676 0 1.174.44 1.174 1.106 0 .624-.42 1.101-.807 1.526L4.99 10.553v.744h4.78v-.99H6.643v-.069L8.41 8.252c.65-.724 1.237-1.332 1.237-2.27C9.646 4.849 8.723 4 7.308 4c-1.573 0-2.36 1.064-2.36 2.15v.057zm6.559 1.883h.786c.823 0 1.374.481 1.379 1.179.01.707-.55 1.216-1.421 1.21-.77-.005-1.326-.419-1.379-.953h-1.095c.042 1.053.938 1.918 2.464 1.918 1.478 0 2.642-.839 2.62-2.144-.02-1.143-.922-1.651-1.551-1.714v-.063c.535-.09 1.347-.66 1.326-1.678-.026-1.053-.933-1.855-2.359-1.845-1.5.005-2.317.88-2.348 1.898h1.116c.032-.498.498-.944 1.206-.944.703 0 1.206.435 1.206 1.07.005.64-.504 1.106-1.2 1.106h-.75z"/></svg>';
                } else if (ftype === 'textarea') {
                    iconBox.innerHTML = '<svg xmlns="http://www.w3.org/2000/svg" width="13" height="13" fill="currentColor" class="bi bi-text-paragraph text-info" viewBox="0 0 16 16"><path fill-rule="evenodd" d="M2 12.5a.5.5 0 0 1 .5-.5h7a.5.5 0 0 1 0 1h-7a.5.5 0 0 1-.5-.5m0-3a.5.5 0 0 1 .5-.5h11a.5.5 0 0 1 0 1h-11a.5.5 0 0 1-.5-.5m0-3a.5.5 0 0 1 .5-.5h11a.5.5 0 0 1 0 1h-11a.5.5 0 0 1-.5-.5m4-3a.5.5 0 0 1 .5-.5h7a.5.5 0 0 1 0 1h-7a.5.5 0 0 1-.5-.5"/></svg>';
                } else if (ftype === 'date' || ftype === 'datetime-local') {
                    iconBox.innerHTML = '<svg xmlns="http://www.w3.org/2000/svg" width="13" height="13" fill="currentColor" class="bi bi-calendar3 text-warning" viewBox="0 0 16 16"><path d="M14 0H2a2 2 0 0 0-2 2v12a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V2a2 2 0 0 0-2-2M1 3.857C1 3.384 1.448 3 2 3h12c.552 0 1 .384 1 .857v10.286c0 .473-.448.857-1 .857H2c-.552 0-1-.384-1-.857z"/><path d="M6.5 7a1 1 0 1 0 0-2 1 1 0 0 0 0 2m3 0a1 1 0 1 0 0-2 1 1 0 0 0 0 2m3 0a1 1 0 1 0 0-2 1 1 0 0 0 0 2m-9 3a1 1 0 1 0 0-2 1 1 0 0 0 0 2m3 0a1 1 0 1 0 0-2 1 1 0 0 0 0 2m3 0a1 1 0 1 0 0-2 1 1 0 0 0 0 2m3 0a1 1 0 1 0 0-2 1 1 0 0 0 0 2m-9 3a1 1 0 1 0 0-2 1 1 0 0 0 0 2m3 0a1 1 0 1 0 0-2 1 1 0 0 0 0 2m3 0a1 1 0 1 0 0-2 1 1 0 0 0 0 2"/></svg>';
                } else if (ftype === 'select') {
                    iconBox.innerHTML = '<svg xmlns="http://www.w3.org/2000/svg" width="13" height="13" fill="currentColor" class="bi bi-menu-button-wide text-primary" viewBox="0 0 16 16"><path d="M0 1.5A1.5 1.5 0 0 1 1.5 0h13A1.5 1.5 0 0 1 16 1.5v2A1.5 1.5 0 0 1 14.5 5h-13A1.5 1.5 0 0 1 0 3.5zM1.5 1a.5.5 0 0 0-.5.5v2a.5.5 0 0 0 .5.5h13a.5.5 0 0 0 .5-.5v-2a.5.5 0 0 0-.5-.5z"/><path d="M2 2.5a.5.5 0 0 1 .5-.5h3a.5.5 0 0 1 0 1h-3a.5.5 0 0 1-.5-.5m10.823.323-.396-.396A.25.25 0 0 1 12.604 2h.792a.25.25 0 0 1 .177.427l-.396.396a.25.25 0 0 1-.354 0M0 8a2 2 0 0 1 2-2h12a2 2 0 0 1 2 2v5a2 2 0 0 1-2 2H2a2 2 0 0 1-2-2zm1 3v2a1 1 0 0 0 1 1h12a1 1 0 0 0 1-1v-2zm14-1V8a1 1 0 0 0-1-1H2a1 1 0 0 0-1 1v2zM2 8.5a.5.5 0 0 1 .5-.5h9a.5.5 0 0 1 0 1h-9a.5.5 0 0 1-.5-.5m0 4a.5.5 0 0 1 .5-.5h6a.5.5 0 0 1 0 1h-6a.5.5 0 0 1-.5-.5"/></svg>';
                } else {
                    iconBox.innerHTML = '<svg xmlns="http://www.w3.org/2000/svg" width="13" height="13" fill="currentColor" class="bi bi-fonts text-primary" viewBox="0 0 16 16"><path d="M12.258 3h-8.51l-.083 2.46h.479c.26-1.544.758-1.783 2.693-1.845l.424-.013v7.827c0 .663-.144.82-1.3.923v.52h4.082v-.52c-1.162-.103-1.306-.26-1.306-.923V3.602l.431.013c1.934.062 2.434.301 2.693 1.846h.479z"/></svg>';
                }
            }

            if (optionsRow) {
                if (isSelect) {
                    optionsRow.classList.remove('d-none');
                    if (optionsInput) {
                        optionsInput.disabled = false;
                        optionsInput.focus();
                    }
                } else {
                    optionsRow.classList.add('d-none');
                    if (optionsInput) {
                        optionsInput.disabled = true;
                    }
                }
            }
        });

        // Live update card header title when editing label
        document.addEventListener('input', function (e) {
            var labelInput = e.target.closest('.cv-custom-field-input-label');
            if (!labelInput) return;

            var card = labelInput.closest('.cv-custom-field-card');
            if (!card) return;

            var headerLabel = card.querySelector('.cv-custom-field-header-label');
            if (headerLabel) {
                headerLabel.textContent = labelInput.value.trim() || card.dataset.fieldName || '';
            }
        });

        // Open Add Custom Field Modal on button click
        document.addEventListener('click', function (e) {
            var btnAdd = e.target.closest('.btn-add-custom-field');
            if (!btnAdd) return;

            e.preventDefault();
            var scope = btnAdd.dataset.scope || 'global';
            var location = btnAdd.dataset.location || '';
            isFieldNameManuallyEdited = false;

            if (formAddCustomField) {
                formAddCustomField.reset();
            }
            if (errAddCustomField) {
                errAddCustomField.classList.add('d-none');
                errAddCustomField.textContent = '';
            }
            if (rowFieldOptions) {
                rowFieldOptions.classList.add('d-none');
            }

            if (selectFieldScope) {
                if (scope === 'detection' && location) {
                    var targetVal = 'detection:' + location;
                    var matchOption = Array.from(selectFieldScope.options).find(function (opt) {
                        return opt.value === targetVal;
                    });
                    if (matchOption) {
                        selectFieldScope.value = targetVal;
                    } else {
                        selectFieldScope.value = 'global';
                    }
                } else {
                    selectFieldScope.value = 'global';
                }
            }

            if (modalAddCustomFieldEl) {
                var modalInst = bootstrap.Modal.getOrCreateInstance(modalAddCustomFieldEl);
                modalInst.show();
                setTimeout(function () {
                    if (inputFieldLabel) inputFieldLabel.focus();
                }, 200);
            }
        });

        // Submit Add Custom Field
        if (formAddCustomField) {
            formAddCustomField.addEventListener('submit', function (e) {
                e.preventDefault();
                if (errAddCustomField) {
                    errAddCustomField.classList.add('d-none');
                    errAddCustomField.textContent = '';
                }

                var formData = new FormData(formAddCustomField);
                var scopeTarget = formData.get('scope_target') || 'global';
                var scope = 'global';
                var location = '';
                if (scopeTarget.indexOf('detection:') === 0) {
                    scope = 'detection';
                    location = scopeTarget.substring('detection:'.length);
                }

                var name = (formData.get('name') || '').trim();
                var label = (formData.get('label') || '').trim();
                var type = formData.get('type') || 'text';
                var options = formData.get('options') || '';
                var defaultValue = (formData.get('default_value') || '').trim();

                if (!name) {
                    if (errAddCustomField) {
                        errAddCustomField.textContent = t('Field name (ID) is required');
                        errAddCustomField.classList.remove('d-none');
                    }
                    return;
                }

                if (!/^[a-zA-Z0-9_]+$/.test(name)) {
                    if (errAddCustomField) {
                        errAddCustomField.textContent = t('Invalid field ID. Use Latin letters, digits, and underscores.');
                        errAddCustomField.classList.remove('d-none');
                    }
                    return;
                }

                var payload = {
                    scope: scope,
                    location: location,
                    name: name,
                    label: label || name,
                    type: type,
                    options: options,
                    default_value: defaultValue
                };

                if (btnSubmitAddCustomField) btnSubmitAddCustomField.disabled = true;
                if (spinnerAddCustomField) spinnerAddCustomField.classList.remove('d-none');

                fetch('/settings/api/custom_fields/add', {
                    method: 'POST',
                    headers: {
                        'Content-Type': 'application/json',
                        'X-Requested-With': 'XMLHttpRequest'
                    },
                    body: JSON.stringify(payload)
                })
                    .then(function (res) { return res.json(); })
                    .then(function (data) {
                        if (data && data.ok) {
                            showToast(data.message || t('Field added successfully'), 'success');
                            if (modalAddCustomFieldEl) {
                                var modalInst = bootstrap.Modal.getInstance(modalAddCustomFieldEl);
                                if (modalInst) modalInst.hide();
                            }
                            if (scope === 'detection') {
                                window.location.hash = '#pills-detections';
                            } else {
                                window.location.hash = '#pills-form';
                            }
                            window.location.reload();
                        } else {
                            var msg = (data && data.error) ? data.error : t('Failed to add field');
                            if (errAddCustomField) {
                                errAddCustomField.textContent = msg;
                                errAddCustomField.classList.remove('d-none');
                            } else {
                                showToast(msg, 'danger');
                            }
                        }
                    })
                    .catch(function (err) {
                        var msg = (err && err.message) ? err.message : t('Failed to add field');
                        if (errAddCustomField) {
                            errAddCustomField.textContent = msg;
                            errAddCustomField.classList.remove('d-none');
                        } else {
                            showToast(msg, 'danger');
                        }
                    })
                    .finally(function () {
                        if (btnSubmitAddCustomField) btnSubmitAddCustomField.disabled = false;
                        if (spinnerAddCustomField) spinnerAddCustomField.classList.add('d-none');
                    });
            });
        }

        // Delete Custom Field Handler
        document.addEventListener('click', async function (e) {
            var btnDelete = e.target.closest('.btn-delete-custom-field');
            if (!btnDelete) return;

            e.preventDefault();
            e.stopPropagation();

            var fieldName = btnDelete.dataset.fieldName;
            var fieldLabel = btnDelete.dataset.fieldLabel || fieldName;
            var scope = btnDelete.dataset.scope || 'global';
            var location = btnDelete.dataset.location || '';

            var confirmMsg = (window.trans ? window.trans('Are you sure you want to delete field "{name}"?', {name: fieldLabel}) : null)
                || ('Are you sure you want to delete field "' + fieldLabel + '"?');

            var confirmed = typeof window.appConfirm === 'function'
                ? await window.appConfirm({
                    title: window.trans ? window.trans('Delete field') : 'Delete field',
                    message: confirmMsg,
                    confirmText: window.trans ? window.trans('Delete') : 'Delete',
                    tone: 'danger',
                })
                : confirm(confirmMsg);

            if (!confirmed) {
                return;
            }

            btnDelete.disabled = true;
            fetch('/settings/api/custom_fields/delete', {
                method: 'POST',
                headers: {
                    'Content-Type': 'application/json',
                    'X-Requested-With': 'XMLHttpRequest'
                },
                body: JSON.stringify({
                    scope: scope,
                    location: location,
                    name: fieldName
                })
            })
                .then(function (res) { return res.json(); })
                .then(function (data) {
                    if (data && data.ok) {
                        showToast(data.message || t('Field deleted successfully'), 'success');
                        var card = btnDelete.closest('.cv-custom-field-card');
                        if (card) {
                            var section = card.closest('.cv-custom-fields-section');
                            card.style.transition = 'opacity 0.3s ease, transform 0.3s ease';
                            card.style.opacity = '0';
                            card.style.transform = 'scale(0.95)';
                            setTimeout(function () {
                                card.remove();
                                if (section) {
                                    var remaining = section.querySelectorAll('.cv-custom-field-card');
                                    var countBadge = section.querySelector('.cv-form-section__header .badge.font-monospace');
                                    if (countBadge) {
                                        countBadge.textContent = remaining.length;
                                    }
                                }
                            }, 300);
                        } else {
                            window.location.reload();
                        }
                    } else {
                        showToast((data && data.error) ? data.error : t('Failed to delete field'), 'danger');
                        btnDelete.disabled = false;
                    }
                })
                .catch(function (err) {
                    showToast((err && err.message) ? err.message : t('Failed to delete field'), 'danger');
                    btnDelete.disabled = false;
                });
        });

        // Quick live search across form fields
        if (searchInput) {
            searchInput.addEventListener('input', function (e) {
                var q = (e.target.value || '').trim().toLowerCase();
                var allFields = document.querySelectorAll('.tab-pane .cv-form-field, .tab-pane .cv-form-section, .tab-pane .cv-camera-card');
                var tabsWithMatches = new Set();

                if (!q) {
                    allFields.forEach(function (el) {
                        el.classList.remove('is-search-match', 'is-search-dimmed');
                        el.style.display = '';
                    });
                    return;
                }

                allFields.forEach(function (el) {
                    var text = (el.textContent || '').toLowerCase();
                    var isMatch = text.indexOf(q) !== -1;
                    el.classList.toggle('is-search-match', isMatch);
                    el.classList.toggle('is-search-dimmed', !isMatch);
                    if (isMatch) {
                        var pane = el.closest('.tab-pane');
                        if (pane && pane.dataset.sectionKey) {
                            tabsWithMatches.add(pane.dataset.sectionKey);
                        }
                        // Auto expand camera card if matched inside
                        var parentCameraCard = el.closest('.cv-camera-card');
                        if (parentCameraCard) {
                            var collapseEl = parentCameraCard.querySelector('.cv-camera-card__collapse');
                            if (collapseEl) {
                                bootstrap.Collapse.getOrCreateInstance(collapseEl, {toggle: false}).show();
                            }
                        }
                        // Auto expand extension card if matched inside
                        var parentExtensionCard = el.closest('.cv-extension-hub-card');
                        if (parentExtensionCard) {
                            var extCollapseEl = parentExtensionCard.querySelector('.cv-extension-hub-card__collapse');
                            if (extCollapseEl) {
                                bootstrap.Collapse.getOrCreateInstance(extCollapseEl, {toggle: false}).show();
                            }
                        }
                    }
                });

                // If matches exist outside current tab, auto-switch to first matching tab
                if (tabsWithMatches.size > 0) {
                    var activePane = document.querySelector('.tab-pane.active');
                    var activeKey = activePane ? activePane.dataset.sectionKey : null;
                    if (!tabsWithMatches.has(activeKey)) {
                        var firstMatchKey = Array.from(tabsWithMatches)[0];
                        var targetBtn = document.querySelector('#pills-tab button[data-section-key="' + firstMatchKey + '"]');
                        if (targetBtn) {
                            bootstrap.Tab.getOrCreateInstance(targetBtn).show();
                        }
                    }
                }
            });
        }

        initApiKeyManagement();

        function initApiKeyManagement() {
            var switchApi = document.getElementById('switch-api-enabled');
            var statusBadge = document.getElementById('api-status-badge');
            var formCreateKey = document.getElementById('form-create-api-key');
            var createKeyModalEl = document.getElementById('createApiKeyModal');
            var btnSubmitKey = document.getElementById('btn-submit-create-key');
            var spinnerKey = document.getElementById('spinner-create-key');
            var successAlert = document.getElementById('create-key-success-alert');
            var errorAlert = document.getElementById('create-key-error-alert');
            var rawKeyInput = document.getElementById('created-raw-key');
            var btnCopyKey = document.getElementById('btn-copy-raw-key');
            var btnCopyText = document.getElementById('btn-copy-text');
            var keysTbody = document.getElementById('api-keys-tbody');

            if (switchApi) {
                switchApi.addEventListener('change', function () {
                    var enabled = switchApi.checked;
                    switchApi.disabled = true;
                    fetch('/settings/api/toggle', {
                        method: 'POST',
                        headers: {'Content-Type': 'application/json'},
                        body: JSON.stringify({enabled: enabled})
                    })
                    .then(function (res) { return res.json(); })
                    .then(function (data) {
                        if (data.ok) {
                            if (statusBadge) {
                                if (enabled) {
                                    statusBadge.className = 'badge bg-success-subtle text-success border border-success-subtle';
                                    statusBadge.textContent = t('Active');
                                } else {
                                    statusBadge.className = 'badge bg-secondary-subtle text-secondary border';
                                    statusBadge.textContent = t('Disabled');
                                }
                            }
                        } else {
                            switchApi.checked = !enabled;
                            var msg = data.error || t('Failed to update status');
                            if (typeof window.showToast === 'function') window.showToast(msg, 'danger');
                            else if (typeof window.appAlert === 'function') window.appAlert(msg, {title: t('Error'), tone: 'danger'});
                        }
                    })
                    .catch(function (err) {
                        switchApi.checked = !enabled;
                        var msg = (err && err.message) || t('Failed to update status');
                        if (typeof window.showToast === 'function') window.showToast(msg, 'danger');
                    })
                    .finally(function () {
                        switchApi.disabled = false;
                    });
                });
            }

            if (formCreateKey) {
                formCreateKey.addEventListener('submit', function (e) {
                    e.preventDefault();
                    var nameInput = document.getElementById('new_api_key_name');
                    var roleInput = document.getElementById('new_api_key_role');
                    var name = (nameInput ? nameInput.value : '').trim();
                    var role = roleInput ? roleInput.value : 'read';

                    if (!name) return;

                    btnSubmitKey.disabled = true;
                    if (spinnerKey) spinnerKey.classList.remove('d-none');
                    if (errorAlert) errorAlert.classList.add('d-none');

                    fetch('/settings/api/keys/create', {
                        method: 'POST',
                        headers: {'Content-Type': 'application/json'},
                        body: JSON.stringify({name: name, role: role})
                    })
                    .then(function (res) { return res.json(); })
                    .then(function (data) {
                        btnSubmitKey.disabled = false;
                        if (spinnerKey) spinnerKey.classList.add('d-none');
                        if (data.ok && data.key) {
                            var k = data.key;
                            if (successAlert && rawKeyInput) {
                                rawKeyInput.value = k.key;
                                successAlert.classList.remove('d-none');
                            }
                            var noKeysTr = document.getElementById('tr-no-api-keys');
                            if (noKeysTr) noKeysTr.remove();

                            var roleBadge = '<span class="badge bg-secondary-subtle text-secondary-emphasis border">' + escapeHtml(t('Read Only')) + '</span>';
                            if (k.role === 'admin') {
                                roleBadge = '<span class="badge bg-danger-subtle text-danger border border-danger-subtle">' + escapeHtml(t('Admin')) + '</span>';
                            } else if (k.role === 'write') {
                                roleBadge = '<span class="badge bg-primary-subtle text-primary border border-primary-subtle">' + escapeHtml(t('Write / Control')) + '</span>';
                            }

                            var maskedKey = (k.key.length > 12) ? (k.key.substring(0, 8) + '••••••••' + k.key.substring(k.key.length - 4)) : '••••••••';
                            var dateStr = k.created_at ? k.created_at.substring(0, 10) : '-';

                            var tr = document.createElement('tr');
                            tr.setAttribute('data-key-id', k.id);
                            tr.setAttribute('data-key-name', k.name);
                            tr.innerHTML = '<td><div class="fw-semibold text-body">' + escapeHtml(k.name) + '</div><div class="text-body-secondary font-monospace fs-3xs">ID: ' + escapeHtml(k.id) + '</div></td>' +
                                '<td>' + roleBadge + '</td>' +
                                '<td><code class="font-monospace text-body-secondary">' + escapeHtml(maskedKey) + '</code></td>' +
                                '<td class="small text-body-secondary">' + escapeHtml(dateStr) + '</td>' +
                                '<td class="text-end"><button type="button" class="btn btn-outline-danger btn-sm py-1 px-2 btn-delete-api-key" data-key-id="' + escapeHtml(k.id) + '" data-key-name="' + escapeHtml(k.name) + '" title="' + escapeHtml(t('Delete Key')) + '"><svg xmlns="http://www.w3.org/2000/svg" width="13" height="13" fill="currentColor" class="bi bi-trash" viewBox="0 0 16 16"><path d="M5.5 5.5A.5.5 0 0 1 6 6v6a.5.5 0 0 1-1 0V6a.5.5 0 0 1 .5-.5m2.5 0a.5.5 0 0 1 .5.5v6a.5.5 0 0 1-1 0V6a.5.5 0 0 1 .5-.5m3 .5a.5.5 0 0 0-1 0v6a.5.5 0 0 0 1 0z"/><path d="M14.5 3a1 1 0 0 1-1 1H13v9a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V4h-.5a1 1 0 0 1-1-1V2a1 1 0 0 1 1-1H6a1 1 0 0 1 1-1h2a1 1 0 0 1 1 1h3.5a1 1 0 0 1 1 1zM4.118 4 4 4.059V13a1 1 0 0 0 1 1h6a1 1 0 0 0 1-1V4.059L11.882 4zM2.5 3h11V2h-11z"/></svg></button></td>';

                            if (keysTbody) keysTbody.prepend(tr);
                            nameInput.value = '';
                        } else {
                            if (errorAlert) {
                                errorAlert.textContent = data.error || 'Failed to create key';
                                errorAlert.classList.remove('d-none');
                            }
                        }
                    })
                    .catch(function (err) {
                        btnSubmitKey.disabled = false;
                        if (spinnerKey) spinnerKey.classList.add('d-none');
                        if (errorAlert) {
                            errorAlert.textContent = String(err);
                            errorAlert.classList.remove('d-none');
                        }
                    });
                });
            }

            if (createKeyModalEl) {
                createKeyModalEl.addEventListener('hidden.bs.modal', function () {
                    if (successAlert) successAlert.classList.add('d-none');
                    if (errorAlert) errorAlert.classList.add('d-none');
                    if (rawKeyInput) rawKeyInput.value = '';
                });
            }

            function copyTextToClipboard(text) {
                if (navigator.clipboard && typeof navigator.clipboard.writeText === 'function') {
                    return navigator.clipboard.writeText(text);
                }
                return new Promise(function (resolve, reject) {
                    try {
                        var ta = document.createElement('textarea');
                        ta.value = text;
                        ta.setAttribute('readonly', '');
                        ta.style.position = 'fixed';
                        ta.style.opacity = '0';
                        document.body.appendChild(ta);
                        ta.select();
                        var ok = document.execCommand('copy');
                        document.body.removeChild(ta);
                        if (ok) resolve();
                        else reject(new Error('execCommand copy failed'));
                    } catch (err) {
                        reject(err);
                    }
                });
            }

            if (btnCopyKey && rawKeyInput) {
                btnCopyKey.addEventListener('click', function () {
                    if (!rawKeyInput.value) return;
                    copyTextToClipboard(rawKeyInput.value).then(function () {
                        if (btnCopyText) btnCopyText.textContent = t('Copied!');
                        setTimeout(function () {
                            if (btnCopyText) btnCopyText.textContent = t('Copy');
                        }, 2000);
                    }).catch(function () {});
                });
            }

            var btnCopyAllCurl = document.getElementById('btn-copy-all-curl') || document.getElementById('btn-copy-curl-examples');
            var btnCopyAllCurlText = document.getElementById('btn-copy-all-curl-text') || document.getElementById('btn-copy-curl-text');
            var allCurlEl = document.getElementById('all-curl-examples-text') || document.getElementById('curl-examples-code');
            if (btnCopyAllCurl && allCurlEl) {
                btnCopyAllCurl.addEventListener('click', function () {
                    var text = allCurlEl.value !== undefined ? allCurlEl.value : allCurlEl.textContent;
                    copyTextToClipboard(text.trim()).then(function () {
                        if (btnCopyAllCurlText) btnCopyAllCurlText.textContent = t('Copied!');
                        setTimeout(function () {
                            if (btnCopyAllCurlText) btnCopyAllCurlText.textContent = t('Copy all');
                        }, 2000);
                    }).catch(function () {});
                });
            }

            document.addEventListener('click', function (e) {
                var btnSingle = e.target.closest('.btn-copy-single-curl');
                if (!btnSingle) return;
                var rawCmd = btnSingle.getAttribute('data-raw-cmd');
                if (!rawCmd) return;
                var spanText = btnSingle.querySelector('span');
                var originalText = spanText ? spanText.textContent : '';
                copyTextToClipboard(rawCmd.trim()).then(function () {
                    if (spanText) spanText.textContent = t('Copied!');
                    setTimeout(function () {
                        if (spanText) spanText.textContent = originalText || t('Copy');
                    }, 2000);
                }).catch(function () {});
            });

            document.addEventListener('click', async function (e) {
                var btn = e.target.closest('.btn-delete-api-key');
                if (!btn) return;
                var keyId = btn.getAttribute('data-key-id');
                if (!keyId) return;
                var keyRow = btn.closest('tr');
                var keyName = btn.getAttribute('data-key-name') || (keyRow ? keyRow.getAttribute('data-key-name') : '') || keyId;

                var confirmMsg = (typeof window.trans === 'function'
                    ? window.trans('Are you sure you want to revoke API key "{name}"? External systems using it will immediately lose access.', {name: keyName})
                    : null) || ('Are you sure you want to revoke API key "' + keyName + '"? External systems using it will immediately lose access.');

                var confirmed = typeof window.appConfirm === 'function'
                    ? await window.appConfirm({
                        title: t('Revoke Key'),
                        message: confirmMsg,
                        confirmText: t('Delete'),
                        tone: 'danger',
                    })
                    : confirm(confirmMsg);

                if (!confirmed) return;

                btn.disabled = true;
                fetch('/settings/api/keys/delete', {
                    method: 'POST',
                    headers: {'Content-Type': 'application/json'},
                    body: JSON.stringify({key_id: keyId})
                })
                .then(function (res) { return res.json(); })
                .then(function (data) {
                    if (data.ok) {
                        var row = btn.closest('tr');
                        if (row) row.remove();
                        if (keysTbody && !keysTbody.querySelector('tr')) {
                            keysTbody.innerHTML = '<tr id="tr-no-api-keys"><td colspan="5" class="text-center py-4 text-body-secondary small">' +
                                escapeHtml(t('No API keys configured yet. Click Create API Key to generate one.')) +
                                '</td></tr>';
                        }
                    } else {
                        btn.disabled = false;
                        var delMsg = data.error || t('Failed to delete key');
                        if (typeof window.showToast === 'function') window.showToast(delMsg, 'danger');
                        else if (typeof window.appAlert === 'function') window.appAlert(delMsg, {title: t('Error'), tone: 'danger'});
                    }
                })
                .catch(function (err) {
                    btn.disabled = false;
                    var errMsg = (err && err.message) || String(err);
                    if (typeof window.showToast === 'function') window.showToast(errMsg, 'danger');
                    else if (typeof window.appAlert === 'function') window.appAlert(errMsg, {title: t('Error'), tone: 'danger'});
                });
            });
        }
    }

    function bootSettings() {
        initSettings();
        if (window.DevicePicker) {
            window.DevicePicker.init();
        }
    }

    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', bootSettings);
    } else {
        bootSettings();
    }
})();
