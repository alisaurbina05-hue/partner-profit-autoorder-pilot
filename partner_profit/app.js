const $ = selector => document.querySelector(selector);
const esc = value => String(value ?? '').replace(/[&<>"']/g, ch => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[ch]));
const rub = value => new Intl.NumberFormat('ru-RU', {maximumFractionDigits:2}).format(Number(value || 0)) + ' ₽';
let state = null;
const tabs = new Set(['overview', 'machines', 'products', 'expenses', 'catalog', 'ingredients']);
let tab = tabs.has(window.location.hash.slice(1)) ? window.location.hash.slice(1) : 'overview';

function card(label, value, hint, primary = false) {
  return `<div class="card ${primary ? 'primary' : ''}"><div class="label">${label}</div><div class="value">${value}</div><div class="hint">${hint}</div></div>`;
}
function warnings(s) {
  if (s.kit_error) return `<div class="alert error">${esc(s.kit_error)} Выручка не загружена. Сохранённые настройки доступны.</div>`;
  const parts = [];
  if (s.unknown_cogs_sales) parts.push(`Нет себестоимости для ${s.unknown_cogs_sales} продаж`);
  if (s.legacy_cost_sales) parts.push(`Себестоимость ${s.legacy_cost_sales} продаж рассчитана по старым техкартам и ценам`);
  if (s.missing_rent_machines) parts.push(`Не задана аренда для ${s.missing_rent_machines} автоматов`);
  if (s.unassigned.sales) parts.push(`${s.unassigned.sales} продаж не привязаны к списку автоматов`);
  return parts.length ? `<div class="alert"><strong>Расчёт предварительный.</strong> ${parts.map(esc).join('. ')}.</div>` : '';
}
function overview(s) {
  const empty = Boolean(s.kit_error);
  const top = (s.machines || []).slice(0, 8);
  const max = Math.max(1, ...top.map(x => x.revenue));
  const lines = [['Выручка',s.revenue],['Себестоимость по известным позициям',-s.cogs_known],['Аренда автоматов',-s.rent],['Постоянные расходы',-s.fixed],['Переменные расходы',-s.variable],['Роялти',-s.royalty]];
  $('#overview').innerHTML = `<div class="cards">
    ${card('Выручка',empty?'—':rub(s.revenue),empty?'Ожидаем KiT':`${s.sales} продаж`,true)}
    ${card('Себестоимость',empty?'—':rub(s.cogs_known),'По известным ценам')}
    ${card('Все расходы',empty?'—':rub(s.rent+s.fixed+s.variable+s.royalty),'Аренда, расходы, роялти')}
    ${card(s.complete?'Чистая прибыль':'Оценка прибыли',empty?'—':rub(s.estimated_profit),s.complete?'Данные заполнены':'Данные требуют проверки')}
  </div><div class="grid"><div class="panel"><h2>Расчёт за месяц</h2>
  ${lines.map(([name,value]) => `<div class="line"><span>${name}</span><strong>${value<0?'− ':''}${rub(Math.abs(value))}</strong></div>`).join('')}
  <div class="line total"><span>${s.complete?'Чистая прибыль':'Предварительная оценка'}</span><strong>${empty?'—':rub(s.estimated_profit)}</strong></div>
  <p>Налоги, обслуживание и эквайринг внесите как расходы, если они применяются.</p></div>
  <div class="panel"><h2>Выручка по автоматам</h2>${top.map(x => `<div class="barrow"><div class="barhead"><span>${esc(x.name)}</span><strong>${rub(x.revenue)}</strong></div><div class="track"><div class="fill" style="width:${100*x.revenue/max}%"></div></div></div>`).join('') || '<p>Нет данных KiT за этот месяц.</p>'}<button class="action light" data-tab="machines">Все автоматы</button></div></div>
  <div class="panel"><h2>Статус расчёта</h2><p>Чистая прибыль появится после подтверждения себестоимости проданных товаров и аренды по автоматам. До этого оценка не включает неизвестные затраты.</p><div class="hint">KiT обновлён: ${s.as_of?esc(new Date(s.as_of).toLocaleString('ru-RU')):'нет данных'}</div></div>`;
}
function machines(s) {
  $('#machines').innerHTML = `<div class="panel"><h2>Автоматы · ${s.machines.length}</h2><p>Откройте автомат для деталей. Аренда сохраняется и применяется каждый месяц.</p>${s.machines.map(x => `<details><summary><strong>${esc(x.name)}</strong><span>${rub(x.revenue)}</span><span>${x.sales} продаж</span><span>${x.rent===null?'<span class="tag warn">Аренда не задана</span>':rub(x.rent)}</span></summary><div class="detail"><div class="field">Адрес<strong>${esc(x.address||'—')}</strong></div><div class="field">ID KiT<strong>${x.id}</strong></div><div class="field">Себестоимость<strong>${rub(x.cogs)}${x.unknown_cogs?' · есть неизвестная':''}</strong></div><div class="field">Расходы месяца<strong>${rub(x.expenses)}</strong></div><div class="field">Маржа до общих расходов<strong>${rub(x.estimated_profit)}</strong></div><label class="field">Аренда, ₽/мес<input type="number" min="0" step="0.01" data-rent="${x.id}" value="${x.rent??''}" placeholder="Введите сумму"></label><button class="action" data-action="save-rent" data-id="${x.id}">Сохранить</button></div></details>`).join('') || '<p>Список появится после подключения KiT.</p>'}</div>`;
}
function products(s) {
  $('#products').innerHTML = `<div class="panel"><h2>Товары в продажах KiT</h2><p>Для каждого товара можно изменить себестоимость одной продажи. Она заменит расчёт по старой техкарте.</p><div class="tablewrap"><table><thead><tr><th>Товар</th><th>Продажи</th><th>Выручка</th><th>Источник</th><th>Себестоимость 1 шт., ₽</th><th></th></tr></thead><tbody>${s.products.map(x => `<tr data-product="${esc(x.name)}"><td><strong>${esc(x.name)}</strong></td><td>${x.sales}</td><td>${rub(x.revenue)}</td><td>${x.source==='вручную'?'<span class="tag">Вручную</span>':x.source==='старый прототип'?'<span class="tag warn">Старый прототип</span>':'<span class="tag bad">Нет цены</span>'}</td><td><input class="product-cost" type="number" min="0" step="0.01" value="${x.unit_cost??''}" placeholder="Укажите"></td><td><button class="action light" data-action="save-cost">Сохранить</button></td></tr>`).join('') || '<tr><td colspan="6">Продажи пока не загружены.</td></tr>'}</tbody></table></div><p>Цены продажи берутся из KiT. Здесь редактируется закупочная себестоимость.</p></div>`;
}
function expenses(s) {
  const recurring = s.recurring.map(x => `<div class="line"><span>${esc(x.title)}</span><span><strong>${rub(x.amount)}</strong> <button class="link" data-action="delete-recurring" data-id="${x.id}">Удалить</button></span></div>`).join('') || '<p>Записей пока нет.</p>';
  const options = s.machines.map(x => `<option value="${x.id}">${esc(x.name)}</option>`).join('');
  const variable = s.expenses.map(x => `<tr><td>${esc(x.title)}</td><td>${esc(s.machines.find(m => m.id===x.machine_id)?.name || 'Весь бизнес')}</td><td>${rub(x.amount)}</td><td><button class="link" data-action="delete-expense" data-id="${x.id}">Удалить</button></td></tr>`).join('') || '<tr><td colspan="4">Записей пока нет.</td></tr>';
  $('#expenses').innerHTML = `<div class="grid"><div class="panel"><h2>Постоянные расходы</h2><p>Вносятся один раз и повторяются каждый месяц.</p>${recurring}<div class="formrow"><input id="rec-title" type="text" placeholder="Связь, обслуживание…"><input id="rec-amount" type="number" min="0" step="0.01" placeholder="₽"><button class="action" data-action="add-recurring">Добавить</button></div></div><div class="panel"><h2>Роялти</h2><p>Процент от выручки. Если роялти нет, укажите 0.</p><div class="formrow"><input id="royalty" type="number" min="0" max="100" step="0.01" value="${s.royalty_percent}"><span>%</span><button class="action" data-action="save-royalty">Сохранить</button></div><div class="line"><span>За месяц</span><strong>${rub(s.royalty)}</strong></div></div></div><div class="panel"><h2>Переменные расходы · ${esc(s.month)}</h2><p>Ремонт, логистика, налоги, эквайринг и другие фактические расходы.</p><div class="formrow"><input id="exp-title" type="text" placeholder="Например, ремонт"><input id="exp-amount" type="number" min="0" step="0.01" placeholder="₽"><select id="exp-machine"><option value="">Весь бизнес</option>${options}</select><button class="action" data-action="add-expense">Добавить</button></div><div class="tablewrap"><table><thead><tr><th>Расход</th><th>Автомат</th><th>Сумма</th><th></th></tr></thead><tbody>${variable}</tbody></table></div></div>`;
}
function catalog(s) {
  const rows = s.ingredients.map((x,i) => `<tr data-index="${i}"><td>${esc(x.label)}</td><td>${esc(x.unit)}</td><td><input class="ing-qty" type="number" value="${x.quantity}"></td><td><input class="ing-price" type="number" value="${x.price}"></td><td><input class="ing-source" type="text" value="${esc(x.source)}"></td><td><button class="action light" data-action="save-ingredient">Сохранить</button></td></tr>`).join('');
  $('#catalog').innerHTML = `<div class="panel"><h2>Закупочные цены</h2><p>Цены из старого прототипа — ориентир. Введите актуальную цену закупки и сохраните.</p><div class="tablewrap"><table><thead><tr><th>Товар</th><th>Упаковка</th><th>Количество</th><th>Цена, ₽</th><th>Источник</th><th></th></tr></thead><tbody>${rows}</tbody></table></div></div>`;
}
function render() {
  if (state) {
    $('#message').innerHTML = tab === 'ingredients' ? '' : warnings(state);
    overview(state); machines(state); products(state); expenses(state); catalog(state);
  }
  document.querySelectorAll('section').forEach(element => element.classList.toggle('active', element.id === tab));
  document.querySelectorAll('nav button').forEach(element => element.classList.toggle('active', element.dataset.tab === tab));
  document.body.classList.toggle('ingredient-tab', tab === 'ingredients');
  if (tab === 'ingredients' && !$('#ingredient-frame').getAttribute('src')) $('#ingredient-frame').src = '/ingredients/';
}
async function load(force = false) {
  $('#message').innerHTML = '<div class="alert">Загружаю данные KiT…</div>';
  try {
    const response = await fetch('/api/overview?month=' + encodeURIComponent($('#month').value) + (force === true ? '&fresh=1' : ''));
    const data = await response.json();
    if (!response.ok) throw Error(data.error || 'Ошибка загрузки');
    state = data; render();
  } catch (error) { $('#message').innerHTML = `<div class="alert error">${esc(error.message)}</div>`; }
}
async function save(path, data) {
  const response = await fetch(path, {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(data)});
  const result = await response.json();
  if (!response.ok) throw Error(result.error || 'Ошибка сохранения');
  await load();
}
document.addEventListener('click', async event => {
  const button = event.target.closest('[data-tab],[data-action]');
  if (!button) return;
  if (button.dataset.tab) { tab = button.dataset.tab; window.location.hash = tab; render(); return; }
  const action = button.dataset.action;
  try {
    if (action === 'save-rent') {
      const id = Number(button.dataset.id), amount = document.querySelector(`[data-rent="${id}"]`).value;
      if (amount === '') throw Error('Укажите аренду; если её нет, введите 0');
      await save('/api/rent', {machine_id:id, amount});
    } else if (action === 'save-cost') {
      const row = button.closest('tr'), cost = row.querySelector('.product-cost').value;
      if (cost === '') throw Error('Укажите себестоимость');
      await save('/api/product-cost', {name:row.dataset.product, cost, source:'Вручную'});
    } else if (action === 'save-ingredient') {
      const row = button.closest('tr'), item = state.ingredients[Number(row.dataset.index)];
      await save('/api/ingredient', {label:item.label, quantity:row.querySelector('.ing-qty').value, price:row.querySelector('.ing-price').value, source:row.querySelector('.ing-source').value});
    } else if (action === 'add-recurring') {
      await save('/api/recurring', {title:$('#rec-title').value, amount:$('#rec-amount').value});
    } else if (action === 'add-expense') {
      await save('/api/expense', {month:$('#month').value, title:$('#exp-title').value, amount:$('#exp-amount').value, machine_id:$('#exp-machine').value || null});
    } else if (action === 'save-royalty') {
      await save('/api/royalty', {percent:$('#royalty').value});
    } else if (action === 'delete-recurring' || action === 'delete-expense') {
      await save('/api/delete', {type:action==='delete-recurring'?'recurring':'expense', id:Number(button.dataset.id)});
    }
  } catch (error) {
    $('#message').innerHTML = `<div class="alert error">${esc(error.message)}</div>`;
    window.scrollTo({top:0, behavior:'smooth'});
  }
});
const today = new Date();
$('#month').value = `${today.getFullYear()}-${String(today.getMonth() + 1).padStart(2, '0')}`;
$('#month').addEventListener('change', () => load());
$('#refresh').addEventListener('click', () => load(true));
load();
