/* Local workspace filters and navigation; server-rendered content works without JS. */
(() => {
    'use strict';
    document.querySelectorAll('[data-filter-scope]').forEach(scope => {
        const search = scope.querySelector('[data-filter-search]');
        const status = scope.querySelector('[data-filter-status]');
        const rows = [...scope.querySelectorAll('[data-filter-item]')];
        const empty = scope.querySelector('[data-filter-empty]');
        const counter = scope.querySelector('[data-filter-count]');
        const refresh = () => {
            const query = (search?.value || '').trim().toLowerCase();
            const selected = status?.value || '';
            let visible = 0;
            rows.forEach(row => {
                row.hidden = !row.textContent.toLowerCase().includes(query) || (selected && row.dataset.status !== selected);
                if (!row.hidden) visible++;
            });
            if (empty) empty.hidden = visible > 0 || rows.length === 0;
            if (counter) counter.textContent = `${visible} of ${rows.length} applications`;
        };
        search?.addEventListener('input', refresh);
        status?.addEventListener('change', refresh);
        refresh();
    });
    const syncNavigation = () => {
        const current = window.location.pathname + window.location.hash;
        document.querySelectorAll('.ws-nav').forEach(nav => {
            const links = [...nav.querySelectorAll('a')];
            const selected = links.find(link => new URL(link.href).pathname + new URL(link.href).hash === current);
            if (!selected) return;
            links.forEach(link => {
                const active = link === selected;
                link.classList.toggle('is-active', active);
                if (active) link.setAttribute('aria-current', 'page');
                else link.removeAttribute('aria-current');
            });
        });
    };
    window.addEventListener('hashchange', syncNavigation);
    syncNavigation();
    document.querySelectorAll('#workspaceNavigation .ws-nav-link').forEach(link => {
        link.addEventListener('click', () => {
            const panel = document.getElementById('workspaceNavigation');
            window.bootstrap?.Offcanvas.getInstance(panel)?.hide();
        });
    });
})();
