/**
 * Омикудзи: диалог выбора листка.
 *
 * Ожидаемая разметка (Django-шаблон):
 *   <button id="draw">Выбрать листок</button>
 *   <dialog id="result" data-autoopen="1">   <!-- data-autoopen="1" — открыть сразу -->
 *     <form method="dialog"><button class="close" aria-label="Закрыть">×</button></form>
 *     <form id="draw-form" method="post" action="…">
 *       <input type="hidden" id="slip-value" name="slip" value="">
 *       <button type="submit" class="lot" data-slip="1">…</button>
 *       <button type="submit" class="lot" data-slip="2">…</button>
 *       <button type="submit" class="lot" data-slip="3">…</button>
 *     </form>
 *   </dialog>
 *
 * Кнопки .lot не отправляют форму сами: скрипт запоминает номер листка
 * в скрытом поле и отправляет форму, чтобы решение принимал сервер.
 * Закрытие по Esc и кнопке «×» работает нативно (form method="dialog").
 */
(() => {
  'use strict';

  const dialog = document.getElementById('result');
  if (!dialog) return;

  const drawButton = document.getElementById('draw');
  const form = document.getElementById('draw-form');
  const slipInput = document.getElementById('slip-value');
  const closeButton = dialog.querySelector('.close');
  const lots = Array.from(dialog.querySelectorAll('.lot[data-slip]'));

  /** Открыть диалог как модальное окно; запасной путь — атрибут open. */
  function openDialog() {
    if (dialog.open) return;
    if (typeof dialog.showModal === 'function') {
      dialog.showModal();
    } else {
      dialog.setAttribute('open', '');
    }
    // Фокус на первом листке — диалог сразу доступен с клавиатуры.
    const first = lots[0] || closeButton;
    if (first) first.focus();
  }

  /** Закрыть диалог (для браузеров без поддержки dialog.close()). */
  function closeDialog() {
    if (!dialog.open) return;
    if (typeof dialog.close === 'function') dialog.close();
    else dialog.removeAttribute('open');
  }

  // Кнопка — это submit внутри формы (работает и без JS). Со скриптом
  // отменяем отправку и показываем диалог выбора листка.
  if (drawButton) {
    drawButton.addEventListener('click', event => {
      event.preventDefault();
      openDialog();
    });
  }

  // data-autoopen="1" — показать результат сразу при загрузке страницы.
  if (dialog.dataset.autoopen === '1') {
    if (document.readyState === 'loading') {
      document.addEventListener('DOMContentLoaded', openDialog, { once: true });
    } else {
      openDialog();
    }
  }

  if (closeButton) {
    closeButton.addEventListener('click', event => {
      // Если браузер не умеет dialog.close(), закрываем вручную.
      if (typeof dialog.close !== 'function') {
        event.preventDefault();
        closeDialog();
      }
    });
  }

  // Клик по затемнённой области вокруг карточки закрывает окно.
  // Клик внутри самой карточки (в том числе по её отступам) ничего не делает.
  dialog.addEventListener('click', event => {
    if (event.target !== dialog) return;
    const rect = dialog.getBoundingClientRect();
    const inside = event.clientX >= rect.left && event.clientX <= rect.right &&
      event.clientY >= rect.top && event.clientY <= rect.bottom;
    if (!inside) closeDialog();
  });

  // Запасной обработчик Esc: нативный dialog делает это сам.
  if (typeof dialog.showModal !== 'function') {
    dialog.addEventListener('keydown', event => {
      if (event.key === 'Escape') closeDialog();
    });
  }

  // После закрытия окна листки снова доступны для следующего открытия.
  dialog.addEventListener('close', () => {
    for (const lot of lots) lot.disabled = false;
  });

  for (const lot of lots) {
    lot.addEventListener('click', event => {
      event.preventDefault();
      if (!slipInput || !form || lot.disabled) return;
      slipInput.value = lot.dataset.slip;
      // Блокируем повторный выбор, пока сервер не ответил.
      for (const item of lots) item.disabled = true;
      if (typeof form.requestSubmit === 'function') form.requestSubmit();
      else form.submit();
    });
  }
})();
