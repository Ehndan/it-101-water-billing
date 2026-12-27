(() => {
    const dialog = document.querySelector('#payment-review');
    const headers = {'X-Requested-With': 'XMLHttpRequest'};

    function bind(panel) {
        const form = panel.querySelector('form');
        const edit = panel.querySelector('#correct-payment');
        const actions = panel.querySelector('.receipt-actions');
        const error = form.querySelector('[role=alert]');
        function editing(active) {
            actions.hidden = active;
            form.hidden = !active;
            if (dialog) dialog.querySelector('.modal-title').textContent =
                (active ? 'Correct receipt #' : 'Receipt #') + panel.dataset.receipt;
            if (active) {
                panel.querySelector('details').open = false;
                form.elements.payment_date.focus();
            } else {
                form.reset();
                error.hidden = true;
                edit.focus();
            }
        }
        edit.onclick = () => editing(true);
        panel.querySelector('#cancel-payment-edit').onclick = () => editing(false);
        return form;
    }

    if (!dialog) {
        bind(document.querySelector('.receipt-panel'));
        return;
    }
    const body = dialog.querySelector('.modal-body');
    let opener;
    function render(html) {
        const panel = new DOMParser().parseFromString(html, 'text/html').querySelector('.receipt-panel');
        if (!panel) throw new Error();
        body.replaceChildren(panel);
        dialog.querySelector('.modal-title').textContent = 'Receipt #' + panel.dataset.receipt;
        dialog.querySelector('.modal').scrollTop = 0;
        return bind(panel);
    }

    document.querySelectorAll('.receipt-action').forEach(link => {
        link.addEventListener('click', async event => {
            if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
            event.preventDefault();
            opener = link;
            const status = document.createElement('p');
            status.setAttribute('role', 'status');
            status.textContent = 'Loading receipt…';
            body.replaceChildren(status);
            dialog.querySelector('.modal-title').textContent = 'Payment receipt';
            openModal(dialog, link);
            try {
                const response = await fetch(link.href, {headers, redirect: 'error', signal: AbortSignal.timeout(12000)});
                if (!response.ok) throw new Error();
                const html = await response.text();
                if (dialog.open && status.isConnected) render(html);
            } catch {
                status.setAttribute('role', 'alert');
                status.textContent = 'Could not load the receipt. Close and try again.';
            }
        });
    });
    dialog.addEventListener('close', () => {
        if (!dialog.open) body.replaceChildren();
    });
    dialog.addEventListener('cancel', event => {
        if (dialog.getAttribute('aria-busy') === 'true') event.preventDefault();
    });
    dialog.addEventListener('submit', async event => {
        event.preventDefault();
        if (dialog.getAttribute('aria-busy') === 'true') return;
        const form = event.target;
        const error = form.querySelector('[role=alert]');
        dialog.setAttribute('aria-busy', 'true');
        dialog.querySelectorAll('button').forEach(button => button.disabled = true);
        error.hidden = true;
        try {
            const response = await fetch(form.action, {
                method: 'POST', body: new FormData(form), headers, redirect: 'error', signal: AbortSignal.timeout(15000)
            });
            if (!response.ok) {
                error.textContent = (await response.json()).message;
                error.hidden = false;
                return;
            }
            const saved = render(await response.text());
            const row = opener.closest('tr');
            const collector = body.querySelector('#receipt-collector').textContent;
            const filter = document.querySelector('[data-filter-field=collector]');
            row.dataset.collector = saved.elements.collector.value;
            if (!Array.from(filter.options).some(option => option.value === row.dataset.collector)) {
                filter.add(new Option(collector, row.dataset.collector));
            }
            row.dataset.paidOn = saved.elements.payment_date.value;
            const dateCell = row.querySelector('[data-sort-value]');
            dateCell.dataset.sortValue = row.dataset.paidOn;
            const name = document.createElement('small');
            name.textContent = collector;
            dateCell.replaceChildren(body.querySelector('#receipt-date').textContent, name);
            row.querySelector('template').content.querySelector('.collector-name').textContent = collector;
            if (!opener.parentElement.querySelector('small')) {
                const badge = document.createElement('small');
                badge.textContent = 'Corrected';
                opener.after(badge);
            }
            row.closest('table').dispatchEvent(new Event('row-updated'));
            dialog.close();
            showAlert('Payment correction recorded.');
        } catch {
            const message = document.createElement('p');
            message.setAttribute('role', 'alert');
            message.textContent = 'Could not confirm the update. Refresh Bill History before retrying.';
            body.prepend(message);
        } finally {
            dialog.removeAttribute('aria-busy');
            dialog.querySelectorAll('button').forEach(button => button.disabled = false);
        }
    });
})();
