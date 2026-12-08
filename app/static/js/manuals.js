(function () {
  "use strict";

  const STATUS_LABELS = {
    uploaded: "загружено",
    processing: "обработка",
    processed: "обработано",
    failed: "ошибка",
  };

  const STATUS_CLASSES = {
    uploaded: "status-chip--pending",
    processing: "status-chip--pending",
    processed: "status-chip--ok",
    failed: "status-chip--fail",
  };

  const state = { manuals: [], labs: [], selectedId: null, q: "", labId: "" };

  const els = {
    body: document.getElementById("manuals-body"),
    empty: document.getElementById("manuals-empty"),
    count: document.getElementById("manuals-count"),
    search: document.getElementById("manual-search"),
    labFilter: document.getElementById("lab-filter"),
    form: document.getElementById("upload-form"),
    file: document.getElementById("manual-file"),
    uploadLab: document.getElementById("upload-lab"),
    uploadLocalOnly: document.getElementById("upload-local-only"),
    uploadError: document.getElementById("upload-error"),
    uploadOk: document.getElementById("upload-ok"),
    panel: document.getElementById("manual-panel"),
    title: document.getElementById("manual-title"),
    subtitle: document.getElementById("manual-subtitle"),
    labsRow: document.getElementById("manual-labs"),
    attachLab: document.getElementById("attach-lab"),
    attachButton: document.getElementById("attach-button"),
    manualError: document.getElementById("manual-error"),
    manualOk: document.getElementById("manual-ok"),
    chunks: document.getElementById("chunks"),
    chunksEmpty: document.getElementById("chunks-empty"),
    chunksNote: document.getElementById("chunks-note"),
  };

  function esc(value) {
    return String(value)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function errorMessage(payload, statusCode) {
    if (!payload) {
      return "Ошибка запроса (" + statusCode + ")";
    }
    if (typeof payload.detail === "string") {
      return payload.detail;
    }
    if (Array.isArray(payload.detail)) {
      const messages = payload.detail
        .map(function (item) {
          return item && item.msg ? item.msg : "";
        })
        .filter(Boolean);
      if (messages.length) {
        return messages.join("; ");
      }
    }
    return "Ошибка запроса (" + statusCode + ")";
  }

  async function api(url, options) {
    const response = await fetch(url, options || {});
    let payload = null;
    if (response.status !== 204) {
      payload = await response.json().catch(function () {
        return null;
      });
    }
    if (!response.ok) {
      throw new Error(errorMessage(payload, response.status));
    }
    return payload;
  }

  function labLabel(lab) {
    return "№" + lab.number + " · " + lab.title;
  }

  function formatSize(bytes) {
    if (!bytes) {
      return "—";
    }
    if (bytes < 1024 * 1024) {
      return Math.round(bytes / 1024) + " КБ";
    }
    return (bytes / (1024 * 1024)).toFixed(1) + " МБ";
  }

  function selectedManual() {
    return state.manuals.find(function (manual) {
      return manual.id === state.selectedId;
    });
  }

  function renderLabFilter() {
    const current = state.labId;
    els.labFilter.innerHTML =
      '<option value="">Все лабораторные</option>' +
      state.labs
        .map(function (lab) {
          return '<option value="' + lab.id + '">' + esc(labLabel(lab)) + "</option>";
        })
        .join("");
    els.labFilter.value = current;
  }

  function renderUploadLabs() {
    const current = els.uploadLab.value;
    els.uploadLab.innerHTML =
      '<option value="">Без привязки</option>' +
      state.labs
        .map(function (lab) {
          return '<option value="' + lab.id + '">' + esc(labLabel(lab)) + "</option>";
        })
        .join("");
    els.uploadLab.value = current;
  }

  function renderManuals() {
    els.body.innerHTML = state.manuals
      .map(function (manual) {
        const labs =
          manual.labs.length === 0
            ? '<span class="muted">—</span>'
            : manual.labs
                .map(function (lab) {
                  return '<span class="chip">№' + lab.number + "</span>";
                })
                .join(" ");

        const statusLabel = STATUS_LABELS[manual.status] || manual.status;
        const statusClass = STATUS_CLASSES[manual.status] || "";

        return (
          "<tr>" +
          "<td>" +
          esc(manual.title) +
          (manual.local_only ? '<span class="chip chip--local">локально</span>' : "") +
          '<div class="muted">' + esc(manual.original_name) + "</div>" +
          "</td>" +
          "<td>" + esc(manual.format.toUpperCase()) + "</td>" +
          '<td><span class="status-chip ' + statusClass + '">' + statusLabel + "</span></td>" +
          "<td>" + manual.chunk_count + "</td>" +
          "<td>" + labs + "</td>" +
          '<td class="cell-actions">' +
          '<button class="link-button" type="button" data-action="open" data-id="' +
          manual.id +
          '">Чанки</button>' +
          '<button class="link-button link-button--danger" type="button" data-action="delete" data-id="' +
          manual.id +
          '">Удалить</button>' +
          "</td>" +
          "</tr>"
        );
      })
      .join("");

    els.empty.hidden = state.manuals.length > 0;
    els.count.textContent = "Показано: " + state.manuals.length;
  }

  async function loadManuals() {
    const params = new URLSearchParams();
    if (state.q) {
      params.set("q", state.q);
    }
    if (state.labId) {
      params.set("lab_id", state.labId);
    }
    const data = await api("/api/manuals?" + params.toString());
    state.manuals = data.items;
    renderManuals();
  }

  async function loadLabs() {
    const data = await api("/api/labs");
    state.labs = data.items;
    renderLabFilter();
    renderUploadLabs();
    if (state.selectedId) {
      updateSelected();
    }
  }

  function updateSelected() {
    const manual = selectedManual();
    if (!manual) {
      return;
    }

    const statusLabel = STATUS_LABELS[manual.status] || manual.status;
    els.title.textContent = manual.title;
    els.subtitle.textContent =
      manual.format.toUpperCase() +
      " · " +
      statusLabel +
      " · чанков: " +
      manual.chunk_count +
      " · " +
      formatSize(manual.size_bytes);

    els.labsRow.innerHTML =
      manual.labs.length === 0
        ? '<span class="muted">Не привязана ни к одной лабораторной.</span>'
        : manual.labs
            .map(function (lab) {
              return (
                '<span class="chip chip--removable">' +
                esc(labLabel(lab)) +
                '<button type="button" class="chip-remove" data-lab-id="' +
                lab.id +
                '" title="Открепить">×</button></span>'
              );
            })
            .join(" ");

    const attached = manual.labs.map(function (lab) {
      return lab.id;
    });
    const available = state.labs.filter(function (lab) {
      return attached.indexOf(lab.id) === -1;
    });

    els.attachLab.innerHTML =
      '<option value="">Выберите лабораторную</option>' +
      available
        .map(function (lab) {
          return '<option value="' + lab.id + '">' + esc(labLabel(lab)) + "</option>";
        })
        .join("");
    els.attachButton.disabled = available.length === 0;
  }

  async function loadChunks(manualId) {
    const data = await api(
      "/api/manuals/" + manualId + "/chunks?limit=50&offset=0"
    );

    els.chunks.innerHTML = data.items
      .map(function (chunk) {
        const meta = ['<span class="chip">#' + (chunk.chunk_index + 1) + "</span>"];
        if (chunk.page !== null) {
          meta.push('<span class="muted">стр. ' + chunk.page + "</span>");
        }
        if (chunk.section) {
          meta.push('<span class="muted">раздел: ' + esc(chunk.section) + "</span>");
        }
        if (chunk.heading) {
          meta.push('<span class="muted">заголовок: ' + esc(chunk.heading) + "</span>");
        }

        return (
          '<article class="chunk">' +
          '<div class="chunk-meta">' + meta.join("") + "</div>" +
          '<p class="chunk-text">' + esc(chunk.text) + "</p>" +
          "</article>"
        );
      })
      .join("");

    els.chunksEmpty.hidden = data.items.length > 0;
    if (data.total > data.items.length) {
      els.chunksNote.hidden = false;
      els.chunksNote.textContent =
        "Показаны первые " + data.items.length + " из " + data.total + " чанков.";
    } else {
      els.chunksNote.hidden = true;
    }
  }

  async function openManual(manualId) {
    const manual = state.manuals.find(function (item) {
      return item.id === manualId;
    });
    if (!manual) {
      return;
    }

    state.selectedId = manualId;
    els.panel.hidden = false;
    els.manualError.hidden = true;
    els.manualOk.hidden = true;
    updateSelected();

    if (manual.status === "failed" && manual.error) {
      els.manualError.hidden = false;
      els.manualError.textContent = "Обработка не удалась: " + manual.error;
    }

    await loadChunks(manualId);
    els.panel.scrollIntoView({ behavior: "smooth", block: "start" });
  }

  els.form.addEventListener("submit", async function (event) {
    event.preventDefault();
    const file = els.file.files[0];
    if (!file) {
      els.uploadError.hidden = false;
      els.uploadError.textContent = "Выберите файл";
      return;
    }

    const body = new FormData();
    body.append("file", file);
    body.append("title", els.form.elements.title.value);
    if (els.uploadLab.value) {
      body.append("lab_id", els.uploadLab.value);
    }
    if (els.uploadLocalOnly.checked) {
      body.append("local_only", "true");
    }

    try {
      const manual = await api("/api/manuals", { method: "POST", body: body });
      els.form.reset();
      state.q = "";
      state.labId = "";
      els.search.value = "";
      els.labFilter.value = "";
      els.uploadOk.hidden = true;
      els.uploadError.hidden = true;

      if (manual.status === "failed") {
        els.uploadError.hidden = false;
        els.uploadError.textContent =
          "Файл загружен, но обработка не удалась: " + (manual.error || "");
      } else {
        els.uploadOk.hidden = false;
        els.uploadOk.textContent =
          "Методичка обработана: чанков " + manual.chunk_count;
      }

      await loadManuals();
      await openManual(manual.id);
    } catch (error) {
      els.uploadOk.hidden = true;
      els.uploadError.hidden = false;
      els.uploadError.textContent = error.message;
    }
  });

  els.body.addEventListener("click", async function (event) {
    const button = event.target.closest("button[data-action]");
    if (!button) {
      return;
    }

    const id = Number(button.dataset.id);
    const manual = state.manuals.find(function (item) {
      return item.id === id;
    });
    if (!manual) {
      return;
    }

    if (button.dataset.action === "open") {
      openManual(id).catch(showPanelError);
      return;
    }

    if (button.dataset.action === "delete") {
      if (!window.confirm("Удалить методичку «" + manual.title + "»?")) {
        return;
      }
      try {
        await api("/api/manuals/" + id, { method: "DELETE" });
        if (state.selectedId === id) {
          state.selectedId = null;
          els.panel.hidden = true;
        }
        await loadManuals();
      } catch (error) {
        window.alert(error.message);
      }
    }
  });

  els.labsRow.addEventListener("click", async function (event) {
    const button = event.target.closest("button[data-lab-id]");
    if (!button || !state.selectedId) {
      return;
    }

    try {
      const manual = await api(
        "/api/manuals/" + state.selectedId + "/labs/" + button.dataset.labId,
        { method: "DELETE" }
      );
      replaceManual(manual);
      await loadManuals();
      updateSelected();
      els.manualOk.hidden = false;
      els.manualOk.textContent = "Лабораторная откреплена";
    } catch (error) {
      showPanelError(error);
    }
  });

  els.attachButton.addEventListener("click", async function () {
    const labId = els.attachLab.value;
    if (!labId || !state.selectedId) {
      return;
    }

    try {
      const manual = await api(
        "/api/manuals/" + state.selectedId + "/labs/" + labId,
        { method: "POST" }
      );
      replaceManual(manual);
      await loadManuals();
      updateSelected();
      els.manualOk.hidden = false;
      els.manualOk.textContent = "Лабораторная прикреплена";
    } catch (error) {
      showPanelError(error);
    }
  });

  function replaceManual(manual) {
    state.manuals = state.manuals.map(function (item) {
      return item.id === manual.id ? manual : item;
    });
  }

  function showPanelError(error) {
    els.panel.hidden = false;
    els.manualOk.hidden = true;
    els.manualError.hidden = false;
    els.manualError.textContent = error.message;
  }

  let searchTimer = null;
  els.search.addEventListener("input", function () {
    window.clearTimeout(searchTimer);
    searchTimer = window.setTimeout(function () {
      state.q = els.search.value.trim();
      loadManuals().catch(showPanelError);
    }, 250);
  });

  els.labFilter.addEventListener("change", function () {
    state.labId = els.labFilter.value;
    loadManuals().catch(showPanelError);
  });

  Promise.all([loadLabs(), loadManuals()]).catch(function (error) {
    els.count.textContent = "Ошибка загрузки: " + error.message;
  });
})();
