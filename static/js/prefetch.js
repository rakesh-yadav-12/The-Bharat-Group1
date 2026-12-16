/* Instant navigation: start loading a page when the pointer rests on its link (or a finger touches it),
   so the click that follows feels immediate. Only plain read-only pages are fetched. */
(() => {
  const c = navigator.connection;
  if (c && (c.saveData || /(^|-)2g$/.test(c.effectiveType || ""))) return;      // respect Data Saver / slow networks
  const seen = new Set(), SKIP = /logout|login|register|verify|wishlist|slip|admin|cart|checkout|order|payment|dashboard|download|delete|remove|clear|cancel|toggle|unsubscribe|\/api\/|\/static\/|wa-qr|\.(pdf|svg|png|jpe?g|webp|zip|csv)$/i;
  let timer = 0;
  const ok = a => {
    if (!a || a.tagName !== "A" || !a.href || a.target === "_blank" || a.hasAttribute("download")) return false;
    const u = new URL(a.href, location.href);
    if (u.origin !== location.origin || !/^https?:$/.test(u.protocol)) return false;
    if (u.pathname === location.pathname && u.search === location.search) return false;   // same page / #hash
    return !SKIP.test(u.pathname) && !seen.has(u.href);
  };
  const go = a => {
    if (!ok(a)) return;
    seen.add(a.href);
    const l = document.createElement("link"); l.rel = "prefetch"; l.href = a.href; l.as = "document";
    document.head.appendChild(l);
  };
  document.addEventListener("mouseover", e => {
    const a = e.target.closest && e.target.closest("a");
    clearTimeout(timer);
    if (a) timer = setTimeout(() => go(a), 65);          // short pause so fly-over hovers don't trigger loads
  }, {passive: true});
  document.addEventListener("mouseout", () => clearTimeout(timer), {passive: true});
  document.addEventListener("touchstart", e => go(e.target.closest && e.target.closest("a")), {passive: true});
})();
