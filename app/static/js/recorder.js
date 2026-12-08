(function () {
  "use strict";

  class AudioRecorder {
    constructor() {
      this.stream = null;
      this.recorder = null;
      this.chunks = [];
      this.mimeType = "";
    }

    isRecording() {
      return Boolean(this.recorder && this.recorder.state === "recording");
    }

    async start() {
      if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
        throw new Error("Браузер не поддерживает запись с микрофона");
      }
      if (!window.MediaRecorder) {
        throw new Error("Браузер не поддерживает MediaRecorder");
      }

      this.stream = await navigator.mediaDevices.getUserMedia({ audio: true });

      const options = {};
      if (MediaRecorder.isTypeSupported("audio/webm;codecs=opus")) {
        options.mimeType = "audio/webm;codecs=opus";
      }

      this.recorder = new MediaRecorder(this.stream, options);
      this.mimeType = this.recorder.mimeType || "audio/webm";
      this.chunks = [];

      this.recorder.ondataavailable = (event) => {
        if (event.data && event.data.size > 0) {
          this.chunks.push(event.data);
        }
      };

      await new Promise((resolve, reject) => {
        this.recorder.onstart = () => resolve();
        this.recorder.onerror = (event) => {
          reject(new Error("Ошибка записи: " + (event.error || "неизвестно")));
        };
        this.recorder.start();
      });
    }

    stop() {
      return new Promise((resolve, reject) => {
        if (!this.recorder) {
          reject(new Error("Запись не была начата"));
          return;
        }

        this.recorder.onstop = () => {
          const blob = new Blob(this.chunks, { type: this.mimeType });
          this._release();
          resolve(blob);
        };

        this.recorder.onerror = () => {
          this._release();
          reject(new Error("Не удалось остановить запись"));
        };

        this.recorder.stop();
      });
    }

    cancel() {
      if (this.recorder && this.recorder.state === "recording") {
        try {
          this.recorder.stop();
        } catch (error) {
          return;
        }
      }
      this._release();
    }

    _release() {
      if (this.stream) {
        this.stream.getTracks().forEach((track) => track.stop());
      }
      this.stream = null;
      this.recorder = null;
      this.chunks = [];
    }
  }

  window.AudioRecorder = AudioRecorder;
})();
