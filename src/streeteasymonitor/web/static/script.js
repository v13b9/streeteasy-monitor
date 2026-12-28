document.addEventListener('DOMContentLoaded', function () {

    new TomSelect('#areas', {
        hidePlaceholder: true,
        plugins: [
            'remove_button',
            'clear_button',
            'optgroup_columns',
        ],
        maxOptions: null,
    });
    
    new TomSelect('#amenities', {
        hidePlaceholder: true,
        plugins: [
            'remove_button',
            'clear_button',
        ],
    });

    const form = document.querySelector('.needs-validation');
    form.addEventListener('submit', function (event) {
        if (form.checkValidity() === false) {
            event.preventDefault();
            event.stopPropagation();
        }
        form.classList.add('was-validated');
    }, false);

});

// Say so when a press or search gets no proper answer.
function complain(text) {
    const box = document.createElement('div');
    box.className = 'alert alert-warning mt-4';
    box.textContent = text;
    document.querySelector('#notice').replaceChildren(box);
}
document.addEventListener('htmx:responseError', (event) =>
    complain(event.detail.xhr.status === 400 ? event.detail.xhr.responseText : 'Something went wrong. Its details are where the program runs.'));
document.addEventListener('htmx:sendError', () => complain('No answer: is the program still running?'));
