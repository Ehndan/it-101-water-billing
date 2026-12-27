document.addEventListener('DOMContentLoaded', function() {
    // Add Consumer Modal functionality
    const addConsumerBtn = document.querySelector('[data-action="add-consumer"]');
    const addModalOverlay = document.getElementById('consumer-modal-overlay');
    const addForm = document.getElementById('add-consumer-form');
    
    // Edit Consumer Modal functionality
    const editButtons = document.querySelectorAll('[data-action="edit-consumer"]');
    const editModalOverlay = document.getElementById('edit-consumer-modal-overlay');
    const editForm = document.getElementById('edit-consumer-form');
    
    // Delete Consumer Modal Functionality
    const deleteModal = document.getElementById('delete-consumer-modal-overlay');
    const deleteButtons = document.querySelectorAll('[data-action="delete-consumer"]');
    const deleteForm = document.getElementById('delete-consumer-form');
    
    addConsumerBtn.addEventListener('click', event => {
        event.preventDefault();
        openModal(addModalOverlay, addConsumerBtn);
    });

    let editRequest = 0;
    // Edit Consumer Modal Events
    if (editButtons && editModalOverlay) {
        editButtons.forEach(button => {
            button.addEventListener('click', function(e) {
                e.preventDefault();
                const consumerId = this.dataset.id;
                
                const request = ++editRequest;
                fetch(`/consumers/${consumerId}/get_data/`)
                    .then(response => {
                        if (!response.ok) throw new Error('Consumer lookup failed');
                        return response.json();
                    })
                    .then(data => {
                        if (request !== editRequest || document.querySelector('dialog[open]')) return;
                        // Populate form with consumer data
                        editForm.querySelector('[name="first_name"]').value = data.first_name;
                        editForm.querySelector('[name="middle_initial"]').value = data.middle_initial;
                        editForm.querySelector('[name="last_name"]').value = data.last_name;
                        editForm.querySelector('[name="contact_number"]').value = data.contact_number;
                        editForm.querySelector('[name="address"]').value = data.address;
                        editForm.querySelector('[name="meter_number"]').value = data.meter_number;
                        editForm.querySelector('[name="account_status"]').value = data.account_status;
                        
                        // Set form action URL
                        editForm.action = `/consumers/edit/${consumerId}/`;
                        
                        // Show modal
                        openModal(editModalOverlay, this);
                    })
                    .catch(error => {
                        console.error('Error:', error);
                        showAlert('Error loading consumer data. Please try again.', 'error');
                    });
            });
        });

    }

    // Delete Consumer Modal Events
    
    deleteButtons.forEach(button => {
        button.addEventListener('click', function() {
            const consumerId = this.dataset.id;
            const consumerName = this.dataset.name;
            
            // Update modal content
            document.getElementById('delete-consumer-name').textContent = consumerName;
            document.getElementById('delete-error').textContent = '';
            deleteForm.elements.confirm.value = consumerId;
            deleteForm.action = `/consumers/delete/${consumerId}/`;
            
            // Show modal
            openModal(deleteModal, this);
        });
    });

    for (const form of [addForm, editForm, deleteForm]) {
        const error = form.querySelector('[role=alert]');
        const submit = form.querySelector('[type=submit]');
        const dialog = form.closest('dialog');
        dialog.addEventListener('close', () => { error.textContent = ''; });
        form.addEventListener('submit', async event => {
            event.preventDefault();
            if (submit.disabled) return;
            submit.disabled = true;
            error.textContent = '';
            try {
                const response = await fetch(form.action, {
                    method: 'POST', body: new FormData(form),
                    headers: {'X-Requested-With': 'XMLHttpRequest'}
                });
                if (response.redirected) {
                    error.textContent = 'Your session may have expired. Sign in again.';
                    return;
                }
                const data = await response.json();
                if (response.ok && data.status === 'success') {
                    dialog.close();
                    window.location.reload();
                } else {
                    error.textContent = data.message || 'Check the consumer details and try again.';
                }
            } catch {
                error.textContent = 'Could not confirm this change. Check the consumer list before retrying.';
            } finally {
                submit.disabled = false;
            }
        });
    }

    const records = document.getElementById('viewBillsModal');
    const title = document.getElementById('records-title');
    const container = document.getElementById('bills-table-container');
    const status = document.getElementById('records-status');
    const retry = document.getElementById('retry-records');
    let selected;
    let activeRequest;

    async function loadRecords(button) {
        activeRequest?.abort();
        const controller = new AbortController();
        activeRequest = controller;
        selected = button;
        title.textContent = 'Bills for ' + button.closest('tr').cells[1].textContent.trim();
        container.replaceChildren();
        status.textContent = 'Loading bills...';
        retry.hidden = true;
        if (!records.open) openModal(records, button);
        const timeout = setTimeout(() => controller.abort(), 12000);
        try {
            const response = await fetch(button.dataset.url, {signal: controller.signal, cache: 'no-store'});
            if (!response.ok) throw new Error();
            const data = await response.json();
            if (activeRequest !== controller || !records.open) return;
            if (String(data.consumer?.consumer_id) !== button.dataset.id || !Array.isArray(data.bills)) {
                throw new Error();
            }
            if (!data.bills.length) {
                status.textContent = 'No bills found for this consumer.';
                return;
            }
            const table = document.createElement('table');
            table.className = 'table';
            const header = table.createTHead().insertRow();
            for (const name of ['Bill ID', 'Billing month', 'Usage (m\u00b3)', 'Charge', 'Balance', 'Status']) {
                const th = document.createElement('th');
                th.scope = 'col';
                th.textContent = name;
                header.append(th);
            }
            const body = table.createTBody();
            for (const bill of data.bills) {
                if (String(bill.consumer) !== button.dataset.id) throw new Error();
                const row = body.insertRow();
                for (const value of [bill.bill_id, bill.billing_period.slice(0, 7),
                    bill.meter_reading_data?.consumption ?? 'Unknown', '\u20b1' + bill.amount,
                    '\u20b1' + bill.balance, bill.status]) {
                    const cell = row.insertCell();
                    cell.dataset.label = header.cells[cell.cellIndex].textContent;
                    cell.textContent = value;
                }
            }
            status.textContent = '';
            container.append(table);
        } catch {
            if (activeRequest !== controller || !records.open) return;
            status.textContent = 'Could not load bills. Check your connection or sign in again.';
            retry.hidden = false;
        } finally {
            clearTimeout(timeout);
        }
    }

    document.querySelectorAll('[data-action="view-bills"]').forEach(button => {
        button.addEventListener('click', () => loadRecords(button));
    });
    retry.addEventListener('click', () => loadRecords(selected));
    records.addEventListener('close', () => {
        if (records.open) return;
        activeRequest?.abort();
        activeRequest = null;

    });

});
