(() => {
    const input = document.getElementById('tb-search');
    const results = document.getElementById('task-results');
    if (!input || !results) return;

    const search = input.closest('[data-task-search]');
    const clear = search.querySelector('.task-search-clear');
    const status = document.getElementById('task-search-status');
    const tableView = results.dataset.view === 'table';
    const storageKey = 'task-table-hidden-columns-v2';
    const defaultHidden = ['created', 'due', 'comments'];
    let hidden = [...defaultHidden];
    let timer;
    let request;
    let version = 0;
    let composing = false;
    let appliedQuery = input.value.trim();
    try {
        const saved = JSON.parse(localStorage.getItem(storageKey));
        if (Array.isArray(saved)) hidden = saved.filter(v => typeof v === 'string');
    } catch { }

    function applyColumns() {
        const table = results.querySelector('[data-task-table]');
        if (!table) return;
        table.querySelectorAll('[data-table-column]').forEach(cell => {
            cell.hidden = hidden.includes(cell.dataset.tableColumn);
        });
        const count = table.querySelectorAll('thead th:not([hidden])').length;
        table.querySelectorAll('[data-table-adjust-colspan]').forEach(cell => cell.colSpan = count);
        document.querySelectorAll('[data-table-column-toggle]').forEach(control => {
            control.checked = !hidden.includes(control.dataset.tableColumnToggle);
        });
    }

    function saveColumns() {
        try { localStorage.setItem(storageKey, JSON.stringify(hidden)); } catch { }
        applyColumns();
    }

    document.addEventListener('change', event => {
        const control = event.target.closest('[data-table-column-toggle]');
        if (!control) return;
        const key = control.dataset.tableColumnToggle;
        hidden = control.checked ? hidden.filter(v => v !== key) : [...new Set([...hidden, key])];
        saveColumns();
    });
    document.addEventListener('click', event => {
        if (!event.target.closest('[data-table-columns-reset]')) return;
        hidden = [...defaultHidden];
        saveColumns();
    });

    function message(text, error = false) {
        status.textContent = text;
        status.hidden = !text;
        status.classList.toggle('task-search-error', error);
    }

    async function runSearch() {
        clearTimeout(timer);
        request?.abort();
        const current = ++version;
        const query = input.value.trim();
        clear.hidden = !input.value;
        if (query === appliedQuery) {
            results.removeAttribute('aria-busy');
            message('');
            return;
        }
        const url = new URL(location.href);
        if (query) url.searchParams.set('search', query); else url.searchParams.delete('search');
        url.searchParams.set('page', '1');

        // Other task views initialise their own charts and timelines on navigation.
        if (!tableView) {
            try { sessionStorage.setItem('task-search-focus', url.pathname + url.search); } catch { }
            location.assign(url);
            return;
        }

        request = new AbortController();
        results.setAttribute('aria-busy', 'true');
        message('Searching…');
        try {
            const response = await fetch(url, { signal: request.signal, cache: 'no-store' });
            if (!response.ok) throw new Error('Search failed');
            const doc = new DOMParser().parseFromString(await response.text(), 'text/html');
            if (current !== version) return;
            const nextResults = doc.getElementById('task-results');
            const nextToolbar = doc.querySelector('[data-task-toolbar]');
            if (!nextResults || !nextToolbar) {
                if (response.redirected) { location.assign(response.url); return; }
                throw new Error('Missing search results');
            }
            // Keep the original search input mounted so typing and focus never restart.
            const toolbar = document.querySelector('[data-task-toolbar]');
            [...toolbar.children].filter(child => child !== search).forEach(child => child.remove());
            [...nextToolbar.children].filter(child => !child.matches('[data-task-search]')).forEach(child => toolbar.append(child));
            window.bulkClearSelection?.();
            results.replaceChildren(...nextResults.childNodes);
            appliedQuery = query;
            history.replaceState(history.state, '', url);
            document.getElementById('adv-search-carry').value = query;
            document.getElementById('tb-adv-btn').setAttribute('aria-expanded', document.getElementById('filter-bar-wrap').style.display !== 'none');
            applyColumns();
            message(query ? `${results.querySelector('.task-results-meta > span')?.textContent.trim() || 'Results updated'}.` : '');
        } catch (error) {
            if (current === version && error.name !== 'AbortError') {
                message('Search could not load. Press Enter to retry.', true);
            }
        } finally {
            if (current === version) results.removeAttribute('aria-busy');
        }
    }

    function scheduleSearch() {
        clear.hidden = !input.value;
        clearTimeout(timer);
        request?.abort();
        ++version;
        if (composing) return;
        timer = setTimeout(runSearch, 300);
    }

    input.addEventListener('input', scheduleSearch);
    input.addEventListener('compositionstart', () => { composing = true; clearTimeout(timer); request?.abort(); ++version; });
    input.addEventListener('compositionend', () => { composing = false; scheduleSearch(); });
    input.addEventListener('keydown', event => {
        if (event.key !== 'Enter' || event.isComposing) return;
        event.preventDefault();
        runSearch();
    });
    clear.addEventListener('click', () => { input.value = ''; input.focus(); runSearch(); });
    window.taskSearch = runSearch;
    applyColumns();
    try {
        if (sessionStorage.getItem('task-search-focus') === location.pathname + location.search) {
            sessionStorage.removeItem('task-search-focus');
            input.focus();
            input.setSelectionRange(input.value.length, input.value.length);
        }
    } catch { }
})();
