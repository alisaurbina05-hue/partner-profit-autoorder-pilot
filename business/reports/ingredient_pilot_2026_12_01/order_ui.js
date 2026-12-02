/* Local order workflow layered over the existing purchase forecast. */
const ingredientNames = ['coffee','milk-new','cocoa','raf-banana','raf-cherry','raf-caramel','raf-raspberry','raf-fig','raf-apricot','cups','lids','stirrers','straws','syrup','sugar'];
if (ingredientNames.length !== products.length) throw new Error('Ingredient list is out of sync');
const orderItems = products.map((item, index) => ({...item, ingredient: ingredientNames[index]}));
const orderDate = value => value ? new Date(value).toLocaleDateString('ru-RU', {timeZone:'Europe/Moscow'}) : '—';
const later = (value, count) => new Date(new Date(value).getTime() + (count - 1) * 86400000).toISOString();
const qtyText = (value, unit) => unit === 'г'
  ? (Math.abs(value) < 1000 ? `${num(value)} г` : `${num(value / 1000)} кг`)
  : unit === 'бут.' ? `${new Intl.NumberFormat('ru-RU', {maximumFractionDigits: 2}).format(value)} бут.`
  : `${num(value)} ${unit}`;

function selectedMachines() {
  return selected === 'all' ? data.machines : data.machines.filter(machine => machine.id === selected);
}
function proposalView() {
  const machines = selectedMachines();
  const pendingOrder = machines.length === 1 ? orders.currentPending(machines[0].id) : null;
  const proposals = machines.map(machine => ({machine, lines: pendingOrder ? pendingOrder.lines : orders.proposal(machine, orderItems, days, data.sales_days)}));
  const lines = orderItems.map(item => {
    let need = 0, packs = 0, fill = 0, reserve = 0;
    for (const entry of proposals) {
      const line = entry.lines.find(candidate => candidate.ingredient === item.ingredient);
      if (!line) continue;
      const station = orders.stock(entry.machine.id, item).station;
      const loading = Math.min(line.qty, Math.max(0, item.capacity - station));
      need += line.need; packs += line.packs; fill += loading; reserve += line.qty - loading;
    }
    return {...item, need, packs, fill, reserve, cost: item.product ? packs * item.product.price_rub : null};
  });
  return {machines, lines, pendingOrder, total: lines.reduce((sum, line) => sum + (line.cost || 0), 0)};
}
function renderOrders() {
  const view = proposalView();
  const actualSales = view.machines.reduce((sum, machine) => sum + machine.sales_count, 0);
  const matched = view.machines.reduce((sum, machine) => sum + machine.known_count, 0);
  const estimated = view.machines.reduce((sum, machine) => sum + (machine.estimated_count || 0), 0);
  const start = view.pendingOrder?.createdAt || new Date().toISOString();
  const coverDays = view.pendingOrder?.days || days;
  document.getElementById('sales-period').textContent = `${orderDate(data.sales_from)} — ${orderDate(data.sales_to)} · ${num(actualSales)} продаж`;
  document.getElementById('cover-period').textContent = `${orderDate(start)} — ${orderDate(later(start, coverDays))} · ${coverDays} дней`;
  document.getElementById('matched-sales').textContent = `${num(matched)} из ${num(actualSales)}${estimated ? ` · ${num(estimated)} оценочно` : ''}`;
  document.getElementById('metric-sales').textContent = num(actualSales);
  const salesCaption = document.getElementById('metric-sales').nextElementSibling;
  if (salesCaption) salesCaption.textContent = 'продаж за указанный период KiT';
  document.getElementById('metric-cost').textContent = rub(view.total);
  document.getElementById('order-title').textContent = view.pendingOrder ? `Ожидающий заказ · ${view.pendingOrder.name || `ТА №${view.pendingOrder.number}`}` : 'Примерный заказ';
  document.getElementById('rows').innerHTML = view.lines.filter(line => line.packs > 0).map(line => {
    const name = line.product ? `<a href="${esc(line.product.url)}" target="_blank" rel="noopener">${esc(line.label)} ↗</a>` : esc(line.label);
    const detail = line.product ? `${esc(line.product.name)} · ${rub(line.product.price_rub)}/уп.` : 'Цена в каталоге не найдена';
    return `<div class="order-row"><div class="product"><div class="product-icon">${line.icon}</div><div><b>${name}</b><small>${detail}</small></div></div><div class="need">${qtyText(line.need,line.unit)}</div><div class="qty">${num(line.packs)} ${line.unit === 'бут.' ? 'бут.' : 'уп.'}</div><div class="${line.cost === null ? 'missing' : 'sum'}">${line.cost === null ? 'нет цены' : rub(line.cost)}</div></div>`;
  }).join('') || '<div class="order-row">Новых позиций к заказу нет. Проверьте уже созданные заказы и остатки ниже.</div>';
  document.getElementById('total').textContent = rub(view.total);
  const cups = view.lines.find(line => line.ingredient === 'cups');
  document.getElementById('summary-cups').textContent = num(Math.ceil(cups.need));
  document.getElementById('current-cups').textContent = `${num(view.machines.reduce((sum, machine) => sum + orders.stock(machine.id, cups).station, 0))} шт.`;
  document.getElementById('first-load').textContent = `${num(cups.fill)} шт.`;
  document.getElementById('reserve').textContent = `${num(cups.reserve)} шт.`;
  document.getElementById('place-order').disabled = Boolean(view.pendingOrder) || !view.lines.some(line => line.packs > 0);

  const ids = new Set(view.machines.map(machine => machine.id));
  const visible = orders.orders.filter(order => ids.has(order.machineId)).slice().reverse();
  document.getElementById('order-cards').innerHTML = visible.map(order => {
    const amount = orders.allocatedTotal(order);
    const contents = (order.calculationVersion === orders.calculationVersion ? '' : '<div class="old-order-note">Состав рассчитан до обновления сопоставления рецептов.</div>') + order.lines.map(line => `<div><span>${esc(line.label)}</span><b>${qtyText(line.qty,line.unit)} · ${num(line.packs)} уп.</b></div>`).join('');
    const stationName = data.machines.find(machine => machine.id === order.machineId)?.name || order.name || `ТА №${order.number}`;
    return `<article class="order-card"><div class="order-card-head"><div><b>${esc(stationName)}</b><small>ТА №${esc(order.number)} · заказ ${orderDate(order.createdAt)} · на ${order.days} дней<br>Покрытие: ${orderDate(order.createdAt)} — ${orderDate(later(order.createdAt,order.days))}</small></div><span class="status ${order.status === 'ordered' ? 'pending' : ''}">${order.status === 'ordered' ? 'Ожидает получения' : order.status === 'cancelled' ? 'Отменён' : 'Получен'}</span></div><small>${order.lines.length} позиций · ${order.status === 'received' ? `получено ${orderDate(order.receivedAt)}` : order.status === 'cancelled' ? `отменён ${orderDate(order.cancelledAt)}` : 'внутренний заказ, поставщику не отправлен'}</small><details class="order-contents"><summary>Состав заказа</summary>${contents}</details>${order.status === 'cancelled' ? '' : renderOrderEditor(order)}<div class="order-card-bottom"><span class="amount">${rub(amount)}</span>${order.status === 'ordered' ? `<button data-receive="${esc(order.id)}">Получить</button><button type="button" data-cancel="${esc(order.id)}">Отменить заказ</button>` : ''}</div></article>`;
  }).join('') || '<div class="empty-flow">Заказов пока нет. Выберите период и нажмите «Заказать».</div>';

  const received = visible.some(order => order.status === 'received');
  document.getElementById('inventory-table').innerHTML = received ? `<div class="inventory-row head"><span>ИНГРЕДИЕНТ</span><span>НА СТАНЦИЯХ</span><span>РЕЗЕРВ</span><span>РАСХОД</span><span>ДНЕЙ НА СТАНЦИИ</span></div>` + orderItems.map(item => {
    const stock = view.machines.reduce((sum, machine) => {
      const one = orders.stock(machine.id, item);
      sum.station += one.station; sum.reserve += one.reserve; sum.consumed += one.consumed; sum.rate += one.dailyRate;
      return sum;
    }, {station:0,reserve:0,consumed:0,rate:0});
    if (!stock.station && !stock.reserve && !stock.consumed) return '';
    return `<div class="inventory-row"><b>${esc(item.label)}</b><span>${qtyText(stock.station,item.unit)}</span><span>${qtyText(stock.reserve,item.unit)}</span><span>${qtyText(stock.consumed,item.unit)}</span><span>${stock.rate ? `${num(stock.station / stock.rate)} дн.` : '—'}</span></div>`;
  }).join('') : '<div class="empty-flow">После получения заказа здесь появятся остатки станции и расчётный расход.</div>';
}

document.getElementById('place-order').addEventListener('click', () => {
  const created = orders.create(selectedMachines(), orderItems, days, data.sales_days);
  document.getElementById('flow-message').textContent = created.length ? `Создано заказов по станциям: ${created.length}. Выберите «Получить» после фактического получения.` : 'Новых позиций к заказу нет.';
  renderOrders();
  document.getElementById('orders').scrollIntoView({behavior:'smooth'});
});
document.getElementById('order-cards').addEventListener('click', event => {
  const cancel = event.target.closest('[data-cancel]');
  if (cancel?.dataset?.cancel) {
    if (orders.cancel(cancel.dataset.cancel)) {
      document.getElementById('flow-message').textContent = 'Заказ отменён; можно сформировать новый.';
      renderOrders();
      if (window.renderInventory) window.renderInventory();
    }
    return;
  }
  const button = event.target.closest('[data-receive]');
  if (!button) return;
  if (orders.receive(button.dataset.receive)) {
    document.getElementById('flow-message').textContent = 'Получение отмечено. Ингредиенты распределены на станцию и в резерв.';
    renderOrders();
  }
});
document.getElementById('order-cards').addEventListener('click', handleOrderEdit);
document.getElementById('order-cards').addEventListener('change', handleStockChoice);
machineEl.addEventListener('change', renderOrders);
document.querySelectorAll('.segmented button').forEach(button => button.addEventListener('click', renderOrders));
document.getElementById('download').addEventListener('click', event => {
  event.stopImmediatePropagation();
  const view = proposalView();
  const cells = [['Примерный заказ','Управляющая франшиза'],['Продажи',`${orderDate(data.sales_from)} — ${orderDate(data.sales_to)}`],['Покрытие',`${orderDate(new Date().toISOString())} — ${orderDate(later(new Date().toISOString(),days))}`],['Товар','Потребность','Упаковок','Сумма, ₽','Ссылка']];
  view.lines.filter(line=>line.packs>0).forEach(line=>cells.push([line.label,qtyText(line.need,line.unit),line.packs,line.cost??'нет цены',line.product?.url??'']));
  cells.push(['Итого','','',view.total]);
  const csv='\ufeff'+cells.map(row=>row.map(cell=>'"'+String(cell).replaceAll('"','""')+'"').join(';')).join('\r\n');
  const url=URL.createObjectURL(new Blob([csv],{type:'text/csv;charset=utf-8'}));
  const link=document.createElement('a'); link.href=url; link.download=`ingredient-order-${selected}-${days}d.csv`; link.click(); setTimeout(()=>URL.revokeObjectURL(url),2000);
}, true);
renderOrders();
