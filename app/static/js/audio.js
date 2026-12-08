(function () {
  "use strict";

  const recorder = new window.AudioRecorder();
  let recordedBlob = null;
  let playbackUrl = null;

  const els = {
    recordButton: document.getElementById("record-button"),
    transcribeButton: document.getElementById("transcribe-button"),
    recordError: document.getElementById("record-error"),
    recordOk: document.getElementById("record-ok"),
    playback: document.getElementById("recording-playback"),
    asrText: document.getElementById("asr-text"),
    ttsText: document.getElementById("tts-text"),
    speakButton: document.getElementById("speak-button"),
    ttsError: document.getElementById("tts-error"),
    asrProviderNote: document.getElementById("asr-provider-note"),
  };

  function errorMessage(payload, status) {
    if (payload && typeof payload.detail === "string") {
      return payload.detail;
    }
    return "Ошибка запроса (" + status + ")";
  }

  function extensionFor(mimeType) {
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

  els.recordButton.addEventListener("click", async function () {
    els.recordError.hidden = true;
    els.recordOk.hidden = true;

    if (recorder.isRecording()) {
      try {
        recordedBlob = await recorder.stop();
        els.recordButton.textContent = "Начать запись";

        if (playbackUrl) {
          URL.revokeObjectURL(playbackUrl);
        }
        playbackUrl = URL.createObjectURL(recordedBlob);
        els.playback.src = playbackUrl;
        els.playback.hidden = false;
        els.transcribeButton.disabled = false;
        els.recordOk.hidden = false;
        els.recordOk.textContent = "Запись готова — нажмите «Распознать».";
      } catch (error) {
        els.recordButton.textContent = "Начать запись";
        els.recordError.hidden = false;
        els.recordError.textContent = error.message;
      }
      return;
    }

    try {
      await recorder.start();
      els.recordButton.textContent = "Остановить запись";
      els.transcribeButton.disabled = true;
      els.asrText.value = "";
      els.playback.hidden = true;
      els.recordOk.hidden = false;
      els.recordOk.textContent = "Идёт запись…";
    } catch (error) {
      els.recordError.hidden = false;
      els.recordError.textContent =
        "Не удалось получить доступ к микрофону: " + error.message;
    }
  });

  els.transcribeButton.addEventListener("click", async function () {
    if (!recordedBlob) {
      return;
    }

    els.recordError.hidden = true;
    els.recordOk.hidden = true;
    els.transcribeButton.disabled = true;

    const body = new FormData();
    body.append(
      "file",
      recordedBlob,
      "recording" + extensionFor(recordedBlob.type)
    );

    try {
      const response = await fetch("/api/asr/transcribe", {
        method: "POST",
        body: body,
      });
      const payload = await response.json().catch(function () {
        return null;
      });

      if (!response.ok) {
        throw new Error(errorMessage(payload, response.status));
      }

      els.asrText.value = payload.text;
      els.recordOk.hidden = false;
      els.recordOk.textContent =
        "Распознано · провайдер: " + payload.provider + " · модель: " + payload.model;
    } catch (error) {
      els.recordError.hidden = false;
      els.recordError.textContent = error.message;
    } finally {
      els.transcribeButton.disabled = false;
    }
  });

  els.speakButton.addEventListener("click", function () {
    els.ttsError.hidden = true;
    const text = els.ttsText.value.trim();

    if (!text) {
      els.ttsError.hidden = false;
      els.ttsError.textContent = "Введите текст для озвучивания";
      return;
    }
    if (!window.speechSynthesis) {
      els.ttsError.hidden = false;
      els.ttsError.textContent = "Браузер не поддерживает синтез речи";
      return;
    }

    window.speechSynthesis.cancel();
    const utterance = new SpeechSynthesisUtterance(text);
    utterance.lang = "ru-RU";
    utterance.onerror = function () {
      els.ttsError.hidden = false;
      els.ttsError.textContent = "Не удалось озвучить текст";
    };
    window.speechSynthesis.speak(utterance);
  });

  window.addEventListener("beforeunload", function () {
    recorder.cancel();
    if (playbackUrl) {
      URL.revokeObjectURL(playbackUrl);
    }
  });

  fetch("/api/asr/info")
    .then(function (response) {
      return response.ok ? response.json() : null;
    })
    .then(function (info) {
      if (!info) {
        return;
      }
      if (info.provider === "mock") {
        els.asrProviderNote.textContent =
          "Провайдер распознавания: mock (фиксированный текст). " +
          "Для реальной речи задайте ASSISTANT_ASR_PROVIDER=faster_whisper " +
          "и перезапустите приложение.";
      } else {
        els.asrProviderNote.textContent =
          "Провайдер распознавания: " + info.provider + " · модель: " + info.model;
      }
    })
    .catch(function () {});
})();
