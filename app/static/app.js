"use strict";

/* SplitSmart frontend: plain JavaScript, no build step.
   It talks to the same FastAPI server it is served from, so there is no CORS to configure.
   User-provided text is only ever added with textContent (see el()), never innerHTML,
   so a malicious group or expense name cannot inject HTML or scripts. */

const $ = (id) => document.getElementById(id);
const PAGE_SIZE = 10;
const TOKEN_KEY = "splitsmart_token";

const state = {
  token: localStorage.getItem(TOKEN_KEY),
  me: null,
  groups: [],
  groupId: null,
  group: null,       // {id, name, created_by, members: [{id, name, email}]}
  expenses: [],
  expenseTotal: 0,
  mode: "login",     // "login" or "register"
};

/* ---------- small helpers ---------- */

function el(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs)) {
    if (value == null || value === false) continue;
    if (key === "class") node.className = value;
    else if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
    else node.setAttribute(key, value === true ? "" : value);
  }
  for (const child of children.flat()) {
    if (child == null || child === false) continue;
    node.append(child instanceof Node ? child : document.createTextNode(String(child)));
  }
  return node;
}

function fill(container, ...children) {
  container.textContent = "";
  for (const child of children.flat()) if (child) container.append(child);
}

function debounce(fn, ms) {
  let timer;
  return (...args) => {
    clearTimeout(timer);
    timer = setTimeout(() => fn(...args), ms);
  };
}

function initials(name) {
  const parts = String(name).trim().split(/\s+/).filter(Boolean);
  if (parts.length === 0) return "?";
  const first = parts[0][0].toUpperCase();
  return parts.length > 1 ? first + parts[parts.length - 1][0].toUpperCase() : first;
}

/* A coloured circle with the person's initials. The colour comes from the user id,
   so the same person always gets the same colour. */
function avatar(name, userId, small = false) {
  return el("span", {
    class: `avatar c${Math.abs(userId) % 8}${small ? " sm" : ""}`,
    "aria-hidden": "true",
  }, initials(name));
}

/* A friendly emoji picked from words in the description. Just for looks. */
const ICON_RULES = [
  [/movie|cinema|film|show|concert|party|game|park|club/i, "🎬"],
  [/flight|airport|airline/i, "✈️"],
  [/train|metro|railway/i, "🚆"],
  [/cab|taxi|uber|ola|bus|auto|fuel|petrol|diesel|toll|parking|ride/i, "🚕"],
  [/hotel|stay|hostel|room|rent|airbnb|resort|villa/i, "🏨"],
  [/dinner|lunch|breakfast|food|meal|restaurant|cafe|pizza|snack|drink|coffee|tea|biryani|brunch|bar/i, "🍽️"],
  [/shop|gift|cloth|mall|grocer|market|vegetable|mart/i, "🛍️"],
  [/bill|electric|wifi|internet|recharge|water|gas|subscription|netflix|phone/i, "💡"],
  [/ticket|entry|museum|trek|tour|safari/i, "🎟️"],
];

function iconFor(description) {
  const rule = ICON_RULES.find(([pattern]) => pattern.test(description));
  return rule ? rule[1] : "🧾";
}

function barLevel(amount, max) {
  return Math.max(amount > 0 ? 1 : 0, Math.round((amount / max) * 10));
}

function formatPaise(paise) {
  const sign = paise < 0 ? "-" : "";
  const abs = Math.abs(paise);
  const rupees = Math.floor(abs / 100).toLocaleString("en-IN");
  return `${sign}₹${rupees}.${String(abs % 100).padStart(2, "0")}`;
}

/* "123.45" -> 12345. Done with string maths so floating point never touches money. */
function parseRupeesToPaise(text) {
  const match = /^\s*(\d+)(?:\.(\d{1,2}))?\s*$/.exec(text);
  if (!match) return null;
  return Number(match[1]) * 100 + Number((match[2] || "").padEnd(2, "0"));
}

function parseServerDate(text) {
  // Some databases return timestamps without a timezone; they are UTC.
  return new Date(/[zZ]|[+-]\d\d:?\d\d$/.test(text) ? text : `${text}Z`);
}

function formatDate(text) {
  return parseServerDate(text).toLocaleDateString("en-IN", {
    day: "numeric", month: "short", year: "numeric",
  });
}

let toastTimer;
function toast(message, bad = false) {
  const box = $("toast");
  box.textContent = message;
  box.className = bad ? "toast bad" : "toast";
  box.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { box.hidden = true; }, 3500);
}

async function busy(button, task) {
  button.disabled = true;
  try {
    return await task();
  } finally {
    button.disabled = false;
  }
}

/* A button that needs two clicks, so a delete is never one accidental tap. */
function confirmButton(label, onConfirm) {
  const button = el("button", { class: "btn small danger", type: "button" }, label);
  let timer;
  button.addEventListener("click", async () => {
    if (button.dataset.armed) {
      clearTimeout(timer);
      await onConfirm();
      return;
    }
    button.dataset.armed = "1";
    button.textContent = "Sure?";
    timer = setTimeout(() => {
      delete button.dataset.armed;
      button.textContent = label;
    }, 3000);
  });
  return button;
}

/* ---------- API ---------- */

class ApiError extends Error {
  constructor(message, status) {
    super(message);
    this.status = status;
  }
}

function errorMessage(data, response) {
  const detail = data && data.detail;
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) {
    return detail.map((item) => String(item.msg).replace(/^Value error, /, "")).join("; ");
  }
  return `Request failed (${response.status})`;
}

async function api(path, { method = "GET", body, form } = {}) {
  const headers = {};
  if (state.token) headers.Authorization = `Bearer ${state.token}`;
  let payload;
  if (form) {
    headers["Content-Type"] = "application/x-www-form-urlencoded";
    payload = new URLSearchParams(form).toString();
  } else if (body !== undefined) {
    headers["Content-Type"] = "application/json";
    payload = JSON.stringify(body);
  }

  let response;
  try {
    response = await fetch(path, { method, headers, body: payload });
  } catch (error) {
    throw new ApiError("Cannot reach the server. Check your connection.", 0);
  }

  if (response.status === 401 && state.token && path !== "/auth/login") {
    logout();
    throw new ApiError("Your session expired. Please log in again.", 401);
  }
  if (response.status === 204) return { data: null, response };

  const data = await response.json().catch(() => null);
  if (!response.ok) throw new ApiError(errorMessage(data, response), response.status);
  return { data, response };
}

/* ---------- auth ---------- */

function setMode(mode) {
  state.mode = mode;
  const registering = mode === "register";
  $("auth-title").textContent = registering ? "Create your account" : "Welcome back";
  $("name-row").hidden = !registering;
  $("auth-name").required = registering;
  $("auth-password").autocomplete = registering ? "new-password" : "current-password";
  $("auth-form").querySelector("button[type=submit]").textContent = registering ? "Sign up" : "Log in";
  $("auth-toggle").textContent = registering
    ? "Already have an account? Log in"
    : "New here? Create an account";
}

async function login(email, password) {
  const { data } = await api("/auth/login", { method: "POST", form: { username: email, password } });
  state.token = data.access_token;
  localStorage.setItem(TOKEN_KEY, state.token);
}

async function handleAuthSubmit(event) {
  event.preventDefault();
  const email = $("auth-email").value.trim();
  const password = $("auth-password").value;
  const button = event.submitter || $("auth-form").querySelector("button[type=submit]");
  await busy(button, async () => {
    try {
      if (state.mode === "register") {
        await api("/auth/register", {
          method: "POST",
          body: { name: $("auth-name").value.trim(), email, password },
        });
      }
      await login(email, password);
      $("auth-password").value = "";
      await startApp();
    } catch (error) {
      toast(error.message, true);
    }
  });
}

function logout() {
  state.token = null;
  state.me = null;
  state.groups = [];
  state.groupId = null;
  state.group = null;
  localStorage.removeItem(TOKEN_KEY);
  showAuth();
}

function showAuth() {
  $("auth-view").hidden = false;
  $("app-view").hidden = true;
  $("topnav").hidden = true;
}

async function startApp() {
  const { data } = await api("/auth/me");
  state.me = data;
  $("whoami").textContent = data.name;
  const meAvatar = $("me-avatar");
  meAvatar.className = `avatar sm c${Math.abs(data.id) % 8}`;
  meAvatar.textContent = initials(data.name);
  $("auth-view").hidden = true;
  $("app-view").hidden = false;
  $("topnav").hidden = false;
  await loadGroups();
}

/* ---------- groups ---------- */

async function loadGroups() {
  const { data } = await api("/groups");
  state.groups = data;
  renderGroups();
  if (state.groupId && !data.some((group) => group.id === state.groupId)) {
    state.groupId = null;
  }
  if (state.groupId) await selectGroup(state.groupId);
  else showGroupView(false);
}

function renderGroups() {
  if (state.groups.length === 0) {
    fill($("group-list"), el("li", { class: "muted small" }, "No groups yet. Create your first one below."));
    return;
  }
  fill(
    $("group-list"),
    state.groups.map((group) => el("li", {},
      el("button", {
        type: "button",
        "data-initial": initials(group.name),
        "aria-current": group.id === state.groupId ? "true" : "false",
        onclick: () => selectGroup(group.id),
      }, group.name))),
  );
}

function showGroupView(show) {
  $("group-view").hidden = !show;
  $("empty-state").hidden = show;
}

async function selectGroup(groupId) {
  state.groupId = groupId;
  renderGroups();
  showGroupView(true);
  await refreshGroup();
}

function memberName(userId) {
  const member = state.group && state.group.members.find((m) => m.id === userId);
  return member ? member.name : `User ${userId}`;
}

function expenseQuery(skip) {
  const params = new URLSearchParams({ limit: PAGE_SIZE, skip, sort: $("sort").value });
  const text = $("search").value.trim();
  if (text) params.set("q", text);
  return params.toString();
}

async function refreshGroup() {
  const groupId = state.groupId;
  try {
    const [group, stats, balances, settle, payments] = await Promise.all([
      api(`/groups/${groupId}`),
      api(`/groups/${groupId}/stats`),
      api(`/groups/${groupId}/balances`),
      api(`/groups/${groupId}/settle`),
      api(`/groups/${groupId}/payments?limit=20`),
    ]);
    if (groupId !== state.groupId) return;  // the user already switched to another group
    state.group = group.data;
    $("group-title").textContent = group.data.name;
    renderMembers();
    renderStats(stats.data);
    renderBalances(balances.data);
    renderSettle(settle.data);
    renderPayments(payments.data);
    await loadExpenses(true);
  } catch (error) {
    toast(error.message, true);
  }
}

function renderMembers() {
  fill(
    $("members"),
    state.group.members.map((member) => el("li", {},
      el("div", { class: "lead" },
        avatar(member.name, member.id),
        el("div", { class: "item-main" },
          el("div", { class: "item-title" }, member.name),
          el("div", { class: "item-sub" }, member.email))),
      member.id === state.group.created_by ? el("span", { class: "chip" }, "creator") : null)),
  );
}

function heroStat(label, value, hint, big = false) {
  return el("div", { class: big ? "hero-stat big" : "hero-stat" },
    el("div", { class: "label" }, label),
    el("div", { class: "value" }, value),
    hint ? el("div", { class: "hint" }, hint) : null);
}

function renderStats(stats) {
  const biggest = stats.largest_expense;
  fill(
    $("stats"),
    heroStat("Total spent", formatPaise(stats.total_spent_paise), null, true),
    heroStat("Expenses", String(stats.expense_count)),
    heroStat("Members", String(state.group.members.length)),
    heroStat("Biggest", biggest ? formatPaise(biggest.amount_paise) : "–", biggest ? biggest.description : "No expenses yet"),
  );
}

function renderBalances(balances) {
  const max = Math.max(1, ...balances.map((row) => Math.abs(row.balance_paise)));
  fill(
    $("balances"),
    balances.map((row) => {
      const kind = row.balance_paise > 0 ? "pos" : row.balance_paise < 0 ? "neg" : "zero";
      const words = row.balance_paise > 0 ? "gets back" : row.balance_paise < 0 ? "owes" : "settled up";
      const level = barLevel(Math.abs(row.balance_paise), max);
      return el("li", {},
        el("div", { class: "lead" },
          avatar(row.name, row.user_id),
          el("div", { class: "item-main" },
            el("div", { class: "item-title" }, row.name),
            el("div", { class: "item-sub" }, words),
            kind === "zero" ? null : el("div", { class: "bar" }, el("span", { class: `${kind} w${level}` })))),
        el("span", { class: `pill ${kind}` }, formatPaise(Math.abs(row.balance_paise))));
    }),
  );
}

function renderSettle(steps) {
  if (steps.length === 0) {
    fill($("settle"), el("li", { class: "settled" },
      el("div", { class: "big" }, "🎉"),
      el("strong", {}, "Everyone is settled up")));
    return;
  }
  fill(
    $("settle"),
    steps.map((step) => el("li", {},
      el("div", { class: "lead" },
        avatar(step.from_name, step.from_user_id, true),
        el("span", { class: "arrow", "aria-hidden": "true" }, "→"),
        avatar(step.to_name, step.to_user_id, true),
        el("div", { class: "item-main" },
          el("div", { class: "item-title" }, `${step.from_name} pays ${step.to_name}`),
          el("div", { class: "item-sub" }, formatPaise(step.amount_paise)))),
      step.from_user_id === state.me.id
        ? el("button", {
          class: "btn small primary",
          type: "button",
          onclick: (event) => recordPayment(event.currentTarget, step),
        }, "Mark as paid")
        : el("span", { class: "pill plain" }, formatPaise(step.amount_paise)))),
  );
}

async function recordPayment(button, step) {
  await busy(button, async () => {
    try {
      await api(`/groups/${state.groupId}/payments`, {
        method: "POST",
        body: { to_user_id: step.to_user_id, amount_paise: step.amount_paise },
      });
      toast(`Recorded ${formatPaise(step.amount_paise)} paid to ${step.to_name}`);
      await refreshGroup();
    } catch (error) {
      toast(error.message, true);
    }
  });
}

function renderPayments(payments) {
  if (payments.length === 0) {
    fill($("payments"), el("li", {}, el("span", { class: "muted small" }, "No payments recorded yet. When someone pays back, it shows up here.")));
    return;
  }
  fill(
    $("payments"),
    payments.map((payment) => {
      const canUndo = [payment.from_user_id, state.group.created_by].includes(state.me.id);
      return el("li", {},
        el("div", { class: "lead" },
          el("span", { class: "icon pay", "aria-hidden": "true" }, "💸"),
          el("div", { class: "item-main" },
            el("div", { class: "item-title" },
              `${memberName(payment.from_user_id)} paid ${memberName(payment.to_user_id)}`),
            el("div", { class: "item-sub" }, formatDate(payment.created_at)))),
        el("div", { class: "row" },
          el("span", { class: "amount-text" }, formatPaise(payment.amount_paise)),
          canUndo ? confirmButton("Undo", () => undoPayment(payment.id)) : null));
    }),
  );
}

async function undoPayment(paymentId) {
  try {
    await api(`/groups/${state.groupId}/payments/${paymentId}`, { method: "DELETE" });
    toast("Payment removed");
    await refreshGroup();
  } catch (error) {
    toast(error.message, true);
  }
}

/* ---------- expenses ---------- */

async function loadExpenses(reset) {
  const groupId = state.groupId;
  const skip = reset ? 0 : state.expenses.length;
  try {
    const { data, response } = await api(`/groups/${groupId}/expenses?${expenseQuery(skip)}`);
    if (groupId !== state.groupId) return;
    state.expenses = reset ? data : state.expenses.concat(data);
    state.expenseTotal = Number(response.headers.get("X-Total-Count") || state.expenses.length);
    renderExpenses();
  } catch (error) {
    toast(error.message, true);
  }
}

function renderExpenses() {
  if (state.expenses.length === 0) {
    fill($("expenses"), el("li", {}, el("span", { class: "muted small" }, "No expenses found")));
  } else {
    fill(
      $("expenses"),
      state.expenses.map((expense) => {
        const canChange = [expense.paid_by, state.group.created_by].includes(state.me.id);
        const foreign = expense.currency !== "INR" && expense.original_amount_minor != null;
        return el("li", {},
          el("div", { class: "lead" },
            el("span", { class: "icon", "aria-hidden": "true" }, iconFor(expense.description)),
            el("div", { class: "item-main" },
              el("div", { class: "item-title" }, expense.description),
              el("div", { class: "item-sub" },
                `Paid by ${memberName(expense.paid_by)} · ${formatDate(expense.created_at)}`),
              el("div", { class: "chips" },
                el("span", { class: "chip" }, `${expense.split_type} split`),
                foreign
                  ? el("span", { class: "chip warm" },
                    `${expense.currency} ${(expense.original_amount_minor / 100).toFixed(2)} at ₹${Number(expense.exchange_rate).toFixed(2)}`)
                  : null))),
          el("div", { class: "row" },
            el("span", { class: "amount-text" }, formatPaise(expense.amount_paise)),
            canChange ? confirmButton("Delete", () => deleteExpense(expense.id)) : null));
      }),
    );
  }
  $("expense-count").textContent = `Showing ${state.expenses.length} of ${state.expenseTotal}`;
  $("load-more").hidden = state.expenses.length >= state.expenseTotal;
}

async function deleteExpense(expenseId) {
  try {
    await api(`/groups/${state.groupId}/expenses/${expenseId}`, { method: "DELETE" });
    toast("Expense deleted");
    await refreshGroup();
  } catch (error) {
    toast(error.message, true);
  }
}

/* ---------- add-expense dialog ---------- */

function openDialog(dialog) {
  if (typeof dialog.showModal === "function") dialog.showModal();
  else dialog.setAttribute("open", "");
}

function closeDialog(dialog) {
  if (typeof dialog.close === "function") dialog.close();
  else dialog.removeAttribute("open");
}

function buildPeopleRows() {
  fill(
    $("exp-people"),
    el("legend", {}, "Who shares it?"),
    state.group.members.map((member) => el("div", { class: "person-row" },
      el("label", {},
        el("input", { type: "checkbox", checked: true, "data-user": member.id }),
        avatar(member.name, member.id, true),
        member.name),
      el("input", { class: "amount", inputmode: "decimal", "data-amount-for": member.id, hidden: true }))),
  );
  updateSplitMode();
}

function updateSplitMode() {
  const split = $("exp-split").value;
  const foreign = $("exp-currency").value !== "INR";
  const exactOption = $("exp-split").querySelector("option[value=exact]");
  exactOption.disabled = foreign;
  if (foreign && split === "exact") $("exp-split").value = "equal";

  const mode = $("exp-split").value;
  for (const input of $("exp-people").querySelectorAll("input.amount")) {
    input.hidden = mode === "equal";
    input.placeholder = mode === "exact" ? "₹ amount" : "% share";
  }
}

function openExpenseDialog() {
  $("expense-form").reset();
  $("exp-error").hidden = true;
  fill(
    $("exp-payer"),
    state.group.members.map((member) => el("option", {
      value: member.id,
      selected: member.id === state.me.id,
    }, member.name)),
  );
  buildPeopleRows();
  openDialog($("expense-dialog"));
}

function collectExpense() {
  const description = $("exp-description").value.trim();
  const currency = $("exp-currency").value;
  const split = $("exp-split").value;
  const amountText = $("exp-amount").value.trim();
  const body = { description, split_type: split, paid_by: Number($("exp-payer").value) };

  if (!description) throw new Error("Please add a description");
  if (currency === "INR") {
    const paise = parseRupeesToPaise(amountText);
    if (!paise) throw new Error("Enter the amount like 450 or 450.50");
    body.amount_paise = paise;
  } else {
    if (!/^\d+(\.\d{1,2})?$/.test(amountText) || Number(amountText) <= 0) {
      throw new Error("Enter the amount like 10 or 10.50");
    }
    body.currency = currency;
    body.amount = amountText;
  }

  const checked = [...$("exp-people").querySelectorAll("input[type=checkbox]:checked")];
  if (checked.length === 0) throw new Error("Pick at least one person to share the expense");
  body.splits = checked.map((box) => {
    const userId = Number(box.dataset.user);
    const input = $("exp-people").querySelector(`input[data-amount-for="${userId}"]`);
    if (split === "equal") return { user_id: userId };
    if (split === "exact") {
      const paise = parseRupeesToPaise(input.value);
      if (!paise) throw new Error("Enter an amount for every selected person");
      return { user_id: userId, amount_paise: paise };
    }
    if (!/^\d+(\.\d{1,2})?$/.test(input.value.trim())) {
      throw new Error("Enter a percentage for every selected person");
    }
    return { user_id: userId, percentage: input.value.trim() };
  });
  return body;
}

async function handleExpenseSubmit(event) {
  event.preventDefault();
  const errorBox = $("exp-error");
  errorBox.hidden = true;
  const button = event.submitter || $("expense-form").querySelector("button[type=submit]");
  await busy(button, async () => {
    try {
      const body = collectExpense();
      await api(`/groups/${state.groupId}/expenses`, { method: "POST", body });
      closeDialog($("expense-dialog"));
      toast("Expense added");
      await refreshGroup();
    } catch (error) {
      errorBox.textContent = error.message;
      errorBox.hidden = false;
    }
  });
}

/* ---------- other forms ---------- */

async function handleGroupSubmit(event) {
  event.preventDefault();
  const name = $("group-name").value.trim();
  const button = event.submitter || $("group-form").querySelector("button");
  await busy(button, async () => {
    try {
      const { data } = await api("/groups", { method: "POST", body: { name } });
      $("group-name").value = "";
      state.groupId = data.id;
      await loadGroups();
    } catch (error) {
      toast(error.message, true);
    }
  });
}

async function handleMemberSubmit(event) {
  event.preventDefault();
  const email = $("member-email").value.trim();
  const button = event.submitter || $("member-form").querySelector("button");
  await busy(button, async () => {
    try {
      await api(`/groups/${state.groupId}/members`, { method: "POST", body: { email } });
      $("member-email").value = "";
      toast("Member added");
      await refreshGroup();
    } catch (error) {
      toast(error.message, true);
    }
  });
}

/* ---------- start ---------- */

function bindEvents() {
  $("auth-form").addEventListener("submit", handleAuthSubmit);
  $("auth-toggle").addEventListener("click", (event) => {
    event.preventDefault();
    setMode(state.mode === "login" ? "register" : "login");
  });
  $("logout").addEventListener("click", logout);
  $("group-form").addEventListener("submit", handleGroupSubmit);
  $("member-form").addEventListener("submit", handleMemberSubmit);
  $("add-expense-btn").addEventListener("click", openExpenseDialog);
  $("expense-form").addEventListener("submit", handleExpenseSubmit);
  $("exp-cancel").addEventListener("click", () => closeDialog($("expense-dialog")));
  $("exp-split").addEventListener("change", updateSplitMode);
  $("exp-currency").addEventListener("change", updateSplitMode);
  $("search").addEventListener("input", debounce(() => loadExpenses(true), 300));
  $("sort").addEventListener("change", () => loadExpenses(true));
  $("load-more").addEventListener("click", () => loadExpenses(false));
}

async function init() {
  bindEvents();
  setMode("login");
  if (!state.token) return showAuth();
  try {
    await startApp();
  } catch (error) {
    showAuth();
  }
}

init();
