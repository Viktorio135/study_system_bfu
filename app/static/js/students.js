(function () {
  "use strict";

  const state = { q: "", group: "", items: [], total: 0 };

  const els = {
    body: document.getElementById("students-body"),
    empty: document.getElementById("students-empty"),
    count: document.getElementById("students-count"),
    search: document.getElementById("search"),
    groupFilter: document.getElementById("group-filter"),
    panel: document.getElementById("form-panel"),
    form: document.getElementById("student-form"),
    formTitle: document.getElementById("form-title"),
    formError: document.getElementById("form-error"),
    studentId: document.getElementById("student-id"),
    importFile: document.getElementById("import-file"),
    report: document.getElementById("import-report"),
    reportSummary: document.getElementById("import-summary"),
    reportErrors: document.getElementById("import-errors"),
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

  function render() {
    els.body.innerHTML = state.items
      .map(function (student) {
        return (
          "<tr>" +
          "<td>" + esc(student.full_name) + "</td>" +
          '<td><span class="chip">' + esc(student.group_name) + "</span></td>" +
          '<td class="cell-actions">' +
          '<button class="link-button" type="button" data-action="edit" data-id="' +
          student.id +
          '">Изменить</button>' +
          '<button class="link-button link-button--danger" type="button" data-action="delete" data-id="' +
          student.id +
          '">Удалить</button>' +
          "</td>" +
          "</tr>"
        );
      })
      .join("");

    els.empty.hidden = state.items.length > 0;
    els.count.textContent = "Показано: " + state.items.length + " из " + state.total;
  }

  async function loadStudents() {
    const params = new URLSearchParams();
    if (state.q) {
      params.set("q", state.q);
    }
    if (state.group) {
      params.set("group", state.group);
    }
    params.set("limit", "500");

    const data = await api("/api/students?" + params.toString());
    state.items = data.items;
    state.total = data.total;
    render();
  }

  async function loadGroups() {
    const data = await api("/api/students/groups");
    const current = state.group;

    els.groupFilter.innerHTML =
      '<option value="">Все группы</option>' +
      data.items
        .map(function (group) {
          return '<option value="' + esc(group) + '">' + esc(group) + "</option>";
        })
        .join("");

    const stillExists = data.items.indexOf(current) !== -1;
    els.groupFilter.value = stillExists ? current : "";
    if (!stillExists) {
      state.group = "";
    }
  }

  async function refresh() {
    await Promise.all([loadStudents(), loadGroups()]);
  }

  function showLoadError(error) {
    els.count.textContent = "Ошибка загрузки: " + error.message;
  }

  function openForm(student) {
    els.form.reset();
    els.formError.hidden = true;
    els.panel.hidden = false;
    els.studentId.value = student ? String(student.id) : "";
    els.formTitle.textContent = student ? "Редактирование студента" : "Новый студент";

    if (student) {
      els.form.elements.last_name.value = student.last_name;
      els.form.elements.first_name.value = student.first_name;
      els.form.elements.middle_name.value = student.middle_name;
      els.form.elements.group_name.value = student.group_name;
    }

    els.panel.scrollIntoView({ behavior: "smooth", block: "nearest" });
    els.form.elements.last_name.focus();
  }

  function closeForm() {
    els.panel.hidden = true;
    els.formError.hidden = true;
  }

  function formPayload() {
    return {
      last_name: els.form.elements.last_name.value,
      first_name: els.form.elements.first_name.value,
      middle_name: els.form.elements.middle_name.value,
      group_name: els.form.elements.group_name.value,
    };
  }

  els.form.addEventListener("submit", async function (event) {
    event.preventDefault();
    const id = els.studentId.value;
    const options = {
      method: id ? "PATCH" : "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(formPayload()),
    };

    try {
      await api(id ? "/api/students/" + id : "/api/students", options);
      closeForm();
      await refresh();
    } catch (error) {
      els.formError.hidden = false;
      els.formError.textContent = error.message;
    }
  });

  els.body.addEventListener("click", async function (event) {
    const button = event.target.closest("button[data-action]");
    if (!button) {
      return;
    }

    const id = Number(button.dataset.id);
    const student = state.items.find(function (item) {
      return item.id === id;
    });
    if (!student) {
      return;
    }

    if (button.dataset.action === "edit") {
      openForm(student);
      return;
    }

    if (button.dataset.action === "delete") {
      if (!window.confirm("Удалить студента «" + student.full_name + "»?")) {
        return;
      }
      try {
        await api("/api/students/" + id, { method: "DELETE" });
        if (els.studentId.value === String(id)) {
          closeForm();
        }
        await refresh();
      } catch (error) {
        window.alert(error.message);
      }
    }
  });

  document.getElementById("add-student").addEventListener("click", function () {
    openForm(null);
  });

  document.getElementById("cancel-form").addEventListener("click", closeForm);

  let searchTimer = null;
  els.search.addEventListener("input", function () {
    window.clearTimeout(searchTimer);
    searchTimer = window.setTimeout(function () {
      state.q = els.search.value.trim();
      loadStudents().catch(showLoadError);
    }, 250);
  });

  els.groupFilter.addEventListener("change", function () {
    state.group = els.groupFilter.value;
    loadStudents().catch(showLoadError);
  });

  function exportStudents(format) {
    const params = new URLSearchParams({ format: format });
    if (state.q) {
      params.set("q", state.q);
    }
    if (state.group) {
      params.set("group", state.group);
    }
    window.location.href = "/api/students/export?" + params.toString();
  }

  document.getElementById("export-csv").addEventListener("click", function () {
    exportStudents("csv");
  });
  document.getElementById("export-xlsx").addEventListener("click", function () {
    exportStudents("xlsx");
  });

  els.importFile.addEventListener("change", async function () {
    const file = els.importFile.files[0];
    if (!file) {
      return;
    }

    const body = new FormData();
    body.append("file", file);

    try {
      const result = await api("/api/students/import", { method: "POST", body: body });
      els.report.hidden = false;
      els.reportSummary.textContent =
        "Импортировано: " +
        result.imported +
        " · Пропущено: " +
        result.skipped +
        " · Всего строк: " +
        result.total;
      els.reportErrors.innerHTML = result.errors
        .map(function (problem) {
          return "<li>Строка " + problem.row + ": " + esc(problem.message) + "</li>";
        })
        .join("");
      await refresh();
    } catch (error) {
      els.report.hidden = false;
      els.reportSummary.textContent = "Импорт не выполнен";
      els.reportErrors.innerHTML = "<li>" + esc(error.message) + "</li>";
    } finally {
      els.importFile.value = "";
    }
  });

  refresh().catch(showLoadError);
})();
