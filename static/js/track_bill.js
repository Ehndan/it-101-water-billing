// Keep codes in POST bodies. The form still works without JavaScript.
document.addEventListener('submit', async event => {
    const form = event.target;
    if (form.id !== 'lookup') return;
    event.preventDefault();
    if (form.getAttribute('aria-busy') === 'true') return;
    const status = form.querySelector('#lookup-status');
    const input = form.elements.code;
    const button = form.querySelector('button');
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), 12000);
    form.querySelector('#code-error')?.remove();
    form.setAttribute('aria-busy', 'true');
    input.readOnly = button.disabled = true;
    status.textContent = 'Checking your bill…';
    try {
        const response = await fetch(form.action, {
            method: 'POST', body: new FormData(form), cache: 'no-store',
            redirect: 'error', signal: controller.signal
        });
        if (!response.ok && response.status !== 429) throw new Error();
        const page = new DOMParser().parseFromString(await response.text(), 'text/html');
        const panel = page.querySelector('.tracking');
        if (!panel) throw new Error();
        document.querySelector('.tracking').replaceWith(panel);
        (panel.querySelector('#code') || panel).focus();
    } catch {
        input.readOnly = button.disabled = false;
        form.removeAttribute('aria-busy');
        status.textContent = 'Could not check your bill. Check your connection and try again, or reload the page.';
    } finally {
        clearTimeout(timeout);
    }
});
