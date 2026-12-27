function billingMonth() {
    const parts = new Intl.DateTimeFormat('en-US', {
        timeZone: 'Asia/Manila', year: 'numeric', month: '2-digit'
    }).formatToParts(new Date());
    const part = type => parts.find(item => item.type === type).value;
    return part('year') + '-' + part('month');
}

class TablePagination {
    constructor(table, rowsPerPage = 5) {
        this.table = table;
        this.rowsPerPage = rowsPerPage;
        this.tbody = table.tBodies[0];
        this.rows = Array.from(this.tbody.rows).filter(row => row.cells.length > 1);
        this.empty = this.tbody.querySelector('td[colspan]')?.parentElement || this.tbody.insertRow();
        if (!this.empty.cells.length) {
            const cell = this.empty.insertCell();
            cell.colSpan = table.tHead.rows[0].cells.length;
            cell.textContent = this.rows.length ? 'No matching records.' : 'No records yet.';
        }
        const container = table.closest('.table-container');
        this.search = container?.querySelector('#table-search');
        this.period = container?.querySelector('#period-filter');
        this.filters = Array.from(container?.querySelectorAll('[data-filter-field]') || []);
        this.filters.forEach(field => field.addEventListener('change', () => this.refresh()));
        container?.querySelector('[data-reset-filters]')?.addEventListener('click', () => {
            for (const field of [this.search, this.period, ...this.filters]) {
                if (field) field.value = '';
            }
            this.refresh();
        });
        this.paginationContainer = document.createElement('div');
        this.paginationContainer.className = 'pagination-container';
        table.closest('.table-responsive').after(this.paginationContainer);
        this.setupPagination();
        this.paginationInfo.setAttribute('aria-live', 'polite');
        this.search?.addEventListener('input', () => this.refresh());
        this.period?.addEventListener('change', () => this.refresh());

        this.headers = table.querySelectorAll('th.sortable');
        this.mobileSort = container?.querySelector('.register-sort');
        if (this.mobileSort) {
            const labels = Array.from(table.tHead.rows[0].cells, cell => cell.textContent.trim());
            this.rows.forEach(row => {
                for (const cell of row.cells) cell.dataset.label = labels[cell.cellIndex];
            });
            this.headers.forEach(header => {
                for (const direction of ['asc', 'desc']) {
                    const arrow = direction === 'asc' ? '↑' : '↓';
                    this.mobileSort.add(new Option(labels[header.cellIndex] + ' ' + arrow,
                        header.cellIndex + '-' + direction));
                }
            });
            this.mobileSort.addEventListener('change', () => {
                const [index, direction] = this.mobileSort.value.split('-');
                this.sort(table.tHead.rows[0].cells[index], direction);
            });
        }
        this.headers.forEach(header => {
            header.tabIndex = 0;
            header.addEventListener('click', () => this.sort(header));
            header.addEventListener('keydown', event => {
                if (event.key === 'Enter' || event.key === ' ') {
                    event.preventDefault();
                    this.sort(header);
                }
            });
        });
        table.addEventListener('row-updated', () => {
            const header = table.querySelector('th[aria-sort]');
            if (header) this.sort(header, header.dataset.sortDir, this.currentPage);
        });
        this.sort(table.querySelector('th[data-default-sort]') || this.headers[0], 'desc');
    }

    sort(header, direction = header.dataset.sortDir === 'asc' ? 'desc' : 'asc', page = 1) {
        for (const item of this.headers) {
            delete item.dataset.sortDir;
            item.removeAttribute('aria-sort');
        }
        header.dataset.sortDir = direction;
        if (this.mobileSort) this.mobileSort.value = header.cellIndex + '-' + direction;
        header.setAttribute('aria-sort', direction === 'asc' ? 'ascending' : 'descending');
        const collator = new Intl.Collator(undefined, {numeric: true, sensitivity: 'base'});
        const value = row => {
            const cell = row.cells[header.cellIndex];
            if (header.dataset.sort === 'billing_period') return row.dataset.period;
            if (header.dataset.sort === 'amount' || header.dataset.sort === 'consumption') {
                return Number(cell.textContent.replace(/[^0-9.-]/g, ''));
            }
            return cell.dataset.sortValue ?? cell.textContent.trim();
        };
        this.rows.sort((a, b) => {
            const x = value(a), y = value(b);
            if (x === '' || y === '') return Number(x === '') - Number(y === '');
            const comparison = typeof x === 'number' ? x - y : collator.compare(x, y);
            return direction === 'asc' ? comparison : -comparison;
        });
        this.rows.forEach(row => this.tbody.append(row));
        this.refresh(page);
    }

    refresh(page = 1) {
        const term = this.search?.value.trim().toLowerCase();
        const month = this.period?.value;
        this.allRows = this.rows.filter(row =>
            (!term || row.cells[1].textContent.toLowerCase().includes(term) ||
                row.dataset.meter?.toLowerCase().includes(term) ||
                (term.startsWith('#') ? row.dataset.searchId === term.slice(1) : row.dataset.searchId?.includes(term))) &&
            (!month || row.dataset.period === month) &&
            this.filters.every(field => !field.value || row.dataset[field.dataset.filterField] === field.value)
        );
        this.totalPages = Math.ceil(this.allRows.length / this.rowsPerPage) || 1;
        this.showPage(Math.min(page, this.totalPages));
    }

    showPage(pageNumber) {
        this.currentPage = pageNumber;
        const start = (pageNumber - 1) * this.rowsPerPage;
        const visible = new Set(this.allRows.slice(start, start + this.rowsPerPage));
        this.rows.forEach(row => row.hidden = !visible.has(row));
        this.empty.hidden = visible.size > 0;
        this.table.dispatchEvent(new CustomEvent('records:display', {detail: this.allRows}));
        this.updatePaginationControls();
    }

    setupPagination() {
        // Create pagination info
        const paginationInfo = document.createElement('div');
        paginationInfo.className = 'pagination-info';
        
        // Create pagination controls
        const paginationControls = document.createElement('div');
        paginationControls.className = 'pagination-controls';
        
        // Previous button
        const prevButton = document.createElement('button');
        prevButton.className = 'pagination-button';
        prevButton.textContent = 'Previous';
        prevButton.addEventListener('click', () => {
            if (this.currentPage > 1) this.showPage(this.currentPage - 1);
        });
        
        // Next button
        const nextButton = document.createElement('button');
        nextButton.className = 'pagination-button';
        nextButton.textContent = 'Next';
        nextButton.addEventListener('click', () => {
            if (this.currentPage < this.totalPages) this.showPage(this.currentPage + 1);
        });
        
        // Add elements to container
        this.paginationContainer.appendChild(paginationInfo);
        paginationControls.appendChild(prevButton);
        paginationControls.appendChild(nextButton);
        this.paginationContainer.appendChild(paginationControls);
        
        // Store references for updating
        this.paginationInfo = paginationInfo;
        this.prevButton = prevButton;
        this.nextButton = nextButton;
    }

    updatePaginationControls() {
        const totalRows = this.allRows.length;
        const start = totalRows === 0 ? 0 : (this.currentPage - 1) * this.rowsPerPage + 1;
        const end = Math.min(start + this.rowsPerPage - 1, totalRows);
        
        // Update info text
        if (totalRows === 0) {
            this.paginationInfo.textContent = 'Showing 0 to 0 of 0 entries';
        } else {
            this.paginationInfo.textContent = `Showing ${start} to ${end} of ${totalRows} entries`;
        }
        
        // Update button states
        this.prevButton.disabled = this.currentPage === 1;
        this.nextButton.disabled = this.currentPage === this.totalPages;
    }

}

document.addEventListener('DOMContentLoaded', () => {
    document.querySelectorAll('.paginated-table').forEach(table => new TablePagination(table));
});

// Native dialogs handle keyboard containment and Escape. Restore the actual opener
// explicitly, including when an asynchronous request opened the dialog.
function openModal(dialog, opener) {
    if (dialog.open) return;
    dialog.addEventListener('close', () => {
        if (!dialog.open) opener.focus();
    }, {once: true});
    dialog.showModal();
    dialog.querySelector('input:not([type=hidden]), select, textarea')?.focus();
}

document.querySelectorAll('dialog.modal-overlay').forEach(dialog => {
    dialog.addEventListener('click', event => {
        if (dialog.getAttribute('aria-busy') !== 'true' &&
            (event.target === dialog || event.target.closest('.modal-close'))) dialog.close();
    });
});

// Global alert function
function showAlert(message, type = 'success', duration = 3000) {
    // Create alert element
    const alertDiv = document.createElement('div');
    alertDiv.className = `alert alert-${type} toast`;
    
    // Add icon based on type
    let icon = '';
    switch(type) {
        case 'success':
            icon = 'check-circle';
            break;
        case 'warning':
            icon = 'exclamation-triangle';
            break;
        case 'error':
        case 'danger':
            icon = 'exclamation-circle';
            break;
        case 'info':
            icon = 'info-circle';
            break;
    }
    
    // Set content with icon
    const symbol = document.createElement('i');
    symbol.className = 'fas fa-' + icon;
    const text = document.createElement('p');
    text.textContent = message;
    alertDiv.setAttribute('role', type === 'error' ? 'alert' : 'status');
    alertDiv.append(symbol, text);

    // Add to document
    document.body.appendChild(alertDiv);
    
    // Remove after duration
    setTimeout(() => {
        alertDiv.style.animation = 'fadeOut 0.3s ease forwards';
        setTimeout(() => alertDiv.remove(), 300);
    }, duration);
}

// Convert Django messages to toast notifications
document.addEventListener('DOMContentLoaded', function() {
    const messages = document.querySelectorAll('.messages .alert');
    messages.forEach(message => {
        const text = message.textContent.trim();
        const type = message.classList.contains('alert-error') ? 'error' : 
                    Array.from(message.classList)
                         .find(cls => cls.startsWith('alert-'))
                         ?.replace('alert-', '') || 'info';
        
        // Remove original message
        message.remove();
        
        // Show as toast
        showAlert(text, type);
    });
    
    // Remove empty messages container
    const messagesContainer = document.querySelector('.messages');
    if (messagesContainer && !messagesContainer.children.length) {
        messagesContainer.remove();
    }
});
