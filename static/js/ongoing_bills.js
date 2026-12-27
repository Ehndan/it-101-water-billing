// Use the same Manila billing day as the server, including after a correction.
function displayDueStatus(row, dueDate) {
    const today = row.closest('table').dataset.today;
    const status = dueDate < today ? 'overdue' : dueDate === today ? 'today' : 'upcoming';
    row.dataset.due = status;
    row.querySelector('[data-due-label]').textContent = {
        overdue: 'Overdue', today: 'Due today', upcoming: 'Upcoming'
    }[status];
}
document.querySelectorAll('table[data-today] tr[data-period]').forEach(row => {
    displayDueStatus(row, row.querySelector('[data-sort-value]').dataset.sortValue);
});

const selectedBill = new URLSearchParams(location.search).get('bill');
if (/^[1-9]\d*$/.test(selectedBill)) {
    document.getElementById('table-search').value = '#' + selectedBill;
    // Payment reloads the list after the selected bill has moved to history.
    const url = new URL(location.href);
    url.searchParams.delete('bill');
    history.replaceState(history.state, '', url);
}

document.addEventListener('DOMContentLoaded', function() {
    const tbody = document.querySelector('.paginated-table tbody');
    if (!tbody) return;

    // Print Bills Modal functionality
    const printBillsBtn = document.querySelector('[data-action="print-bills"]');
    const printBillsModal = document.getElementById('print-bills-modal-overlay');
    const printBillsForm = document.getElementById('print-bills-form');
    const printErrorContainer = document.createElement('div');
    printErrorContainer.className = 'alert alert-error print-error-message';
    printErrorContainer.style.display = 'none';

    
    printErrorContainer.setAttribute('role', 'alert');
    printBillsBtn.addEventListener('click', event => {
        event.preventDefault();
        printErrorContainer.style.display = 'none';
        printBillsForm.elements.billing_period.value = billingMonth();
        openModal(printBillsModal, printBillsBtn);
    });

    // Handle print bills form submission via AJAX to avoid opening a new page when no bills
    if (printBillsForm) {
        // Attach error container once
        const modalBody = printBillsForm.closest('.modal-body') || printBillsForm;
        modalBody.appendChild(printErrorContainer);

        printBillsForm.addEventListener('submit', async function(e) {
            e.preventDefault();
            printErrorContainer.textContent = '';
            printErrorContainer.style.display = 'none';

            const submitBtn = printBillsForm.querySelector('button[type="submit"]');
            if (submitBtn) submitBtn.disabled = true;

            try {
                const formData = new FormData(printBillsForm);
                const response = await fetch(printBillsForm.action, {
                    method: 'POST',
                    body: formData,
                    headers: {
                        'X-Requested-With': 'XMLHttpRequest'
                    }
                });

                const data = await response.json();

                if (response.ok && data.status === 'ok' && data.html) {
                    // Open a new window with the returned HTML
                    const win = window.open('', '_blank');
                    if (!win) {
                        printErrorContainer.textContent = 'Allow pop-ups for this site and try printing again.';
                        printErrorContainer.style.display = 'block';
                        return;
                    }
                    win.document.open();
                    win.document.write(data.html);
                    win.document.close();
                    win.focus();
                    printBillsModal.close();
                } else {
                    printErrorContainer.textContent = data.message || 'Review the month and status and try again.';
                    printErrorContainer.style.display = 'block';
                }
            } catch {
                printErrorContainer.textContent = 'Could not load bills. Check your connection and try again.';
                printErrorContainer.style.display = 'block';
            } finally {
                if (submitBtn) submitBtn.disabled = false;
            }
        });
    }

    // Mark as Paid functionality
    const markPaidModal = document.getElementById('mark-paid-modal-overlay');
    const markPaidForm = document.getElementById('mark-paid-form');
    
    // Add event listener for mark as paid buttons
    tbody.addEventListener('click', function(e) {
        const markPaidBtn = e.target.closest('[data-action="mark-paid"]');
        const printBillBtn = e.target.closest('[data-action="print-bill"]');
        
        if (printBillBtn) {
            const billId = printBillBtn.dataset.id;
            // Open print page in new window
            window.open(`/bills/print/?bill_id=${billId}`, '_blank');
            return;
        }
        
        if (markPaidBtn) {
            const billId = markPaidBtn.dataset.id;
            const consumer = markPaidBtn.dataset.consumer;
            const amount = markPaidBtn.dataset.amount;
            
            // Update modal content
            document.getElementById('preview-bill-id').textContent = '#' + billId + ' · ' + markPaidBtn.dataset.month;
            document.getElementById('preview-consumer').textContent = consumer;
            document.getElementById('preview-amount').textContent = amount;
            
            // Set form action
            markPaidForm.reset();
            markPaidForm.elements.amount.value = amount;
            markPaidForm.elements.payment_date.min = markPaidBtn.closest('tr').dataset.period + '-01';
            document.getElementById('payment-error').textContent = '';
            markPaidForm.action = `/bills/mark-paid/${billId}/`;
            
            // Show modal
            openModal(markPaidModal, markPaidBtn);
        }
    });
    
    // Handle mark as paid form submission
    if (markPaidForm) {
        markPaidForm.addEventListener('submit', function(e) {
            e.preventDefault();
            const submitButton = this.querySelector('button[type="submit"]');
            if (submitButton.disabled) return;
            const errorBox = document.getElementById('payment-error');
            errorBox.textContent = '';
            submitButton.disabled = true;
            
            fetch(this.action, {
                method: 'POST',
                body: new FormData(this),
                headers: {
                    'X-Requested-With': 'XMLHttpRequest'
                }
            })
            .then(response => response.json())
            .then(data => {
                if (data.status === 'success') {
                    // Close modal
                    markPaidModal.close();
                    // Reload page to update table
                    window.location.reload();
                } else {
                    errorBox.textContent = data.message || 'Check the payment and try again.';
                    submitButton.disabled = false;
                }
            })
            .catch(() => {
                errorBox.textContent = 'Could not confirm payment. Check bill history before retrying.';
                submitButton.disabled = false;
            });
        });
    }

    // Generate Bill Modal functionality
    const generateBillBtn = document.querySelector('[data-action="generate-bill"]');
    const generateBillModal = document.getElementById('bill-modal-overlay');
    const generateBillForm = document.getElementById('generate-bill-form');
    const consumerSelect = generateBillForm.querySelector('[name="consumer"]');
    const billingPeriodInput = generateBillForm.querySelector('[name="billing_period"]');
    const previousReadingInput = generateBillForm.querySelector('[name="previous_reading"]');
    const currentReadingInput = generateBillForm.querySelector('[name="current_reading"]');
    const dueDateInput = generateBillForm.querySelector('[name="due_date"]');

    const submitBill = generateBillForm.querySelector('[type="submit"]');
    const readingStatus = document.getElementById('reading-status');
    const retryReading = document.getElementById('retry-reading');
    const billError = document.getElementById('bill-error');
    let lookupVersion = 0;
    let verifiedConsumer = null;
    let submitting = false;

    const preview = billPreview(generateBillForm, () => !submitting && verifiedConsumer === consumerSelect.value);

    function clearReading(message, failed = false) {
        verifiedConsumer = null;
        previousReadingInput.value = '';
        billingPeriodInput.removeAttribute('min');
        readingStatus.textContent = message;
        readingStatus.classList.toggle('reading-error', failed);
        retryReading.hidden = !failed;
        billError.textContent = '';
        preview.refresh();
    }

    async function loadReading() {
        const version = ++lookupVersion;
        const consumerId = consumerSelect.value;
        if (!consumerId) {
            clearReading('Select a consumer to load the previous reading.');
            return;
        }
        clearReading('Loading the previous reading…');
        const controller = new AbortController();
        const timeout = setTimeout(() => controller.abort(), 12000);
        try {
            const response = await fetch('/bills/last-reading/' + consumerId + '/', {
                cache: 'no-store', signal: controller.signal
            });
            const data = await response.json();
            if (version !== lookupVersion || consumerId !== consumerSelect.value) return;
            if (response.status === 409 && data.message) {
                clearReading(data.message, true);
                return;
            }
            const first = data.has_reading === false && data.last_reading === 0 &&
                data.reading_date === null && data.latest_bill_period === null;
            const existing = data.has_reading === true && Number.isFinite(data.last_reading) &&
                data.last_reading >= 0 && /^\d{4}-\d{2}-\d{2}$/.test(data.reading_date);
            if (!response.ok || String(data.consumer_id) !== consumerId || !(first || existing)) {
                throw new Error('Unverified reading');
            }
            if (existing) {
                const [year, month] = data.reading_date.split('-').map(Number);
                const nextMonth = new Date(Date.UTC(year, month, 1)).toISOString().slice(0, 7);
                billingPeriodInput.min = nextMonth;
                if (billingPeriodInput.value < nextMonth) {
                    billingPeriodInput.value = nextMonth;
                    updateDueDate();
                }
            }
            verifiedConsumer = consumerId;
            previousReadingInput.value = data.last_reading.toFixed(1);
            readingStatus.textContent = first
                ? 'First bill. No prior reading recorded. Starting from 0.0 m³.'
                : 'Previous reading verified for ' + data.reading_date + '.';
            preview.refresh();
        } catch {
            if (version === lookupVersion && consumerId === consumerSelect.value) {
                clearReading('Could not verify the previous reading. Retry before generating a bill.', true);
            }
        } finally {
            clearTimeout(timeout);
        }
    }

    function updateDueDate() {
        if (!billingPeriodInput.value) {
            dueDateInput.removeAttribute('min');
            return;
        }
        const [year, month] = billingPeriodInput.value.split('-').map(Number);
        const nextMonth = new Date(Date.UTC(year, month, 1)).toISOString().slice(0, 10);
        dueDateInput.min = nextMonth;
        if (dueDateInput.value < nextMonth) dueDateInput.value = nextMonth;
    }

    generateBillBtn.addEventListener('click', function(e) {
        e.preventDefault();
        if (submitting) return;
        generateBillForm.reset();
        billingPeriodInput.value = billingMonth();
        updateDueDate();
        loadReading();
        openModal(generateBillModal, generateBillBtn);
    });

    generateBillModal.addEventListener('close', () => {
        if (!generateBillModal.open) ++lookupVersion;
    });

    consumerSelect.addEventListener('change', () => {
        currentReadingInput.value = '';
        loadReading();
    });
    retryReading.addEventListener('click', loadReading);
    billingPeriodInput.addEventListener('change', updateDueDate);

    generateBillForm.addEventListener('submit', async function(e) {
        e.preventDefault();
        if (!preview.ready() || submitBill.disabled || !this.reportValidity()) return;
        const formData = new FormData(this);
        submitting = true;
        submitBill.disabled = true;
        consumerSelect.disabled = true;
        billError.textContent = '';
        try {
            const response = await fetch(this.action, {
                method: 'POST', body: formData,
                headers: { 'X-Requested-With': 'XMLHttpRequest' }
            });
            const data = await response.json();
            if (response.ok && data.status === 'success') {
                window.location.reload();
            } else if (response.status === 409 && (!data.code || data.code === 'reading_changed')) {
                clearReading(data.message, true);
            } else {
                billError.textContent = data.message || 'Unable to generate the bill.';
            }
        } catch {
            billError.textContent = 'Could not confirm generation. Retry with the same details to retrieve or create the bill.';
        } finally {
            submitting = false;
            consumerSelect.disabled = false;
            preview.refresh();
        }
    });
});
