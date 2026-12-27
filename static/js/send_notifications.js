document.addEventListener('DOMContentLoaded', () => {
    const form = document.getElementById('send-notifications-form');
    const templates = JSON.parse(document.getElementById('notice-templates').textContent);
    const preview = document.getElementById('message-template');
    const submit = form.querySelector('[type=submit]');
    const confirmation = document.getElementById('confirmation');

    function refresh() {
        const live = form.elements.mode.value === 'sms';
        const period = form.elements.billing_period.value;
        const sampleDate = new Date(period + '-28T00:00:00Z');
        if (period && Number.isFinite(sampleDate.getTime())) {
            const format = options => sampleDate.toLocaleDateString('en-US', {timeZone: 'UTC', ...options});
            const example = {
                name: 'Juan Dela Cruz', amount: '150.00',
                month: format({month: 'long', year: 'numeric'}),
                due: format({month: 'short', day: 'numeric', year: 'numeric'})
            };
            preview.textContent = templates[form.elements.notification_type.value]
                .replace(/\{(name|amount|month|due)\}/g, (_, key) => example[key]);
        } else {
            preview.textContent = 'Select a billing month to preview a sample notice.';
        }
        submit.textContent = live ? 'Send live SMS' : 'Run simulation';
        if (confirmation) {
            confirmation.hidden = !live;
            form.elements.confirm.required = live;
            form.elements.confirm.checked = false;
        }
    }
    for (const field of ['mode', 'notification_type', 'billing_period']) {
        form.elements[field].addEventListener('change', refresh);
    }
    form.addEventListener('submit', () => {
        submit.disabled = true;
        submit.textContent = form.elements.mode.value === 'sms' ? 'Sending…' : 'Simulating…';
    });
    window.addEventListener('pageshow', () => {
        submit.disabled = false;
        refresh();
    });
    refresh();
});
