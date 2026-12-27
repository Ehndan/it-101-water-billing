// The server owns unit conversion, monetary rounding and rate selection.
function billPreview(form, isReady, prefix = '') {
    const previous = form.elements.previous_reading;
    const current = form.elements.current_reading;
    const period = form.elements.billing_period;
    const submit = form.querySelector('[type=submit]');
    const rate = form.querySelector('#' + prefix + 'rate-preview');
    const retry = form.querySelector('#' + prefix + 'retry-rate');
    const amount = form.querySelector('#' + prefix + 'amount-display');
    const consumption = form.querySelector('#' + prefix + 'consumption-display');
    const id = form.elements.tariff_id;
    let version = 0;
    let pending;
    let verified;

    function inputs() {
        return new URLSearchParams({
            previous_reading: previous.value, current_reading: current.value, billing_period: period.value
        }).toString();
    }

    function ready() {
        return isReady() && verified === inputs() && !!id.value;
    }

    function refresh() {
        const request = ++version;
        clearTimeout(pending);
        verified = null;
        id.value = '';
        submit.disabled = true;
        retry.hidden = true;
        rate.textContent = '';
        amount.textContent = consumption.textContent = '—';
        const valid = isReady() && Number.isFinite(previous.valueAsNumber);
        current.setCustomValidity(valid && current.valueAsNumber <= previous.valueAsNumber
            ? 'Current reading must be greater than previous reading.' : '');
        if (current.value && !current.validity.valid) rate.textContent = current.validationMessage;
        if (!valid || !period.value || !current.validity.valid || !current.value) return;
        const params = inputs();
        rate.textContent = 'Checking rate…';
        pending = setTimeout(async () => {
            const controller = new AbortController();
            const timeout = setTimeout(() => controller.abort(), 12000);
            try {
                const response = await fetch('/bills/preview/?' + params, {
                    cache: 'no-store', signal: controller.signal
                });
                const data = await response.json();
                if (request !== version || params !== inputs()) return;
                if (!response.ok || !Number.isInteger(data.tariff_id) || !/^\d+\.\d{2}$/.test(data.amount)) {
                    throw new Error(data.message || 'Could not confirm the rate.');
                }
                id.value = data.tariff_id;
                consumption.textContent = data.consumption;
                amount.textContent = data.amount;
                rate.textContent = data.rate;
                verified = params;
                submit.disabled = !ready();
            } catch (error) {
                if (request !== version) return;
                rate.textContent = error.name === 'Error' ? error.message : 'Could not confirm the rate.';
                retry.hidden = false;
            } finally {
                clearTimeout(timeout);
            }
        }, 150);
    }
    retry.addEventListener('click', refresh);
    current.addEventListener('input', refresh);
    period.addEventListener('input', refresh);
    form.addEventListener('submit', e => {
        if (!ready()) {
            e.preventDefault();
            refresh();
        }
    });
    return {refresh, ready};
}
