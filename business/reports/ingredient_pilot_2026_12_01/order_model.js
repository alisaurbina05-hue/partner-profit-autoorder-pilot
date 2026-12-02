/* Local draft orders. No checkout or network requests. */
(function (root) {
  const storageName = 'tw-ingredient-orders-v1';
  const calculationVersion = 'new-recipes-nk-2026-12-02';
  const safe = n => Math.max(0, Number(n) || 0);

  class IngredientOrders {
    constructor(storage, clock = () => new Date()) {
      this.storage = storage;
      this.clock = clock;
      this.calculationVersion = calculationVersion;
      this.salesByMachine = {};
      this.historyFrom = null;
      this.historyGap = false;
      try {
        const saved = JSON.parse(storage.getItem(storageName) || '{}');
        this.orders = Array.isArray(saved.orders) ? saved.orders : [];
        this.adjustments = Array.isArray(saved.adjustments) ? saved.adjustments : [];
      } catch (_) {
        this.orders = [];
        this.adjustments = [];
      }
    }
    save() { this.storage.setItem(storageName, JSON.stringify({orders: this.orders, adjustments: this.adjustments})); }
    setStock(machineId, ingredient, station, reserve, at = this.clock().toISOString(), capacity = null) {
      if (![station, reserve].every(value => Number.isFinite(Number(value)) && Number(value) >= 0) ||
        (capacity !== null && (!Number.isFinite(Number(capacity)) || Number(station) > Number(capacity)))) return false;
      this.adjustments.push({machineId, ingredient, station:Number(station), reserve:Number(reserve), at});
      this.save();
      return true;
    }
    updateLine(id, index, changes) {
      const order = this.orders.find(o => o.id === id && o.status === 'ordered');
      if (!order || !order.lines[index]) return false;
      const line = order.lines[index];
      for (const key of ['packs','price','qty']) if (key in changes) {
        if (!Number.isFinite(Number(changes[key])) || Number(changes[key]) < 0) return false;
        line[key] = Number(changes[key]);
      }
      if ('packs' in changes && !('qty' in changes)) line.qty = line.packs * (line.pack || 1);
      this.save(); return true;
    }
    addLine(id, line) {
      const order = this.orders.find(o => o.id === id && o.status === 'ordered');
      if (!order || !line?.label || !Number.isFinite(Number(line.packs)) || Number(line.packs) <= 0 || !Number.isFinite(Number(line.price)) || Number(line.price) < 0) return false;
      order.lines.push({...line, packs:Number(line.packs), price:Number(line.price), qty:Number(line.qty) || 0});
      this.save(); return true;
    }
    removeLine(id, index) {
      const order = this.orders.find(o => o.id === id && o.status === 'ordered');
      if (!order || !order.lines[index]) return false;
      order.lines.splice(index, 1); this.save(); return true;
    }
    setPricing(id, discountPercent, finalOverride) {
      const order = this.orders.find(o => o.id === id);
      if (!order || !Number.isFinite(Number(discountPercent)) || Number(discountPercent) < 0 || Number(discountPercent) > 100 ||
        (finalOverride !== null && (!Number.isFinite(Number(finalOverride)) || Number(finalOverride) < 0))) return false;
      for (const member of this.orders.filter(o => o.id === id || (order.batchId && o.batchId === order.batchId))) {
        member.discountPercent = Number(discountPercent);
        member.finalOverride = finalOverride === null ? null : Number(finalOverride);
      }
      this.save(); return true;
    }
    pricing(order) {
      const members = order.batchId ? this.orders.filter(o => o.batchId === order.batchId && o.status !== 'cancelled') : [order];
      const subtotal = members.reduce((sum, member) => sum + member.lines.reduce((part, line) => part + safe(line.price) * safe(line.packs), 0), 0);
      const threshold = subtotal >= 100000 ? 100000 : subtotal >= 50000 ? 50000 : subtotal >= 20000 ? 20000 : 0;
      const discounted = Math.round(subtotal * (1 - safe(order.discountPercent) / 100) * 100) / 100;
      return {subtotal, threshold, discounted, final:order.finalOverride == null ? discounted : safe(order.finalOverride)};
    }
    allocatedTotal(order) {
      const members = order.batchId ? this.orders.filter(member => member.batchId === order.batchId && member.status !== 'cancelled') : [order];
      const totals = members.map(member => member.lines.reduce((sum, line) => sum + safe(line.price) * safe(line.packs), 0));
      const final = Math.round(this.pricing(order).final * 100);
      const subtotal = totals.reduce((sum, value) => sum + value, 0);
      const index = members.indexOf(order);
      if (index < 0 || !subtotal) return 0;
      const before = totals.slice(0, index).reduce((sum, value) => sum + value, 0);
      return (Math.round(final * (before + totals[index]) / subtotal) - Math.round(final * before / subtotal)) / 100;
    }
    setSalesEvents(events, historyFrom = null, historyGap = false) {
      this.salesByMachine = {};
      for (const event of events || []) (this.salesByMachine[event.machine_id] ||= []).push(event);
      for (const machineEvents of Object.values(this.salesByMachine)) machineEvents.sort((a,b) => Date.parse(a.at) - Date.parse(b.at));
      this.historyFrom = historyFrom;
      this.historyGap = historyGap;
    }
    unmatchedSinceReceipt(machineId, at = this.clock().toISOString()) {
      const received = this.orders.filter(order => order.machineId === machineId && order.status === 'received' && Date.parse(order.receivedAt) <= Date.parse(at))
        .sort((a,b) => Date.parse(a.receivedAt) - Date.parse(b.receivedAt));
      if (!received.length) return 0;
      return (this.salesByMachine[machineId] || []).filter(event => Date.parse(event.at) > Date.parse(received[0].receivedAt) && Date.parse(event.at) <= Date.parse(at) && !event.matched).length;
    }
    currentPending(machineId) { return this.orders.find(o => o.machineId === machineId && o.status === 'ordered'); }
    pending(machineId) { return Boolean(this.currentPending(machineId)); }
    stock(machineId, item, at = this.clock().toISOString()) {
      const received = this.orders.filter(o => o.machineId === machineId && o.status === 'received' && Date.parse(o.receivedAt) <= Date.parse(at));
      const adjustments = this.adjustments.filter(x => x.machineId === machineId && x.ingredient === item.ingredient && Date.parse(x.at) <= Date.parse(at));
      const timeline = [
        ...received.map(value => ({kind:'receipt', at:value.receivedAt, value})),
        ...adjustments.map(value => ({kind:'adjust', at:value.at, value})),
        ...(this.salesByMachine[machineId] || []).filter(value => Date.parse(value.at) <= Date.parse(at)).map(value => ({kind:'sale', at:value.at, value}))
      ].sort((a,b) => Date.parse(a.at)-Date.parse(b.at) || ({receipt:0,adjust:1,sale:2}[a.kind]-{receipt:0,adjust:1,sale:2}[b.kind]));
      let station = 0, reserve = 0, consumed = 0, shortage = 0, rate = 0, started = false;
      for (const event of timeline) {
        if (event.kind === 'receipt') {
          const lines = event.value.lines.filter(x => x.ingredient === item.ingredient);
          if (lines.length) {
            const quantity = lines.reduce((sum, line) => sum + safe(line.qty), 0);
            const loaded = Math.min(quantity, Math.max(0, item.capacity - station));
            station += loaded; reserve += quantity - loaded; rate = safe(lines[0].dailyRate);
            started = true;
          }
        } else if (event.kind === 'adjust') {
          station = event.value.station; reserve = event.value.reserve; started = true;
        } else if (started) {
          const required = safe(event.value.ingredients?.[item.ingredient]);
          const used = Math.min(station, required);
          station -= used; consumed += used; shortage += required - used;
        }
      }
      return {station, reserve, consumed, shortage, dailyRate: rate,
        historyComplete: Boolean((received.length || adjustments.length) && this.historyFrom && !this.historyGap && Math.min(...[...received.map(o => Date.parse(o.receivedAt)),...adjustments.map(x => Date.parse(x.at))]) >= Date.parse(this.historyFrom))};
    }
    proposal(machine, items, days, salesDays, at = this.clock().toISOString()) {
      if (!machine || machine.known_count <= 0 || this.pending(machine.id)) return [];
      return items.map(item => {
        const rate = item.monthly ? item.monthly / 30 : safe(machine.ingredient_counts[item.ingredient]) / salesDays;
        const demand = rate * days;
        const stock = this.stock(machine.id, item, at);
        const need = Math.max(0, demand - stock.station - stock.reserve);
        const qty = Math.ceil(need / item.pack) * item.pack;
        return {ingredient: item.ingredient, label: item.label, unit: item.unit, pack: item.pack,
          packs: qty / item.pack, qty, need, demand, dailyRate: rate,
          price: item.product?.price_rub ?? null, url: item.product?.url ?? null};
      }).filter(line => line.qty > 0);
    }
    create(machines, items, days, salesDays, at = this.clock().toISOString()) {
      const created = [];
      const batchId = `${at}-${this.orders.length}`;
      for (const machine of machines) {
        const lines = this.proposal(machine, items, days, salesDays, at);
        if (!lines.length) continue;
        const order = {id: `${at}-${machine.id}-${this.orders.length}`, batchId, machineId: machine.id, number: machine.number, name: machine.name || `ТА №${machine.number}`,
          status: 'ordered', createdAt: at, days, lines, calculationVersion};
        this.orders.push(order);
        created.push(order);
      }
      if (created.length) this.save();
      return created;
    }
    receive(id, at = this.clock().toISOString()) {
      const order = this.orders.find(o => o.id === id);
      if (!order || order.status !== 'ordered') return false;
      order.status = 'received';
      order.receivedAt = at;
      this.save();
      return true;
    }
    cancel(id, at = this.clock().toISOString()) {
      const order = this.orders.find(o => o.id === id);
      if (!order || order.status !== 'ordered') return false;
      order.status = 'cancelled';
      order.cancelledAt = at;
      this.save();
      return true;
    }
  }
  root.IngredientOrders = IngredientOrders;
})(window);
