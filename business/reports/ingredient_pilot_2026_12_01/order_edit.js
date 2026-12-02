/* Local editing of a station order; supplier checkout remains external. */
const editNumber = (value, step = 'any') => `<input type="number" min="0" step="${step}" value="${Number(value) || 0}">`;
function renderOrderEditor(order) {
  const pricing = orders.pricing(order);
  const editable = order.status === 'ordered';
  const lines = order.lines.map((line, index) => `<div class="edit-line" data-line="${index}">
    <span>${esc(line.label)}</span><label>Упаковок ${editable ? editNumber(line.packs, '1') : num(line.packs)}</label>
    <label>Цена/уп. ${editable ? editNumber(line.price) : rub(line.price || 0)}</label>
    ${editable ? `<button type="button" data-action="line-save">Сохранить</button><button type="button" data-action="line-remove">Убрать</button>` : ''}
  </div>`).join('');
  const catalogOptions = (data.catalog || []).map((product, index) => `<option value="${index}">${esc(product.name)} · ${rub(product.price_rub)}</option>`).join('');
  const ingredientOptions = `<option value="">Не учитывать в остатках</option>` + orderItems.map(item => `<option value="${esc(item.ingredient)}">${esc(item.label)}</option>`).join('');
  const firstItem = orderItems[0];
  const firstStock = orders.stock(order.machineId, firstItem);
  const stockOptions = orderItems.map(item => `<option value="${esc(item.ingredient)}">${esc(item.label)}</option>`).join('');
  return `<details class="order-editor" data-order="${esc(order.id)}"><summary>Изменить состав и стоимость</summary>
    <div class="edit-lines">${lines}</div>
    ${editable ? `<div class="edit-add"><select data-field="catalog">${catalogOptions}</select><label>Упаковок ${editNumber(1,'1')}</label><select data-field="ingredient">${ingredientOptions}</select><button type="button" data-action="add">Добавить товар</button></div>` : ''}
    <div class="edit-pricing"><b>Вся закупка: ${rub(pricing.subtotal)}</b><span>Оптовый порог: ${pricing.threshold ? `от ${rub(pricing.threshold)}` : 'не достигнут'}</span><b>К оплате: ${rub(pricing.final)}</b>
      <label>Скидка на весь заказ, % ${editNumber(order.discountPercent || 0)}</label>
      <label>Итог вручную, ₽ <input type="number" min="0" step="any" placeholder="Автоматический итог" value="${order.finalOverride ?? ''}"></label>
      <button type="button" data-action="pricing-save">Сохранить стоимость</button>
      <small>Размер оптовой скидки уточните у Торгового дома. Подарки и компенсации подтвердите с менеджером при оформлении заказа.</small>
    </div>
    <div class="edit-stock"><b>Фактическая загрузка этой станции</b><select data-stock-ingredient>${stockOptions}</select>
      <label>На станции <input type="number" min="0" max="${firstItem.capacity}" step="any" value="${firstStock.station}"></label>
      <label>В резерве <input type="number" min="0" step="any" value="${firstStock.reserve}"></label>
      <button type="button" data-action="stock-save">Сохранить остаток</button></div>
  </details>`;
}
function handleOrderEdit(event) {
  const button = event.target.closest('[data-action]');
  if (!button?.dataset?.action) return;
  const editor = button.closest('[data-order]');
  const id = editor?.dataset.order;
  const action = button.dataset.action;
  let success = false;
  if (action === 'line-save' || action === 'line-remove') {
    const row = button.closest('[data-line]');
    const index = Number(row.dataset.line);
    const inputs = row.querySelectorAll('input');
    success = action === 'line-remove' ? orders.removeLine(id, index) : orders.updateLine(id, index, {packs:inputs[0].value, price:inputs[1].value});
  } else if (action === 'add') {
    const add = button.closest('.edit-add');
    const product = data.catalog[Number(add.querySelector('[data-field="catalog"]').value)];
    const ingredient = add.querySelector('[data-field="ingredient"]').value;
    const item = orderItems.find(candidate => candidate.ingredient === ingredient);
    const packs = Number(add.querySelector('input').value);
    success = orders.addLine(id, {ingredient:ingredient || null, label:product.name, unit:item?.unit || 'уп.', pack:item?.pack || 1,
      packs, qty:packs * (item?.pack || 1), price:product.price_rub, url:product.url, dailyRate:0});
  } else if (action === 'pricing-save') {
    const inputs = editor.querySelectorAll('.edit-pricing input');
    success = orders.setPricing(id, inputs[0].value, inputs[1].value === '' ? null : inputs[1].value);
  } else if (action === 'stock-save') {
    const stock = editor.querySelector('.edit-stock');
    const order = orders.orders.find(candidate => candidate.id === id);
    const inputs = stock.querySelectorAll('input');
    const item = orderItems.find(candidate => candidate.ingredient === stock.querySelector('select').value);
    success = orders.setStock(order.machineId, item.ingredient, inputs[0].value, inputs[1].value, undefined, item.capacity);
  }
  document.getElementById('flow-message').textContent = success ? 'Изменения заказа сохранены.' : 'Проверьте введённые значения.';
  if (success) {
    const open = editor.open;
    renderOrders();
    const updated = [...document.querySelectorAll('.order-editor')].find(node => node.dataset.order === id);
    if (updated) updated.open = open;
    if (window.renderInventory) window.renderInventory();
  }
}
function handleStockChoice(event) {
  if (!event.target.matches?.('[data-stock-ingredient]')) return;
  const editor = event.target.closest('[data-order]');
  const order = orders.orders.find(candidate => candidate.id === editor.dataset.order);
  const item = orderItems.find(candidate => candidate.ingredient === event.target.value);
  const values = orders.stock(order.machineId, item);
  const inputs = editor.querySelectorAll('.edit-stock input');
  inputs[0].value = values.station;
  inputs[0].max = item.capacity;
  inputs[1].value = values.reserve;
}
