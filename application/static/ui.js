function registrationError(field, finished) {
  const value = field.value;
  if (!value) {
    if (!finished || !field.required) return '';
    return field.name === 'username' ? 'Введите логин.' : 'Введите пароль.';
  }
  if (field.name === 'phone') {
    if (/[^0-9+]/.test(value)) return 'Введите номер цифрами без букв, пробелов, скобок и дефисов.';
    if (!/^\+?\d*$/.test(value)) return 'Знак + можно поставить только один раз в начале номера.';
    const digits = value.replace('+', '').length;
    if (digits > 15 || (finished && digits < 10)) return `В номере должно быть 10–15 цифр. Сейчас введено ${digits}.`;
  } else {
    if (field.validity.patternMismatch) return 'Используйте латинские буквы, цифры и знаки . - _ без пробелов.';
    if (!value.trim()) return 'Добавьте в пароль хотя бы один символ кроме пробела.';
    const length = Array.from(value).length;
    if (finished && length < field.minLength) return `Минимум ${field.minLength} символов. Сейчас введено ${length}.`;
  }
  return '';
}

const fields = [...document.querySelectorAll('.reg-field input')];
if (fields.length) {
  const form = fields[0].form;
  function validate(field, finished) {
    const error = document.getElementById(field.id + '-error');
    const message = registrationError(field, finished);
    if (error.textContent !== message) error.textContent = message;
    field.setAttribute('aria-invalid', String(Boolean(message)));
    return !message;
  }
  fields.forEach(field => {
    field.addEventListener('input', () => validate(field, field.getAttribute('aria-invalid') === 'true'));
    field.addEventListener('blur', event => {
      // Не сдвигаем кнопку между нажатием и отпусканием мыши.
      if (event.relatedTarget?.type !== 'submit') validate(field, true);
    });
  });
  form.addEventListener('submit', event => {
    const invalid = fields.filter(field => !validate(field, true));
    if (invalid.length) {
      event.preventDefault();
      invalid[0].focus();
    }
  });
  form.noValidate = true;
}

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
