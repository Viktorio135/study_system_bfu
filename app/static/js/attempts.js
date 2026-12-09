(function () {
  "use strict";

  const STATUS_LABELS = {
    in_progress: "идёт",
    completed: "завершена",
    failed: "прервана",
  };

  const state = { attempts: [], selectedId: null };

  const els = {
    body: document.getElementById("attempts-body"),
    empty: document.getElementById("attempts-empty"),
    error: document.getElementById("attempts-error"),
    count: document.getElementById("attempts-count"),
    statsCards: document.getElementById("stats-cards"),
    labStatsBody: document.getElementById("lab-stats-body"),
    search: document.getElementById("attempt-search"),
    studentFilter: document.getElementById("filter-student"),
    groupFilter: document.getElementById("filter-group"),
    labFilter: document.getElementById("filter-lab"),
    statusFilter: document.getElementById("filter-status"),
    reviewFilter: document.getElementById("filter-review"),
    sortFilter: document.getElementById("filter-sort"),
    dynamicsPanel: document.getElementById("dynamics-panel"),
    dynamicsSubtitle: document.getElementById("dynamics-subtitle"),
    dynamicsChart: document.getElementById("dynamics-chart"),
    dynamicsEmpty: document.getElementById("dynamics-empty"),
    panel: document.getElementById("attempt-panel"),
    title: document.getElementById("attempt-title"),
    subtitle: document.getElementById("attempt-subtitle"),
    badges: document.getElementById("attempt-badges"),
    justification: document.getElementById("attempt-justification"),
    media: document.getElementById("attempt-media"),
    answers: document.getElementById("attempt-answers"),
    form: document.getElementById("correction-form"),
    grade: document.getElementById("correction-grade"),
    comment: document.getElementById("correction-comment"),
    correctionError: document.getElementById("correction-error"),
    correctionOk: document.getElementById("correction-ok"),
  };

  function audioUrl(attempt, format) {
    const version = attempt.datetime_end || attempt.datetime_start || "";
    return (
      "/api/attempts/" +
      attempt.id +
      "/audio?format=" +
      format +
      "&v=" +
      encodeURIComponent(version)
    );
  }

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
          .join("; ") || "Проверьте данные"
      );
    }
    return "Ошибка запроса (" + status + ")";
  }

  async function api(url, options) {
    const response = await fetch(
      url,
      Object.assign({ cache: "no-store" }, options || {})
    );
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

  function formatDate(value) {
    if (!value) {
      return "—";
    }
    return new Date(value).toLocaleString();
  }

  function renderAttempts() {
    els.body.innerHTML = state.attempts
      .map(function (attempt) {
        const grade =
          attempt.final_grade !== null ? String(attempt.final_grade) : "—";
        const badges = [];
        if (attempt.needs_review) {
          badges.push('<span class="status-chip status-chip--pending">проверить</span>');
        }
        if (attempt.manually_corrected) {
          badges.push('<span class="status-chip status-chip--ok">вручную</span>');
        }

        return (
          "<tr>" +
          "<td>" + esc(attempt.student_name) + "</td>" +
          "<td><span class=\"chip\">" + esc(attempt.group_name) + "</span></td>" +
          "<td>№" + attempt.lab_number + " · " + esc(attempt.lab_title) + "</td>" +
          "<td>" + attempt.attempt_number + "</td>" +
          "<td>" + esc(formatDate(attempt.datetime_start)) + "</td>" +
          "<td><strong>" + grade + "</strong></td>" +
          "<td>" +
          '<span class="status-chip">' +
          (STATUS_LABELS[attempt.status] || attempt.status) +
          "</span> " +
          badges.join(" ") +
          "</td>" +
          '<td class="cell-actions">' +
          '<button class="link-button" type="button" data-id="' +
          attempt.id +
          '">Открыть</button>' +
          "</td>" +
          "</tr>"
        );
      })
      .join("");

    els.empty.hidden = state.attempts.length > 0;
  }

  async function loadAttempts() {
    const params = new URLSearchParams({
      limit: "200",
      sort: els.sortFilter.value,
    });
    const q = els.search.value.trim();
    if (q) {
      params.set("q", q);
    }
    if (els.studentFilter.value) {
      params.set("student_id", els.studentFilter.value);
    }
    if (els.groupFilter.value) {
      params.set("group", els.groupFilter.value);
    }
    if (els.labFilter.value) {
      params.set("lab_id", els.labFilter.value);
    }
    if (els.statusFilter.value) {
      params.set("status", els.statusFilter.value);
    }
    if (els.reviewFilter.checked) {
      params.set("needs_review", "true");
    }

    const data = await api("/api/attempts?" + params.toString());
    state.attempts = data.items;
    els.count.textContent =
      "Показано: " + data.items.length + " из " + data.total;
    els.error.hidden = true;
    renderAttempts();
  }

  async function loadStats() {
    const data = await api("/api/attempts/stats");

    els.statsCards.innerHTML = [
      ["Всего попыток", data.total_attempts],
      ["Завершено", data.completed],
      ["Требуют проверки", data.needs_review],
    ]
      .map(function (entry) {
        return (
          '<article class="stat-card"><span class="muted">' +
          entry[0] +
          "</span><strong>" +
          entry[1] +
          "</strong></article>"
        );
      })
      .join("");

    els.labStatsBody.innerHTML = data.labs
      .map(function (lab) {
        return (
          "<tr>" +
          "<td>№" + lab.lab_number + " · " + esc(lab.lab_title) + "</td>" +
          "<td>" + lab.attempts + "</td>" +
          "<td>" + lab.completed + "</td>" +
          "<td>" + (lab.average_grade !== null ? lab.average_grade : "—") + "</td>" +
          "<td>" +
          (lab.last_attempt_at ? esc(formatDate(lab.last_attempt_at)) : "—") +
          "</td>" +
          "</tr>"
        );
      })
      .join("");
  }

  async function loadDynamics() {
    const studentId = els.studentFilter.value;
    if (!studentId) {
      els.dynamicsPanel.hidden = true;
      return;
    }

    const params = new URLSearchParams({ student_id: studentId });
    if (els.labFilter.value) {
      params.set("lab_id", els.labFilter.value);
    }

    const data = await api("/api/attempts/dynamics?" + params.toString());
    const studentLabel =
      els.studentFilter.selectedOptions[0].textContent || "Студент";
    const labLabel =
      els.labFilter.value && els.labFilter.selectedOptions[0]
        ? els.labFilter.selectedOptions[0].textContent
        : "все лабораторные";

    els.dynamicsPanel.hidden = false;
    els.dynamicsSubtitle.textContent = studentLabel + " · " + labLabel;

    if (data.points.length === 0) {
      els.dynamicsChart.innerHTML = "";
      els.dynamicsEmpty.hidden = false;
      return;
    }

    els.dynamicsEmpty.hidden = true;
    els.dynamicsChart.innerHTML = data.points
      .map(function (point) {
        const height = 24 + ((point.final_grade - 2) / 3) * 100;
        const date = new Date(point.datetime_start).toLocaleDateString();
        return (
          '<div class="dynamics-item">' +
          '<div class="dynamics-bar' +
          (point.manually_corrected ? " dynamics-bar--manual" : "") +
          '" style="height:' + height + 'px"><span>' +
          point.final_grade +
          "</span></div>" +
          "<small>#" + point.attempt_number + "</small>" +
          '<small class="muted">' + esc(date) + "</small>" +
          "</div>"
        );
      })
      .join("");
  }

  async function loadFilters() {
    const [students, groups, labs] = await Promise.all([
      api("/api/students?limit=500"),
      api("/api/students/groups"),
      api("/api/labs"),
    ]);

    els.studentFilter.innerHTML =
      '<option value="">Все студенты</option>' +
      students.items
        .map(function (student) {
          return (
            '<option value="' +
            student.id +
            '">' +
            esc(student.full_name) +
            " · " +
            esc(student.group_name) +
            "</option>"
          );
        })
        .join("");

    els.groupFilter.innerHTML =
      '<option value="">Все группы</option>' +
      groups.items
        .map(function (group) {
          return '<option value="' + esc(group) + '">' + esc(group) + "</option>";
        })
        .join("");

    els.labFilter.innerHTML =
      '<option value="">Все лабораторные</option>' +
      labs.items
        .map(function (lab) {
          return (
            '<option value="' +
            lab.id +
            '">№' +
            lab.number +
            " · " +
            esc(lab.title) +
            "</option>"
          );
        })
        .join("");
  }

  function renderDetail(attempt) {
    state.selectedId = attempt.id;
    els.panel.hidden = false;

    els.title.textContent =
      attempt.student_name +
      " · лабораторная №" +
      attempt.lab_number +
      " · попытка " +
      attempt.attempt_number;

    els.subtitle.textContent =
      attempt.group_name +
      " · " +
      (STATUS_LABELS[attempt.status] || attempt.status) +
      " · начало: " +
      formatDate(attempt.datetime_start) +
      (attempt.datetime_end ? " · конец: " + formatDate(attempt.datetime_end) : "");

    const badges = [];
    if (attempt.final_grade !== null) {
      badges.push('<span class="chip">Оценка ' + attempt.final_grade + "</span>");
    }
    if (attempt.needs_review) {
      badges.push('<span class="status-chip status-chip--pending">требует проверки</span>');
    }
    if (attempt.manually_corrected) {
      badges.push('<span class="status-chip status-chip--ok">изменено вручную</span>');
    }
    els.badges.innerHTML = badges.join(" ");

    els.justification.textContent = attempt.justification || "Обоснование отсутствует.";

    const media = [];
    const links = [];

    if (attempt.has_audio) {
      media.push(
        '<audio controls preload="none" src="' +
          audioUrl(attempt, "wav") +
          '"></audio>'
      );
      links.push(
        '<a class="link-button" href="' +
          audioUrl(attempt, "wav") +
          '">Скачать WAV</a>'
      );
    }
    if (attempt.has_audio_webm) {
      links.push(
        '<a class="link-button" href="' +
          audioUrl(attempt, "webm") +
          '">Скачать WebM</a>'
      );
    }
    if (attempt.has_protocol) {
      links.push(
        '<a class="link-button" href="/api/attempts/' +
          attempt.id +
          '/protocol?format=txt">Протокол TXT</a>'
      );
    }
    if (attempt.has_protocol_pdf) {
      links.push(
        '<a class="link-button" href="/api/attempts/' +
          attempt.id +
          '/protocol?format=pdf">Протокол PDF</a>'
      );
    }

    els.media.innerHTML =
      media.join("") +
      (links.length ? '<div class="media-links">' + links.join(" ") + "</div>" : "");

    els.answers.innerHTML = attempt.answers
      .map(function (answer, index) {
        const meta = [
          '<span class="chip">#' + (index + 1) + "</span>",
          answer.is_followup ? "Уточнение" : "Основной ответ",
          answer.intermediate_grade !== null
            ? "оценка " + answer.intermediate_grade
            : "без оценки",
        ];
        if (answer.needs_review) {
          meta.push("требует проверки");
        }

        const feedback = answer.feedback
          ? '<p class="muted">Комментарий: ' + esc(answer.feedback) + "</p>"
          : "";
        const missing = answer.missing_points.length
          ? '<p class="muted">Пробелы: ' + esc(answer.missing_points.join(", ")) + "</p>"
          : "";

        return (
          '<article class="answer-review">' +
          '<div class="review-meta">' + meta.join(" · ") + "</div>" +
          '<p class="review-question">' + esc(answer.question_text) + "</p>" +
          '<p class="muted">Ответ: ' +
          esc(answer.recognized_text || "—") +
          "</p>" +
          feedback +
          missing +
          "</article>"
        );
      })
      .join("");

    const canCorrect = attempt.status === "completed";
    els.form.hidden = !canCorrect;
    if (canCorrect) {
      els.grade.value = String(attempt.final_grade || 3);
      els.comment.value = "";
    }
    els.correctionError.hidden = true;
    els.correctionOk.hidden = true;
  }

  async function openAttempt(attemptId) {
    const attempt = await api("/api/attempts/" + attemptId);
    renderDetail(attempt);
    els.panel.scrollIntoView({ behavior: "smooth", block: "start" });
  }

  els.body.addEventListener("click", function (event) {
    const button = event.target.closest("button[data-id]");
    if (!button) {
      return;
    }
    openAttempt(button.dataset.id).catch(function (error) {
      els.error.hidden = false;
      els.error.textContent = error.message;
    });
  });

  els.form.addEventListener("submit", async function (event) {
    event.preventDefault();
    if (!state.selectedId) {
      return;
    }

    els.correctionError.hidden = true;
    els.correctionOk.hidden = true;

    try {
      const attempt = await api(
        "/api/attempts/" + state.selectedId + "/grade",
        {
          method: "PATCH",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            final_grade: Number(els.grade.value),
            justification: els.comment.value.trim() || null,
          }),
        }
      );
      renderDetail(attempt);
      els.correctionOk.hidden = false;
      els.correctionOk.textContent = "Оценка сохранена и отмечена как изменённая вручную.";
      await loadAttempts();
      await loadStats();
      await loadDynamics();
    } catch (error) {
      els.correctionError.hidden = false;
      els.correctionError.textContent = error.message;
    }
  });

  function showError(error) {
    els.error.hidden = false;
    els.error.textContent = "Ошибка загрузки: " + error.message;
  }

  let searchTimer = null;
  els.search.addEventListener("input", function () {
    window.clearTimeout(searchTimer);
    searchTimer = window.setTimeout(function () {
      loadAttempts().catch(showError);
    }, 250);
  });

  [
    els.studentFilter,
    els.groupFilter,
    els.labFilter,
    els.statusFilter,
    els.reviewFilter,
    els.sortFilter,
  ].forEach(function (element) {
    element.addEventListener("change", function () {
      loadAttempts().catch(showError);
      loadDynamics().catch(showError);
    });
  });

  (async function init() {
    try {
      await loadFilters();
      await Promise.all([loadAttempts(), loadStats(), loadDynamics()]);
    } catch (error) {
      showError(error);
    }
  })();
})();
