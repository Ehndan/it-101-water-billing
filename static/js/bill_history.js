const historyTable = document.querySelector('.bill-history table');
const total = document.getElementById('receipt-total');
const filterToggle = document.getElementById('filter-toggle');
filterToggle.addEventListener('click', () => {
    const open = filterToggle.getAttribute('aria-expanded') === 'true';
    filterToggle.setAttribute('aria-expanded', String(!open));
});
const pesos = new Intl.NumberFormat('en-PH', {minimumFractionDigits: 2, maximumFractionDigits: 2});

function closeDetails() {
    historyTable.querySelector('.payment-detail')?.remove();
    historyTable.querySelector('.expand[aria-expanded="true"]')?.setAttribute('aria-expanded', 'false');
}

historyTable.addEventListener('records:display', ({detail: rows}) => {
    closeDetails();
    const recorded = rows.filter(row => row.dataset.record === 'recorded');
    document.getElementById('receipt-count').textContent = recorded.length;
    document.getElementById('missing-count').textContent = rows.length - recorded.length;
    if (total) {
        const cents = recorded.reduce((sum, row) => sum + Number(row.dataset.paid.replace('.', '')), 0);
        total.textContent = '₱' + pesos.format(cents / 100);
    }
    const count = Array.from(document.querySelectorAll('#period-filter, [data-filter-field]'))
        .filter(field => field.value).length;
    document.getElementById('filter-count').textContent = count ? ' (' + count + ')' : '';
    const filtered = count || document.getElementById('table-search').value.trim();
    document.getElementById('filter-state').textContent = filtered ? 'Filtered results' : 'All paid bills';
});

historyTable.addEventListener('click', event => {
    const toggle = event.target.closest('.expand');
    if (!toggle) return;
    const open = toggle.getAttribute('aria-expanded') === 'true';
    closeDetails();
    if (open) return;
    toggle.setAttribute('aria-expanded', 'true');
    const row = toggle.closest('tr');
    const details = document.createElement('tr');
    details.className = 'payment-detail';
    const cell = details.insertCell();
    cell.colSpan = row.cells.length;
    cell.append(row.querySelector('template').content.cloneNode(true));
    row.after(details);
});
