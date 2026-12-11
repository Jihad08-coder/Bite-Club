document.documentElement.classList.add("js");

const $ = (query, root = document) => root.querySelector(query);
const drawer = $("#cart-drawer");
const cartPanel = $("#cart-panel");
const toast = $("#toast");
let toastTimer;
let panelRequest;
let changingCart = false;

function announce(message) {
  window.clearTimeout(toastTimer);
  toast.textContent = message;
  toast.classList.add("show");
  toastTimer = window.setTimeout(() => toast.classList.remove("show"), 2400);
}

async function openCart(event) {
  if (!drawer.showModal || event.ctrlKey || event.metaKey || event.shiftKey) return;
  event.preventDefault();
  panelRequest?.abort();
  panelRequest = new AbortController();
  cartPanel.textContent = "কার্ট লোড হচ্ছে…";
  drawer.showModal();
  document.body.style.overflow = "hidden";
  try {
    const response = await fetch("/cart/panel", { signal: panelRequest.signal });
    if (!response.ok) throw new Error();
    cartPanel.innerHTML = await response.text();
  } catch (error) {
    if (error.name !== "AbortError") window.location.assign("/cart");
  }
}

$("[data-open-cart]")?.addEventListener("click", openCart);
$("[data-close-cart]").addEventListener("click", () => drawer.close());
drawer.addEventListener("close", () => {
  panelRequest?.abort();
  document.body.style.overflow = "";
});
drawer.addEventListener("click", event => {
  if (event.target !== drawer) return;
  const rect = drawer.getBoundingClientRect();
  if (event.clientX < rect.left || event.clientX > rect.right) drawer.close();
});

async function changeCart(event, form) {
  event.preventDefault();
  if (changingCart) return;
  changingCart = true;
  const trigger = event.submitter;
  const data = new FormData(form);
  if (trigger?.name) data.set(trigger.name, trigger.value);
  if (trigger) trigger.disabled = true;
  try {
    // Cart buttons are named "action", which shadows form.action in the DOM.
    const response = await fetch(form.getAttribute("action"), {
      method: "POST", body: data, headers: { "X-Requested-With": "fetch" }
    });
    const result = await response.json();
    if (typeof result.panel !== "string") throw new Error();
    $("[data-cart-count]").textContent = result.count.toLocaleString("bn-BD");
    if (drawer.open) {
      const oldId = data.get("id");
      cartPanel.innerHTML = result.panel;
      const feedback = document.createElement("p");
      feedback.className = "drawer-message";
      feedback.setAttribute("role", "status");
      feedback.textContent = result.message;
      cartPanel.prepend(feedback);
      const qty = Array.from(cartPanel.querySelectorAll("form.qty"))
        .find(candidate => candidate.elements.id.value === oldId);
      (qty?.querySelector('button[value="' + (data.get("action") === "minus" ? "minus" : "add") + '"]')
        || $("[data-close-cart]")).focus({ preventScroll: true });
    } else {
      announce(result.message);
    }
  } catch {
    if (drawer.open) {
      window.location.assign("/cart");
    } else {
      announce("কার্ট আপডেট যাচাই করতে কার্ট খুলে দেখুন।");
    }
  } finally {
    changingCart = false;
    if (trigger) trigger.disabled = false;
  }
}

let menuRequest;
let searchTimer;

function formUrl(form) {
  const url = new URL("/", location.origin);
  for (const [key, value] of new FormData(form)) {
    if (value && !(key === "sort" && value === "popular")) url.searchParams.set(key, value);
  }
  url.hash = "menu";
  return url;
}

async function updateMenu(url, replaceHistory = false, fromHistory = false) {
  clearTimeout(searchTimer);
  menuRequest?.abort();
  menuRequest = new AbortController();
  const section = $("#menu");
  try {
    const response = await fetch(url, { signal: menuRequest.signal });
    if (!response.ok) throw new Error();
    const html = new DOMParser().parseFromString(await response.text(), "text/html");
    const next = $("#menu", html);
    if (!next) throw new Error();
    const focused = document.activeElement;
    const isSearch = focused.matches('input[type="search"]');
    const caret = isSearch ? focused.selectionStart : 0;
    const catScroll = $(".category-list", section).scrollLeft;
    const restore = isSearch ? 'input[type="search"]'
      : focused.matches("[data-menu-filter]") ? ".chip.chosen"
      : focused.matches(".sort-form select") ? ".sort-form select" : null;
    section.replaceChildren(...next.childNodes);
    $(".category-list", section).scrollLeft = catScroll;
    if (restore) {
      const control = $(restore, section);
      control?.focus({ preventScroll: true });
      if (isSearch) control?.setSelectionRange(caret, caret);
    }
    if (!fromHistory && String(url) !== location.href) {
      history[replaceHistory ? "replaceState" : "pushState"]({}, "", url);
    }
  } catch (error) {
    if (error.name !== "AbortError") window.location.assign(url);
  }
}

document.addEventListener("submit", event => {
  const form = event.target;
  if (form.dataset.confirm && !window.confirm(form.dataset.confirm)) {
    event.preventDefault();
  } else if (form.matches(".quick-add") || (drawer.open && form.matches(".qty,.qty-remove"))) {
    changeCart(event, form);
  } else if (form.matches(".search-box,.sort-form")) {
    event.preventDefault();
    updateMenu(formUrl(form));
  }
});

document.addEventListener("click", event => {
  const chip = event.target.closest("[data-menu-filter]");
  if (!chip || event.ctrlKey || event.metaKey || event.shiftKey) return;
  event.preventDefault();
  updateMenu(chip.href);
});

document.addEventListener("change", event => {
  if (event.target.matches(".sort-form select")) event.target.form.requestSubmit();
});
document.addEventListener("input", event => {
  if (!event.target.matches(".search-box input[type=search]")) return;
  menuRequest?.abort();
  clearTimeout(searchTimer);
  searchTimer = setTimeout(() => updateMenu(formUrl(event.target.form), true), 300);
});
window.addEventListener("popstate", () => {
  if ($("#menu") && location.pathname === "/") updateMenu(location.href, false, true);
});

const slides = Array.from(document.querySelectorAll("[data-slide]"));
const slideDots = Array.from(document.querySelectorAll("[data-slide-to]"));
let activeSlide = 0;
function selectSlide(index) {
  activeSlide = (index + slides.length) % slides.length;
  slides.forEach((slide, i) => { slide.hidden = i !== activeSlide; });
  slideDots.forEach((dot, i) => {
    dot.classList.toggle("current", i === activeSlide);
    dot.setAttribute("aria-pressed", String(i === activeSlide));
  });
}
slideDots.forEach(dot => dot.addEventListener("click", () => selectSlide(Number(dot.dataset.slideTo))));
document.querySelectorAll("[data-slide-step]").forEach(button => {
  button.addEventListener("click", () => selectSlide(activeSlide + Number(button.dataset.slideStep)));
});

const progress = $("#order-progress[data-url]");
if (progress) {
  let refreshing = false;
  const status = () => $("[data-status]", progress).dataset.status;
  const complete = () => ["cancelled", "delivered"].includes(status());
  async function refreshProgress() {
    if (refreshing || document.hidden || complete()) return;
    refreshing = true;
    try {
      const response = await fetch(progress.dataset.url);
      if (!response.ok || response.redirected) return;
      const html = new DOMParser().parseFromString(await response.text(), "text/html");
      const next = $("[data-status]", html)?.dataset.status;
      if (next && next !== status()) {
        progress.replaceChildren(...html.body.childNodes);
        announce($(".status", progress).textContent);
      }
    } catch {
      // The next poll will retry when the connection is available.
    } finally {
      refreshing = false;
      if (complete()) clearInterval(timer);
    }
  }
  const timer = complete() ? null : setInterval(refreshProgress, 15000);
  document.addEventListener("visibilitychange", refreshProgress);
}
