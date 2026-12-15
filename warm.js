/* Wake a project's backend when the visitor shows interest in that project.

   Four of the projects run on Render's free tier, which sleeps an idle service
   and takes 30-75 s to wake it (measured 2026-10-27: AlphaGlyph 74 s,
   QuantumSafe 32 s). Pinging a backend when the reader reaches that project's
   card gives it a head start before they click "Try it live".

   The first version pinged all four on every page load. Each wake keeps a
   service up for at least 15 minutes, so every visit cost about an hour of the
   750 instance-hours a month the free tier shares across all services, and on
   2026-10-28 the account ran out and every backend was suspended. The second
   also pinged a card kept on screen 1.5 s, so a reader who just scrolled the
   page woke all four, and December 2026 ran at about one hour per clock hour.
   This one pings only on interest: the mouse moved onto a card and still on it
   0.6 s later (scrolling under a still mouse doesn't count), a click or
   tap, or keyboard focus
   inside it. At most once per backend per browser session.

   Skipped for automated browsers and data-saver mode. "no-cors" because only
   the request matters, not the response. */
(function () {
  "use strict";
  var BACKENDS = {
    "alphaglyph":  "https://trading-bot-jy87.onrender.com/health",
    "tradeski":    "https://tradeski.onrender.com/health",
    "quantumsafe": "https://quantumsafe-api.onrender.com/health",
    "rl-trader":   "https://rl-for-crypto-and-stocks.onrender.com/health",
  };

  if (navigator.webdriver) return;
  if (navigator.connection && navigator.connection.saveData) return;

  function ping(id) {
    var key = "warm-" + id;
    try { if (sessionStorage.getItem(key)) return; sessionStorage.setItem(key, "1"); }
    catch (e) { /* storage blocked: ping anyway */ }
    try { fetch(BACKENDS[id], { mode: "no-cors", cache: "no-store", keepalive: true }).catch(function () {}); }
    catch (e) { /* very old browser: nothing to do */ }
  }

  function wire() {
    Object.keys(BACKENDS).forEach(function (id) {
      var card = document.getElementById(id);
      if (!card) return;
      var once = function () { ping(id); };
      // Hover counts only if the mouse really moved on the card and is still
      // on it 0.6 s later. Content scrolling under a still mouse fires
      // pointerenter (and synthetic moves with no movement), which is reading
      // past, not interest. A finger "enters" a card at the start of every
      // swipe, so touch and pen count only when they tap (click, below).
      var timer = null, moved = false;
      card.addEventListener("pointermove", function (e) {
        if (e.pointerType !== "mouse" || !(e.movementX || e.movementY)) return;
        moved = true;
        if (!timer) timer = setTimeout(function () { if (moved) ping(id); }, 600);
      });
      card.addEventListener("pointerleave", function () {
        clearTimeout(timer); timer = null; moved = false;
      });
      card.addEventListener("focusin", once, { once: true });
      card.addEventListener("click", once, { once: true });
    });
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", wire);
  else wire();
})();
