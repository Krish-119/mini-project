/* frontend/js/app.js */

(() => {
    const API_BASE = window.location.origin;
    const refreshBtn = document.getElementById('refresh-btn');
    const themeToggle = document.getElementById('theme-toggle');
    const pageTitle = document.getElementById('page-title');
    const navItems = document.querySelectorAll('.nav-item');
    const tabContents = document.querySelectorAll('.tab-content');
    const proxyStatusSpan = document.getElementById('proxy-status');

    // Request Tester elements
    const urlInput = document.getElementById('url-input');
    const goBtn = document.getElementById('go-btn');
    const previewFrame = document.getElementById('preview-frame');
    const rawView = document.getElementById('raw-response');
    const headersTableBody = document.querySelector('#headers-table tbody');
    const browserBadges = document.getElementById('browser-badges');
    const browserTabs = document.getElementById('browser-tabs');
    const previewDiv = document.getElementById('preview-view');
    const rawDiv = document.getElementById('raw-view');
    const headersDiv = document.getElementById('headers-view');

    // Cache Table & Ratio elements
    const cacheTableBody = document.querySelector('#cache-table tbody');
    const clearCacheBtn = document.getElementById('clear-cache-btn');
    const metricsGrid = document.getElementById('metrics-grid');
    const hitRatioBar = document.getElementById('hit-ratio-bar');
    const hitRatioSummary = document.getElementById('hit-ratio-summary');

    let originBaseUrl = 'http://127.0.0.1:9000';

    function escapeHtml(str) {
        return String(str)
            .replace(/&/g, '&amp;')
            .replace(/</g, '&lt;')
            .replace(/>/g, '&gt;')
            .replace(/"/g, '&quot;');
    }

    function fetchJson(path) {
        return fetch(`${API_BASE}${path}`)
            .then(res => {
                if (!res.ok) throw new Error('Network error: ' + res.status);
                return res.json();
            })
            .catch(err => {
                console.error('Fetch error', err);
                return null;
            });
    }

    function updateMetrics(data) {
        metricsGrid.innerHTML = '';
        const capEntries = data.cache_capacity_entries ?? 1000;
        const capMb = data.cache_capacity_mb ?? 64;
        const memMb = typeof data.cache_memory_mb === 'number'
            ? data.cache_memory_mb.toFixed(3)
            : ((data.cache_memory_bytes || 0) / (1024 * 1024)).toFixed(3);
        const totalWorkers = data.total_workers ?? 8;
        const activeWorkers = data.active_workers ?? 0;
        const hitPct = (data.cache_hit_ratio_percent ?? 0).toFixed(2);

        const cards = [
            { label: 'Proxy Status', value: (data.status || 'healthy').toUpperCase(), type: 'success' },
            { label: 'Total Requests', value: data.total_requests ?? 0, type: 'info' },
            { label: 'Cache HITs', value: data.cache_hits ?? 0, type: 'success' },
            { label: 'Cache MISSes', value: data.cache_misses ?? 0, type: 'warning' },
            { label: 'Cache HIT %', value: `${hitPct}%`, type: 'purple' },
            { label: 'Origin Requests', value: data.origin_requests ?? 0, type: 'info' },
            { label: 'Avg Response Time', value: `${(data.avg_response_time_ms ?? 0).toFixed(2)} ms`, type: 'info' },
            { label: 'Active Workers', value: `${activeWorkers} / ${totalWorkers}`, type: 'info' },
            { label: 'Pending Queue', value: `${data.queue_length ?? 0} / ${data.queue_capacity ?? 100}`, type: 'info' },
            { label: 'Cache Entries', value: `${data.cache_entries ?? 0} / ${capEntries}`, type: 'success' },
            { label: 'Cache Memory Used', value: `${memMb} / ${capMb} MB`, type: 'info' },
            { label: 'LRU Evictions', value: data.cache_evictions ?? 0, type: 'warning' }
        ];

        cards.forEach(c => {
            const el = document.createElement('div');
            el.className = `metric-card ${c.type}`;
            el.innerHTML = `
                <div class="metric-header"><span class="metric-label">${escapeHtml(c.label)}</span></div>
                <div class="metric-val">${escapeHtml(c.value)}</div>
            `;
            metricsGrid.appendChild(el);
        });

        hitRatioBar.style.width = `${Math.min(100, Math.max(0, Number(hitPct)))}%`;
        hitRatioSummary.textContent = `${hitPct}% (${data.cache_hits ?? 0} HIT / ${data.cache_misses ?? 0} MISS)`;
        proxyStatusSpan.textContent = data.status || 'healthy';
    }

    function updatePresetUrls(originHost, originPort) {
        if (!originHost || !originPort) return;
        originBaseUrl = `http://${originHost}:${originPort}`;
        document.querySelectorAll('.preset-pill[data-path]').forEach(pill => {
            pill.dataset.url = `${originBaseUrl}${pill.dataset.path}`;
        });
        if (!urlInput.value.trim()) {
            urlInput.value = `${originBaseUrl}/hello`;
        }
    }

    async function refreshDashboard() {
        const stats = await fetchJson('/api/stats');
        if (!stats) {
            proxyStatusSpan.textContent = 'offline';
            return;
        }
        updatePresetUrls(stats.origin_host, stats.origin_port);
        updateMetrics(stats);
        await loadCacheTable();
    }

    // Request Tester: forwards GET request through the C++ Proxy Server (/proxy?url=...)
    async function performRequest() {
        const url = urlInput.value.trim();
        if (!url) return alert('Please enter an HTTP URL');

        const proxyFetchUrl = `${API_BASE}/proxy?url=${encodeURIComponent(url)}`;
        const start = performance.now();
        let res;
        try {
            res = await fetch(proxyFetchUrl, { method: 'GET' });
        } catch (e) {
            alert('Request failed: ' + e.message);
            return;
        }
        const latency = performance.now() - start;
        const text = await res.text();

        const cacheHeader = res.headers.get('X-Proxy-Cache') || 'BYPASS';
        const serverLatency = res.headers.get('X-Response-Time-ms');
        const status = res.status;
        const badgeClass = {
            'HIT': 'badge-hit',
            'MISS': 'badge-miss',
            'BYPASS': 'badge-bypass',
            'ORIGIN_ERROR': 'badge-error',
            'BLOCKED': 'badge-error'
        }[cacheHeader] || 'badge-bypass';

        const displayLatency = serverLatency ? `${parseFloat(serverLatency).toFixed(2)} ms (proxy)` : `${latency.toFixed(1)} ms`;
        browserBadges.innerHTML = `<span class="badge ${badgeClass}">${escapeHtml(cacheHeader)}</span> <span class="badge badge-${status}">${status}</span> <span class="badge">${escapeHtml(displayLatency)}</span>`;

        previewFrame.srcdoc = text;
        rawView.textContent = text;

        headersTableBody.innerHTML = '';
        res.headers.forEach((value, name) => {
            const tr = document.createElement('tr');
            tr.innerHTML = `<td>${escapeHtml(name)}</td><td>${escapeHtml(value)}</td>`;
            headersTableBody.appendChild(tr);
        });

        await refreshDashboard();
    }

    function switchTab(tabId) {
        tabContents.forEach(t => t.classList.toggle('active', t.id === tabId));
        pageTitle.textContent = document.querySelector(`.nav-item[data-tab="${tabId.replace('-tab', '')}"] button`).textContent.trim();
    }

    navItems.forEach(item => {
        item.addEventListener('click', () => {
            navItems.forEach(i => i.classList.remove('active'));
            item.classList.add('active');
            switchTab(item.dataset.tab + '-tab');
        });
    });

    document.querySelectorAll('.preset-pill').forEach(p => {
        p.addEventListener('click', () => {
            urlInput.value = p.dataset.url || `${originBaseUrl}${p.dataset.path || '/'}`;
        });
    });

    browserTabs.addEventListener('click', e => {
        if (!e.target.matches('.browser-tab')) return;
        const view = e.target.dataset.view;
        previewDiv.style.display = view === 'preview' ? '' : 'none';
        rawDiv.style.display = view === 'raw' ? '' : 'none';
        headersDiv.style.display = view === 'headers' ? '' : 'none';
        browserTabs.querySelectorAll('.browser-tab').forEach(t => t.classList.toggle('active', t === e.target));
    });

    goBtn.addEventListener('click', performRequest);
    urlInput.addEventListener('keydown', e => {
        if (e.key === 'Enter') performRequest();
    });
    refreshBtn.addEventListener('click', refreshDashboard);

    themeToggle.addEventListener('click', () => {
        const html = document.documentElement;
        const current = html.getAttribute('data-theme');
        html.setAttribute('data-theme', current === 'dark' ? 'light' : 'dark');
    });

    clearCacheBtn.addEventListener('click', async () => {
        await fetchJson('/api/cache/clear');
        await refreshDashboard();
    });

    async function loadCacheTable() {
        const entries = await fetchJson('/api/cache');
        if (!entries) return;
        cacheTableBody.innerHTML = '';
        entries.forEach(e => {
            const tr = document.createElement('tr');
            tr.innerHTML = `
                <td>${escapeHtml(e.key)}</td>
                <td>${e.is_expired ? 'Expired' : 'Fresh'}</td>
                <td>${e.age_seconds}</td>
                <td>${e.ttl_seconds}</td>
                <td>${(e.memory_bytes / 1024).toFixed(2)}</td>
                <td>${e.access_count}</td>
            `;
            cacheTableBody.appendChild(tr);
        });
    }

    refreshDashboard();
    setInterval(refreshDashboard, 5000);
})();
