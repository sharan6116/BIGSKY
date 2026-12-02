/**
 * Main Dashboard application logic for BIGSKY AI DATA CONTAINER.
 */
document.addEventListener("DOMContentLoaded", async () => {
  const api = window.BigSkyAPI;
  const { escapeHtml, formatBytes, formatDate } = api;

  if (!api.getToken()) {
    window.location.href = "login.html";
    return;
  }

  const state = {
    user: api.getUser(),
    files: [],
    stats: null,
    selectedMetadataFileId: null,
    viewMode: "table", // "table" | "grid"
    uploadQueue: [], // { id, file, status, progress, error }
    isUploading: false,
    pendingDeleteFile: null,
    previewBlobUrl: null,
    previewFile: null,
  };

  const VIEW_TITLES = {
    overview: "Overview",
    files: "My Files",
    upload: "Upload Files",
    recent: "Recent Files",
    metadata: "File Metadata",
    settings: "Settings",
  };

  // DOM References
  const sidebar = document.getElementById("sidebar");
  const sidebarBackdrop = document.getElementById("sidebarBackdrop");
  const topbarTitle = document.getElementById("topbarTitle");
  const toastContainer = document.getElementById("toastContainer");

  function showToast(message, type = "info") {
    const toast = document.createElement("div");
    toast.className = `toast ${type}`;
    toast.textContent = message;
    toastContainer.appendChild(toast);
    setTimeout(() => {
      toast.style.opacity = "0";
      toast.style.transform = "translateX(16px)";
      toast.style.transition = "all 0.2s ease";
      setTimeout(() => toast.remove(), 220);
    }, 3400);
  }

  function closeSidebarMobile() {
    sidebar.classList.remove("open");
    sidebarBackdrop.classList.remove("open");
  }

  function switchView(viewName) {
    document.querySelectorAll(".sidebar-item-btn[data-view]").forEach((btn) => {
      btn.classList.toggle("active", btn.dataset.view === viewName);
    });
    document.querySelectorAll(".view-panel").forEach((panel) => {
      panel.classList.toggle("active", panel.id === `view-${viewName}`);
    });
    topbarTitle.textContent = VIEW_TITLES[viewName] || "Dashboard";
    closeSidebarMobile();

    if (viewName === "files") {
      loadFiles();
    } else if (viewName === "recent") {
      loadRecentFiles();
    } else if (viewName === "metadata") {
      renderMetadataPicker();
    } else if (viewName === "overview") {
      loadDashboardStats();
    }
  }

  // Sidebar & Navigation Bindings
  document.querySelectorAll(".sidebar-item-btn[data-view]").forEach((btn) => {
    btn.addEventListener("click", () => switchView(btn.dataset.view));
  });

  document.getElementById("sidebarToggleBtn").addEventListener("click", () => {
    sidebar.classList.toggle("open");
    sidebarBackdrop.classList.toggle("open");
  });
  sidebarBackdrop.addEventListener("click", closeSidebarMobile);

  document.getElementById("quickUploadTopBtn").addEventListener("click", () => switchView("upload"));
  document.getElementById("overviewQuickUploadBtn").addEventListener("click", () => switchView("upload"));
  document.getElementById("myFilesUploadBtn").addEventListener("click", () => switchView("upload"));
  document.getElementById("overviewManageFilesBtn").addEventListener("click", () => switchView("files"));
  document.getElementById("viewAllFilesLinkBtn").addEventListener("click", () => switchView("files"));

  // Helper: Badge classification by file category/extension
  function getExtInfo(file) {
    const parts = (file.file_name || "").split(".");
    const ext = parts.length > 1 ? parts.pop().slice(0, 4).toUpperCase() : "FILE";
    let cls = "";
    if (file.category === "Images") cls = "img";
    else if (file.category === "Documents") cls = "doc";
    else if (file.category === "Data & Sheets") cls = "data";
    else if (file.category === "Archives") cls = "zip";
    else if (file.category === "Media") cls = "media";
    return { ext, cls };
  }

  function renderActionButtons(file, compact = false) {
    const previewBtn = file.preview_supported
      ? `<button type="button" class="btn-icon" data-action="preview" data-id="${escapeHtml(file.id)}" title="Preview file">
           <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
             <path d="M1 12s4-8 11-8 11 8 11 8-4 8-11 8-11-8-11-8z"/><circle cx="12" cy="12" r="3"/>
           </svg>
         </button>`
      : "";

    const detailsBtn = compact
      ? ""
      : `<button type="button" class="btn-icon" data-action="details" data-id="${escapeHtml(file.id)}" title="View metadata details">
           <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
             <circle cx="12" cy="12" r="10"/><line x1="12" y1="16" x2="12" y2="12"/><line x1="12" y1="8" x2="12.01" y2="8"/>
           </svg>
         </button>`;

    return `
      <div class="action-group">
        ${previewBtn}
        <button type="button" class="btn-icon" data-action="download" data-id="${escapeHtml(file.id)}" title="Download file">
          <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
            <path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><polyline points="7 10 12 15 17 10"/><line x1="12" y1="15" x2="12" y2="3"/>
          </svg>
        </button>
        ${detailsBtn}
        <button type="button" class="btn-icon danger" data-action="delete" data-id="${escapeHtml(file.id)}" title="Delete file">
          <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
            <polyline points="3 6 5 6 21 6"/><path d="M19 6l-1 14a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2L5 6"/><path d="M10 11v6"/><path d="M14 11v6"/>
          </svg>
        </button>
      </div>
    `;
  }

  // Load User Profile
  async function loadUserProfile() {
    const user = await api.request("/auth/me");
    state.user = user;
    api.setSession(api.getToken(), user);

    document.getElementById("userAvatar").textContent = (user.username || "U").charAt(0).toUpperCase();
    document.getElementById("userDisplayName").textContent = user.username;
    document.getElementById("userDisplayEmail").textContent = user.email;

    document.getElementById("settingsUsername").textContent = user.username;
    document.getElementById("settingsEmail").textContent = user.email;
    document.getElementById("settingsCreatedAt").textContent = formatDate(user.created_at);
    document.getElementById("settingsUserId").textContent = user.id;
  }

  // Load Dashboard Stats
  async function loadDashboardStats() {
    try {
      const stats = await api.request("/dashboard/stats");
      state.stats = stats;

      document.getElementById("statTotalFiles").textContent = String(stats.total_files);
      document.getElementById("statStorageUsed").textContent = formatBytes(stats.total_storage_used);
      document.getElementById("statUsagePercentSub").textContent = `${stats.storage_usage_percent}% of quota`;
      document.getElementById("statRecentUploads").textContent = String(stats.recent_uploads_count);
      document.getElementById("statStorageAvailable").textContent = formatBytes(stats.storage_available);
      document.getElementById("statQuotaTotalSub").textContent = `${formatBytes(stats.storage_quota_bytes)} total capacity`;

      const pct = Math.min(100, stats.storage_usage_percent || 0);
      document.getElementById("overviewStorageBar").style.width = `${pct}%`;
      document.getElementById("overviewStorageDetail").textContent =
        `${formatBytes(stats.total_storage_used)} used of ${formatBytes(stats.storage_quota_bytes)} (${pct}%)`;

      document.getElementById("sidebarStoragePercent").textContent = `${pct}%`;
      document.getElementById("sidebarStorageBar").style.width = `${pct}%`;
      document.getElementById("sidebarStorageText").textContent =
        `${formatBytes(stats.total_storage_used)} / ${formatBytes(stats.storage_quota_bytes)}`;

      // Render Recent Files in Overview
      const overviewBody = document.getElementById("overviewRecentFilesBody");
      if (!stats.recent_files.length) {
        overviewBody.innerHTML = '<tr><td colspan="4" class="empty-state">No files uploaded yet. Click "Quick Upload" to get started.</td></tr>';
      } else {
        overviewBody.innerHTML = stats.recent_files
          .map((file) => {
            const { ext, cls } = getExtInfo(file);
            return `
              <tr>
                <td>
                  <div class="file-name-cell">
                    <span class="file-ext-badge ${cls}">${escapeHtml(ext)}</span>
                    <span>${escapeHtml(file.file_name)}</span>
                  </div>
                </td>
                <td>${escapeHtml(formatBytes(file.size_bytes))}</td>
                <td>${escapeHtml(formatDate(file.upload_date))}</td>
                <td>${renderActionButtons(file)}</td>
              </tr>
            `;
          })
          .join("");
      }

      // Render File Type Distribution
      const distList = document.getElementById("distributionList");
      if (!stats.file_type_distribution.length) {
        distList.innerHTML = '<div class="empty-state" style="padding: 1rem;">No files uploaded yet.</div>';
      } else {
        distList.innerHTML = stats.file_type_distribution
          .map(
            (item) => `
            <div>
              <div class="dist-item-top">
                <strong>${escapeHtml(item.category)} (${item.count})</strong>
                <span style="color: var(--text-muted);">${escapeHtml(formatBytes(item.size_bytes))} • ${item.percentage}%</span>
              </div>
              <div class="progress-track">
                <div class="progress-fill" style="width: ${item.percentage}%;"></div>
              </div>
            </div>
          `
          )
          .join("");
      }

      // Render Recent Activity
      const activityList = document.getElementById("activityList");
      if (!stats.recent_activity.length) {
        activityList.innerHTML = '<div class="empty-state" style="padding: 1rem;">No recorded activity yet.</div>';
      } else {
        activityList.innerHTML = stats.recent_activity
          .map(
            (act) => `
            <div class="activity-item">
              <span class="activity-dot ${escapeHtml(act.action)}"></span>
              <div>
                <div class="activity-text">
                  <strong style="text-transform: capitalize;">${escapeHtml(act.action.replace("_", " "))}</strong>
                  ${act.target_name ? `— ${escapeHtml(act.target_name)}` : ""}
                </div>
                <div class="activity-time">${escapeHtml(act.details || "")} • ${escapeHtml(formatDate(act.created_at))}</div>
              </div>
            </div>
          `
          )
          .join("");
      }
    } catch (err) {
      showToast(err.message || "Failed to load dashboard statistics.", "error");
    }
  }

  // Load All Files (My Files)
  async function loadFiles() {
    const search = document.getElementById("fileSearchInput").value.trim();
    const fileType = document.getElementById("fileTypeFilter").value;
    const sortBy = document.getElementById("fileSortBy").value;
    const sortOrder = document.getElementById("fileSortOrder").value;

    const params = new URLSearchParams({ sort_by: sortBy, sort_order: sortOrder });
    if (search) params.set("search", search);
    if (fileType && fileType !== "all") params.set("file_type", fileType);

    try {
      const data = await api.request(`/files?${params.toString()}`);
      state.files = data.files || [];
      renderMyFiles();
      renderMetadataPicker();
    } catch (err) {
      showToast(err.message || "Failed to load files.", "error");
    }
  }

  function renderMyFiles() {
    const tableBody = document.getElementById("myFilesTableBody");
    const gridContainer = document.getElementById("myFilesGridContainer");

    if (!state.files.length) {
      tableBody.innerHTML = '<tr><td colspan="6" class="empty-state">No matching files found.</td></tr>';
      gridContainer.innerHTML = '<div class="empty-state" style="grid-column: 1 / -1;">No matching files found.</div>';
      return;
    }

    tableBody.innerHTML = state.files
      .map((file) => {
        const { ext, cls } = getExtInfo(file);
        return `
          <tr>
            <td><span class="file-ext-badge ${cls}">${escapeHtml(ext)}</span></td>
            <td style="font-weight: 600;">${escapeHtml(file.file_name)}</td>
            <td>
              <div style="font-size: 0.85rem;">${escapeHtml(file.category)}</div>
              <div style="font-size: 0.74rem; color: var(--text-muted);">${escapeHtml(file.mime_type)}</div>
            </td>
            <td>${escapeHtml(formatBytes(file.size_bytes))}</td>
            <td>${escapeHtml(formatDate(file.upload_date))}</td>
            <td>${renderActionButtons(file)}</td>
          </tr>
        `;
      })
      .join("");

    gridContainer.innerHTML = state.files
      .map((file) => {
        const { ext, cls } = getExtInfo(file);
        return `
          <div class="file-grid-card">
            <div style="display: flex; align-items: center; justify-content: space-between;">
              <span class="file-ext-badge ${cls}">${escapeHtml(ext)}</span>
              <span style="font-size: 0.76rem; color: var(--text-muted);">${escapeHtml(formatBytes(file.size_bytes))}</span>
            </div>
            <div>
              <div class="file-grid-title">${escapeHtml(file.file_name)}</div>
              <div class="file-grid-meta">${escapeHtml(file.category)} • ${escapeHtml(formatDate(file.upload_date))}</div>
            </div>
            ${renderActionButtons(file)}
          </div>
        `;
      })
      .join("");
  }

  async function loadRecentFiles() {
    try {
      const data = await api.request("/files?sort_by=date&sort_order=desc");
      const files = (data.files || []).slice(0, 20);
      const tbody = document.getElementById("recentFilesTableBody");
      if (!files.length) {
        tbody.innerHTML = '<tr><td colspan="6" class="empty-state">No recent files available.</td></tr>';
        return;
      }
      tbody.innerHTML = files
        .map((file) => {
          const { ext, cls } = getExtInfo(file);
          return `
            <tr>
              <td><span class="file-ext-badge ${cls}">${escapeHtml(ext)}</span></td>
              <td style="font-weight: 600;">${escapeHtml(file.file_name)}</td>
              <td>${escapeHtml(file.category)}</td>
              <td>${escapeHtml(formatBytes(file.size_bytes))}</td>
              <td>${escapeHtml(formatDate(file.upload_date))}</td>
              <td>${renderActionButtons(file)}</td>
            </tr>
          `;
        })
        .join("");
    } catch (err) {
      showToast(err.message || "Failed to load recent files.", "error");
    }
  }

  // File Filter / Sort Listeners
  let searchDebounce = null;
  document.getElementById("fileSearchInput").addEventListener("input", () => {
    clearTimeout(searchDebounce);
    searchDebounce = setTimeout(loadFiles, 250);
  });
  document.getElementById("fileTypeFilter").addEventListener("change", loadFiles);
  document.getElementById("fileSortBy").addEventListener("change", loadFiles);
  document.getElementById("fileSortOrder").addEventListener("change", loadFiles);
  document.getElementById("refreshRecentBtn").addEventListener("click", loadRecentFiles);

  const toggleViewBtn = document.getElementById("toggleViewModeBtn");
  toggleViewBtn.addEventListener("click", () => {
    state.viewMode = state.viewMode === "table" ? "grid" : "table";
    document.getElementById("myFilesTableContainer").style.display = state.viewMode === "table" ? "block" : "none";
    document.getElementById("myFilesGridContainer").style.display = state.viewMode === "grid" ? "grid" : "none";
    toggleViewBtn.textContent = state.viewMode === "table" ? "Grid View" : "Table View";
  });

  // Metadata Explorer
  function renderMetadataPicker() {
    const picker = document.getElementById("metadataPickerList");
    const filter = document.getElementById("metadataSearchInput").value.trim().toLowerCase();
    const list = state.files.filter((f) => f.file_name.toLowerCase().includes(filter));

    if (!list.length) {
      picker.innerHTML = '<div class="empty-state" style="padding: 1rem;">No files available.</div>';
      return;
    }

    picker.innerHTML = list
      .map(
        (file) => `
        <button type="button" class="metadata-picker-item ${file.id === state.selectedMetadataFileId ? "active" : ""}" data-meta-id="${escapeHtml(file.id)}">
          <div style="font-weight: 600; font-size: 0.88rem; word-break: break-word;">${escapeHtml(file.file_name)}</div>
          <div style="font-size: 0.74rem; color: var(--text-muted);">${escapeHtml(formatBytes(file.size_bytes))} • ${escapeHtml(file.category)}</div>
        </button>
      `
      )
      .join("");
  }

  document.getElementById("metadataSearchInput").addEventListener("input", renderMetadataPicker);

  document.getElementById("metadataPickerList").addEventListener("click", (e) => {
    const btn = e.target.closest("[data-meta-id]");
    if (btn) {
      openFileMetadata(btn.dataset.metaId, false);
    }
  });

  async function openFileMetadata(fileId, navigateToView = true) {
    state.selectedMetadataFileId = fileId;
    if (navigateToView) {
      switchView("metadata");
    }
    renderMetadataPicker();

    try {
      const meta = await api.request(`/files/${encodeURIComponent(fileId)}`);
      document.getElementById("metadataEmptyState").style.display = "none";
      document.getElementById("metadataFieldsGrid").style.display = "grid";
      document.getElementById("metadataActionButtons").style.display = "flex";

      document.getElementById("metaFileName").textContent = meta.file_name;
      document.getElementById("metaFileSize").textContent = `${formatBytes(meta.file_size)} (${meta.file_size.toLocaleString()} bytes)`;
      document.getElementById("metaMimeType").textContent = meta.mime_type;
      document.getElementById("metaUploadDate").textContent = formatDate(meta.upload_date);
      document.getElementById("metaLastModified").textContent = formatDate(meta.last_modified_date);
      document.getElementById("metaEtag").textContent = meta.etag || "N/A";
      document.getElementById("metaBucket").textContent = meta.storage_bucket;
      document.getElementById("metaObjectKey").textContent = meta.object_key;

      const metaPreviewBtn = document.getElementById("metaPreviewBtn");
      metaPreviewBtn.style.display = meta.preview_supported ? "inline-flex" : "none";
      metaPreviewBtn.onclick = () => openPreviewModal({
        id: meta.id,
        file_name: meta.file_name,
        mime_type: meta.mime_type,
        size_bytes: meta.file_size,
        preview_supported: meta.preview_supported,
      });
      document.getElementById("metaDownloadBtn").onclick = () => triggerDownload(meta.id, meta.file_name);
      document.getElementById("metaDeleteBtn").onclick = () => openDeleteModal({ id: meta.id, file_name: meta.file_name });
    } catch (err) {
      showToast(err.message || "Failed to load file metadata.", "error");
    }
  }

  // Delegated File Actions (Preview, Download, Details, Delete)
  document.addEventListener("click", (e) => {
    const btn = e.target.closest("[data-action][data-id]");
    if (!btn) return;
    const action = btn.dataset.action;
    const fileId = btn.dataset.id;
    const file =
      state.files.find((f) => f.id === fileId) ||
      (state.stats && state.stats.recent_files.find((f) => f.id === fileId));

    if (!file) return;

    if (action === "preview") {
      openPreviewModal(file);
    } else if (action === "download") {
      triggerDownload(file.id, file.file_name);
    } else if (action === "details") {
      openFileMetadata(file.id, true);
    } else if (action === "delete") {
      openDeleteModal(file);
    }
  });

  // Download File preserving original filename
  async function triggerDownload(fileId, fileName) {
    try {
      showToast(`Preparing download for "${fileName}"...`, "info");
      const { blob } = await api.fetchFileBlob(fileId, false);
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = fileName;
      document.body.appendChild(link);
      link.click();
      link.remove();
      setTimeout(() => URL.revokeObjectURL(url), 1500);
      showToast(`Downloaded "${fileName}".`, "success");
      loadDashboardStats();
    } catch (err) {
      showToast(err.message || "Failed to download file.", "error");
    }
  }

  // File Preview Modal
  const previewModal = document.getElementById("previewModal");
  const previewBody = document.getElementById("previewModalBody");

  function closePreviewModal() {
    previewModal.classList.remove("open");
    previewBody.innerHTML = "";
    if (state.previewBlobUrl) {
      URL.revokeObjectURL(state.previewBlobUrl);
      state.previewBlobUrl = null;
    }
    state.previewFile = null;
  }

  async function openPreviewModal(file) {
    state.previewFile = file;
    document.getElementById("previewModalTitle").textContent = file.file_name;
    document.getElementById("previewModalSub").textContent = `${file.mime_type} • ${formatBytes(file.size_bytes)}`;
    previewBody.innerHTML = '<div style="display:flex;align-items:center;gap:0.6rem;color:var(--text-muted);"><span class="spinner"></span> Loading preview...</div>';
    previewModal.classList.add("open");

    document.getElementById("previewDownloadBtn").onclick = () => triggerDownload(file.id, file.file_name);

    try {
      const { blob, contentType } = await api.fetchFileBlob(file.id, true);
      const mime = (contentType || file.mime_type || "").toLowerCase();

      if (mime.startsWith("text/") || mime === "application/json" || mime === "application/xml" || mime === "application/javascript") {
        const text = await blob.text();
        const pre = document.createElement("pre");
        pre.textContent = text.slice(0, 200000);
        previewBody.innerHTML = "";
        previewBody.appendChild(pre);
        return;
      }

      const blobUrl = URL.createObjectURL(blob);
      state.previewBlobUrl = blobUrl;

      if (mime.startsWith("image/")) {
        previewBody.innerHTML = "";
        const img = document.createElement("img");
        img.src = blobUrl;
        img.alt = file.file_name;
        previewBody.appendChild(img);
      } else if (mime === "application/pdf") {
        previewBody.innerHTML = "";
        const iframe = document.createElement("iframe");
        iframe.src = blobUrl;
        iframe.title = file.file_name;
        previewBody.appendChild(iframe);
      } else if (mime.startsWith("video/")) {
        previewBody.innerHTML = "";
        const video = document.createElement("video");
        video.src = blobUrl;
        video.controls = true;
        video.style.maxWidth = "100%";
        video.style.maxHeight = "60vh";
        previewBody.appendChild(video);
      } else if (mime.startsWith("audio/")) {
        previewBody.innerHTML = "";
        const audio = document.createElement("audio");
        audio.src = blobUrl;
        audio.controls = true;
        previewBody.appendChild(audio);
      } else {
        previewBody.innerHTML = '<div class="empty-state">Preview is not supported for this file format. Use "Download Original" below.</div>';
      }
    } catch (err) {
      previewBody.innerHTML = `<div class="empty-state" style="color:#fca5a5;">${escapeHtml(err.message || "Could not preview file.")}</div>`;
    }
  }

  document.getElementById("closePreviewModalBtn").addEventListener("click", closePreviewModal);
  document.getElementById("previewCloseFooterBtn").addEventListener("click", closePreviewModal);

  // Delete Confirmation Modal
  const deleteModal = document.getElementById("deleteModal");
  const confirmDeleteBtn = document.getElementById("confirmDeleteBtn");

  function openDeleteModal(file) {
    state.pendingDeleteFile = file;
    document.getElementById("deleteFileNameText").textContent = file.file_name;
    deleteModal.classList.add("open");
  }

  function closeDeleteModal() {
    state.pendingDeleteFile = null;
    deleteModal.classList.remove("open");
    confirmDeleteBtn.disabled = false;
    confirmDeleteBtn.textContent = "Delete File";
  }

  document.getElementById("closeDeleteModalBtn").addEventListener("click", closeDeleteModal);
  document.getElementById("cancelDeleteBtn").addEventListener("click", closeDeleteModal);

  confirmDeleteBtn.addEventListener("click", async () => {
    if (!state.pendingDeleteFile) return;
    const target = state.pendingDeleteFile;
    confirmDeleteBtn.disabled = true;
    confirmDeleteBtn.innerHTML = '<span class="spinner"></span> Deleting...';

    try {
      await api.request(`/files/${encodeURIComponent(target.id)}`, { method: "DELETE" });
      showToast(`Deleted "${target.file_name}" from MinIO storage.`, "success");
      if (state.selectedMetadataFileId === target.id) {
        state.selectedMetadataFileId = null;
        document.getElementById("metadataEmptyState").style.display = "block";
        document.getElementById("metadataFieldsGrid").style.display = "none";
        document.getElementById("metadataActionButtons").style.display = "none";
      }
      closeDeleteModal();
      await Promise.all([loadFiles(), loadDashboardStats(), loadRecentFiles()]);
    } catch (err) {
      showToast(err.message || "Failed to delete file.", "error");
      confirmDeleteBtn.disabled = false;
      confirmDeleteBtn.textContent = "Delete File";
    }
  });

  // Upload Module (Drag & Drop + Multi-File + Progress)
  const dropzone = document.getElementById("uploadDropzone");
  const fileInputHidden = document.getElementById("fileInputHidden");
  const browseFilesBtn = document.getElementById("browseFilesBtn");
  const uploadQueueList = document.getElementById("uploadQueueList");
  const uploadControlsBar = document.getElementById("uploadControlsBar");
  const startUploadBtn = document.getElementById("startUploadBtn");
  const clearQueueBtn = document.getElementById("clearQueueBtn");

  function addFilesToQueue(fileList) {
    const incoming = Array.from(fileList || []);
    if (!incoming.length) return;

    incoming.forEach((file) => {
      state.uploadQueue.push({
        id: `${Date.now()}-${Math.random().toString(16).slice(2)}`,
        file,
        status: "queued", // queued | uploading | done | error
        progress: 0,
        error: null,
      });
    });
    renderUploadQueue();
  }

  function renderUploadQueue() {
    if (!state.uploadQueue.length) {
      uploadControlsBar.style.display = "none";
      uploadQueueList.innerHTML = "";
      return;
    }

    uploadControlsBar.style.display = "flex";
    const totalBytes = state.uploadQueue.reduce((sum, item) => sum + item.file.size, 0);
    const pendingCount = state.uploadQueue.filter((i) => i.status === "queued" || i.status === "error").length;
    document.getElementById("uploadQueueSummary").textContent =
      `${state.uploadQueue.length} file(s) • ${formatBytes(totalBytes)} total (${pendingCount} ready)`;

    startUploadBtn.disabled = state.isUploading || pendingCount === 0;
    clearQueueBtn.disabled = state.isUploading;

    uploadQueueList.innerHTML = state.uploadQueue
      .map((item) => {
        const mimeDisplay = item.file.type || "Auto-detected on upload";
        let statusBadge = `<span style="color: var(--text-muted); font-size: 0.8rem;">Ready</span>`;
        if (item.status === "uploading") {
          statusBadge = `<span style="color: var(--accent-blue); font-size: 0.8rem;">Uploading ${item.progress}%</span>`;
        } else if (item.status === "done") {
          statusBadge = `<span style="color: #6ee7b7; font-size: 0.8rem;">Uploaded</span>`;
        } else if (item.status === "error") {
          statusBadge = `<span style="color: #fca5a5; font-size: 0.8rem;">${escapeHtml(item.error || "Failed")}</span>`;
        }

        const removeBtn =
          item.status !== "uploading"
            ? `<button type="button" class="btn-icon danger" data-remove-queue="${escapeHtml(item.id)}" title="Remove">&times;</button>`
            : "";

        return `
          <div class="upload-queue-item">
            <div class="upload-queue-top">
              <div>
                <div style="font-weight: 600; font-size: 0.92rem;">${escapeHtml(item.file.name)}</div>
                <div style="font-size: 0.76rem; color: var(--text-muted);">${escapeHtml(formatBytes(item.file.size))} • ${escapeHtml(mimeDisplay)}</div>
              </div>
              <div style="display: flex; align-items: center; gap: 0.65rem;">
                ${statusBadge}
                ${removeBtn}
              </div>
            </div>
            <div class="progress-track">
              <div class="progress-fill" style="width: ${item.progress}%;"></div>
            </div>
          </div>
        `;
      })
      .join("");
  }

  uploadQueueList.addEventListener("click", (e) => {
    const btn = e.target.closest("[data-remove-queue]");
    if (!btn || state.isUploading) return;
    state.uploadQueue = state.uploadQueue.filter((item) => item.id !== btn.dataset.removeQueue);
    renderUploadQueue();
  });

  browseFilesBtn.addEventListener("click", (e) => {
    e.stopPropagation();
    fileInputHidden.click();
  });

  dropzone.addEventListener("click", () => fileInputHidden.click());

  fileInputHidden.addEventListener("change", () => {
    addFilesToQueue(fileInputHidden.files);
    fileInputHidden.value = "";
  });

  dropzone.addEventListener("dragover", (e) => {
    e.preventDefault();
    dropzone.classList.add("dragover");
  });

  dropzone.addEventListener("dragleave", () => {
    dropzone.classList.remove("dragover");
  });

  dropzone.addEventListener("drop", (e) => {
    e.preventDefault();
    dropzone.classList.remove("dragover");
    addFilesToQueue(e.dataTransfer.files);
  });

  clearQueueBtn.addEventListener("click", () => {
    if (state.isUploading) return;
    state.uploadQueue = [];
    renderUploadQueue();
  });

  startUploadBtn.addEventListener("click", async () => {
    if (state.isUploading) return;
    state.isUploading = true;
    startUploadBtn.disabled = true;
    startUploadBtn.innerHTML = '<span class="spinner"></span> Uploading...';

    let successCount = 0;
    let failCount = 0;

    for (const item of state.uploadQueue) {
      if (item.status === "done") continue;
      item.status = "uploading";
      item.progress = 0;
      item.error = null;
      renderUploadQueue();

      try {
        await api.uploadFileWithProgress(item.file, (pct) => {
          item.progress = pct;
          renderUploadQueue();
        });
        item.status = "done";
        item.progress = 100;
        successCount++;
      } catch (err) {
        item.status = "error";
        item.error = err.message || "Upload failed";
        failCount++;
      }
      renderUploadQueue();
    }

    state.isUploading = false;
    startUploadBtn.textContent = "Upload All Files";
    renderUploadQueue();

    if (successCount > 0) {
      showToast(`Uploaded ${successCount} file(s) to MinIO storage.`, "success");
      await Promise.all([loadDashboardStats(), loadFiles(), loadRecentFiles()]);
    }
    if (failCount > 0) {
      showToast(`${failCount} file(s) failed to upload.`, "error");
    }
  });

  // Settings: Change Password
  const changePasswordForm = document.getElementById("changePasswordForm");
  const settingsAlert = document.getElementById("settingsAlert");

  changePasswordForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    settingsAlert.className = "alert";
    const current_password = document.getElementById("currentPassword").value;
    const new_password = document.getElementById("newPassword").value;
    const confirm_new_password = document.getElementById("confirmNewPassword").value;
    const saveBtn = document.getElementById("savePasswordBtn");

    if (new_password.length < 8) {
      settingsAlert.textContent = "New password must be at least 8 characters long.";
      settingsAlert.className = "alert show alert-error";
      return;
    }
    if (new_password !== confirm_new_password) {
      settingsAlert.textContent = "New passwords do not match.";
      settingsAlert.className = "alert show alert-error";
      return;
    }

    saveBtn.disabled = true;
    saveBtn.innerHTML = '<span class="spinner"></span> Updating...';

    try {
      const res = await api.request("/auth/password", {
        method: "PUT",
        body: JSON.stringify({ current_password, new_password, confirm_new_password }),
      });
      settingsAlert.textContent = res.message || "Password updated successfully.";
      settingsAlert.className = "alert show alert-success";
      changePasswordForm.reset();
      showToast("Password updated successfully.", "success");
      loadDashboardStats();
    } catch (err) {
      settingsAlert.textContent = err.message || "Could not update password.";
      settingsAlert.className = "alert show alert-error";
    } finally {
      saveBtn.disabled = false;
      saveBtn.textContent = "Update Password";
    }
  });

  // Logout
  document.getElementById("logoutBtn").addEventListener("click", async () => {
    try {
      await api.request("/auth/logout", { method: "POST", skipAuthRedirect: true });
    } catch {
      // Ignore network errors on logout and clear local session regardless
    }
    api.clearSession();
    window.location.href = "login.html";
  });

  // Initial Load
  try {
    await loadUserProfile();
    await Promise.all([loadDashboardStats(), loadFiles()]);
  } catch (err) {
    showToast(err.message || "Failed to initialize dashboard.", "error");
  }
});
