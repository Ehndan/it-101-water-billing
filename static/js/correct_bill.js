(() => {
    const dialog = document.querySelector('#bill-correction');
    const headers = {'X-Requested-With': 'XMLHttpRequest'};

    function updateRow(row, bill) {
        const table = row.closest('table');
        const cell = key => row.cells[table.querySelector('[data-sort="' + key + '"]').cellIndex];
        cell('consumption').textContent = bill.consumption;
        cell('amount').textContent = '₱' + Number(bill.amount).toLocaleString('en-PH', {
            minimumFractionDigits: 2, maximumFractionDigits: 2
        });
        cell('due_date').dataset.sortValue = bill.due_date;
        displayDueStatus(row, bill.due_date);
        cell('due_date').textContent = new Date(bill.due_date).toLocaleDateString('en-US', {
            month: 'short', day: '2-digit', year: 'numeric', timeZone: 'UTC'
        });
        row.querySelector('[data-action=mark-paid]').dataset.amount = bill.amount;
        table.dispatchEvent(new Event('row-updated'));
    }

    function init(form, row) {
        const {current_reading: reading, due_date: due, reason} = form.elements;
        const submit = form.querySelector('[type=submit]');
        const back = form.querySelector('#revise');
        const fields = form.querySelector('#correction-fields');
        const summary = form.querySelector('#review-reason');
        const error = form.querySelector('[role=alert]');
        const preview = billPreview(form, () => true, 'correction-');

        function compare() {
            form.querySelector('#new-reading').textContent = reading.value ? reading.value + ' m³' : '—';
            form.querySelector('#new-due').textContent = due.valueAsDate?.toLocaleDateString('en-GB', {
                day: 'numeric', month: 'short', year: 'numeric', timeZone: 'UTC'
            }) || '—';
            reason.setCustomValidity(reading.valueAsNumber === Number(reading.defaultValue) && due.value === due.defaultValue
                ? 'Change the reading or due date first.' : '');
        }
        function review(active) {
            fields.hidden = active;
            back.hidden = summary.hidden = !active;
            summary.textContent = 'Reason: ' + reason.value.trim();
            submit.textContent = active ? 'Save correction' : 'Review correction';
            if (dialog) {
                dialog.querySelector('.modal-title').textContent = active ? 'Confirm bill correction' : 'Correct bill';
                dialog.querySelector('.modal').scrollTop = 0;
            }
            (active ? back : reading).focus();
        }
        form.addEventListener('input', compare);
        back.addEventListener('click', () => review(false));
        compare();
        preview.refresh();
        form.addEventListener('submit', async event => {
            if (event.defaultPrevented || !preview.ready()) return;
            if (!fields.hidden) {
                event.preventDefault();
                review(true);
                return;
            }
            if (!dialog) return; // Direct link uses the normal Django POST.
            event.preventDefault();
            if (submit.disabled) return;
            dialog.setAttribute('aria-busy', 'true');
            dialog.querySelectorAll('button').forEach(button => button.disabled = true);
            submit.textContent = 'Saving…';
            error.hidden = true;
            try {
                const response = await fetch(form.action, {
                    method: 'POST', headers, body: new FormData(form), redirect: 'error',
                    signal: AbortSignal.timeout(15000)
                });
                const data = await response.json();
                if (!response.ok || data.status !== 'success') {
                    error.textContent = data.message || 'Could not save. Reopen the bill to check its details.';
                    error.hidden = false;
                    return;
                }
                updateRow(row, data.bill);
                dialog.close();
                showAlert('Correction saved for bill #' + data.bill.id + '.');
            } catch {
                error.textContent = 'Save unconfirmed. Reopen the bill to verify before retrying.';
                error.hidden = false;
            } finally {
                dialog.removeAttribute('aria-busy');
                dialog.querySelectorAll('button').forEach(button => button.disabled = false);
                submit.textContent = 'Save correction';
            }
        });
    }

    if (!dialog) {
        init(document.querySelector('#correction'));
        return;
    }
    const body = dialog.querySelector('#correction-body');
    dialog.addEventListener('cancel', event => {
        if (dialog.getAttribute('aria-busy') === 'true') event.preventDefault();
    });
    document.querySelectorAll('[data-action=edit-bill]').forEach(link => {
        link.addEventListener('click', async event => {
            if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
            event.preventDefault();
            const loading = document.createElement('p');
            loading.setAttribute('role', 'status');
            loading.textContent = 'Loading bill…';
            body.replaceChildren(loading);
            dialog.querySelector('.modal-title').textContent = 'Correct bill';
            openModal(dialog, link);
            dialog.addEventListener('close', () => {
                if (!dialog.open) body.replaceChildren();
            }, {once: true});
            try {
                const response = await fetch(link.href + '?dialog=1', {
                    headers, cache: 'no-store', redirect: 'error', signal: AbortSignal.timeout(12000)
                });
                if (!response.ok) {
                    loading.setAttribute('role', 'alert');
                    loading.textContent = (await response.json()).message || 'Bill unavailable.';
                    return;
                }
                const page = new DOMParser().parseFromString(await response.text(), 'text/html');
                const form = page.querySelector('#correction');
                if (!form) throw new Error();
                if (!dialog.open || !loading.isConnected) return;
                body.replaceChildren(form);
                init(form, link.closest('tr'));
                form.elements.current_reading.focus();
            } catch {
                loading.setAttribute('role', 'alert');
                loading.textContent = 'Could not load this bill. Close and try again.';
            }
        });
    });
})();
