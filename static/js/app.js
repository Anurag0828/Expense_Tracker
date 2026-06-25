/**
 * Multi-Modal AI Expense Pipeline — Frontend Application
 *
 * Handles: ZIP upload, WebSocket progress, state transitions, Excel download
 */

// ─── State ────────────────────────────────────────
let currentTaskId = null;
let selectedFileId = null;
let selectedFileName = null;
let selectedLocalFile = null;
let ws = null;

// ─── DOM Elements ─────────────────────────────────
const sections = {
    upload: document.getElementById('upload-section'),
    processing: document.getElementById('processing-section'),
    complete: document.getElementById('complete-section'),
    error: document.getElementById('error-section'),
};

const gdriveLoading = document.getElementById('gdrive-loading');
const gdriveFileList = document.getElementById('gdrive-file-list');
const gdriveEmpty = document.getElementById('gdrive-empty');
const processBtn = document.getElementById('process-btn');
const downloadBtn = document.getElementById('download-btn');
const newUploadBtn = document.getElementById('new-upload-btn');
const retryBtn = document.getElementById('retry-btn');

// Local Upload Elements
const tabBtns = document.querySelectorAll('.tab-btn');
const tabContents = document.querySelectorAll('.tab-content');
const dropZone = document.getElementById('upload-form');
const fileInput = document.getElementById('file-input');
const filePreview = document.getElementById('file-preview');
const previewFilename = document.getElementById('preview-filename');
const previewFilesize = document.getElementById('preview-filesize');
const clearFileBtn = document.getElementById('clear-file-btn');
const uploadBtn = document.getElementById('upload-btn');

// ─── Section Management ───────────────────────────
function showSection(name) {
    Object.entries(sections).forEach(([key, el]) => {
        el.classList.toggle('active', key === name);
    });
}

// ─── Google Drive File Listing ─────────────────────
async function loadGDriveFiles() {
    gdriveLoading.classList.remove('hidden');
    gdriveFileList.classList.add('hidden');
    gdriveEmpty.classList.add('hidden');
    processBtn.disabled = true;
    selectedFileId = null;
    selectedFileName = null;

    try {
        const controller = new AbortController();
        const timeoutId = setTimeout(() => controller.abort(), 15000);
        
        const response = await fetch('/api/gdrive/files', { signal: controller.signal });
        clearTimeout(timeoutId);
        
        if (!response.ok) {
            throw new Error('Failed to load files from Google Drive');
        }
        
        const files = await response.json();
        gdriveLoading.classList.add('hidden');
        
        if (files.length === 0) {
            gdriveEmpty.classList.remove('hidden');
            return;
        }

        gdriveFileList.innerHTML = '';
        files.forEach((file) => {
            const item = document.createElement('div');
            item.className = 'gdrive-file-item';
            item.dataset.id = file.id;
            item.dataset.name = file.name;
            
            // Format size
            const sizeStr = formatFileSize(file.size);
            const dateStr = file.formatted_date ? `(${file.formatted_date})` : '';

            item.innerHTML = `
                <div class="gdrive-file-icon">📦</div>
                <div class="gdrive-file-details">
                    <p class="gdrive-file-name">${file.name}</p>
                    <div class="gdrive-file-meta">
                        <span class="gdrive-file-date">${dateStr}</span>
                        <span class="gdrive-file-size">${sizeStr}</span>
                    </div>
                </div>
            `;

            item.addEventListener('click', () => {
                // Remove selected class from others
                document.querySelectorAll('.gdrive-file-item').forEach(el => el.classList.remove('selected'));
                // Add to this one
                item.classList.add('selected');
                selectedFileId = file.id;
                selectedFileName = file.name;
                processBtn.disabled = false;
            });

            gdriveFileList.appendChild(item);
        });

        gdriveFileList.classList.remove('hidden');

    } catch (error) {
        gdriveLoading.classList.add('hidden');
        gdriveEmpty.classList.remove('hidden');
        if (error.name === 'AbortError') {
            gdriveEmpty.querySelector('p').textContent = 'Request timed out. Google Drive fetch is slow or blocked.';
        } else {
            gdriveEmpty.querySelector('p').textContent = `Error: ${error.message}`;
        }
    }
}

// Load files on DOMContentLoaded
document.addEventListener('DOMContentLoaded', loadGDriveFiles);

// ─── Tabs ─────────────────────────────────────────
tabBtns.forEach(btn => {
    btn.addEventListener('click', () => {
        tabBtns.forEach(b => b.classList.remove('active'));
        tabContents.forEach(c => c.classList.remove('active'));
        
        btn.classList.add('active');
        document.getElementById(btn.dataset.tab).classList.add('active');
    });
});

// ─── Local File Upload ────────────────────────────
function handleLocalFile(file) {
    if (!file) return;
    if (!file.name.toLowerCase().endsWith('.zip')) {
        alert('Please select a ZIP file');
        return;
    }
    
    selectedLocalFile = file;
    dropZone.classList.add('hidden');
    filePreview.classList.remove('hidden');
    previewFilename.textContent = file.name;
    previewFilesize.textContent = formatFileSize(file.size);
    uploadBtn.disabled = false;
}

if (fileInput) {
    fileInput.addEventListener('change', (e) => {
        handleLocalFile(e.target.files[0]);
    });
}

if (dropZone) {
    dropZone.addEventListener('click', () => {
        if (fileInput) fileInput.click();
    });

    dropZone.addEventListener('dragover', (e) => {
        e.preventDefault();
        dropZone.classList.add('drag-over');
    });

    dropZone.addEventListener('dragleave', () => {
        dropZone.classList.remove('drag-over');
    });

    dropZone.addEventListener('drop', (e) => {
        e.preventDefault();
        dropZone.classList.remove('drag-over');
        if (e.dataTransfer.files.length) {
            handleLocalFile(e.dataTransfer.files[0]);
        }
    });
}

if (clearFileBtn) {
    clearFileBtn.addEventListener('click', () => {
        selectedLocalFile = null;
        if (fileInput) fileInput.value = '';
        if (filePreview) filePreview.classList.add('hidden');
        if (dropZone) dropZone.classList.remove('hidden');
        if (uploadBtn) uploadBtn.disabled = true;
    });
}

if (uploadBtn) {
    uploadBtn.addEventListener('click', async () => {
        if (!selectedLocalFile) return;

        uploadBtn.disabled = true;
        uploadBtn.innerHTML = `
            <svg class="spinner" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                <path d="M21 12a9 9 0 11-6.219-8.56"/>
            </svg>
            <span>Uploading...</span>
        `;

        const formData = new FormData();
        formData.append('file', selectedLocalFile);

        try {
            const response = await fetch('/api/upload', {
                method: 'POST',
                body: formData
            });

            if (!response.ok) {
                const err = await response.json();
                throw new Error(err.detail || 'Upload failed');
            }

            const task = await response.json();
            currentTaskId = task.id;

            // Switch to processing view
            document.getElementById('processing-filename').textContent = selectedLocalFile.name;
            showSection('processing');
            resetStages();

            connectWebSocket(task.id);
            startPolling(task.id);

        } catch (error) {
            showError(error.message);
        }
    });
}

// ─── Process Selected Document ─────────────────────
processBtn.addEventListener('click', async () => {
    if (!selectedFileId) return;

    processBtn.disabled = true;
    processBtn.innerHTML = `
        <svg class="spinner" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
            <path d="M21 12a9 9 0 11-6.219-8.56"/>
        </svg>
        <span>Processing...</span>
    `;

    try {
        const response = await fetch(`/api/gdrive/process/${selectedFileId}`, {
            method: 'POST',
        });

        if (!response.ok) {
            const err = await response.json();
            throw new Error(err.detail || 'Failed to start processing');
        }

        const task = await response.json();
        currentTaskId = task.id;

        // Switch to processing view
        document.getElementById('processing-filename').textContent = selectedFileName;
        showSection('processing');
        resetStages();

        // Connect WebSocket for progress
        connectWebSocket(task.id);

        // Also poll for status as fallback
        startPolling(task.id);

    } catch (error) {
        showError(error.message);
    }
});

// ─── WebSocket Progress ───────────────────────────
function connectWebSocket(taskId) {
    const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
    const wsUrl = `${protocol}//${window.location.host}/ws/progress/${taskId}`;

    ws = new WebSocket(wsUrl);

    ws.onmessage = (event) => {
        if (event.data === 'pong' || event.data === 'ping') return;
        try {
            const data = JSON.parse(event.data);
            handleProgressUpdate(data);
        } catch (e) {
            console.error('Error parsing WS message:', e, event.data);
        }
    };

    ws.onerror = (error) => {
        console.warn('WebSocket error:', error);
    };

    ws.onclose = () => {
        console.log('WebSocket closed');
    };

    // Keepalive ping every 25 seconds
    const pingInterval = setInterval(() => {
        if (ws && ws.readyState === WebSocket.OPEN) {
            ws.send('ping');
        } else {
            clearInterval(pingInterval);
        }
    }, 25000);
}

function handleProgressUpdate(data) {
    const { stage, progress, message, current, total } = data;

    // Update progress ring
    updateProgressRing(progress);

    // Update stages
    updateStages(stage);

    // Update live message
    document.getElementById('live-message-text').textContent = message;

    // Check for completion
    if (stage === 'completed') {
        setTimeout(() => showComplete(), 800);
    } else if (stage === 'failed') {
        showError(message);
    }
}

function updateProgressRing(pct) {
    const circle = document.getElementById('progress-circle');
    const circumference = 2 * Math.PI * 52; // r=52
    const offset = circumference - (pct / 100) * circumference;
    circle.style.strokeDashoffset = offset;
    document.getElementById('progress-pct').textContent = `${Math.round(pct)}%`;
}

function resetStages() {
    document.querySelectorAll('.stage').forEach(el => {
        el.classList.remove('active', 'completed');
        el.querySelector('.stage-status').textContent = 'Waiting';
    });
    updateProgressRing(0);
}

const stageOrder = [
    'downloading_gdrive', 'extracting_zip', 'checking_index', 'ocr_processing',
    'vlm_verifying', 'chat_parsing', 'deduplicating', 'generating_excel'
];

function updateStages(currentStage) {
    const currentIndex = stageOrder.indexOf(currentStage);

    document.querySelectorAll('.stage').forEach((el) => {
        const stageKey = el.dataset.stage;
        const stageIndex = stageOrder.indexOf(stageKey);

        if (stageIndex < currentIndex) {
            el.classList.remove('active');
            el.classList.add('completed');
            el.querySelector('.stage-status').textContent = 'Done';
        } else if (stageKey === currentStage) {
            el.classList.add('active');
            el.classList.remove('completed');
            el.querySelector('.stage-status').textContent = 'In Progress';
        } else {
            el.classList.remove('active', 'completed');
            el.querySelector('.stage-status').textContent = 'Waiting';
        }
    });
}

// ─── Polling Fallback ─────────────────────────────
let pollTimer = null;

function startPolling(taskId) {
    pollTimer = setInterval(async () => {
        try {
            const res = await fetch(`/api/tasks/${taskId}`);
            if (!res.ok) return;
            const task = await res.json();

            updateProgressRing(task.progress);
            updateStages(task.current_stage);

            if (task.status === 'completed') {
                clearInterval(pollTimer);
                showComplete();
            } else if (task.status === 'failed') {
                clearInterval(pollTimer);
                showError(task.error_message || 'Processing failed');
            }
        } catch (e) {
            console.warn('Polling error:', e);
        }
    }, 2000);
}

// ─── Complete State ───────────────────────────────
async function showComplete() {
    if (pollTimer) clearInterval(pollTimer);
    if (ws) ws.close();

    try {
        // Fetch task details
        const res = await fetch(`/api/tasks/${currentTaskId}`);
        const task = await res.json();

        // Fetch expenses
        const expRes = await fetch(`/api/tasks/${currentTaskId}/expenses`);
        const expenses = await expRes.json();

        // Update stats
        document.getElementById('stat-transactions').textContent = expenses.length;
        document.getElementById('stat-images').textContent = task.processed_images || 0;
        document.getElementById('stat-dedup').textContent = task.duplicates_removed || 0;

        const totalAmount = expenses.reduce((sum, e) => sum + (e.amount || 0), 0);
        document.getElementById('stat-amount').textContent = `₹${totalAmount.toLocaleString('en-IN', { minimumFractionDigits: 0, maximumFractionDigits: 2 })}`;

        // Update summary text
        const summaryText = document.getElementById('complete-summary-text');
        if (summaryText) {
            summaryText.textContent = `Successfully extracted ${expenses.length} transactions to CSV/Excel format.`;
        }

        // Build preview table
        const tbody = document.getElementById('expense-table-body');
        tbody.innerHTML = '';
        expenses.slice(0, 20).forEach((expense, idx) => {
            const conf = (expense.confidence * 100).toFixed(0);
            let confClass = 'confidence-high';
            if (conf < 75) confClass = 'confidence-low';
            else if (conf < 90) confClass = 'confidence-medium';

            const row = document.createElement('tr');
            row.innerHTML = `
                <td>${idx + 1}</td>
                <td>${expense.date || '—'}</td>
                <td>${expense.vendor_name || expense.description?.substring(0, 30) || '—'}</td>
                <td style="font-weight:600">₹${(expense.amount || 0).toLocaleString('en-IN')}</td>
                <td>${(expense.source_type || '').replace('_', ' ')}</td>
                <td><span class="confidence-badge ${confClass}">${conf}%</span></td>
            `;
            tbody.appendChild(row);
        });

        if (expenses.length > 20) {
            const moreRow = document.createElement('tr');
            moreRow.innerHTML = `<td colspan="6" style="text-align:center;color:var(--text-muted);padding:16px;">
                + ${expenses.length - 20} more transactions in Excel
            </td>`;
            tbody.appendChild(moreRow);
        }

    } catch (e) {
        console.warn('Error loading results:', e);
    }

    showSection('complete');
}

// ─── Download ─────────────────────────────────────
downloadBtn.addEventListener('click', () => {
    if (currentTaskId) {
        window.open(`/api/download/${currentTaskId}`, '_blank');
    }
});

// ─── New Upload ───────────────────────────────────
newUploadBtn.addEventListener('click', resetToUpload);
retryBtn.addEventListener('click', resetToUpload);

function resetToUpload() {
    currentTaskId = null;
    selectedFileId = null;
    selectedFileName = null;
    processBtn.disabled = true;
    processBtn.innerHTML = `
        <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
            <polygon points="5 3 19 12 5 21 5 3"/>
        </svg>
        <span>Process Selected Document</span>
    `;

    // Reset local upload
    selectedLocalFile = null;
    if (fileInput) fileInput.value = '';
    if (filePreview) filePreview.classList.add('hidden');
    if (dropZone) dropZone.classList.remove('hidden');
    if (uploadBtn) {
        uploadBtn.disabled = true;
        uploadBtn.innerHTML = `
            <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                <polygon points="5 3 19 12 5 21 5 3"/>
            </svg>
            <span>Upload & Process Document</span>
        `;
    }

    showSection('upload');
    loadGDriveFiles();
}

// ─── Error State ──────────────────────────────────
function showError(message) {
    if (pollTimer) clearInterval(pollTimer);
    if (ws) ws.close();
    document.getElementById('error-message').textContent = message;
    showSection('error');
}

// ─── Utilities ────────────────────────────────────
function formatFileSize(bytes) {
    if (bytes === 0) return '0 Bytes';
    const k = 1024;
    const sizes = ['Bytes', 'KB', 'MB', 'GB'];
    const i = Math.floor(Math.log(bytes) / Math.log(k));
    return parseFloat((bytes / Math.pow(k, i)).toFixed(1)) + ' ' + sizes[i];
}

// Add spinner animation CSS dynamically
const style = document.createElement('style');
style.textContent = `
    .spinner {
        animation: spin 1s linear infinite;
    }
    @keyframes spin {
        from { transform: rotate(0deg); }
        to { transform: rotate(360deg); }
    }
`;
document.head.appendChild(style);
