/**
 * Омикудзи: диалог с тремя листками и «живое» открытие результата.
 *
 * Разметка — как в исходном сайте:
 *   <button id="draw">Выбрать листок</button>
 *   <dialog id="result" data-autoopen="0|1" data-has-card="0|1">
 *     <form id="draw-form" method="post" action="/draw/">
 *       <input type="hidden" name="slip" id="slip-value">
 *       <button class="lot" data-slip="1">…</button> ×3
 *       <div id="reading"><h2 id="fortune">…</h2><p id="advice">…</p><small id="reward">…</small></div>
 *     </form>
 *     <div id="drawStatus"></div>
 *     <button id="tryLot" name="trial" value="1">Вытянуть пробный листок</button>
 *   </dialog>
 *
 * Сервер отвечает JSON в том же формате, что рендерит шаблон:
 *   {sign, title, advice, reward, saved, slip}
 * Если JSON получить не удалось (нет сети, отключён JS-перехват), форма
 * отправляется обычным POST — страница перезагрузится с тем же результатом.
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
  const reading = document.getElementById('reading');
  const fortune = document.getElementById('fortune');
  const advice = document.getElementById('advice');
  const reward = document.getElementById('reward');
  const pickTitle = document.getElementById('pickTitle');
  const drawStatus = document.getElementById('drawStatus');
  const tryLot = document.getElementById('tryLot');

  /** Открыть модальное окно (запасной путь — атрибут open). */
  function openDialog() {
    if (!dialog.open) {
      if (typeof dialog.showModal === 'function') dialog.showModal();
      else dialog.setAttribute('open', '');
    }
    // Если сервер уже отдал сегодняшний листок, окно открыто в состоянии
    // «показан результат»: остаётся отдать фокус кнопке закрытия.
    if (dialog.classList.contains('revealed')) {
      if (closeButton) closeButton.focus();
      return;
    }
    const first = lots[0] || closeButton;
    if (first) first.focus();
  }

  /** Показать результат: перевернуть листок и напечатать текст. */
  function reveal(payload) {
    const slip = String(payload.slip || '1');
    const chosen = lots.find(lot => lot.dataset.slip === slip) || lots[0];
    if (chosen) {
      const face = chosen.querySelector('.face');
      if (face) face.textContent = payload.sign || '';
    }
    if (fortune) fortune.textContent = payload.title || '';
    if (advice) advice.textContent = payload.advice || '';
    if (reward) {
      reward.textContent = payload.reward == null
        ? 'Пробный листок · без начисления'
        : 'Удача за сегодня: +' + payload.reward;
    }
    if (pickTitle) {
      pickTitle.textContent = payload.saved ? 'Твой листок на сегодня' : 'Твой листок';
    }
    if (drawStatus) {
      drawStatus.textContent = payload.saved
        ? 'Следующий ежедневный листок — после полуночи по Владивостоку.'
        : '';
    }
    for (const lot of lots) {
      lot.disabled = true;
      lot.classList.toggle('chosen', lot === chosen);
    }

    // Как в исходном сайте: настоящий листок «переезжает» и на картинку
    // в герой-блоке — знак на бумаге и подпись для скринридера.
    if (payload.reward != null) {
      const art = document.querySelector('.art');
      const front = art && art.querySelector('.paper.front');
      const back = art && art.querySelector('.paper.back');
      const strong = front && front.querySelector('strong');
      if (strong) strong.textContent = payload.sign || '';
      if (back) back.hidden = true;
      if (art) {
        art.setAttribute('role', 'img');
        art.setAttribute('aria-label', 'Твой листок — ' + (payload.title || ''));
      }
    }

    dialog.classList.remove('dealing');
    dialog.classList.add('revealed');
    if (reading) reading.hidden = false;
    if (tryLot) tryLot.hidden = false;
    if (closeButton) closeButton.focus();
  }

  /** Отправить форму листка и вернуть JSON-ответ сервера. */
  async function send(data) {
    const response = await fetch(form.action, {
      method: 'POST',
      body: data,
      credentials: 'same-origin',
      headers: {
        'X-Requested-With': 'XMLHttpRequest',
        Accept: 'application/json'
      }
    });
    if (!response.ok) {
      let message = 'Не удалось открыть листок. Выбери ещё раз.';
      try {
        const body = await response.json();
        if (body && body.error) message = body.error;
      } catch (error) {
        /* тело не JSON — оставляем текст по умолчанию */
      }
      throw new Error(message);
    }
    return response.json();
  }

  if (drawButton) {
    drawButton.addEventListener('click', event => {
      // Кнопка — submit внутри формы (работает и без JS), но со скриптом
      // мы не отправляем её сразу, а сначала показываем выбор листка.
      event.preventDefault();
      openDialog();
    });
  }

  // data-autoopen="1" — результат пришёл обычной отправкой формы, показываем сразу.
  if (dialog.dataset.autoopen === '1') {
    if (document.readyState === 'loading') {
      document.addEventListener('DOMContentLoaded', openDialog, { once: true });
    } else {
      openDialog();
    }
  }

  if (form) {
    form.addEventListener('submit', async event => {
      event.preventDefault();

      // Какой листок выбрали: у кнопок-листков есть data-slip, у «пробного»
      // листка — name="trial". Обе кнопки находятся внутри формы.
      const submitter = event.submitter || null;
      if (submitter && submitter.dataset && submitter.dataset.slip) {
        if (slipInput) slipInput.value = submitter.dataset.slip;
      }

      const data = new FormData(form);
      if (submitter && submitter.name) data.set(submitter.name, submitter.value);
      if (slipInput) data.set('slip', slipInput.value || '1');

      for (const lot of lots) lot.disabled = true;
      if (drawStatus) drawStatus.textContent = 'Открываем листок…';

      try {
        reveal(await send(data));
      } catch (error) {
        if (drawStatus) drawStatus.textContent = error.message;
        // Разрешаем попробовать снова, если листка на сегодня ещё нет.
        if (dialog.dataset.hasCard !== '1') {
          for (const lot of lots) lot.disabled = false;
        }
      }
    });
  }

  // Клик по затемнённому фону закрывает окно.
  dialog.addEventListener('click', event => {
    if (event.target !== dialog) return;
    const rect = dialog.getBoundingClientRect();
    const inside = event.clientX >= rect.left && event.clientX <= rect.right &&
      event.clientY >= rect.top && event.clientY <= rect.bottom;
    if (!inside && typeof dialog.close === 'function') dialog.close();
  });
})();
