// Progressive enhancement only. Every page works without this script.
(function () {
  "use strict";

  // Password strength meter (a hint only; the server enforces the real rules).
  document.querySelectorAll("input[data-meter]").forEach(function (input) {
    var bar = document.getElementById(input.getAttribute("data-meter"));
    if (!bar) return;
    input.addEventListener("input", function () {
      var v = input.value, score = 0;
      if (v.length >= 12) score++;
      if (v.length >= 16) score++;
      if (/[a-z]/.test(v) && /[A-Z]/.test(v)) score++;
      if (/\d/.test(v)) score++;
      if (/[^A-Za-z0-9]/.test(v)) score++;
      var pct = v ? Math.max(8, score * 20) : 0;
      bar.style.width = pct + "%";
      bar.style.background = score <= 1 ? "var(--bad)" : score <= 3 ? "var(--warn)" : "var(--good)";
    });
  });

  // Tabs that swap chart panes.
  document.querySelectorAll("[data-tabs]").forEach(function (box) {
    var buttons = box.querySelectorAll("[data-tab]");
    buttons.forEach(function (btn) {
      btn.addEventListener("click", function () {
        buttons.forEach(function (b) {
          var on = b === btn;
          b.classList.toggle("on", on);
          b.setAttribute("aria-selected", on ? "true" : "false");
        });
        box.querySelectorAll("[data-pane]").forEach(function (pane) {
          pane.hidden = pane.getAttribute("data-pane") !== btn.getAttribute("data-tab");
        });
      });
    });
  });

  // Chart tooltips.
  var tip = document.getElementById("tip");
  if (tip) {
    document.addEventListener("mousemove", function (e) {
      var t = e.target.closest ? e.target.closest("[data-tip]") : null;
      if (!t) { tip.hidden = true; return; }
      tip.textContent = t.getAttribute("data-tip");
      tip.hidden = false;
      var x = Math.min(e.clientX + 14, window.innerWidth - tip.offsetWidth - 8);
      tip.style.left = x + "px";
      tip.style.top = (e.clientY - 36) + "px";
    });
  }

  // Copy / download recovery codes.
  function codesText(id) {
    var list = document.getElementById(id);
    return Array.prototype.map.call(list.querySelectorAll("li"), function (li) { return li.textContent.trim(); }).join("\n");
  }
  document.querySelectorAll("[data-copy]").forEach(function (btn) {
    btn.addEventListener("click", function () {
      if (!navigator.clipboard) return;
      navigator.clipboard.writeText(codesText(btn.getAttribute("data-copy"))).then(function () {
        btn.textContent = "Copied";
      });
    });
  });
  document.querySelectorAll("[data-download]").forEach(function (btn) {
    btn.addEventListener("click", function () {
      var text = "King Flip recovery codes\nEach code works once.\n\n" + codesText(btn.getAttribute("data-download")) + "\n";
      var url = URL.createObjectURL(new Blob([text], {type: "text/plain"}));
      var a = document.createElement("a");
      a.href = url;
      a.download = btn.getAttribute("data-filename") || "recovery-codes.txt";
      document.body.appendChild(a);
      a.click();
      a.remove();
      setTimeout(function () { URL.revokeObjectURL(url); }, 1000);
    });
  });
})();
