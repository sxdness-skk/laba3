/**
 * Демо-оплата: маски полей карты и проверка перед отправкой.
 *
 * Поля ищутся по стандартным атрибутам autocomplete="cc-number|cc-exp|cc-csc",
 * поэтому id в Django-форме могут быть любыми. Запасные варианты — name/id полей.
 * Сообщения проверки показываются штатным браузерным способом
 * (setCustomValidity + reportValidity), поэтому работают и без стилей.
 */
(() => {
  'use strict';

  const pick = selectors => {
    for (const selector of selectors) {
      const field = document.querySelector(selector);
      if (field) return field;
    }
    return null;
  };

  const number = pick([
    'input[autocomplete="cc-number"]',
    'input[name="card_number"]',
    '#id_card_number',
    '#card-number'
  ]);
  const expiry = pick([
    'input[autocomplete="cc-exp"]',
    'input[name="expiry"]',
    '#id_expiry',
    '#card-expiry'
  ]);
  const cvc = pick([
    'input[autocomplete="cc-csc"]',
    'input[name="cvc"]',
    '#id_cvc',
    '#card-cvc'
  ]);

  // Без полей карты скрипту нечего делать (например, на других страницах).
  if (!number || !expiry || !cvc) return;

  const form = number.form || number.closest('form');

  const NUMBER_MESSAGE = 'Введи 16 цифр номера карты.';
  const EXPIRY_MESSAGE = 'Укажи текущий или будущий месяц в формате ММ/ГГ.';
  const CVC_MESSAGE = 'Введи три цифры CVC.';

  /** 16 цифр, разбитые на группы по четыре: «0000 0000 0000 0000». */
  function formatNumber(value) {
    return value
      .replace(/\D/g, '')
      .slice(0, 16)
      .replace(/(\d{4})(?=\d)/g, '$1 ');
  }

  /** Четыре цифры с косой чертой после месяца: «ММ/ГГ». */
  function formatExpiry(value) {
    const digits = value.replace(/\D/g, '').slice(0, 4);
    return digits.length <= 2 ? digits : digits.slice(0, 2) + '/' + digits.slice(2);
  }

  function isNumberValid() {
    return /^\d{16}$/.test(number.value.replace(/\s/g, ''));
  }

  /** Срок действия — текущий или будущий месяц (карта жива до конца месяца). */
  function isExpiryValid() {
    const match = /^(0[1-9]|1[0-2])\/(\d{2})$/.exec(expiry.value);
    if (!match) return false;
    const month = Number(match[1]);
    const year = 2000 + Number(match[2]);
    const now = new Date();
    return year * 12 + month >= now.getFullYear() * 12 + now.getMonth() + 1;
  }

  function isCvcValid() {
    return /^\d{3}$/.test(cvc.value);
  }

  /** Проверить все поля и проставить/снять русские сообщения об ошибках. */
  function validate() {
    const numberOk = isNumberValid();
    const expiryOk = isExpiryValid();
    const cvcOk = isCvcValid();
    number.setCustomValidity(numberOk ? '' : NUMBER_MESSAGE);
    expiry.setCustomValidity(expiryOk ? '' : EXPIRY_MESSAGE);
    cvc.setCustomValidity(cvcOk ? '' : CVC_MESSAGE);
    return numberOk && expiryOk && cvcOk;
  }

  // Маски: значения переформатируются на каждом вводе, ошибка снимается.
  number.addEventListener('input', () => {
    number.value = formatNumber(number.value);
    number.setCustomValidity('');
  });

  expiry.addEventListener('input', () => {
    expiry.value = formatExpiry(expiry.value);
    expiry.setCustomValidity('');
  });

  cvc.addEventListener('input', () => {
    cvc.value = cvc.value.replace(/\D/g, '').slice(0, 3);
    cvc.setCustomValidity('');
  });

  // Встроенная проверка формы: при ошибке показываем её до отправки на сервер.
  if (form) {
    form.addEventListener('submit', event => {
      if (validate()) return;
      event.preventDefault();
      form.reportValidity();
    });
  }
})();
