(function () {
  const node = document.getElementById("server-status");
  if (!node) {
    return;
  }

  const text = node.querySelector(".status-text");

  fetch("/health", { headers: { Accept: "application/json" } })
    .then(function (response) {
      if (!response.ok) {
        throw new Error("HTTP " + response.status);
      }
      return response.json();
    })
    .then(function (data) {
      node.dataset.state = "ok";
      if (text) {
        text.textContent = "сервер работает · v" + (data.version || "");
      }
    })
    .catch(function () {
      node.dataset.state = "fail";
      if (text) {
        text.textContent = "сервер недоступен";
      }
    });
})();
