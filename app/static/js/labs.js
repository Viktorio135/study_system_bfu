(function () {
  "use strict";

  const state = { labs: [], questions: [], selectedLabId: null, editingQuestionId: null };

  const els = {
    labsBody: document.getElementById("labs-body"),
    labsEmpty: document.getElementById("labs-empty"),
    labsError: document.getElementById("labs-error"),
    panel: document.getElementById("lab-form-panel"),
    form: document.getElementById("lab-form"),
    formTitle: document.getElementById("lab-form-title"),
    formError: document.getElementById("lab-form-error"),
    labId: document.getElementById("lab-id"),
    questionsPanel: document.getElementById("questions-panel"),
    questionsTitle: document.getElementById("questions-title"),
    questionsSubtitle: document.getElementById("questions-subtitle"),
    questionsBody: document.getElementById("questions-body"),
    questionsEmpty: document.getElementById("questions-empty"),
    questionsError: document.getElementById("questions-error"),
    questionsOk: document.getElementById("questions-ok"),
    questionForm: document.getElementById("question-form"),
    questionSubmit: document.getElementById("question-submit"),
    questionCancel: document.getElementById("question-cancel"),
    questionsFile: document.getElementById("questions-file"),
    preprocessButton: document.getElementById("preprocess-button"),
    preprocessForce: document.getElementById("preprocess-force"),
    preprocessStatus: document.getElementById("preprocess-status"),
    ragPanel: document.getElementById("rag-panel"),
    ragStatus: document.getElementById("rag-status"),
    ragRebuild: document.getElementById("rag-rebuild"),
    ragError: document.getElementById("rag-error"),
    ragForm: document.getElementById("rag-form"),
    ragQuery: document.getElementById("rag-query"),
    ragResults: document.getElementById("rag-results"),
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

  function selectedLab() {
    return state.labs.find(function (lab) {
      return lab.id === state.selectedLabId;
    });
  }

  function updateSubtitle() {
    const lab = selectedLab();
    if (!lab) {
      return;
    }
    els.questionsTitle.textContent = "Вопросы · Лабораторная №" + lab.number;
    els.questionsSubtitle.textContent =
      lab.title +
      " · основных вопросов: " +
      lab.main_questions_count +
      " · уточнений на вопрос: " +
      lab.max_followups +
      " · вопросов в списке: " +
      lab.question_count;
  }

  function renderLabs() {
    els.labsBody.innerHTML = state.labs
      .map(function (lab) {
        return (
          "<tr>" +
          "<td>" + lab.number + "</td>" +
          "<td>" + esc(lab.title) + "</td>" +
          "<td>" + lab.main_questions_count + "</td>" +
          "<td>" + lab.max_followups + "</td>" +
          "<td>" + lab.question_count + "</td>" +
          '<td class="cell-actions">' +
          '<button class="link-button" type="button" data-action="questions" data-id="' +
          lab.id +
          '">Вопросы</button>' +
          '<button class="link-button" type="button" data-action="edit" data-id="' +
          lab.id +
          '">Изменить</button>' +
          '<button class="link-button link-button--danger" type="button" data-action="delete" data-id="' +
          lab.id +
          '">Удалить</button>' +
          "</td>" +
          "</tr>"
        );
      })
      .join("");

    els.labsEmpty.hidden = state.labs.length > 0;
  }

  async function loadLabs() {
    const data = await api("/api/labs");
    state.labs = data.items;
    els.labsError.hidden = true;
    renderLabs();
  }

  function renderQuestions() {
    els.questionsBody.innerHTML = state.questions
      .map(function (question) {
        const reference = question.reference_answer
          ? '<div class="muted">Эталон: ' + esc(question.reference_answer) + "</div>"
          : "";
        const keywords =
          question.criteria && Array.isArray(question.criteria.keywords)
            ? question.criteria.keywords
            : [];
        const criteria = keywords.length
          ? '<div class="muted">Ключевые слова: ' + esc(keywords.join(", ")) + "</div>"
          : "";
        const source = question.source === "teacher" ? "Преподаватель" : "ИИ";
        return (
          "<tr>" +
          '<td class="question-text"><div>' +
          esc(question.text) +
          "</div>" +
          reference +
          criteria +
          "</td>" +
          '<td><span class="chip">' + source + "</span></td>" +
          '<td class="cell-actions">' +
          '<button class="link-button" type="button" data-action="edit-question" data-id="' +
          question.id +
          '">Изменить</button>' +
          '<button class="link-button link-button--danger" type="button" data-action="delete-question" data-id="' +
          question.id +
          '">Удалить</button>' +
          "</td>" +
          "</tr>"
        );
      })
      .join("");

    els.questionsEmpty.hidden = state.questions.length > 0;
  }

  async function loadQuestions() {
    if (!state.selectedLabId) {
      return;
    }
    const data = await api("/api/labs/" + state.selectedLabId + "/questions");
    state.questions = data.items;
    renderQuestions();
  }

  async function openQuestions(labId) {
    const lab = state.labs.find(function (item) {
      return item.id === labId;
    });
    if (!lab) {
      return;
    }

    state.selectedLabId = labId;
    els.questionsPanel.hidden = false;
    els.ragPanel.hidden = false;
    els.questionsError.hidden = true;
    els.questionsOk.hidden = true;
    els.preprocessStatus.textContent = "";
    els.preprocessForce.checked = false;
    resetQuestionForm();
    clearRag();
    updateSubtitle();
    await loadQuestions();
    await loadRagStatus();
    els.questionsPanel.scrollIntoView({ behavior: "smooth", block: "start" });
  }

  function openLabForm(lab) {
    els.form.reset();
    els.formError.hidden = true;
    els.panel.hidden = false;
    els.labId.value = lab ? String(lab.id) : "";
    els.formTitle.textContent = lab
      ? "Редактирование лабораторной работы"
      : "Новая лабораторная работа";

    if (lab) {
      els.form.elements.number.value = lab.number;
      els.form.elements.title.value = lab.title;
      els.form.elements.main_questions_count.value = lab.main_questions_count;
      els.form.elements.max_followups.value = lab.max_followups;
    }

    els.panel.scrollIntoView({ behavior: "smooth", block: "nearest" });
    els.form.elements.number.focus();
  }

  function closeLabForm() {
    els.panel.hidden = true;
    els.formError.hidden = true;
  }

  els.form.addEventListener("submit", async function (event) {
    event.preventDefault();
    const id = els.labId.value;
    const payload = {
      number: Number(els.form.elements.number.value),
      title: els.form.elements.title.value,
      main_questions_count: Number(els.form.elements.main_questions_count.value),
      max_followups: Number(els.form.elements.max_followups.value),
    };

    try {
      await api(id ? "/api/labs/" + id : "/api/labs", {
        method: id ? "PATCH" : "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      closeLabForm();
      await loadLabs();
      updateSubtitle();
    } catch (error) {
      els.formError.hidden = false;
      els.formError.textContent = error.message;
    }
  });

  document.getElementById("add-lab").addEventListener("click", function () {
    openLabForm(null);
  });

  document.getElementById("cancel-lab-form").addEventListener("click", closeLabForm);

  els.labsBody.addEventListener("click", async function (event) {
    const button = event.target.closest("button[data-action]");
    if (!button) {
      return;
    }

    const id = Number(button.dataset.id);
    const lab = state.labs.find(function (item) {
      return item.id === id;
    });
    if (!lab) {
      return;
    }

    if (button.dataset.action === "questions") {
      openQuestions(id).catch(showQuestionsError);
      return;
    }

    if (button.dataset.action === "edit") {
      openLabForm(lab);
      return;
    }

    if (button.dataset.action === "delete") {
      if (!window.confirm("Удалить лабораторную работу №" + lab.number + " «" + lab.title + "»?")) {
        return;
      }
      try {
        await api("/api/labs/" + id, { method: "DELETE" });
        if (state.selectedLabId === id) {
          state.selectedLabId = null;
          els.questionsPanel.hidden = true;
          els.ragPanel.hidden = true;
        }
        await loadLabs();
      } catch (error) {
        window.alert(error.message);
      }
    }
  });

  function resetQuestionForm() {
    state.editingQuestionId = null;
    els.questionForm.reset();
    els.questionSubmit.textContent = "Добавить вопрос";
    els.questionCancel.hidden = true;
  }

  function openQuestionEdit(question) {
    state.editingQuestionId = question.id;
    els.questionForm.elements.text.value = question.text;
    els.questionForm.elements.reference_answer.value = question.reference_answer || "";

    const keywords =
      question.criteria && Array.isArray(question.criteria.keywords)
        ? question.criteria.keywords
        : [];
    els.questionForm.elements.criteria_keywords.value = keywords.join(", ");

    els.questionSubmit.textContent = "Сохранить вопрос";
    els.questionCancel.hidden = false;
    els.questionsError.hidden = true;
    els.questionsOk.hidden = true;
    els.questionForm.scrollIntoView({ behavior: "smooth", block: "nearest" });
    els.questionForm.elements.text.focus();
  }

  els.questionForm.addEventListener("submit", async function (event) {
    event.preventDefault();
    if (!state.selectedLabId) {
      return;
    }

    const text = els.questionForm.elements.text.value;
    const reference = els.questionForm.elements.reference_answer.value;
    const keywords = els.questionForm.elements.criteria_keywords.value
      .split(",")
      .map(function (item) {
        return item.trim();
      })
      .filter(Boolean);

    const payload = {
      text: text,
      reference_answer: reference.trim() ? reference : null,
    };

    if (state.editingQuestionId) {
      const original = state.questions.find(function (item) {
        return item.id === state.editingQuestionId;
      });
      payload.criteria = Object.assign({}, (original && original.criteria) || {}, {
        keywords: keywords,
      });
    } else if (keywords.length) {
      payload.criteria = { keywords: keywords };
    }

    try {
      if (state.editingQuestionId) {
        await api("/api/questions/" + state.editingQuestionId, {
          method: "PATCH",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(payload),
        });
      } else {
        await api("/api/labs/" + state.selectedLabId + "/questions", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(payload),
        });
      }

      resetQuestionForm();
      els.questionsError.hidden = true;
      els.questionsOk.hidden = true;
      await loadLabs();
      await loadQuestions();
      updateSubtitle();
    } catch (error) {
      els.questionsError.hidden = false;
      els.questionsError.textContent = error.message;
    }
  });

  els.questionCancel.addEventListener("click", resetQuestionForm);

  els.questionsBody.addEventListener("click", async function (event) {
    const button = event.target.closest("button[data-action]");
    if (!button) {
      return;
    }

    const id = Number(button.dataset.id);

    if (button.dataset.action === "edit-question") {
      const question = state.questions.find(function (item) {
        return item.id === id;
      });
      if (question) {
        openQuestionEdit(question);
      }
      return;
    }

    if (button.dataset.action !== "delete-question") {
      return;
    }

    if (!window.confirm("Удалить вопрос из списка?")) {
      return;
    }

    try {
      await api("/api/questions/" + id, { method: "DELETE" });
      if (state.editingQuestionId === id) {
        resetQuestionForm();
      }
      await loadLabs();
      await loadQuestions();
      updateSubtitle();
    } catch (error) {
      els.questionsError.hidden = false;
      els.questionsError.textContent = error.message;
    }
  });

  els.questionsFile.addEventListener("change", async function () {
    const file = els.questionsFile.files[0];
    if (!file || !state.selectedLabId) {
      return;
    }

    const body = new FormData();
    body.append("file", file);

    try {
      const result = await api(
        "/api/labs/" + state.selectedLabId + "/questions/import",
        { method: "POST", body: body }
      );
      els.questionsError.hidden = true;
      els.questionsOk.hidden = false;
      els.questionsOk.textContent =
        "Импортировано: " +
        result.imported +
        " · Пропущено дубликатов: " +
        result.skipped +
        " · Всего строк: " +
        result.total;
      await loadLabs();
      await loadQuestions();
      updateSubtitle();
    } catch (error) {
      els.questionsOk.hidden = true;
      els.questionsError.hidden = false;
      els.questionsError.textContent = error.message;
    } finally {
      els.questionsFile.value = "";
    }
  });

  els.preprocessButton.addEventListener("click", async function () {
    if (!state.selectedLabId) {
      return;
    }

    els.preprocessButton.disabled = true;
    els.preprocessStatus.textContent = "Генерация вопросов…";
    els.questionsError.hidden = true;
    els.questionsOk.hidden = true;

    try {
      const force = els.preprocessForce.checked;
      const result = await api(
        "/api/labs/" +
          state.selectedLabId +
          "/preprocess?force=" +
          (force ? "true" : "false"),
        { method: "POST" }
      );

      if (result.warning) {
        els.questionsError.hidden = false;
        els.questionsError.textContent = result.warning;
      } else if (result.generated > 0) {
        els.questionsOk.hidden = false;
        els.questionsOk.textContent =
          "Сгенерировано: " +
          result.generated +
          " · всего вопросов: " +
          result.total_questions +
          " · провайдер: " +
          result.provider;
        if (result.provider === "mock") {
          els.questionsOk.textContent +=
            ". Mock-провайдер строит шаблонные вопросы по терминам; " +
            "для осмысленной генерации включите Ollama в настройках.";
        }
      } else {
        els.questionsOk.hidden = false;
        els.questionsOk.textContent =
          "Вопросов уже достаточно: " + result.total_questions;
      }

      await loadLabs();
      await loadQuestions();
      updateSubtitle();
    } catch (error) {
      els.questionsError.hidden = false;
      els.questionsError.textContent = error.message;
    } finally {
      els.preprocessStatus.textContent = "";
      els.preprocessButton.disabled = false;
    }
  });

  function showQuestionsError(error) {
    els.questionsPanel.hidden = false;
    els.questionsError.hidden = false;
    els.questionsError.textContent = error.message;
  }

  function clearRag() {
    els.ragQuery.value = "";
    els.ragResults.innerHTML = "";
    els.ragError.hidden = true;
    els.ragStatus.textContent = "";
  }

  function renderRagStatus(info) {
    if (!info.exists) {
      els.ragStatus.textContent =
        info.actual_chunk_count === 0
          ? "Нет чанков для индексации — загрузите и привяжите методички к лабораторной."
          : "Индекс не построен. Доступно чанков: " + info.actual_chunk_count + ".";
      return;
    }

    if (info.stale) {
      els.ragStatus.textContent =
        "Индекс устарел: в индексе " +
        info.chunk_count +
        " чанков, сейчас " +
        info.actual_chunk_count +
        ". Перестройте индекс.";
      return;
    }

    const built = info.built_at ? " · " + new Date(info.built_at).toLocaleString() : "";
    els.ragStatus.textContent =
      "Индекс готов: чанков " +
      info.chunk_count +
      " · " +
      info.provider +
      " · dim " +
      info.dim +
      built;
  }

  async function loadRagStatus() {
    if (!state.selectedLabId) {
      return;
    }
    const info = await api("/api/labs/" + state.selectedLabId + "/index");
    renderRagStatus(info);
  }

  function renderRagResults(results) {
    if (results.length === 0) {
      els.ragResults.innerHTML = '<p class="empty">Ничего не найдено.</p>';
      return;
    }

    els.ragResults.innerHTML = results
      .map(function (result) {
        const meta = [
          '<span class="chip">score ' + result.score.toFixed(3) + "</span>",
          '<span class="muted">' + esc(result.manual_title) + "</span>",
        ];
        if (result.page !== null) {
          meta.push('<span class="muted">стр. ' + result.page + "</span>");
        }
        if (result.section) {
          meta.push('<span class="muted">раздел: ' + esc(result.section) + "</span>");
        }
        if (result.heading) {
          meta.push('<span class="muted">заголовок: ' + esc(result.heading) + "</span>");
        }

        return (
          '<article class="chunk">' +
          '<div class="chunk-meta">' + meta.join("") + "</div>" +
          '<p class="chunk-text">' + esc(result.text) + "</p>" +
          "</article>"
        );
      })
      .join("");
  }

  function showRagError(error) {
    els.ragError.hidden = false;
    els.ragError.textContent = error.message;
  }

  els.ragRebuild.addEventListener("click", async function () {
    if (!state.selectedLabId) {
      return;
    }
    els.ragError.hidden = true;

    try {
      const info = await api("/api/labs/" + state.selectedLabId + "/index", {
        method: "POST",
      });
      renderRagStatus(info);
      if (!info.exists) {
        showRagError(
          new Error("Нет чанков для индексации: привяжите методички к лабораторной.")
        );
      }
    } catch (error) {
      showRagError(error);
    }
  });

  els.ragForm.addEventListener("submit", async function (event) {
    event.preventDefault();
    const query = els.ragQuery.value.trim();
    if (!query || !state.selectedLabId) {
      return;
    }

    els.ragError.hidden = true;

    try {
      const data = await api(
        "/api/labs/" +
          state.selectedLabId +
          "/search?q=" +
          encodeURIComponent(query) +
          "&k=5"
      );
      renderRagResults(data.results);
    } catch (error) {
      showRagError(error);
    }
  });

  loadLabs().catch(function (error) {
    els.labsError.hidden = false;
    els.labsError.textContent = "Ошибка загрузки: " + error.message;
  });
})();
