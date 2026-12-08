(function () {
  "use strict";

  const FIELDS = [
    "asr_provider",
    "asr_model",
    "asr_device",
    "asr_compute_type",
    "asr_language",
    "asr_mock_text",
    "llm_provider",
    "llm_model",
    "llm_base_url",
    "llm_timeout",
    "llm_temperature",
    "llm_max_retries",
    "llm_auto_pull",
    "llm_auto_start",
    "llm_auto_install",
    "allow_external_llm",
    "prompt_version",
    "embedding_provider",
    "embedding_model",
    "embedding_dim",
    "tts_provider",
    "piper_binary",
    "piper_model_path",
    "ffmpeg_binary",
    "ssl_cert_file",
  ];

  const NUMERIC_FIELDS = new Set([
    "llm_timeout",
    "llm_temperature",
    "llm_max_retries",
    "embedding_dim",
  ]);

  const READ_ONLY_LABELS = {
    app_name: "Приложение",
    version: "Версия",
    host: "Адрес",
    port: "Порт",
    base_dir: "Каталог проекта",
    storage_dir: "Хранилище",
    database_path: "База данных",
    log_level: "Уровень логов",
    open_browser: "Открывать браузер",
    llm_api_key_configured: "API-ключ LLM",
    overrides_file: "Файл настроек",
  };

  const els = {
    form: document.getElementById("settings-form"),
    info: document.getElementById("settings-info"),
    statusList: document.getElementById("status-list"),
    bootstrapStatus: document.getElementById("bootstrap-status"),
    versions: document.getElementById("versions-line"),
    error: document.getElementById("settings-error"),
    ok: document.getElementById("settings-ok"),
    check: document.getElementById("check-status"),
    reset: document.getElementById("reset-settings"),
  };

  function esc(value) {
    return String(value)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function errorMessage(payload, status) {
    if (payload && typeof payload.detail === "string") {
      return payload.detail;
    }
    if (payload && Array.isArray(payload.detail)) {
      return (
        payload.detail
          .map(function (item) {
            return item && item.msg ? item.msg : "";
          })
          .filter(Boolean)
          .join("; ") || "Проверьте настройки"
      );
    }
    return "Ошибка запроса (" + status + ")";
  }

  async function api(url, options) {
    const response = await fetch(url, options || {});
    const payload = await response.json().catch(function () {
      return null;
    });
    if (!response.ok) {
      throw new Error(errorMessage(payload, response.status));
    }
    return payload;
  }

  function fillForm(values) {
    FIELDS.forEach(function (field) {
      const element = document.getElementById(field);
      if (!element) {
        return;
      }
      if (element.type === "checkbox") {
        element.checked = Boolean(values[field]);
      } else {
        element.value = values[field] === null ? "" : values[field];
      }
    });
  }

  function collectForm() {
    const data = {};
    FIELDS.forEach(function (field) {
      const element = document.getElementById(field);
      if (!element) {
        return;
      }
      if (element.type === "checkbox") {
        data[field] = element.checked;
      } else if (NUMERIC_FIELDS.has(field)) {
        data[field] = Number(element.value);
      } else {
        data[field] = element.value;
      }
    });
    return data;
  }

  function renderInfo(info) {
    els.info.innerHTML = Object.keys(READ_ONLY_LABELS)
      .filter(function (key) {
        return key in info;
      })
      .map(function (key) {
        let value = info[key];
        if (typeof value === "boolean") {
          value = value ? "да" : "нет";
        }
        return (
          '<div class="info-item"><span class="muted">' +
          esc(READ_ONLY_LABELS[key]) +
          "</span><strong>" +
          esc(value) +
          "</strong></div>"
        );
      })
      .join("");
  }

  function renderStatus(data) {
    els.statusList.innerHTML = data.components
      .map(function (component) {
        const stateClass =
          component.available === true
            ? "status-chip--ok"
            : component.available === false
              ? "status-chip--fail"
              : "status-chip--pending";
        const stateLabel =
          component.available === true
            ? "доступно"
            : component.available === false
              ? "недоступно"
              : "неизвестно";
        return (
          '<div class="status-row">' +
          '<span class="status-name">' + esc(component.name) + "</span>" +
          '<span class="status-chip ' + stateClass + '">' + stateLabel + "</span>" +
          '<span class="muted">' + esc(component.detail) + "</span>" +
          "</div>"
        );
      })
      .join("");

    const versions = data.versions || {};
    els.versions.textContent = Object.keys(versions)
      .filter(function (key) {
        return versions[key];
      })
      .map(function (key) {
        return key + " " + versions[key];
      })
      .join(" · ");

    renderBootstrap(data.ollama_bootstrap);
  }

  const BOOTSTRAP_LABELS = {
    checking: "проверка Ollama",
    starting: "запуск Ollama",
    installing: "установка Ollama",
    pulling: "скачивание модели",
    ready: "модель готова",
    error: "ошибка загрузки модели",
    idle: "ожидание",
  };

  function renderBootstrap(bootstrap) {
    if (!bootstrap || !bootstrap.enabled || bootstrap.status === "disabled") {
      els.bootstrapStatus.hidden = true;
      clearStatusPoll();
      return;
    }

    let text =
      "Ollama: " +
      (BOOTSTRAP_LABELS[bootstrap.status] || bootstrap.status) +
      " · " +
      bootstrap.detail;

    if (bootstrap.total > 0) {
      text +=
        " · " +
        Math.round((bootstrap.downloaded / bootstrap.total) * 100) +
        "%";
    }

    els.bootstrapStatus.hidden = false;
    els.bootstrapStatus.textContent = text;
    els.bootstrapStatus.dataset.state = bootstrap.status;

    if (["checking", "starting", "pulling"].includes(bootstrap.status)) {
      scheduleStatusPoll();
    } else {
      clearStatusPoll();
    }
  }

  let statusTimer = null;

  function scheduleStatusPoll() {
    if (statusTimer) {
      return;
    }
    statusTimer = window.setTimeout(function () {
      statusTimer = null;
      loadStatus().catch(function () {});
    }, 3000);
  }

  function clearStatusPoll() {
    if (statusTimer) {
      window.clearTimeout(statusTimer);
      statusTimer = null;
    }
  }

  async function loadSettings() {
    const data = await api("/api/settings");
    fillForm(data.settings);
    renderInfo(data.read_only);
  }

  async function loadStatus() {
    const data = await api("/api/settings/status");
    renderStatus(data);
  }

  els.form.addEventListener("submit", async function (event) {
    event.preventDefault();
    els.error.hidden = true;
    els.ok.hidden = true;

    try {
      const data = await api("/api/settings", {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(collectForm()),
      });
      fillForm(data.settings);
      renderInfo(data.read_only);
      els.ok.hidden = false;
      els.ok.textContent = "Настройки сохранены и применены к новым запросам.";
      await loadStatus();
    } catch (error) {
      els.error.hidden = false;
      els.error.textContent = error.message;
    }
  });

  els.reset.addEventListener("click", async function () {
    if (!window.confirm("Сбросить все переопределения и вернуть значения из .env?")) {
      return;
    }

    els.error.hidden = true;
    els.ok.hidden = true;

    try {
      const data = await api("/api/settings/reset", { method: "POST" });
      fillForm(data.settings);
      renderInfo(data.read_only);
      els.ok.hidden = false;
      els.ok.textContent = "Настройки сброшены.";
      await loadStatus();
    } catch (error) {
      els.error.hidden = false;
      els.error.textContent = error.message;
    }
  });

  els.check.addEventListener("click", function () {
    loadStatus().catch(function (error) {
      els.error.hidden = false;
      els.error.textContent = error.message;
    });
  });

  (async function init() {
    try {
      await loadSettings();
      await loadStatus();
    } catch (error) {
      els.error.hidden = false;
      els.error.textContent = "Ошибка загрузки: " + error.message;
    }
  })();
})();
