// Inline "Check SSL / GET / ping" toggles: submit in the background and swap only
// the record's row, so the page never reloads and filters, paging and expanded
// zone groups are kept. Delegated from the document, so rows inserted later work too.
(() => {
  document.addEventListener('submit', async (event) => {
    const form = event.target.closest('form.ssl-inline-toggle');
    if (!form) return;
    event.preventDefault();
    event.stopImmediatePropagation();

    const row = form.closest('tr');
    const input = form.querySelector('input[name="enabled"]');
    if (!row || !input || input.disabled) return;
    const body = new FormData(form);
    const selected = row.querySelector('.record-select')?.checked ?? false;
    input.disabled = true;

    try {
      const response = await fetch(form.action, {
        method: 'POST',
        body,
        headers: {'HX-Request': 'true', 'HX-Current-URL': window.location.href},
      });
      if (!response.ok) throw new Error(await response.text() || 'The check could not be changed.');
      const template = document.createElement('template');
      template.innerHTML = (await response.text()).trim();
      const updatedRow = template.content.firstElementChild;
      if (!updatedRow || updatedRow.tagName !== 'TR') throw new Error('Unexpected server response.');
      updatedRow.hidden = row.hidden;
      row.replaceWith(updatedRow);
      const checkbox = updatedRow.querySelector('.record-select');
      if (checkbox) checkbox.checked = selected;
      window.htmx?.process(updatedRow);
      document.dispatchEvent(new CustomEvent('records:changed'));
    } catch (error) {
      input.checked = !input.checked;
      input.disabled = false;
      window.alert(error.message || 'The check could not be changed.');
    }
  }, true);
})();
