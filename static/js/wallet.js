// Wallet linking. Talks to the collector's own browser wallet through the
// standard EIP-1193 provider API, found with EIP-6963 multi-wallet discovery.
// No third-party scripts. The wallet signs; this page never sees a key.
(function () {
  "use strict";
  var box = document.getElementById("wallet-connect");
  var list = box && box.querySelector("[data-wallet-list]");
  if (!list) return;

  var allowed = box.getAttribute("data-chains").split(",").map(function (c) { return parseInt(c, 10); });
  var defaultChain = box.getAttribute("data-default-chain");
  var defaultChainName = box.getAttribute("data-default-chain-name");
  var csrf = box.querySelector("input[name=csrfmiddlewaretoken]").value;
  var found = [];
  var busy = false;

  function status(text, isError) {
    var p = list.querySelector("[data-wallet-status]");
    if (!p) {
      p = document.createElement("p");
      p.setAttribute("data-wallet-status", "");
      list.appendChild(p);
    }
    p.className = isError ? "err" : "muted";
    p.setAttribute("role", "status");
    p.textContent = text;
  }

  function post(url, body) {
    return fetch(url, {
      method: "POST",
      credentials: "same-origin",
      headers: { "Content-Type": "application/json", "X-CSRFToken": csrf },
      body: JSON.stringify(body)
    }).then(function (r) {
      return r.json().catch(function () { return { ok: false, error: "Unexpected server response." }; });
    });
  }

  function utf8ToHex(text) {
    var bytes = new TextEncoder().encode(text), out = "0x";
    for (var i = 0; i < bytes.length; i++) out += ("0" + bytes[i].toString(16)).slice(-2);
    return out;
  }

  function friendly(err) {
    if (err && err.code === 4001) return "You cancelled the request in your wallet. Nothing was linked.";
    if (err && err.code === -32002) return "Your wallet already has a request open. Open the wallet to finish or cancel it.";
    return (err && err.message) ? err.message : "Something went wrong talking to your wallet.";
  }

  function ensureTestnet(provider) {
    return provider.request({ method: "eth_chainId" }).then(function (hex) {
      var id = parseInt(hex, 16);
      if (allowed.indexOf(id) !== -1) return id;
      status("Asking your wallet to switch to " + defaultChainName + "…");
      return provider.request({ method: "wallet_switchEthereumChain", params: [{ chainId: defaultChain }] })
        .then(function () { return parseInt(defaultChain, 16); })
        .catch(function (e) {
          if (e && e.code === 4902) throw new Error("Add " + defaultChainName + " to your wallet, then try again.");
          throw new Error("Please switch your wallet to " + defaultChainName + ". Main networks aren't supported yet.");
        });
    });
  }

  function connect(provider) {
    if (busy) return;
    busy = true;
    var address, chainId;
    status("Waiting for your wallet to approve the connection…");
    provider.request({ method: "eth_requestAccounts" })
      .then(function (accounts) {
        if (!accounts || !accounts.length) throw new Error("Your wallet didn't share an address.");
        address = accounts[0];
        return ensureTestnet(provider);
      })
      .then(function (id) {
        chainId = id;
        return post(box.getAttribute("data-challenge-url"), { address: address, chainId: chainId });
      })
      .then(function (res) {
        if (!res.ok) throw new Error(res.error);
        status("Sign the message in your wallet. It's free and is not a transaction.");
        return provider.request({ method: "personal_sign", params: [utf8ToHex(res.message), address] });
      })
      .then(function (signature) {
        status("Checking the signature…");
        return post(box.getAttribute("data-verify-url"), { signature: signature });
      })
      .then(function (res) {
        if (!res.ok) throw new Error(res.error);
        window.location.assign(res.redirect);
      })
      .catch(function (err) { status(friendly(err), true); })
      .then(function () { busy = false; });
  }

  function render() {
    list.querySelectorAll("button[data-wallet]").forEach(function (b) { b.remove(); });
    found.forEach(function (w, i) {
      var b = document.createElement("button");
      b.type = "button";
      b.className = i === 0 ? "btn gold" : "btn";
      b.setAttribute("data-wallet", "");
      if (w.icon && /^data:image\/(png|svg\+xml|webp|jpeg);/.test(w.icon)) {
        var img = document.createElement("img");
        img.src = w.icon; img.alt = ""; img.width = 18; img.height = 18;
        b.appendChild(img);
      }
      b.appendChild(document.createTextNode("Connect " + w.name));
      b.addEventListener("click", function () { connect(w.provider); });
      list.insertBefore(b, list.querySelector("[data-wallet-status]"));
    });
    if (found.length) status("Choose a wallet.");
  }

  window.addEventListener("eip6963:announceProvider", function (e) {
    var d = e.detail;
    if (!d || !d.info || !d.provider) return;
    if (found.some(function (w) { return w.uuid === d.info.uuid; })) return;
    found.push({ uuid: d.info.uuid, name: String(d.info.name || "wallet").slice(0, 40), icon: d.info.icon, provider: d.provider });
    render();
  });
  window.dispatchEvent(new Event("eip6963:requestProvider"));

  // Older wallets that don't announce themselves.
  setTimeout(function () {
    if (!found.length && window.ethereum) {
      found.push({ uuid: "legacy", name: "browser wallet", provider: window.ethereum });
      render();
    }
    if (!found.length) {
      status("No wallet found in this browser. Install a wallet extension such as MetaMask, or open this page in your wallet app's built-in browser, then reload.");
    }
  }, 600);
})();
