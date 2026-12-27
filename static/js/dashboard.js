document.addEventListener('DOMContentLoaded', () => {
    const header = document.querySelector('[data-sort="consumer_name"]');
    const sortName = document.getElementById('sort-name');
    sortName.addEventListener('click', () => {
        header.click();
        sortName.textContent = header.dataset.sortDir === 'asc' ? 'Consumer ↑' : 'Consumer ↓';
    });
    document.querySelector('.dashboard tbody').addEventListener('click', event => {
        const opener = event.target.closest('.bill-detail');
        if (!opener) return;
        document.getElementById('summary-meter').textContent = 'Meter ' + opener.dataset.meter;
        const cells = opener.closest('tr').cells;
        document.getElementById('open-selected-bill').search = new URLSearchParams({
            bill: opener.textContent.trim().slice(1)
        });
        document.getElementById('summary-title').textContent = 'Bill ' + opener.textContent + ' · ' + opener.dataset.period;
        ['consumer', 'usage', 'date', 'amount'].forEach((field, index) => {
            document.getElementById('bill-' + field).textContent = cells[index + 1].textContent;
        });
        openModal(document.getElementById('bill-summary'), opener);
    });
    const button = document.querySelector('[data-action="generate-report"]');
    const dialog = document.getElementById('report-modal-overlay');
    if (!button || !dialog) return;
    button.addEventListener('click', event => {
        event.preventDefault();
        dialog.querySelector('[name="report_month"]').value = billingMonth();
        openModal(dialog, button);
    });
    drawCollections(JSON.parse(document.getElementById('collection-series').textContent));
});

function drawCollections(series) {
    const svg = document.getElementById('collectionsChart');
    const ceiling = Math.max(1, ...series.map(item => item.total));
    const compact = new Intl.NumberFormat('en-PH', {notation: 'compact', maximumFractionDigits: 1});
    function add(tag, attributes, text, parent = svg) {
        const node = document.createElementNS(svg.namespaceURI, tag);
        for (const [key, value] of Object.entries(attributes)) node.setAttribute(key, value);
        if (text) node.textContent = text;
        parent.append(node);
        return node;
    }
    [0, 0.5, 1].forEach(fraction => {
        add('text', {x: 48, y: 140 - 120 * fraction, 'text-anchor': 'end'}, '₱' + compact.format(ceiling * fraction));
    });
    const points = series.map(({month, total}, index) => {
        const x = 55 + index * 46;
        const y = 136 - 120 * total / ceiling;
        add('text', {x, y: 158, 'text-anchor': 'middle'}, month.split(' ')[0]);
        const dot = add('circle', {cx: x, cy: y, r: 4.5, fill: '#10a37a', stroke: 'white', 'stroke-width': 2});
        add('title', {}, month + ' · ₱' + total.toFixed(2), dot);
        return [x, y];
    });
    const path = 'M' + points.join(' L');
    svg.querySelector('#curve').setAttribute('d', path);
    svg.querySelector('#area').setAttribute('d', path + ' V136H55Z');
    svg.removeAttribute('hidden');
}
