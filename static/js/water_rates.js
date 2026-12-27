const estimate = document.getElementById('estimate');
const result = document.getElementById('estimate-result');
let activeEstimate;

estimate.addEventListener('input', () => {
    activeEstimate?.abort();
    result.textContent = '';
});

estimate.addEventListener('submit', async event => {
    event.preventDefault();
    activeEstimate?.abort();
    const controller = activeEstimate = new AbortController();
    result.textContent = 'Calculating…';
    try {
        const query = new URLSearchParams(new FormData(estimate));
        const response = await fetch(estimate.action + '?' + query, {signal: controller.signal});
        const data = await response.json();
        if (controller.signal.aborted) return;
        result.textContent = response.ok
            ? 'Estimated charge ₱' + data.amount + ' · ' + data.rate
            : data.message || 'Unable to calculate this bill.';
    } catch {
        if (!controller.signal.aborted) result.textContent = 'Could not load the rate. Check your connection or sign in again.';
    }
});

const editor = document.getElementById('schedule-rate');
const comparison = document.getElementById('comparison');
if (comparison) {
    comparison.focus();
    function editProposal() {
        comparison.remove();
        editor.removeEventListener('input', invalidateReview);
    }
    function invalidateReview(event) {
        if (!comparison.contains(event.target)) editProposal();
    }
    editor.addEventListener('input', invalidateReview);
    document.getElementById('edit-rate').addEventListener('click', () => {
        editProposal();
        editor.elements.effective_month.focus();
    });
}
