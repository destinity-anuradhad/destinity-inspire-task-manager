// Viewport sizing, focus and dismissal shared by the existing dialog implementations.
document.addEventListener('DOMContentLoaded', () => {
    const selectors = [
        { panel: '#task-canvas', close: () => window.closeCanvas?.(), title: 'canvas-title', drawer: true },
        { panel: '#imp-drawer', close: () => window.impClose?.(), drawer: true },
        { panel: '#sprint-panel', close: () => window.closeSprintPanel?.(), title: 'sp-title', drawer: true },
        { panel: '#mc-canvas', close: () => window.closeMcCanvas?.(), title: 'mc-title', drawer: true },
        { panel: '#createModal > .app-modal', host: '#createModal', close: () => document.getElementById('createModal').classList.add('hidden') },
        { panel: '#newUserModal > .app-modal', host: '#newUserModal', close: () => document.getElementById('newUserModal').classList.add('hidden') },
        { panel: '#cap-modal > .capacity-dialog', host: '#cap-modal', close: () => window.closeCapacity?.(), title: 'cap-title' }
    ];
    const dialogs = selectors.map(config => {
        const panel = document.querySelector(config.panel);
        if (!panel) return null;
        const host = config.host ? document.querySelector(config.host) : panel;
        panel.classList.add('app-managed-dialog');
        panel.setAttribute('tabindex', '-1');
        const heading = panel.querySelector('h3, h2');
        if (heading) {
            heading.id ||= `app-dialog-title-${host.id}`;
            panel.setAttribute('aria-labelledby', config.title || heading.id);
        }
        panel.querySelectorAll('.app-modal-close:not([aria-label])').forEach(button => button.setAttribute('aria-label', 'Close dialog'));
        if (config.host) host.classList.add('app-dialog-overlay');
        return { ...config, panel, host, open: false, previousFocus: null };
    }).filter(Boolean);
    const stack = [];
    const background = ['appMain', 'appSidebar'].map(id => document.getElementById(id)).filter(Boolean);
    const mobileNav = document.querySelector('.mnav');
    if (mobileNav) background.push(mobileNav);
    const focusable = root => [...root.querySelectorAll('a[href], button, input:not([type="hidden"]), select, textarea, summary, [tabindex="0"]')]
        .filter(element => !element.disabled && !element.closest('[inert]') && element.getClientRects().length && getComputedStyle(element).visibility !== 'hidden');

    function syncDialogs() {
        let restoreFocus = null;
        for (const dialog of dialogs) {
            const open = !dialog.host.classList.contains('hidden')
                && getComputedStyle(dialog.host).display !== 'none'
                && (!dialog.drawer || !dialog.panel.classList.contains('translate-x-full'));
            if (open === dialog.open) continue;
            dialog.open = open;
            dialog.panel.inert = !open;
            dialog.panel.setAttribute('aria-hidden', String(!open));
            if (open) {
                dialog.previousFocus = document.activeElement;
                dialog.panel.setAttribute('role', 'dialog');
                dialog.panel.setAttribute('aria-modal', 'true');
                stack.push(dialog);
                if (!dialog.panel.contains(document.activeElement) && !window.Swal?.isVisible()) {
                    (focusable(dialog.panel).find(element => element.matches('input, select, textarea')) || dialog.panel)
                        .focus({ preventScroll: true });
                }
            } else {
                if (stack[stack.length - 1] === dialog) restoreFocus = dialog.previousFocus;
                dialog.panel.removeAttribute('aria-modal');
                const index = stack.indexOf(dialog);
                if (index !== -1) stack.splice(index, 1);
            }
        }
        const open = stack.length > 0;
        document.body.classList.toggle('app-dialog-open', open);
        background.forEach(element => { element.inert = open; });
        if (restoreFocus?.isConnected && !restoreFocus.closest('[inert]') && !window.Swal?.isVisible()) restoreFocus.focus({ preventScroll: true });
    }
    dialogs.forEach(dialog => {
        dialog.panel.inert = true;
        dialog.panel.setAttribute('aria-hidden', 'true');
        const observer = new MutationObserver(syncDialogs);
        observer.observe(dialog.host, { attributes: true, attributeFilter: ['class', 'style'] });
        if (dialog.host !== dialog.panel) observer.observe(dialog.panel, { attributes: true, attributeFilter: ['class', 'style'] });
    });
    syncDialogs();

    document.addEventListener('keydown', event => {
        const top = stack[stack.length - 1];
        if (!top || window.Swal?.isVisible()) return; // SweetAlert manages its own nested focus and Escape policy.
        if (document.querySelector('.tt-select-panel[data-open="true"]')) return;
        if (event.key === 'Escape' && !event.defaultPrevented) {
            // Autocomplete and owner menus dismiss before their containing editor.
            const menu = top.panel.querySelector('#cf-owner-panel:not(.hidden), #cf-ac-dropdown:not(.hidden)');
            if (menu) {
                if (menu.id === 'cf-owner-panel') {
                    window.toggleOwnerPicker?.();
                    document.getElementById('cf-owner-trigger')?.focus({ preventScroll: true });
                }
                else window._acClose?.();
            } else {
                top.close();
                syncDialogs();
                if (top.previousFocus?.isConnected && !top.previousFocus.closest('[inert]')) top.previousFocus.focus({ preventScroll: true });
            }
            event.preventDefault();
            event.stopImmediatePropagation();
        } else if (event.key === 'Tab') {
            const controls = focusable(top.panel);
            const first = controls[0];
            const last = controls[controls.length - 1];
            if (!first) {
                event.preventDefault();
                top.panel.focus();
            } else if (event.shiftKey && (document.activeElement === first || document.activeElement === top.panel)) {
                event.preventDefault();
                last.focus();
            } else if (!event.shiftKey && (document.activeElement === last || !top.panel.contains(document.activeElement))) {
                event.preventDefault();
                first.focus();
            }
        }
    }, true);

    const popovers = new Set();
    function fitPopover(element) {
        if (element.classList.contains('hidden') || getComputedStyle(element).display === 'none') return;
        const viewport = window.visualViewport;
        const leftEdge = (viewport?.offsetLeft || 0) + 8;
        const topEdge = (viewport?.offsetTop || 0) + 8;
        const width = viewport?.width || innerWidth;
        const height = viewport?.height || innerHeight;
        const set = (property, value) => { if (element.style[property] !== value) element.style[property] = value; };
        set('maxWidth', `${Math.floor(width - 16)}px`);
        set('maxHeight', `${Math.floor(height - 16)}px`);
        set('overflowY', 'auto');
        const anchorId = { 'cf-owner-panel': 'cf-owner-trigger', 'cf-link-results': 'cf-link-search' }[element.id];
        const anchor = anchorId && document.getElementById(anchorId);
        if (anchor) {
            const anchorRect = anchor.getBoundingClientRect();
            set('position', 'fixed');
            set('right', 'auto');
            set('marginTop', '0px');
            set('width', `${Math.min(Math.max(anchorRect.width, 230), width - 16)}px`);
            set('maxHeight', `${Math.min(300, height - 16)}px`);
            const list = element.querySelector('ul');
            if (list) list.style.maxHeight = `${Math.max(48, Math.min(176, height - 100))}px`;
            const menuHeight = element.getBoundingClientRect().height;
            set('left', `${Math.round(Math.max(leftEdge, Math.min(anchorRect.left, leftEdge + width - 16 - element.offsetWidth)))}px`);
            set('top', `${Math.round(Math.max(topEdge, Math.min(anchorRect.bottom + menuHeight + 4 > topEdge + height - 16 ? anchorRect.top - menuHeight - 4 : anchorRect.bottom + 4, topEdge + height - 16 - menuHeight)))}px`);
            anchor.setAttribute('aria-expanded', 'true');
            return;
        }
        const rect = element.getBoundingClientRect();
        set('left', `${Math.round(Math.max(leftEdge, Math.min(rect.left, leftEdge + width - 16 - rect.width)))}px`);
        set('top', `${Math.round(Math.max(topEdge, Math.min(rect.top, topEdge + height - 16 - rect.height)))}px`);
    }
    function discoverPopovers() {
        document.querySelectorAll('#chat-settings, #chat-emoji-pop, #chat-emoji-insert, #status-dropdown, #cf-ac-dropdown, #cf-owner-panel, #cf-link-results').forEach(element => {
            if (popovers.has(element)) return;
            popovers.add(element);
            new MutationObserver(() => {
                fitPopover(element);
                if (element.id === 'cf-owner-panel') document.getElementById('cf-owner-trigger')?.setAttribute('aria-expanded', String(!element.classList.contains('hidden')));
            }).observe(element, { attributes: true, attributeFilter: ['class'] });
            fitPopover(element);
        });
    }
    discoverPopovers();
    const ownerTrigger = document.getElementById('cf-owner-trigger');
    if (ownerTrigger) {
        ownerTrigger.setAttribute('role', 'button');
        ownerTrigger.setAttribute('tabindex', '0');
        ownerTrigger.setAttribute('aria-haspopup', 'true');
        ownerTrigger.setAttribute('aria-expanded', 'false');
        ownerTrigger.setAttribute('aria-label', 'Select assignees');
        ownerTrigger.addEventListener('keydown', event => {
            if (event.key === 'Enter' || event.key === ' ') {
                event.preventDefault();
                window.toggleOwnerPicker?.();
            }
        });
    }
    document.addEventListener('scroll', event => {
        popovers.forEach(element => {
            if ((element.id === 'cf-owner-panel' || element.id === 'cf-link-results') && !element.contains(event.target)) fitPopover(element);
        });
    }, true);
    new MutationObserver(discoverPopovers).observe(document.body, { childList: true, subtree: true });
    let resizeFrame;
    function updateViewport() {
        cancelAnimationFrame(resizeFrame);
        resizeFrame = requestAnimationFrame(() => {
            const viewport = window.visualViewport;
            const height = viewport?.height || innerHeight;
            const top = viewport?.offsetTop || 0;
            document.documentElement.style.setProperty('--app-viewport-height', `${height}px`);
            document.documentElement.style.setProperty('--app-viewport-top', `${top}px`);
            document.documentElement.style.setProperty('--app-keyboard-inset', `${Math.max(0, innerHeight - height - top)}px`);
            popovers.forEach(fitPopover);
        });
    }
    window.addEventListener('resize', updateViewport);
    window.visualViewport?.addEventListener('resize', updateViewport);
    window.visualViewport?.addEventListener('scroll', updateViewport);
    updateViewport();
});
