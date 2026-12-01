/* frontend/js/app.js */

(() => {
    const API_BASE = window.location.origin; // Works from localhost AND from remote laptops (e.g. http://<LAPTOP1_IP>:8080)
    const refreshBtn = document.getElementById('refresh-btn');
    const themeToggle = document.getElementById('theme-toggle');
    const pageTitle = document.getElementById('page-title');
    const navItems = document.querySelectorAll('.nav-item');
    const tabContents = document.querySelectorAll('.tab-content');
    const nodeIdSpan = document.getElementById('node-id');

    // Mini-browser elements
    const methodSelect = document.getElementById('method-select');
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

    // Cache analytics elements
    const cacheTableBody = document.querySelector('#cache-table tbody');
    const clearCacheBtn = document.getElementById('clear-cache-btn');
    const policySelect = document.getElementById('policy-select');
    const policyBadge = document.getElementById('policy-badge');

    // Metric cards container
    const metricsGrid = document.getElementById('metrics-grid');

    // Chart objects (instantiated only if Chart.js loaded)
    let hitMissChart = null;
    let responseTimeChart = null;
    let throughputChart = null;
    let memoryChart = null;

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

        const cards = [
            { label: 'Total Requests', value: data.total_requests ?? 0, type: 'info' },
            { label: 'Cache Hits', value: data.cache_hits ?? 0, type: 'success' },
            { label: 'Cache Misses', value: data.cache_misses ?? 0, type: 'warning' },
            { label: 'Cache Hit Ratio', value: (data.cache_hit_ratio_percent ?? 0).toFixed(2) + '%', type: 'purple' },
            { label: 'Origin Requests', value: data.origin_requests ?? 0, type: 'info' },
            { label: 'Cache Memory Used', value: `${memMb} MB`, type: 'info' },
            { label: 'Cache Capacity', value: `${capEntries} / ${capMb} MB`, type: 'info' },
            { label: 'Cache Entries', value: data.cache_entries ?? 0, type: 'success' },
            { label: 'Evictions', value: data.cache_evictions ?? 0, type: 'warning' },
            { label: 'Active Workers', value: data.active_workers ?? 0, type: 'info' },
            { label: 'Queue Length', value: `${data.queue_length ?? 0} / ${data.queue_capacity ?? 100}`, type: 'info' },
            { label: 'Avg Response Time', value: (data.avg_response_time_ms ?? 0).toFixed(2) + ' ms', type: 'info' },
            { label: 'Error Count', value: data.total_errors ?? 0, type: (data.total_errors > 0 ? 'warning' : 'info') },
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
    }

    function initCharts() {
        if (typeof Chart === 'undefined') {
            console.warn('Chart.js unavailable (offline mode); metric cards and analytics remain active.');
            return;
        }
        try {
            const hitMissCtx = document.getElementById('hitMissChart').getContext('2d');
            const responseTimeCtx = document.getElementById('responseTimeChart').getContext('2d');
            const throughputCtx = document.getElementById('throughputChart').getContext('2d');
            const memoryCtx = document.getElementById('memoryChart').getContext('2d');

            hitMissChart = new Chart(hitMissCtx, {
                type: 'doughnut',
                data: { labels: ['Hit', 'Miss'], datasets: [{ data: [0, 0], backgroundColor: ['#10b981', '#f59e0b'] }] },
                options: { responsive: true, plugins: { legend: { position: 'bottom' } } }
            });
            responseTimeChart = new Chart(responseTimeCtx, {
                type: 'line',
                data: { labels: [], datasets: [{ label: 'Avg Response Time (ms)', data: [], borderColor: '#3b82f6', fill: false, tension: 0.25 }] },
                options: { responsive: true, scales: { y: { beginAtZero: true } } }
            });
            throughputChart = new Chart(throughputCtx, {
                type: 'line',
                data: { labels: [], datasets: [{ label: 'Throughput (req/s)', data: [], borderColor: '#8b5cf6', fill: false, tension: 0.25 }] },
                options: { responsive: true, scales: { y: { beginAtZero: true } } }
            });
            memoryChart = new Chart(memoryCtx, {
                type: 'line',
                data: { labels: [], datasets: [{ label: 'Cache Memory (MB)', data: [], borderColor: '#06b6d4', fill: false, tension: 0.25 }] },
                options: { responsive: true, scales: { y: { beginAtZero: true } } }
            });
        } catch (err) {
            console.error('Failed to initialize charts:', err);
        }
    }

    function updateCharts(data) {
        if (!hitMissChart) return;

        hitMissChart.data.datasets[0].data = [data.cache_hits ?? 0, data.cache_misses ?? 0];
        hitMissChart.update();

        const now = new Date().toLocaleTimeString();

        responseTimeChart.data.labels.push(now);
        responseTimeChart.data.datasets[0].data.push(data.avg_response_time_ms ?? 0);
        if (responseTimeChart.data.labels.length > 30) {
            responseTimeChart.data.labels.shift();
            responseTimeChart.data.datasets[0].data.shift();
        }
        responseTimeChart.update();

        throughputChart.data.labels.push(now);
        throughputChart.data.datasets[0].data.push(data.throughput_rps ?? 0);
        if (throughputChart.data.labels.length > 30) {
            throughputChart.data.labels.shift();
            throughputChart.data.datasets[0].data.shift();
        }
        throughputChart.update();

        memoryChart.data.labels.push(now);
        memoryChart.data.datasets[0].data.push(data.cache_memory_mb ?? 0);
        if (memoryChart.data.labels.length > 30) {
            memoryChart.data.labels.shift();
            memoryChart.data.datasets[0].data.shift();
        }
        memoryChart.update();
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
        if (!stats) return;
        updatePresetUrls(stats.origin_host, stats.origin_port);
        updateMetrics(stats);
        updateCharts(stats);
        nodeIdSpan.textContent = stats.node_id || 'node-1';
        if (stats.policy) {
            policyBadge.textContent = `Policy: ${stats.policy}`;
            policySelect.value = stats.policy;
        }
        await loadCacheTable();
    }

    // Mini-browser logic (routes through C++ Proxy Server via /proxy?url=...)
    async function performRequest() {
        const method = methodSelect.value;
        const url = urlInput.value.trim();
        if (!url) return alert('Please enter a URL');

        const proxyFetchUrl = `${API_BASE}/proxy?url=${encodeURIComponent(url)}`;
        const opts = { method, headers: { 'X-Proxy-Client': 'mini-browser' } };
        const start = performance.now();
        let res;
        try {
            res = await fetch(proxyFetchUrl, opts);
        } catch (e) {
            alert('Request failed: ' + e.message);
            return;
        }
        const latency = performance.now() - start;
        const text = method === 'HEAD' ? '(HEAD request - no body)' : await res.text();

        const cacheHeader = res.headers.get('X-Proxy-Cache') || 'BYPASS';
        const serverLatency = res.headers.get('X-Response-Time-ms');
        const status = res.status;
        const badgeClass = {
            'HIT': 'badge-hit',
            'MISS': 'badge-miss',
            'MISS (REFRESHED)': 'badge-miss',
            'REVALIDATED': 'badge-reval',
            'PEER_HIT': 'badge-peer',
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
            const tab = item.dataset.tab + '-tab';
            switchTab(tab);
        });
    });

    document.querySelectorAll('.preset-pill').forEach(p => {
        p.addEventListener('click', () => {
            const targetUrl = p.dataset.url || `${originBaseUrl}${p.dataset.path || '/'}`;
            urlInput.value = targetUrl;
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

    policySelect.addEventListener('change', async () => {
        const type = policySelect.value;
        await fetchJson(`/api/cache/policy?type=${type}`);
        policyBadge.textContent = `Policy: ${type}`;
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
                <td>${e.is_expired ? 'Expired' : 'Valid'}</td>
                <td>${e.age_seconds}</td>
                <td>${e.ttl_seconds}</td>
                <td>${(e.memory_bytes / 1024).toFixed(2)}</td>
                <td>${e.access_count}</td>
            `;
            cacheTableBody.appendChild(tr);
        });
    }

    initCharts();
    refreshDashboard();
    setInterval(refreshDashboard, 5000);
})();
