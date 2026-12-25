/**
 * CVCounter Media Manager extension.
 * Handles media management, browsing, selection, preview, download, delete,
 * and ZIP archive creation.
 *
 * Developed by: Aleksandr Kireev
 * Website: https://bespredel.name
 */

(function () {
    "use strict";

    const sdk = window.CVCounterExtensions;
    const ext = sdk ? sdk.forExtension("media_manager") : null;
    const BASE = "/extensions/media_manager";

    function esc(str) {
        return String(str == null ? "" : str)
            .replace(/&/g, "&amp;")
            .replace(/</g, "&lt;")
            .replace(/>/g, "&gt;")
            .replace(/"/g, "&quot;")
            .replace(/'/g, "&#39;");
    }

    function toast(msg, type) {
        if (ext && typeof ext.toast === "function") {
            ext.toast(msg, type || "info");
            return;
        }
        if (typeof window.showToast === "function") {
            window.showToast(msg, type || "info");
        }
    }

    function initMediaManager(root) {
        const d = root.dataset;
        const labels = {
            allFolders: d.labelAllFolders || "All folders",
            rootFiles: d.labelRootFiles || "Root files",
            files: d.labelFiles || "Files",
            empty: d.labelEmpty || "No files found",
            emptyHint: d.labelEmptyHint || "",
            loading: d.labelLoading || "Loading...",
            preview: d.labelPreview || "Preview",
            download: d.labelDownload || "Download",
            del: d.labelDelete || "Delete",
            copyPath: d.labelCopyPath || "Copy path",
            pathCopied: d.labelPathCopied || "Path copied",
            confirmDeleteSingle: d.labelConfirmDeleteSingle || "Delete this file?",
            confirmDeleteBulk: d.labelConfirmDeleteBulk || "Delete selected files?",
            deleted: d.labelDeleted || "Files deleted",
            deleteFailed: d.labelDeleteFailed || "Failed to delete files",
            selected: d.labelSelected || "Selected",
            images: d.labelImages || "Images",
            videos: d.labelVideos || "Videos",
            other: d.labelOther || "Other",
        };

        function categoryLabel(name) {
            if (!name) return labels.rootFiles;
            const key = "label" + name.charAt(0).toUpperCase() + name.slice(1);
            // dataset converts kebab/snake literally; look up exact attribute via getAttribute.
            return root.getAttribute("data-label-" + name) || name;
        }

        const state = {
            folder: "",
            includeAll: false,
            includeOther: false,
            type: "all",
            q: "",
            sort: "date_desc",
            page: 1,
            perPage: 48,
            view: "grid",
            items: [],
            selected: new Set(),
            activeModalItem: null,
        };

        const els = {
            folderTree: root.querySelector("[data-mm-folder-tree]"),
            itemsContainer: root.querySelector("[data-mm-items-container]"),
            includeAll: root.querySelector("#mmIncludeAll"),
            includeOther: root.querySelector("#mmIncludeOther"),
            search: root.querySelector("#mmSearch"),
            typeSelect: root.querySelector("#mmTypeSelect"),
            sortSelect: root.querySelector("#mmSortSelect"),
            perPageSelect: root.querySelector("#mmPerPageSelect"),
            refreshBtn: root.querySelector("[data-mm-refresh]"),
            viewButtons: root.querySelectorAll("[data-mm-view]"),
            currentFolder: root.querySelector("[data-mm-current-folder]"),
            totalCount: root.querySelector("[data-mm-total-count]"),
            totalSize: root.querySelector("[data-mm-total-size]"),
            selectAllBtn: root.querySelector("[data-mm-select-all]"),
            clearBtn: root.querySelector("[data-mm-clear-selection]"),
            selectedBadge: root.querySelector("[data-mm-selected-badge]"),
            downloadZipBtn: root.querySelector("[data-mm-download-zip]"),
            deleteSelectedBtn: root.querySelector("[data-mm-delete-selected]"),
            pagination: root.querySelector("[data-mm-pagination]"),
            pageInfo: root.querySelector("[data-mm-page-info]"),
            prevBtn: root.querySelector("[data-mm-prev]"),
            nextBtn: root.querySelector("[data-mm-next]"),
            zipForm: root.querySelector("[data-mm-zip-form]"),
            modalEl: root.querySelector("#mmPreviewModal"),
            modalTitle: root.querySelector("[data-mm-modal-title]"),
            modalStage: root.querySelector("[data-mm-modal-stage]"),
            modalSource: root.querySelector("[data-mm-meta-source]"),
            modalSize: root.querySelector("[data-mm-meta-size]"),
            modalRes: root.querySelector("[data-mm-meta-res]"),
            modalDate: root.querySelector("[data-mm-meta-date]"),
            modalPath: root.querySelector("[data-mm-meta-path]"),
            modalCopy: root.querySelector("[data-mm-modal-copy]"),
            modalOpen: root.querySelector("[data-mm-modal-open]"),
            modalDownload: root.querySelector("[data-mm-modal-download]"),
            modalDelete: root.querySelector("[data-mm-modal-delete]"),
        };

        const modal = els.modalEl && window.bootstrap ? new window.bootstrap.Modal(els.modalEl) : null;
        if (els.modalEl) {
            els.modalEl.addEventListener("hidden.bs.modal", () => {
                // Stop video playback when closing the modal.
                els.modalStage.innerHTML = "";
                state.activeModalItem = null;
            });
        }

        async function fetchJson(path, options) {
            if (ext && typeof ext.fetchJson === "function") {
                return ext.fetchJson(path, options);
            }
            const res = await fetch(BASE + path, options);
            if (!res.ok) throw new Error("HTTP " + res.status);
            return res.json();
        }

        function fileUrl(path, download) {
            return BASE + "/file?path=" + encodeURIComponent(path) + (download ? "&download=1" : "");
        }

        function thumbUrl(path) {
            return BASE + "/thumb?path=" + encodeURIComponent(path);
        }

        function videoUrl(path) {
            return BASE + "/video?path=" + encodeURIComponent(path);
        }

        function updateSelectionBar() {
            const count = state.selected.size;
            if (count > 0) {
                els.selectedBadge.textContent = labels.selected + ": " + count;
                els.selectedBadge.classList.remove("d-none");
                els.clearBtn.classList.remove("d-none");
                els.downloadZipBtn.classList.remove("d-none");
                els.deleteSelectedBtn.classList.remove("d-none");
            } else {
                els.selectedBadge.classList.add("d-none");
                els.clearBtn.classList.add("d-none");
                els.downloadZipBtn.classList.add("d-none");
                els.deleteSelectedBtn.classList.add("d-none");
            }
        }

        function updateFolderLabel() {
            if (!state.folder) {
                els.currentFolder.textContent = labels.allFolders;
                return;
            }
            const parts = state.folder.split("/");
            const cat = categoryLabel(parts[0]);
            if (parts.length === 1) {
                els.currentFolder.textContent = cat;
            } else {
                els.currentFolder.textContent = cat + " / " + parts.slice(1).join("/");
            }
        }

        function renderFolders(data) {
            const folders = data.folders || [];
            let html = "";

            html += `<button type="button" class="mm-folder-btn ${state.folder === "" ? "is-active" : ""}" data-mm-folder="">
                <span class="text-truncate">${esc(labels.allFolders)}</span>
                <span class="mm-folder-meta"><span>${data.total_count || 0}</span></span>
            </button>`;

            for (const cat of folders) {
                const isActive = state.folder === cat.path;
                const display = categoryLabel(cat.name);
                html += `<button type="button" class="mm-folder-btn ${isActive ? "is-active" : ""}" data-mm-folder="${esc(cat.path)}" title="${esc(cat.path)} · ${esc(cat.size_label)}">
                    <span class="text-truncate">${esc(display)}</span>
                    <span class="mm-folder-meta"><span>${cat.count}</span></span>
                </button>`;

                if (cat.subfolders && cat.subfolders.length > 0) {
                    for (const sub of cat.subfolders) {
                        const subActive = state.folder === sub.path;
                        const subName = sub.display_name || sub.name;
                        html += `<button type="button" class="mm-folder-btn mm-folder-btn--sub ${subActive ? "is-active" : ""}" data-mm-folder="${esc(sub.path)}" title="${esc(sub.path)} · ${esc(sub.size_label)}">
                            <span class="text-truncate">${esc(subName)}</span>
                            <span class="mm-folder-meta"><span>${sub.count}</span></span>
                        </button>`;
                    }
                }
            }

            els.folderTree.innerHTML = html;
            els.folderTree.querySelectorAll("[data-mm-folder]").forEach((btn) => {
                btn.addEventListener("click", () => {
                    state.folder = btn.getAttribute("data-mm-folder") || "";
                    state.page = 1;
                    els.folderTree.querySelectorAll("[data-mm-folder]").forEach((b) => b.classList.remove("is-active"));
                    btn.classList.add("is-active");
                    updateFolderLabel();
                    loadItems();
                });
            });
        }

        function mediaBadgeLabel(item) {
            if (item.media_type === "image") return (item.ext || "").replace(".", "") || "IMG";
            if (item.media_type === "video") return (item.ext || "").replace(".", "") || "VID";
            return (item.ext || "").replace(".", "") || "FILE";
        }

        function sourceText(item) {
            const cat = categoryLabel(item.category);
            if (item.location_label) return cat + " · " + item.location_label;
            if (item.subfolder) return cat + " · " + item.subfolder;
            return cat;
        }

        function renderThumbInner(item) {
            if (item.media_type === "image" || item.media_type === "video") {
                return `<img loading="lazy" src="${esc(thumbUrl(item.path))}" alt="${esc(item.name)}">`;
            }
            return `<svg xmlns="http://www.w3.org/2000/svg" width="36" height="36" fill="currentColor" class="text-body-secondary" viewBox="0 0 16 16">
                <path d="M4 0h5.293A1 1 0 0 1 10 .293L13.707 4a1 1 0 0 1 .293.707V14a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V2a2 2 0 0 1 2-2m5.5 1.5v2a1 1 0 0 0 1 1h2z"/>
            </svg>`;
        }

        function renderItems(data) {
            state.items = data.items || [];
            els.totalCount.textContent = data.total || 0;
            els.totalSize.textContent = data.total_size_label || "0 B";

            if (state.items.length === 0) {
                els.itemsContainer.innerHTML = `<div class="text-center py-5 text-body-secondary">
                    <div class="fw-medium mb-1">${esc(labels.empty)}</div>
                    <div class="small">${esc(labels.emptyHint)}</div>
                </div>`;
                els.pagination.classList.add("d-none");
                return;
            }

            if (state.view === "list") {
                let rows = "";
                for (const item of state.items) {
                    const checked = state.selected.has(item.path) ? "checked" : "";
                    const thumb = item.media_type === "image" || item.media_type === "video"
                        ? `<img class="mm-list-thumb" loading="lazy" src="${esc(thumbUrl(item.path))}" alt="" data-mm-open="${esc(item.path)}">`
                        : `<div class="mm-list-thumb d-flex align-items-center justify-content-center text-body-secondary small" data-mm-open="${esc(item.path)}">${esc(mediaBadgeLabel(item))}</div>`;
                    rows += `<tr class="${checked ? "table-active" : ""}">
                        <td style="width:32px">
                            <input type="checkbox" class="form-check-input" data-mm-check="${esc(item.path)}" ${checked}>
                        </td>
                        <td style="width:68px">${thumb}</td>
                        <td class="text-truncate" style="max-width:260px">
                            <button type="button" class="btn btn-link btn-sm p-0 text-start text-decoration-none text-body fw-medium" data-mm-open="${esc(item.path)}">${esc(item.name)}</button>
                        </td>
                        <td class="small text-body-secondary">${esc(sourceText(item))}</td>
                        <td class="small text-nowrap">${esc(item.size_label)}</td>
                        <td class="small text-nowrap text-body-secondary">${esc(item.mtime_label)}</td>
                        <td class="text-end text-nowrap">
                            <a href="${esc(fileUrl(item.path, true))}" class="btn btn-sm btn-outline-secondary py-0 px-2" title="${esc(labels.download)}">↓</a>
                            <button type="button" class="btn btn-sm btn-outline-danger py-0 px-2" data-mm-del="${esc(item.path)}" title="${esc(labels.del)}">×</button>
                        </td>
                    </tr>`;
                }
                els.itemsContainer.innerHTML = `<div class="table-responsive">
                    <table class="table table-sm table-hover align-middle mb-0">
                        <tbody>${rows}</tbody>
                    </table>
                </div>`;
            } else {
                let cards = "";
                for (const item of state.items) {
                    const checked = state.selected.has(item.path);
                    cards += `<div class="mm-card ${checked ? "is-selected" : ""}" data-mm-card="${esc(item.path)}">
                        <div class="mm-card__thumb" data-mm-open="${esc(item.path)}">
                            <input type="checkbox" class="form-check-input mm-card__check" data-mm-check="${esc(item.path)}" ${checked ? "checked" : ""}>
                            <span class="mm-card__badge">${esc(mediaBadgeLabel(item))}</span>
                            ${renderThumbInner(item)}
                        </div>
                        <div class="mm-card__body">
                            <div class="mm-card__name" title="${esc(item.name)}" data-mm-open="${esc(item.path)}">${esc(item.name)}</div>
                            <div class="mm-card__sub" title="${esc(item.path)}">${esc(sourceText(item))}</div>
                            <div class="mm-card__sub">${esc(item.size_label)} · ${esc(item.mtime_label)}</div>
                        </div>
                        <div class="mm-card__actions">
                            <a href="${esc(fileUrl(item.path, true))}" class="btn btn-sm btn-outline-secondary py-0 px-2" title="${esc(labels.download)}">↓</a>
                            <button type="button" class="btn btn-sm btn-outline-danger py-0 px-2" data-mm-del="${esc(item.path)}" title="${esc(labels.del)}">×</button>
                        </div>
                    </div>`;
                }
                els.itemsContainer.innerHTML = `<div class="mm-grid">${cards}</div>`;
            }

            bindItemEvents();

            if (data.pages > 1) {
                els.pagination.classList.remove("d-none");
                els.pageInfo.textContent = data.page + " / " + data.pages;
                els.prevBtn.disabled = data.page <= 1;
                els.nextBtn.disabled = data.page >= data.pages;
            } else {
                els.pagination.classList.add("d-none");
            }
        }

        function bindItemEvents() {
            els.itemsContainer.querySelectorAll("[data-mm-check]").forEach((cb) => {
                cb.addEventListener("click", (e) => e.stopPropagation());
                cb.addEventListener("change", () => {
                    const p = cb.getAttribute("data-mm-check");
                    if (cb.checked) state.selected.add(p);
                    else state.selected.delete(p);
                    const card = cb.closest(".mm-card");
                    if (card) card.classList.toggle("is-selected", cb.checked);
                    const row = cb.closest("tr");
                    if (row) row.classList.toggle("table-active", cb.checked);
                    updateSelectionBar();
                });
            });

            els.itemsContainer.querySelectorAll("[data-mm-open]").forEach((el) => {
                el.addEventListener("click", () => {
                    const p = el.getAttribute("data-mm-open");
                    const item = state.items.find((i) => i.path === p);
                    if (item) openPreview(item);
                });
            });

            els.itemsContainer.querySelectorAll("[data-mm-del]").forEach((btn) => {
                btn.addEventListener("click", () => {
                    const p = btn.getAttribute("data-mm-del");
                    confirmAndDelete([p], false);
                });
            });
        }

        async function openPreview(item) {
            state.activeModalItem = item;
            els.modalTitle.textContent = item.name;
            els.modalSource.textContent = sourceText(item);
            els.modalSize.textContent = item.size_label;
            els.modalDate.textContent = item.mtime_label;
            els.modalRes.textContent = "—";
            els.modalPath.textContent = "storage/" + item.path;
            els.modalOpen.href = fileUrl(item.path, false);
            els.modalDownload.href = fileUrl(item.path, true);

            if (item.media_type === "image") {
                els.modalStage.innerHTML = `<img src="${esc(fileUrl(item.path, false))}" alt="${esc(item.name)}">`;
            } else if (item.media_type === "video") {
                els.modalStage.innerHTML = `<video controls autoplay playsinline src="${esc(videoUrl(item.path))}"></video>`;
            } else {
                els.modalStage.innerHTML = `<div class="p-5 text-center text-body-secondary">
                    <div class="mb-2">${esc(item.name)}</div>
                    <a class="btn btn-sm btn-primary" href="${esc(fileUrl(item.path, true))}">${esc(labels.download)}</a>
                </div>`;
            }

            if (modal) modal.show();

            try {
                const res = await fetchJson("/api/meta?path=" + encodeURIComponent(item.path));
                if (res && res.item && state.activeModalItem && state.activeModalItem.path === item.path) {
                    const m = res.item;
                    if (m.width && m.height) {
                        let extra = m.width + "×" + m.height;
                        if (m.duration_sec) extra += " · " + m.duration_sec + " s";
                        if (m.fps) extra += " · " + m.fps + " fps";
                        els.modalRes.textContent = extra;
                    }
                }
            } catch (_e) {
                // Non-critical metadata lookup.
            }
        }

        async function loadFolders() {
            const qs = new URLSearchParams({
                include_all: state.includeAll ? "1" : "0",
                include_other: state.includeOther ? "1" : "0",
            });
            try {
                const data = await fetchJson("/api/folders?" + qs.toString());
                renderFolders(data);
            } catch (err) {
                els.folderTree.innerHTML = `<div class="text-danger small">Error</div>`;
                toast((err && err.message) ? err.message : "Error loading folders", "danger");
            }
        }

        async function loadItems() {
            const qs = new URLSearchParams({
                folder: state.folder,
                include_all: state.includeAll ? "1" : "0",
                include_other: state.includeOther ? "1" : "0",
                type: state.type,
                q: state.q,
                sort: state.sort,
                page: String(state.page),
                per_page: String(state.perPage),
            });
            els.itemsContainer.innerHTML = `<div class="text-center text-body-secondary py-5">${esc(labels.loading)}</div>`;
            try {
                const data = await fetchJson("/api/items?" + qs.toString());
                renderItems(data);
            } catch (err) {
                els.itemsContainer.innerHTML = `<div class="text-center text-danger py-5">Error loading files</div>`;
                toast((err && err.message) ? err.message : "Error loading files", "danger");
            }
        }

        async function confirmAction(opts) {
            if (ext && typeof ext.confirm === "function") {
                return ext.confirm(opts);
            }
            if (typeof window.appConfirm === "function") {
                return window.appConfirm(opts);
            }
            return window.confirm(opts.message || "");
        }

        async function confirmAndDelete(paths, isBulk) {
            if (!paths || paths.length === 0) return;
            const msg = isBulk
                ? labels.confirmDeleteBulk + " (" + paths.length + ")"
                : labels.confirmDeleteSingle + "\n" + paths[0];
            const confirmed = await confirmAction({
                title: labels.del,
                message: msg,
                confirmText: labels.del,
                tone: "danger",
            });
            if (!confirmed) return;

            try {
                const res = await fetchJson("/api/delete", {
                    method: "POST",
                    headers: { "Content-Type": "application/json" },
                    body: JSON.stringify({ paths }),
                });
                const deleted = res.deleted || [];
                for (const p of deleted) state.selected.delete(p);
                updateSelectionBar();
                if (deleted.length > 0) {
                    toast(labels.deleted + ": " + deleted.length + " (" + (res.freed_label || "") + ")", "success");
                }
                if (res.failed && res.failed.length > 0) {
                    toast(labels.deleteFailed + ": " + res.failed.length, "danger");
                }
                if (modal && state.activeModalItem && deleted.includes(state.activeModalItem.path)) {
                    modal.hide();
                }
                loadFolders();
                loadItems();
            } catch (_err) {
                toast(labels.deleteFailed, "danger");
            }
        }

        // Controls
        els.includeAll.addEventListener("change", () => {
            state.includeAll = els.includeAll.checked;
            if (!state.includeAll) state.folder = "";
            state.page = 1;
            updateFolderLabel();
            loadFolders();
            loadItems();
        });

        els.includeOther.addEventListener("change", () => {
            state.includeOther = els.includeOther.checked;
            state.page = 1;
            loadFolders();
            loadItems();
        });

        let searchTimer = null;
        els.search.addEventListener("input", () => {
            clearTimeout(searchTimer);
            searchTimer = setTimeout(() => {
                state.q = els.search.value.trim();
                state.page = 1;
                loadItems();
            }, 250);
        });

        els.typeSelect.addEventListener("change", () => {
            state.type = els.typeSelect.value;
            if (state.type === "other" && !state.includeOther) {
                state.includeOther = true;
                els.includeOther.checked = true;
                loadFolders();
            }
            state.page = 1;
            loadItems();
        });

        els.sortSelect.addEventListener("change", () => {
            state.sort = els.sortSelect.value;
            state.page = 1;
            loadItems();
        });

        els.perPageSelect.addEventListener("change", () => {
            state.perPage = parseInt(els.perPageSelect.value, 10) || 48;
            state.page = 1;
            loadItems();
        });

        els.viewButtons.forEach((btn) => {
            btn.addEventListener("click", () => {
                state.view = btn.getAttribute("data-mm-view") || "grid";
                els.viewButtons.forEach((b) => b.classList.toggle("active", b === btn));
                renderItems({
                    items: state.items,
                    total: parseInt(els.totalCount.textContent, 10) || state.items.length,
                    total_size_label: els.totalSize.textContent,
                    page: state.page,
                    pages: els.pagination.classList.contains("d-none") ? 1 : (parseInt((els.pageInfo.textContent.split("/")[1] || "1").trim(), 10) || 1),
                });
            });
        });

        els.refreshBtn.addEventListener("click", () => {
            loadFolders();
            loadItems();
        });

        els.selectAllBtn.addEventListener("click", () => {
            for (const item of state.items) state.selected.add(item.path);
            updateSelectionBar();
            els.itemsContainer.querySelectorAll("[data-mm-check]").forEach((cb) => {
                cb.checked = true;
                const card = cb.closest(".mm-card");
                if (card) card.classList.add("is-selected");
                const row = cb.closest("tr");
                if (row) row.classList.add("table-active");
            });
        });

        els.clearBtn.addEventListener("click", () => {
            state.selected.clear();
            updateSelectionBar();
            els.itemsContainer.querySelectorAll("[data-mm-check]").forEach((cb) => {
                cb.checked = false;
                const card = cb.closest(".mm-card");
                if (card) card.classList.remove("is-selected");
                const row = cb.closest("tr");
                if (row) row.classList.remove("table-active");
            });
        });

        els.downloadZipBtn.addEventListener("click", () => {
            if (state.selected.size === 0) return;
            const input = els.zipForm.querySelector('input[name="paths_json"]');
            input.value = JSON.stringify(Array.from(state.selected));
            els.zipForm.submit();
        });

        els.deleteSelectedBtn.addEventListener("click", () => {
            confirmAndDelete(Array.from(state.selected), true);
        });

        els.prevBtn.addEventListener("click", () => {
            if (state.page > 1) {
                state.page -= 1;
                loadItems();
            }
        });

        els.nextBtn.addEventListener("click", () => {
            state.page += 1;
            loadItems();
        });

        els.modalCopy.addEventListener("click", async () => {
            if (!state.activeModalItem) return;
            const text = "storage/" + state.activeModalItem.path;
            try {
                await navigator.clipboard.writeText(text);
                toast(labels.pathCopied, "success");
            } catch (_e) {
                toast("Copy failed", "warning");
            }
        });

        els.modalDelete.addEventListener("click", () => {
            if (!state.activeModalItem) return;
            confirmAndDelete([state.activeModalItem.path], false);
        });

        // Initial load
        updateFolderLabel();
        loadFolders();
        loadItems();
    }

    function boot() {
        const root = document.querySelector("[data-mm-root]");
        if (root) initMediaManager(root);
    }

    if (document.readyState === "loading") {
        document.addEventListener("DOMContentLoaded", boot);
    } else {
        boot();
    }
})();
