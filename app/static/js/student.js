(function () {
  "use strict";

  const recorder = new window.AudioRecorder();
  let lastResult = null;
  let defenseState = null;

  const screens = {
    welcome: document.getElementById("screen-welcome"),
    record: document.getElementById("screen-record"),
    result: document.getElementById("screen-result"),
    defense: document.getElementById("screen-defense"),
    final: document.getElementById("screen-final"),
  };

  const els = {
    consent: document.getElementById("consent"),
    startButton: document.getElementById("start-button"),

    recordToggle: document.getElementById("record-toggle"),
    recordCancel: document.getElementById("record-cancel"),
    recordStateText: document.getElementById("record-state-text"),
    recordError: document.getElementById("record-error"),
    recordOk: document.getElementById("record-ok"),
    manualToggle: document.getElementById("manual-toggle"),
    manualBox: document.getElementById("manual-box"),
    manualText: document.getElementById("manual-text"),
    manualSubmit: document.getElementById("manual-submit"),

    recognizedText: document.getElementById("recognized-text"),
    studentValue: document.getElementById("student-value"),
    groupValue: document.getElementById("group-value"),
    labValue: document.getElementById("lab-value"),
    issuesList: document.getElementById("issues-list"),
    resultError: document.getElementById("result-error"),
    confirmButton: document.getElementById("confirm-button"),
    retryButton: document.getElementById("retry-button"),
    confidenceNote: document.getElementById("confidence-note"),

    defenseProgress: document.getElementById("defense-progress"),
    defenseStage: document.getElementById("defense-stage"),
    defenseQuestion: document.getElementById("defense-question"),
    defenseHint: document.getElementById("defense-hint"),
    speakQuestion: document.getElementById("speak-question"),
    answerToggle: document.getElementById("answer-toggle"),
    defenseError: document.getElementById("defense-error"),
    defenseOk: document.getElementById("defense-ok"),
    answerManualToggle: document.getElementById("answer-manual-toggle"),
    answerManualBox: document.getElementById("answer-manual-box"),
    answerManualText: document.getElementById("answer-manual-text"),
    answerManualSubmit: document.getElementById("answer-manual-submit"),
    abortDefense: document.getElementById("abort-defense"),

    finalGrade: document.getElementById("final-grade"),
    finalJustification: document.getElementById("final-justification"),
    defenseFinish: document.getElementById("defense-finish"),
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
          .join("; ") || "Проверьте введённые данные"
      );
    }
    return "Ошибка запроса (" + status + ")";
  }

  async function parseResponse(response) {
    const payload = await response.json().catch(function () {
      return null;
    });
    if (!response.ok) {
      throw new Error(errorMessage(payload, response.status));
    }
    return payload;
  }

  function showScreen(name) {
    Object.keys(screens).forEach(function (key) {
      screens[key].hidden = key !== name;
    });
  }

  function audioExtension(mimeType) {
    if (!mimeType) {
      return ".webm";
    }
    if (mimeType.includes("ogg")) {
      return ".ogg";
    }
    if (mimeType.includes("mp4")) {
      return ".m4a";
    }
    if (mimeType.includes("wav")) {
      return ".wav";
    }
    return ".webm";
  }

  function speak(text) {
    if (!window.speechSynthesis || !text) {
      return;
    }
    window.speechSynthesis.cancel();
    const utterance = new SpeechSynthesisUtterance(text);
    utterance.lang = "ru-RU";
    window.speechSynthesis.speak(utterance);
  }

  /* ---------- Идентификация ---------- */

  function showRecordError(message) {
    els.recordOk.hidden = true;
    els.recordError.hidden = false;
    els.recordError.textContent = message;
  }

  function showRecordOk(message) {
    els.recordError.hidden = true;
    els.recordOk.hidden = false;
    els.recordOk.textContent = message;
  }

  function resetRecordUi() {
    els.recordError.hidden = true;
    els.recordOk.hidden = true;
    els.manualBox.hidden = true;
    els.manualText.value = "";
    els.recordStateText.textContent = "Идёт запись…";
    els.recordToggle.textContent = "Остановить и распознать";
    els.recordToggle.disabled = false;
  }

  async function beginRecording() {
    resetRecordUi();
    try {
      await recorder.start();
    } catch (error) {
      els.recordToggle.textContent = "Начать запись";
      showRecordError("Не удалось получить доступ к микрофону: " + error.message);
    }
  }

  async function stopAndRecognize() {
    els.recordToggle.disabled = true;
    els.recordToggle.textContent = "Обработка…";
    showRecordOk("Запись остановлена, распознаю речь…");

    let blob;
    try {
      blob = await recorder.stop();
    } catch (error) {
      els.recordToggle.disabled = false;
      els.recordToggle.textContent = "Начать запись";
      showRecordError(error.message);
      return;
    }

    const body = new FormData();
    body.append("file", blob, "identification" + audioExtension(blob.type));

    try {
      const response = await fetch("/api/identity/recognize", {
        method: "POST",
        body: body,
      });
      const data = await parseResponse(response);
      renderResult(data);
    } catch (error) {
      els.recordToggle.disabled = false;
      els.recordToggle.textContent = "Начать запись";
      showRecordError(error.message);
    }
  }

  function renderResult(data) {
    lastResult = data;
    els.resultError.hidden = true;

    els.recognizedText.textContent = data.recognized_text
      ? "Распознано: «" + data.recognized_text + "»"
      : "Речь не распознана.";

    els.studentValue.textContent = data.student ? data.student.full_name : "не найден";
    els.groupValue.textContent =
      data.group || (data.student ? data.student.group_name : "—");
    els.labValue.textContent = data.lab
      ? "№" + data.lab.number + " · " + data.lab.title
      : data.lab_number
        ? "№" + data.lab_number + " (не найдена)"
        : "—";

    const issues = Array.isArray(data.issues) ? data.issues.slice() : [];
    const ready = Boolean(data.ready);

    if (!ready && issues.length === 0) {
      issues.push(
        "Материалы для защиты не готовы: проверьте обработанную методичку и вопросы лабораторной."
      );
    }

    els.issuesList.innerHTML = issues
      .map(function (issue) {
        return "<li>" + esc(issue) + "</li>";
      })
      .join("");

    els.confirmButton.disabled = !ready;
    els.confirmButton.textContent = ready
      ? "Подтвердить и продолжить"
      : "Защита недоступна";

    if (data.matched) {
      els.confidenceNote.hidden = false;
      els.confidenceNote.textContent =
        "Совпадение: " + Math.round((data.confidence || 0) * 100) + "%";
    } else {
      els.confidenceNote.hidden = true;
      els.confidenceNote.textContent = "";
    }

    showScreen("result");
  }

  /* ---------- Защита ---------- */

  function showDefenseError(message) {
    els.defenseOk.hidden = true;
    els.defenseError.hidden = false;
    els.defenseError.textContent = message;
  }

  function showDefenseOk(message) {
    els.defenseError.hidden = true;
    els.defenseOk.hidden = false;
    els.defenseOk.textContent = message;
  }

  function resetDefenseUi() {
    els.defenseError.hidden = true;
    els.defenseOk.hidden = true;
    els.answerToggle.textContent = "Ответить";
    els.answerToggle.disabled = false;
    els.answerManualBox.hidden = true;
    els.answerManualText.value = "";
  }

  function renderDefense(state) {
    defenseState = state;

    if (state.finished) {
      els.finalGrade.textContent = state.final_grade
        ? "Оценка: " + state.final_grade
        : "Попытка не завершена";
      els.finalJustification.textContent = state.justification || "";
      showScreen("final");
      return;
    }

    const prompt = state.prompt;
    els.defenseProgress.textContent =
      "Вопрос " + (prompt.question_index + 1) + " из " + prompt.total_questions;
    els.defenseStage.textContent =
      prompt.stage === "followup"
        ? "Уточнение " + prompt.followup_number + " из " + prompt.max_followups
        : "Основной вопрос";
    els.defenseQuestion.textContent = prompt.text;
    els.defenseHint.textContent =
      prompt.stage === "followup"
        ? "Уточните ответ, затем остановите запись."
        : "Ответьте устно, затем остановите запись.";

    resetDefenseUi();
    showScreen("defense");
    speak(prompt.text);
  }

  async function startDefense() {
    if (!lastResult || !lastResult.ready) {
      return;
    }

    els.confirmButton.disabled = true;
    els.resultError.hidden = true;

    try {
      const response = await fetch("/api/defense/start", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          student_id: lastResult.student.id,
          lab_id: lastResult.lab.id,
        }),
      });
      const state = await parseResponse(response);
      renderDefense(state);
    } catch (error) {
      els.resultError.hidden = false;
      els.resultError.textContent = error.message;
    } finally {
      els.confirmButton.disabled = !(lastResult && lastResult.ready);
    }
  }

  async function beginAnswerRecording() {
    resetDefenseUi();
    if (window.speechSynthesis) {
      window.speechSynthesis.cancel();
    }
    try {
      await recorder.start();
      els.answerToggle.textContent = "Остановить и отправить";
    } catch (error) {
      els.answerToggle.textContent = "Ответить";
      showDefenseError("Не удалось получить доступ к микрофону: " + error.message);
    }
  }

  async function stopAnswerAndSubmit() {
    els.answerToggle.disabled = true;
    els.answerToggle.textContent = "Анализирую ответ…";
    showDefenseOk("Распознаю и оцениваю ответ…");

    let blob;
    try {
      blob = await recorder.stop();
    } catch (error) {
      els.answerToggle.disabled = false;
      els.answerToggle.textContent = "Ответить";
      showDefenseError(error.message);
      return;
    }

    const body = new FormData();
    body.append("file", blob, "answer" + audioExtension(blob.type));

    try {
      const response = await fetch(
        "/api/defense/" + defenseState.attempt_id + "/answer-audio",
        { method: "POST", body: body }
      );
      const state = await parseResponse(response);
      renderDefense(state);
    } catch (error) {
      els.answerToggle.disabled = false;
      els.answerToggle.textContent = "Ответить";
      showDefenseError(error.message);
    }
  }

  function resetToWelcome() {
    lastResult = null;
    defenseState = null;
    recorder.cancel();
    window.speechSynthesis && window.speechSynthesis.cancel();
    els.consent.checked = false;
    els.startButton.disabled = true;
    els.resultError.hidden = true;
    resetRecordUi();
    resetDefenseUi();
    showScreen("welcome");
  }

  /* ---------- Обработчики ---------- */

  els.consent.addEventListener("change", function () {
    els.startButton.disabled = !els.consent.checked;
  });

  els.startButton.addEventListener("click", function () {
    showScreen("record");
    beginRecording();
  });

  els.recordToggle.addEventListener("click", function () {
    if (recorder.isRecording()) {
      stopAndRecognize();
    } else {
      beginRecording();
    }
  });

  els.recordCancel.addEventListener("click", function () {
    recorder.cancel();
    resetRecordUi();
    showScreen("welcome");
  });

  els.retryButton.addEventListener("click", function () {
    showScreen("record");
    beginRecording();
  });

  els.confirmButton.addEventListener("click", startDefense);

  els.manualToggle.addEventListener("click", function () {
    els.manualBox.hidden = !els.manualBox.hidden;
    if (!els.manualBox.hidden) {
      els.manualText.focus();
    }
  });

  els.manualSubmit.addEventListener("click", async function () {
    const text = els.manualText.value.trim();
    if (!text) {
      showRecordError("Введите данные для распознавания");
      return;
    }

    els.manualSubmit.disabled = true;
    showRecordOk("Проверяю данные…");

    try {
      const response = await fetch("/api/identity/parse", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ text: text }),
      });
      const data = await parseResponse(response);
      renderResult(data);
    } catch (error) {
      showRecordError(error.message);
    } finally {
      els.manualSubmit.disabled = false;
    }
  });

  els.speakQuestion.addEventListener("click", function () {
    if (defenseState && defenseState.prompt) {
      speak(defenseState.prompt.text);
    }
  });

  els.answerToggle.addEventListener("click", function () {
    if (recorder.isRecording()) {
      stopAnswerAndSubmit();
    } else {
      beginAnswerRecording();
    }
  });

  els.answerManualToggle.addEventListener("click", function () {
    els.answerManualBox.hidden = !els.answerManualBox.hidden;
    if (!els.answerManualBox.hidden) {
      els.answerManualText.focus();
    }
  });

  els.answerManualSubmit.addEventListener("click", async function () {
    if (!defenseState) {
      return;
    }

    const text = els.answerManualText.value.trim();
    if (!text) {
      showDefenseError("Введите ответ");
      return;
    }

    els.answerManualSubmit.disabled = true;
    showDefenseOk("Отправляю ответ…");

    try {
      const response = await fetch(
        "/api/defense/" + defenseState.attempt_id + "/answer",
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ text: text }),
        }
      );
      const state = await parseResponse(response);
      renderDefense(state);
    } catch (error) {
      showDefenseError(error.message);
    } finally {
      els.answerManualSubmit.disabled = false;
    }
  });

  els.abortDefense.addEventListener("click", async function () {
    if (!defenseState) {
      return;
    }
    if (!window.confirm("Прервать защиту? Попытка будет отмечена как незавершённая.")) {
      return;
    }

    recorder.cancel();
    window.speechSynthesis && window.speechSynthesis.cancel();

    try {
      const response = await fetch(
        "/api/defense/" + defenseState.attempt_id + "/abort",
        { method: "POST" }
      );
      const state = await parseResponse(response);
      renderDefense(state);
    } catch (error) {
      showDefenseError(error.message);
    }
  });

  els.defenseFinish.addEventListener("click", resetToWelcome);

  window.addEventListener("beforeunload", function () {
    recorder.cancel();
  });
})();
