// Shared keyboard and navigation behavior for the workspace shell.
document.addEventListener('DOMContentLoaded', () => {
    const search = document.querySelector('.workspace-search input');
    const sheet = document.getElementById('mCreateSheet');
    const sidebar = document.getElementById('appSidebar');
    const menuButton = document.getElementById('sbHam');
    const phone = window.matchMedia('(max-width: 767px)');
    // Share one page heading in the top bar at every viewport width.
    const pageHeading = document.querySelector('#main-content > .workspace-page-heading');
    const headingSlot = document.getElementById('topbarPageHeading');
    if (pageHeading && headingSlot) {
        headingSlot.append(pageHeading);
    }
    let activeComposer = null;
    const composerBackdrop = document.createElement('div');
    composerBackdrop.className = 'app-composer-backdrop';
    composerBackdrop.hidden = true;
    composerBackdrop.setAttribute('aria-hidden', 'true');
    document.body.append(composerBackdrop);

    function syncComposer() {
        const isSheet = activeComposer?.open && phone.matches;
        composerBackdrop.hidden = !isSheet;
        document.body.classList.toggle('composer-open', Boolean(isSheet));
        document.querySelectorAll('[data-app-composer]').forEach(composer => {
            if (isSheet && composer === activeComposer) {
                composer.setAttribute('role', 'dialog');
                composer.setAttribute('aria-modal', 'true');
                composer.setAttribute('aria-labelledby', composer.querySelector('summary').id);
            } else {
                composer.removeAttribute('role');
                composer.removeAttribute('aria-modal');
                composer.removeAttribute('aria-labelledby');
            }
        });
    }
    function closeComposer() {
        if (!activeComposer) return;
        const previous = activeComposer;
        activeComposer = null;
        previous.open = false;
        syncComposer();
        previous.querySelector('summary').focus({ preventScroll: true });
    }
    composerBackdrop.addEventListener('click', closeComposer);
    phone.addEventListener('change', syncComposer);
    document.querySelectorAll('[data-app-composer]').forEach((composer, index) => {
        composer.querySelector('summary').id ||= `app-composer-title-${index}`;
        composer.addEventListener('toggle', () => {
            if (composer.open) {
                if (activeComposer && activeComposer !== composer) activeComposer.open = false;
                activeComposer = composer;
                syncComposer();
                if (phone.matches) composer.querySelector('input:not([type="hidden"]), select, textarea')?.focus({ preventScroll: true });
            } else if (activeComposer === composer) {
                activeComposer = null;
                syncComposer();
            }
        });
    });

    // Annotate the original cells rather than duplicating controls or their handlers.
    document.querySelectorAll('table[data-app-list]').forEach(table => {
        const headers = [...(table.tHead?.rows[0]?.cells || [])].map(cell => cell.textContent.trim());
        const primaryIndex = Number(table.dataset.appTitle || 0);
        const decorate = () => {
            [...table.tBodies].forEach(body => [...body.rows].forEach(row => {
                [...row.cells].forEach((cell, index) => {
                    if (cell.colSpan > 1) {
                        cell.classList.add('app-list-message');
                        return;
                    }
                    if (!cell.hasAttribute('data-label')) cell.dataset.label = headers[index] || '';
                    cell.classList.toggle('app-list-primary', index === primaryIndex);
                    cell.classList.toggle('app-list-actions', !headers[index] || /^(actions?|manage)$/i.test(headers[index]));
                });
            }));
        };
        decorate();
        table.closest('.app-table-wrap')?.classList.add('app-list-surface');
        table.closest('.app-card')?.classList.add('app-collection');
        const observer = new MutationObserver(decorate);
        observer.observe(table, { childList: true, subtree: true });
    });

    document.addEventListener('keydown', event => {
        if (activeComposer?.open && phone.matches) {
            if (event.key === 'Escape') {
                event.preventDefault();
                closeComposer();
                return;
            }
            if (event.key === 'Tab') {
                const focusable = [...activeComposer.querySelectorAll('summary, input:not([type="hidden"]):not([disabled]), select:not([disabled]), textarea:not([disabled]), button:not([disabled]), a[href]')]
                    .filter(element => element.getClientRects().length);
                const first = focusable[0];
                const last = focusable[focusable.length - 1];
                if (event.shiftKey && document.activeElement === first) {
                    event.preventDefault();
                    last?.focus();
                } else if (!event.shiftKey && document.activeElement === last) {
                    event.preventDefault();
                    first?.focus();
                }
            }
        }
        const editing = event.target instanceof Element && event.target.closest('input, textarea, select, [contenteditable="true"]');
        if (event.key === '/' && !editing && !event.ctrlKey && !event.metaKey && !event.altKey && search?.getClientRects().length) {
            event.preventDefault();
            search.focus();
        }
        if (event.key === 'Escape' && sheet?.classList.contains('open')) {
            event.preventDefault();
            mCreateToggle();
        }
        if (event.key === 'Tab' && sheet?.classList.contains('open')) {
            const links = [...sheet.querySelectorAll('a[href], button, [tabindex="0"]')];
            const first = links[0];
            const last = links[links.length - 1];
            if (event.shiftKey && document.activeElement === first) {
                event.preventDefault();
                last?.focus();
            } else if (!event.shiftKey && document.activeElement === last) {
                event.preventDefault();
                first?.focus();
            }
        }
    });

    // Mark the current task view as well as the section containing it.
    const current = new URL(location.href);
    document.querySelectorAll('.sb-grp-body a, .mnav-item, .sb-nav > a').forEach(link => {
        const target = new URL(link.href);
        const isCurrent = target.pathname.toLowerCase() === current.pathname.toLowerCase()
            && (!target.searchParams.has('view') || target.searchParams.get('view') === (current.searchParams.get('view') || 'table'));
        if (isCurrent) {
            link.setAttribute('aria-current', 'page');
            link.classList.add('active');
        }
    });
    document.querySelectorAll('.sb-grp-btn').forEach(button => {
        button.setAttribute('aria-expanded', String(button.classList.contains('open')));
        new MutationObserver(() => button.setAttribute('aria-expanded', String(button.classList.contains('open'))))
            .observe(button, { attributes: true, attributeFilter: ['class'] });
    });
    if (sidebar && menuButton) {
        menuButton.setAttribute('aria-controls', 'appSidebar');
        const syncSidebar = () => menuButton.setAttribute('aria-expanded', String(sidebar.classList.contains('sb-open')));
        syncSidebar();
        new MutationObserver(syncSidebar).observe(sidebar, { attributes: true, attributeFilter: ['class'] });
    }
});
