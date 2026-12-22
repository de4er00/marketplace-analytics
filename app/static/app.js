const $ = (selector, root = document) => root.querySelector(selector);
const state = { mode: "all", from: "", to: "", tab: "sales", catalog: null, report: null, journal: null };

// Форматирование

const plain = new Intl.NumberFormat("ru-RU", { maximumFractionDigits: 0 });
const exact = new Intl.NumberFormat("ru-RU", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const money = (kopecks) => `${(kopecks % 100 ? exact : plain).format(kopecks / 100)}\u00a0₽`;
const percent = (value) => value === null ? "нет выручки"
  : `${new Intl.NumberFormat("ru-RU", { maximumFractionDigits: 1 }).format(value)}%`;
const pieces = (qty) => `${plain.format(qty)}\u00a0шт.`;
const day = (iso) => iso.split("-").reverse().join(".");
const shortDay = (iso) => day(iso).slice(0, 5);
const iso = (date) => new Date(date - date.getTimezoneOffset() * 60000).toISOString().slice(0, 10);
const esc = (text) => String(text).replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`);
const signed = (kopecks) => `<span class="${kopecks < 0 ? "minus" : ""}">${money(kopecks)}</span>`;

const KINDS = { commission: "Комиссия", logistics: "Логистика", ads: "Реклама" };
const METRICS = {
  revenue: "Выручка", cogs: "Себестоимость", expenses: "Расходы площадок", profit: "Прибыль",
  commission: "Комиссия", logistics: "Логистика", ads: "Реклама",
};

// Запросы. В демо-версии вместо сети вызывается тот же бэкенд, запущенный в браузере.

async function api(method, url, body) {
  const response = window.demoApi
    ? await window.demoApi(method, url, body)
    : await fetch(url, {
        method, headers: { "Content-Type": "application/json" }, body: body && JSON.stringify(body),
      }).then(async (r) => ({ status: r.status, body: r.status === 204 ? null : await r.json() }));
  if (response.status >= 400) {
    const detail = response.body?.detail;
    throw new Error(typeof detail === "string" ? detail : "Проверьте заполнение полей");
  }
  return response.body;
}

function setPeriod(mode) {
  const today = new Date();
  state.mode = mode;
  if (mode === "all") {
    const { date_from, date_to } = state.catalog.bounds;
    [state.from, state.to] = [date_from ?? iso(today), date_to ?? iso(today)];
  } else if (mode === "month") {
    state.from = iso(new Date(today.getFullYear(), today.getMonth(), 1));
    state.to = iso(new Date(today.getFullYear(), today.getMonth() + 1, 0));
  } else if (mode === "week") {
    state.from = iso(new Date(today.getFullYear(), today.getMonth(), today.getDate() - 6));
    state.to = iso(today);
  }
}

async function refresh() {
  $("#main").setAttribute("aria-busy", "true");
  try {
    state.catalog = await api("GET", "/api/catalog");
    if (state.mode !== "custom") setPeriod(state.mode);
    const query = `?date_from=${state.from}&date_to=${state.to}`;
    [state.report, state.journal] = await Promise.all([
      api("GET", `/api/report${query}`), api("GET", `/api/journal${query}`)]);
    render();
  } catch (error) {
    say(`Не удалось получить данные. ${error.message}`, true);
  }
  $("#main").setAttribute("aria-busy", "false");
}

function say(text, bad = false) {
  const box = $("#message");
  box.textContent = text;
  box.classList.toggle("bad", bad);
  box.hidden = !text;
}

// Экран

const figure = (metric, value, filter = "") =>
  `<button type="button" class="figure" data-metric="${metric}" ${filter}>${money(value)}</button>`;
const link = (metric, value, filter) =>
  `<button type="button" class="link ${value < 0 ? "minus" : ""}" data-metric="${metric}" ${filter}>${money(value)}</button>`;

function render() {
  const form = $("#period");
  form.from.value = state.from;
  form.to.value = state.to;
  for (const button of form.querySelectorAll("[data-preset]")) {
    button.setAttribute("aria-pressed", button.dataset.preset === state.mode);
  }
  $("#product-names").innerHTML = state.catalog.products.map((p) => `<option value="${esc(p.name)}">`).join("");
  $("#sale select[name=product_id]").innerHTML =
    state.catalog.products.map((p) => `<option value="${p.id}">${esc(p.name)}</option>`).join("");
  $("#sale select[name=marketplace]").innerHTML =
    state.catalog.marketplaces.map((m) => `<option value="${esc(m.code)}">${esc(m.name)}</option>`).join("");

  const { total } = state.report;
  $("#main").innerHTML = [
    total ? summary() : noSales(),
    state.report.notes.length ? notes() : "",
    total ? products() + marketplaces() + expenses() : "",
    stock(),
    journal(),
  ].join("");
}

function noSales() {
  return `<section class="card summary"><div>
    <p class="label">${day(state.from)} - ${day(state.to)}</p>
    <h2>За этот период продаж не было</h2>
    <p class="sentence">Все операции в базе: ${day(state.catalog.bounds.date_from)} - ${day(state.catalog.bounds.date_to)}.</p>
  </div>${stockTotal()}</section>`;
}

const stockTotal = () => `<div class="stock-total">
  <p class="label">В товарных остатках на ${shortDay(state.to)}</p>
  <button type="button" class="figure" data-metric="stock">${money(state.report.stock.value)}</button>
  <p class="label">${pieces(state.report.stock.qty)} по закупочной цене</p></div>`;

function summary() {
  const t = state.report.total;
  const parts = [["cogs", t.cogs], ["commission", t.commission], ["logistics", t.logistics], ["ads", t.ads], ["profit", t.profit]];
  // Полоса делит выручку на части. При убытке или отрицательной части делить нечего.
  const splits = t.revenue > 0 && parts.every(([, value]) => value >= 0);
  const share = (value) => (100 * value) / t.revenue;
  const bar = !splits ? "" : `<div class="split">
    <div class="bar" role="group" aria-label="На что разошлась выручка">${parts.filter(([, v]) => v).map(([kind, value]) =>
      `<button type="button" class="${kind}" style="flex: ${value} 0 0" data-metric="${kind}"
        data-tip="${METRICS[kind]}: ${money(value)}, ${percent(share(value))} выручки"
        aria-label="${METRICS[kind]}: ${money(value)}, ${percent(share(value))} выручки">${share(value) >= 7 ? percent(share(value)) : ""}</button>`).join("")}
    </div>
    <ul class="legend">${parts.filter(([, v]) => v).map(([kind, value]) =>
      `<li><i class="${kind}"></i>${METRICS[kind]}${share(value) < 7 ? ` ${percent(share(value))}` : ""}</li>`).join("")}</ul></div>`;
  return `<section class="card summary">
    <div>
      <p class="label">${t.profit < 0 ? "Убыток" : "Заработали"} за ${day(state.from)} - ${day(state.to)}</p>
      <button type="button" class="hero ${t.profit < 0 ? "minus" : ""}" data-metric="profit">${money(t.profit)}</button>
      <p class="sentence">Выручка ${figure("revenue", t.revenue)} минус себестоимость ${figure("cogs", t.cogs)}
        и расходы площадок ${figure("expenses", t.expenses)}. Маржинальность <b>${percent(t.margin)}</b>.
        Нажмите на любую сумму, чтобы увидеть её операции.</p>
    </div>
    ${stockTotal()}${bar}</section>`;
}

function notes() {
  const text = {
    missing: (n) => `<b>${esc(n.product)}</b>: продано на ${pieces(n.qty)} больше, чем поступило. Их себестоимость неизвестна, прибыль завышена. Добавьте поступление.`,
    loss: (n) => `<b>${esc(n.product)}</b> на ${esc(n.marketplace)} продаётся в убыток: ${money(n.profit)}.`,
    margin_gap: ({ product, worst, best }) => {
      const reasons = [];
      if (worst.cogs > best.cogs) reasons.push(`себестоимость штуки ${money(worst.cogs)} против ${money(best.cogs)}, потому что продажа попала на более дорогую партию`);
      if (worst.expenses > best.expenses) reasons.push(`расходы на штуку ${money(worst.expenses)} против ${money(best.expenses)}`);
      return `<b>${esc(product)}</b> на ${esc(worst.marketplace)} приносит ${percent(worst.margin)} с выручки, на ${esc(best.marketplace)} - ${percent(best.margin)}.${reasons.length ? ` Причина: ${reasons.join("; ")}.` : ""}`;
    },
    low_stock: (n) => `<b>${esc(n.product)}</b>: в остатке ${pieces(n.left)}, а за период продано ${pieces(n.sold)} Пора планировать закупку.`,
  };
  return `<section class="notes"><h2>На что обратить внимание</h2>
    <ul>${state.report.notes.map((n) => `<li>${text[n.kind](n)}</li>`).join("")}</ul></section>`;
}

function profitCells(row, filter) {
  return `<td class="wide">${plain.format(row.qty)}</td>${["revenue", "cogs", "expenses", "profit"].map((metric) =>
    `<td class="${metric === "cogs" || metric === "expenses" ? "wide" : ""}">${link(metric, row[metric], filter)}</td>`).join("")}<td>${row.margin === null ? "" : percent(row.margin)}</td>`;
}

const PROFIT_HEAD = ["Продано, шт.", "Выручка", "Себестоимость", "Расходы", "Прибыль", "Маржа"]
  .map((title) => `<th class="${["Продано, шт.", "Себестоимость", "Расходы"].includes(title) ? "wide" : ""}">${title}</th>`).join("");

function products() {
  const body = state.report.products.map((p) => {
    const pairs = state.report.pairs.filter((pair) => pair.product_id === p.product_id);
    return `<tr><th>${esc(p.product)}</th>${profitCells(p, `data-product="${p.product_id}"`)}</tr>` +
      pairs.map((pair) => `<tr class="child"><th>${esc(pair.marketplace_name)}</th>${
        profitCells(pair, `data-product="${p.product_id}" data-marketplace="${pair.marketplace}"`)}</tr>`).join("");
  }).join("");
  return `<section class="card"><header><h2>Какие товары приносят прибыль</h2><p>Сверху самые прибыльные</p></header>
    <div class="scroll"><table><thead><tr><th>Товар и площадка</th>${PROFIT_HEAD}</tr></thead>
    <tbody>${body}</tbody></table></div></section>`;
}

function marketplaces() {
  return `<section class="card w7"><header><h2>Площадки</h2></header>
    <div class="scroll"><table><thead><tr><th>Площадка</th>${PROFIT_HEAD}</tr></thead>
    <tbody>${state.report.marketplaces.map((m) =>
      `<tr><th>${esc(m.marketplace_name)}</th>${profitCells(m, `data-marketplace="${m.marketplace}"`)}</tr>`).join("")}</tbody>
    <tfoot><tr><th>Итого</th>${profitCells(state.report.total, "")}</tr></tfoot></table></div></section>`;
}

function expenses() {
  const rows = state.report.marketplaces.flatMap((m) => Object.keys(KINDS).map((kind) => ({
    kind, value: m[kind], marketplace: m.marketplace, name: m.marketplace_name, share: m.revenue > 0 ? (100 * m[kind]) / m.revenue : null,
  }))).filter((row) => row.value).sort((a, b) => b.value - a.value);
  const max = Math.max(...rows.map((row) => row.value), 1);
  return `<section class="card w5"><header><h2>Где самые высокие расходы</h2><p>% от выручки площадки</p></header>
    ${rows.length ? `<div class="rows">${rows.map((row) => `<div class="row">
      <span class="kind"><i class="${row.kind}"></i>${esc(row.name)}, ${KINDS[row.kind].toLowerCase()}</span>
      <span class="track"><span class="${row.kind}" style="width: ${Math.max(0, (100 * row.value) / max)}%"
        data-tip="${esc(row.name)}, ${KINDS[row.kind].toLowerCase()}: ${money(row.value)}"></span></span>
      <span class="value">${figure(row.kind, row.value, `data-marketplace="${row.marketplace}"`)} <small>${row.share === null ? "" : percent(row.share)}</small></span></div>`).join("")}</div>`
      : `<p class="empty">Расходов за период нет.</p>`}</section>`;
}

function stock() {
  const { lots, value, qty } = state.report.stock;
  const { bought, written_off, ok } = state.report.control;
  const left = lots.filter((lot) => lot.left_qty);
  return `<section class="card"><header><h2>Деньги в товарных остатках</h2><p>На конец дня ${day(state.to)}, по партиям</p></header>
    ${left.length ? `<div class="scroll"><table>
      <thead><tr><th>Товар</th><th>Поступление</th><th class="wide">Куплено, шт.</th><th>Осталось, шт.</th><th class="wide">Цена закупки</th><th>Стоимость</th></tr></thead>
      <tbody>${left.map((lot) => `<tr><th>${esc(lot.product)}</th><td>${day(lot.received_on)}</td><td class="wide">${plain.format(lot.received_qty)}</td>
        <td>${plain.format(lot.left_qty)}</td><td class="wide">${money(lot.unit_cost)}</td><td>${money(lot.left_value)}</td></tr>`).join("")}</tbody>
      <tfoot><tr><th>Итого</th><td></td><td class="wide"></td><td>${plain.format(qty)}</td><td class="wide"></td><td>${money(value)}</td></tr></tfoot></table></div>`
      : `<p class="empty">На эту дату товаров в остатке нет.</p>`}
    <p class="control ${ok ? "" : "bad"}"><b>${ok ? "Сверка сходится." : "Сверка не сходится."}</b>
      Куплено с начала учёта на ${money(bought)}, списано в продажи ${money(written_off)}, в остатке ${money(value)}.</p></section>`;
}

const lotsText = (operation) => operation.lots.map((lot) =>
  `${pieces(Math.abs(lot.qty))} по ${money(lot.unit_cost)} из поступления ${shortDay(lot.received_on)}`)
  .concat(operation.missing_qty ? [`${pieces(operation.missing_qty)} нет в поступлениях`] : []).join("<br>");
const nameOf = (operation) => `${esc(operation.product)}, ${esc(operation.marketplace_name)}${
  operation.kind === "return" ? ' <span class="tag">возврат</span>' : ""}`;

function journal() {
  const { operations, receipts } = state.journal;
  const sales = operations.length ? `<table>
    <thead><tr><th>Дата</th><th class="left">Товар и площадка</th><th>Кол-во</th><th>Цена</th><th>Выручка</th><th>Себестоимость по FIFO</th><th>Расходы</th><th>Прибыль</th><th></th></tr></thead>
    <tbody>${operations.map((o) => `<tr><td>${day(o.day)}</td><td class="left">${nameOf(o)}</td><td>${plain.format(o.qty)}</td>
      <td>${money(o.unit_price)}</td><td>${signed(o.revenue)}</td><td>${signed(o.cogs)}<span class="lots">${lotsText(o)}</span></td>
      <td>${signed(o.expenses)}<span class="lots">${Object.entries(KINDS).filter(([k]) => o[k]).map(([k, title]) => `${title.toLowerCase()} ${money(o[k])}`).join("<br>")}</span></td>
      <td>${signed(o.profit)}</td>
      <td>${o.external_id ? "" : `<button type="button" class="remove" data-remove="sales/${o.sale_id}">Удалить</button>`}</td></tr>`).join("")}</tbody></table>`
    : `<p class="empty">За этот период продаж не было.</p>`;
  const bought = receipts.length ? `<table>
    <thead><tr><th>Дата</th><th class="left">Товар</th><th>Кол-во</th><th>Цена закупки</th><th>Сумма</th><th></th></tr></thead>
    <tbody>${receipts.map((r) => `<tr><td>${day(r.received_on)}</td><td class="left">${esc(r.product)}</td><td>${plain.format(r.qty)}</td>
      <td>${money(r.unit_cost)}</td><td>${money(r.amount)}</td>
      <td><button type="button" class="remove" data-remove="receipts/${r.id}">Удалить</button></td></tr>`).join("")}</tbody></table>`
    : `<p class="empty">За этот период поступлений не было.</p>`;
  const tab = (name, title) => `<button type="button" role="tab" data-tab="${name}" aria-selected="${state.tab === name}">${title}</button>`;
  return `<section class="card"><header><div class="tabs" role="tablist">${tab("sales", "Продажи")}${tab("receipts", "Поступления")}</div></header>
    <div class="scroll" role="tabpanel">${state.tab === "sales" ? sales : bought}</div></section>`;
}

// Из каких операций сложилось число

function showDetails({ metric, product, marketplace }) {
  const cell = (value) => `<td>${signed(value)}</td>`;
  let title, formula, head, body, foot;

  if (metric === "stock") {
    const { lots, value } = state.report.stock;
    title = `В товарных остатках ${money(value)}`;
    formula = "Для каждой партии: осталось штук, умноженное на её закупочную цену.";
    head = ["Поступление", "Товар", "Куплено, шт.", "Продано, шт.", "Осталось, шт.", "Цена", "Стоимость"];
    body = lots.map((lot) => `<tr><td>${day(lot.received_on)}</td><td class="left">${esc(lot.product)}</td><td>${lot.received_qty}</td>
      <td>${lot.received_qty - lot.left_qty}</td><td>${lot.left_qty}</td><td>${money(lot.unit_cost)}</td>${cell(lot.left_value)}</tr>`);
    foot = `<td colspan="6">Итого</td>${cell(value)}`;
  } else {
    const operations = state.journal.operations.filter((o) =>
      (!product || o.product_id === Number(product)) && (!marketplace || o.marketplace === marketplace));
    const sum = (name) => operations.reduce((total, o) => total + o[name], 0);
    const scope = [product && operations[0]?.product, marketplace && operations[0]?.marketplace_name].filter(Boolean).join(", ");
    const views = {
      revenue: ["Количество, умноженное на цену продажи.", ["Количество и цена", "Выручка"],
        (o) => `<td>${plain.format(o.qty)} × ${money(o.unit_price)}</td>${cell(o.revenue)}`, 1],
      cogs: ["Первыми списываются самые старые поступления, какой бы ни была площадка: склад общий.", ["Из каких поступлений", "Себестоимость"],
        (o) => `<td>${lotsText(o)}</td>${cell(o.cogs)}`, 1],
      expenses: ["Комиссия, логистика и реклама по каждой продаже.", ["Комиссия", "Логистика", "Реклама", "Всего"],
        (o) => cell(o.commission) + cell(o.logistics) + cell(o.ads) + cell(o.expenses), 0],
      profit: ["Выручка минус себестоимость минус расходы площадок.", ["Выручка", "Себестоимость", "Расходы", "Прибыль"],
        (o) => cell(o.revenue) + cell(o.cogs) + cell(o.expenses) + cell(o.profit), 0],
    };
    const [text, columns, cells, skip] = views[metric]
      ?? ["Удержания площадок по каждой продаже.", [METRICS[metric]], (o) => cell(o[metric]), 0];
    title = `${METRICS[metric]} ${money(sum(metric))}`;
    formula = `${scope ? `${esc(scope)}. ` : ""}${day(state.from)} - ${day(state.to)}. ${text}`;
    head = ["Дата", "Операция", ...columns];
    body = operations.map((o) => `<tr><td>${day(o.day)}</td><td class="left">${nameOf(o)}</td>${cells(o)}</tr>`);
    const totals = { expenses: ["commission", "logistics", "ads", "expenses"], profit: ["revenue", "cogs", "expenses", "profit"] }[metric] ?? [metric];
    foot = `<td colspan="${2 + skip}">Итого</td>${totals.map((name) => cell(sum(name))).join("")}`;
  }

  $("#details").innerHTML = `<header><h2 id="details-title">${title}</h2><button type="button" data-close>Закрыть</button></header>
    <p class="formula">${formula}</p>
    <div class="scroll"><table><thead><tr>${head.map((h, i) => `<th class="${i === 1 ? "left" : ""}">${h}</th>`).join("")}</tr></thead>
    <tbody>${body.join("")}</tbody><tfoot><tr>${foot}</tr></tfoot></table></div>`;
  $("#details").showModal();
}

// События

document.addEventListener("click", async (event) => {
  const button = event.target.closest("button");
  if (event.target.matches("dialog")) return event.target.close();
  if (!button) return;
  const { metric, preset, open, tab, remove } = button.dataset;
  if (metric) showDetails(button.dataset);
  if ("close" in button.dataset) button.closest("dialog").close();
  if (preset) { setPeriod(preset); say(""); refresh(); }
  if (tab) { state.tab = tab; render(); $(`[data-tab=${tab}]`).focus(); }
  if (open) {
    const form = $(`#${open} form`);
    form.reset();
    $(".error", form).hidden = true;
    form.day.value = iso(new Date());
    $(`#${open}`).showModal();
  }
  if (remove) act(button, () => api("DELETE", `/api/${remove}`), () => "Операция удалена, показатели пересчитаны.");
});

async function act(button, action, text) {
  button.disabled = true;
  say("Пересчитываю");
  try {
    const result = await action();
    await refresh();
    say(text(result));
  } catch (error) {
    say(error.message, true);
  }
  button.disabled = false;
  $("#message").scrollIntoView({ block: "nearest" });
}

$("#sync").addEventListener("click", ({ target }) => act(target, () => api("POST", "/api/sync"), (results) =>
  results.map((r) => {
    const name = state.catalog.marketplaces.find((m) => m.code === r.marketplace).name;
    return `${name}: получено ${r.received}, новых ${r.created}, изменено ${r.changed}, повторов ${r.duplicates}. ${r.problems.join(". ")}`;
  }).join(" ")));
$("#reset").addEventListener("click", ({ target }) => act(target, () => api("POST", "/api/reset"), () => "Восстановлены данные из задания."));

$("#period").addEventListener("change", ({ currentTarget: form }) => {
  if (!form.from.value || !form.to.value) return;
  if (form.from.value > form.to.value) return say("Начало периода позже его конца.", true);
  Object.assign(state, { mode: "custom", from: form.from.value, to: form.to.value });
  say("");
  refresh();
});
$("#period").addEventListener("submit", (event) => event.preventDefault());

for (const form of document.querySelectorAll("dialog form")) {
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const values = Object.fromEntries(new FormData(form));
    const error = $(".error", form);
    const submit = $("button.primary", form);
    submit.disabled = true;
    try {
      await api("POST", form.dataset.url, values);
      form.closest("dialog").close();
      // Новая операция должна быть видна сразу, даже если её дата вне выбранного периода.
      if (values.day < state.from || values.day > state.to) state.mode = "all";
      state.tab = form.dataset.url.endsWith("sales") ? "sales" : "receipts";
      await refresh();
      say(`${form.dataset.url.endsWith("sales") ? "Продажа добавлена" : "Поступление добавлено"}, показатели пересчитаны.`);
    } catch (problem) {
      error.textContent = problem.message;
      error.hidden = false;
    }
    submit.disabled = false;
  });
}

const tip = $("#tip");
for (const name of ["pointermove", "focusin"]) {
  document.addEventListener(name, (event) => {
    const target = event.target.closest?.("[data-tip]");
    tip.hidden = !target;
    if (!target) return;
    tip.textContent = target.dataset.tip;
    const box = target.getBoundingClientRect();
    const x = event.clientX ?? box.left + box.width / 2;
    tip.style.left = `${Math.max(8, Math.min(x - tip.offsetWidth / 2, innerWidth - tip.offsetWidth - 8))}px`;
    tip.style.top = `${box.top - tip.offsetHeight - 6}px`;
  });
}

refresh();
