/**
 * Профиль: выбор талисмана в слоте отправляется сразу.
 *
 * В исходном сайте смена значения в списке вызывала set_profile_pin и
 * перерисовку витрины — кнопки «Сохранить» не было. Здесь так же: меняем
 * значение → форма слота уходит на сервер → страница показывает витрину
 * заново. Без JavaScript остаётся кнопка «Сохранить» (она в <noscript>).
 */
(() => {
  'use strict';

  const selects = document.querySelectorAll('select[data-autopin]');
  for (const select of selects) {
    select.addEventListener('change', () => {
      const form = select.form;
      if (!form) return;
      // Важно не отключать сам select: отключённое поле не попадает
      // в данные формы, и сервер не узнал бы выбранный талисман.
      if (typeof form.requestSubmit === 'function') form.requestSubmit();
      else form.submit();
    });
  }
})();
