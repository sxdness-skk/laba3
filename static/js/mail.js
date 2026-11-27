/**
 * Подарки: поиск получателя без перезагрузки страницы.
 *
 * Ожидаемая разметка (Django-шаблон):
 *   <form id="search-form" method="get">           <!-- data-mail-search тоже подойдёт -->
 *     <input id="search-term" name="term">
 *   </form>
 *   <div id="search-results" aria-live="polite"></div>
 *   <form id="gift-form" method="post">
 *     <input type="hidden" id="id_recipient" name="recipient">
 *     <div id="gift-block" hidden>…</div>
 *     <span id="recipient-name"></span>
 *   </form>
 *
 * Представление /mail/search/ отвечает JSON:
 *   {"results": [{"uuid": "…", "nickname": "…"}]}
 * Подойдёт и обычный массив. Неизвестные поля не ломают рендер.
 */
(() => {
  'use strict';

  const pick = selectors => {
    for (const selector of selectors) {
      const element = document.querySelector(selector);
      if (element) return element;
    }
    return null;
  };

  const searchForm = pick(['#search-form', 'form[data-mail-search]', '#searchForm']);
  const searchTerm = pick([
    '#search-term',
    'form[data-mail-search] input[name="term"]',
    '#searchTerm',
    'input[name="term"]'
  ]);
  const results = pick(['#search-results', '[data-search-results]', '#matches']);
  const recipient = document.getElementById('id_recipient');
  const giftBlock = document.getElementById('gift-block');
  const recipientName = pick(['#recipient-name', '#gift-recipient']);

  if (!searchForm || !searchTerm || !results) return;

  let controller = null;
  let chosenButton = null;

  /** Короткий текстовый блок вместо ручного innerHTML. */
  function note(text) {
    const paragraph = document.createElement('p');
    paragraph.className = 'form-note';
    paragraph.textContent = text;
    return paragraph;
  }

  /** Список игроков из ответа: массив или объект с частым именем поля. */
  function playersOf(data) {
    if (Array.isArray(data)) return data;
    for (const key of ['results', 'players', 'items']) {
      if (Array.isArray(data?.[key])) return data[key];
    }
    return [];
  }

  function showPlayerName(name) {
    if (recipientName) recipientName.textContent = 'Кому — ' + name;
  }

  function choosePlayer(uuid, name, button) {
    if (recipient) recipient.value = uuid;
    showPlayerName(name);

    // Подсвечиваем выбранную кнопку, не перестраивая список.
    if (chosenButton && chosenButton !== button) {
      chosenButton.disabled = false;
      chosenButton.textContent = 'Выбрать';
    }
    chosenButton = button;
    button.textContent = 'Выбран';
    button.disabled = true;

    if (giftBlock) {
      giftBlock.hidden = false;
      const amount = giftBlock.querySelector(
        'input[name="amount"], #id_amount, input[type="number"]'
      );
      if (amount) amount.focus();
    }
  }

  function render(players) {
    results.replaceChildren();
    if (!players.length) {
      results.append(note('Никого не нашли. Проверь имя игрока.'));
      return;
    }
    for (const player of players) {
      const uuid = player?.uuid || player?.id;
      const name = player?.nickname || player?.name || 'Игрок';
      if (!uuid) continue;

      const row = document.createElement('div');
      row.className = 'person-row';

      const label = document.createElement('span');
      label.textContent = name;

      const choose = document.createElement('button');
      choose.type = 'button';
      choose.className = 'button-link';
      choose.textContent = 'Выбрать';
      choose.addEventListener('click', () => choosePlayer(uuid, name, choose));

      row.append(label, choose);
      results.append(row);
    }
  }

  async function search(term) {
    // Отменяем предыдущий запрос, чтобы старый ответ не перетёр новый.
    if (controller) controller.abort();
    controller = new AbortController();
    const { signal } = controller;

    results.replaceChildren(note('Ищем…'));
    try {
      const url = '/mail/search/?term=' + encodeURIComponent(term);
      const response = await fetch(url, {
        headers: { Accept: 'application/json' },
        signal
      });
      if (!response.ok) throw new Error('HTTP ' + response.status);
      const data = await response.json();
      if (signal.aborted) return;
      render(playersOf(data));
    } catch (error) {
      if (error?.name === 'AbortError') return;
      results.replaceChildren(note('Не удалось выполнить поиск. Попробуй ещё раз.'));
    }
  }

  searchForm.addEventListener('submit', event => {
    event.preventDefault();
    const term = searchTerm.value.trim();
    // Новый поиск сбрасывает ранее выбранного получателя.
    if (recipient) recipient.value = '';
    if (giftBlock) giftBlock.hidden = true;
    chosenButton = null;
    if (!term) {
      results.replaceChildren(note('Введи имя игрока.'));
      return;
    }
    void search(term);
  });
})();
