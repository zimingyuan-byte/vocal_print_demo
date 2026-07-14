/**
 * 页面逻辑：注册区 / 测试区各自一套录音控件，录满全部文本后可提交。
 */
(function () {
  'use strict';

  const csrfToken = document.querySelector('[name=csrfmiddlewaretoken]').value;
  const audioSpec = JSON.parse(document.getElementById('audio-config').textContent);

  /* ---------------------- 波形绘制 ---------------------- */

  const WAVE_LIVE_COLOR = '#4f6ef7';
  const WAVE_DONE_COLOR = '#16a34a';

  function clearWave(canvas) {
    const ctx = canvas.getContext('2d');
    ctx.clearRect(0, 0, canvas.width, canvas.height);
    ctx.strokeStyle = '#e5e7eb';
    ctx.beginPath();
    ctx.moveTo(0, canvas.height / 2);
    ctx.lineTo(canvas.width, canvas.height / 2);
    ctx.stroke();
  }

  /** 录制中实时波形，返回停止函数 */
  function startLiveWave(canvas, analyser) {
    const ctx = canvas.getContext('2d');
    const data = new Uint8Array(analyser.fftSize);
    let rafId = null;

    function draw() {
      analyser.getByteTimeDomainData(data);
      ctx.clearRect(0, 0, canvas.width, canvas.height);
      ctx.strokeStyle = WAVE_LIVE_COLOR;
      ctx.lineWidth = 1.5;
      ctx.beginPath();
      const step = canvas.width / data.length;
      for (let i = 0; i < data.length; i++) {
        const y = (data[i] / 255) * canvas.height;
        if (i === 0) ctx.moveTo(0, y);
        else ctx.lineTo(i * step, y);
      }
      ctx.stroke();
      rafId = requestAnimationFrame(draw);
    }
    draw();
    return () => cancelAnimationFrame(rafId);
  }

  /** 停止后绘制整段录音的波形概览（每列取该段的最大/最小幅度） */
  function drawOverviewWave(canvas, samples) {
    const ctx = canvas.getContext('2d');
    const w = canvas.width;
    const h = canvas.height;
    const mid = h / 2;
    ctx.clearRect(0, 0, w, h);
    if (!samples || samples.length === 0) { clearWave(canvas); return; }

    const samplesPerCol = Math.max(1, Math.floor(samples.length / w));
    ctx.strokeStyle = WAVE_DONE_COLOR;
    ctx.lineWidth = 1;
    ctx.beginPath();
    for (let x = 0; x < w; x++) {
      const start = x * samplesPerCol;
      if (start >= samples.length) break;
      let min = 1.0, max = -1.0;
      for (let i = start; i < Math.min(start + samplesPerCol, samples.length); i++) {
        if (samples[i] < min) min = samples[i];
        if (samples[i] > max) max = samples[i];
      }
      ctx.moveTo(x + 0.5, mid - max * mid * 0.9 - 0.5);
      ctx.lineTo(x + 0.5, mid - min * mid * 0.9 + 0.5);
    }
    ctx.stroke();
  }

  /**
   * 为一个区块（注册或测试）绑定录音控件。
   * 返回 { getBlobs, isComplete, onChange }。
   */
  function setupSection(listId, onChange) {
    const items = Array.from(document.querySelectorAll(`#${listId} .text-item`));
    const blobs = new Array(items.length).fill(null);
    let activeRecorder = null;

    items.forEach((item, idx) => {
      const btnRecord = item.querySelector('.btn-record');
      const btnStop = item.querySelector('.btn-stop');
      const audio = item.querySelector('.preview');
      const status = item.querySelector('.status');
      const wave = item.querySelector('.wave');
      let stopLiveWave = null;

      btnRecord.addEventListener('click', async () => {
        if (activeRecorder) return; // 同一时间只允许一段在录
        try {
          activeRecorder = new WavRecorder(audioSpec);
          await activeRecorder.start();
        } catch (err) {
          activeRecorder = null;
          alert('无法访问麦克风：' + err.message);
          return;
        }
        btnRecord.disabled = true;
        btnStop.disabled = false;
        status.textContent = '录音中...';
        status.className = 'status status-recording';
        wave.hidden = false;
        stopLiveWave = startLiveWave(wave, activeRecorder.analyser);
      });

      btnStop.addEventListener('click', async () => {
        if (!activeRecorder) return;
        if (stopLiveWave) { stopLiveWave(); stopLiveWave = null; }
        const blob = await activeRecorder.stop();
        drawOverviewWave(wave, activeRecorder.lastSamples);
        activeRecorder = null;
        blobs[idx] = blob;
        audio.src = URL.createObjectURL(blob);
        audio.hidden = false;
        btnRecord.disabled = false;
        btnRecord.textContent = '重新录音';
        btnStop.disabled = true;
        status.textContent = `已录制 (${(blob.size / 1024).toFixed(1)} KB)`;
        status.className = 'status status-done';
        onChange();
      });
    });

    return {
      getBlobs: () => blobs,
      isComplete: () => items.length > 0 && blobs.every((b) => b !== null),
    };
  }

  function appendBlobs(formData, blobs) {
    blobs.forEach((blob, i) => formData.append(`audio_${i}`, blob, `audio_${i}.wav`));
  }

  async function postForm(url, formData) {
    const resp = await fetch(url, {
      method: 'POST',
      headers: { 'X-CSRFToken': csrfToken },
      body: formData,
    });
    return resp.json();
  }

  function showResult(el, text, ok) {
    el.textContent = text;
    el.className = 'result ' + (ok ? 'result-ok' : 'result-fail');
  }

  /* ---------------------- 注册区 ---------------------- */
  const regSubmit = document.getElementById('reg-submit');
  const regResult = document.getElementById('reg-result');
  const regUserId = document.getElementById('reg-user-id');

  const regSection = setupSection('reg-text-list', () => {
    regSubmit.disabled = !regSection.isComplete();
  });

  const modal = document.getElementById('overwrite-modal');
  const modalMessage = document.getElementById('overwrite-message');

  async function doRegister() {
    const userId = regUserId.value.trim();
    const formData = new FormData();
    formData.append('user_id', userId);
    appendBlobs(formData, regSection.getBlobs());

    regSubmit.disabled = true;
    showResult(regResult, '注册中，请稍候...', true);
    try {
      const data = await postForm('/api/register', formData);
      showResult(regResult, data.message, data.ok);
    } catch (err) {
      showResult(regResult, '请求失败：' + err.message, false);
    } finally {
      regSubmit.disabled = !regSection.isComplete();
    }
  }

  regSubmit.addEventListener('click', async () => {
    const userId = regUserId.value.trim();
    if (!userId) {
      showResult(regResult, '请先输入用户ID', false);
      return;
    }
    if (!regSection.isComplete()) {
      showResult(regResult, '请先录制全部文本', false);
      return;
    }
    // 检查是否已注册，已注册则弹窗确认覆盖
    try {
      const resp = await fetch('/api/check_user?user_id=' + encodeURIComponent(userId));
      const data = await resp.json();
      if (data.ok && data.exists) {
        modalMessage.textContent = `用户ID「${userId}」已存在注册数据，覆盖后旧的音频和声纹特征将被替换，是否继续？`;
        modal.hidden = false;
        return;
      }
    } catch (err) {
      showResult(regResult, '请求失败：' + err.message, false);
      return;
    }
    doRegister();
  });

  document.getElementById('overwrite-confirm').addEventListener('click', () => {
    modal.hidden = true;
    doRegister();
  });
  document.getElementById('overwrite-cancel').addEventListener('click', () => {
    modal.hidden = true;
  });

  /* ---------------------- 测试区 ---------------------- */
  const testSubmit = document.getElementById('test-submit');
  const testResult = document.getElementById('test-result');
  const testUserId = document.getElementById('test-user-id');
  const testThreshold = document.getElementById('test-threshold');

  const testSection = setupSection('test-text-list', () => {
    testSubmit.disabled = !testSection.isComplete();
  });

  testSubmit.addEventListener('click', async () => {
    const threshold = parseFloat(testThreshold.value);
    if (isNaN(threshold) || threshold < 0 || threshold > 1) {
      showResult(testResult, '阈值必须在 0-1 之间', false);
      return;
    }
    if (!testSection.isComplete()) {
      showResult(testResult, '请先录制全部文本', false);
      return;
    }

    const formData = new FormData();
    formData.append('user_id', testUserId.value.trim());
    formData.append('threshold', String(threshold));
    appendBlobs(formData, testSection.getBlobs());

    testSubmit.disabled = true;
    showResult(testResult, '测试中，请稍候...', true);
    try {
      const data = await postForm('/api/test', formData);
      let text = data.message;
      if (data.ok && typeof data.score === 'number') {
        text += `（相似度 ${data.score.toFixed(4)}）`;
      }
      showResult(testResult, text, data.ok && data.matched === true);
    } catch (err) {
      showResult(testResult, '请求失败：' + err.message, false);
    } finally {
      testSubmit.disabled = !testSection.isComplete();
    }
  });
})();
