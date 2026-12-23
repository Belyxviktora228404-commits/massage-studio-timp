document.querySelectorAll('form[data-confirm]').forEach(form => {
  form.addEventListener('submit', event => {
    if (!window.confirm(form.dataset.confirm)) event.preventDefault();
  });
});

document.querySelectorAll('.times input').forEach(slot => {
  slot.addEventListener('change', () => {
    document.querySelectorAll('.times input:checked').forEach(other => {
      if (other !== slot) other.checked = false;
    });
  });
});