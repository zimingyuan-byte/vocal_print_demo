/**
 * 浏览器录音器：采集麦克风 PCM，按配置的音频规格重采样并编码为 WAV。
 * 规格来自后端 config.json（采样率 / 位宽，支持 8 / 16 / 32 bit PCM；录制为单声道）。
 */
(function (global) {
  'use strict';

  class WavRecorder {
    /**
     * @param {{sample_rate?: number, sample_width_bits?: number}} spec 音频规格
     */
    constructor(spec) {
      spec = spec || {};
      this.targetSampleRate = spec.sample_rate || 16000;
      this.bitDepth = spec.sample_width_bits || 16;
      if ([8, 16, 32].indexOf(this.bitDepth) === -1) {
        throw new Error('不支持的位宽: ' + this.bitDepth);
      }
      this.stream = null;
      this.audioContext = null;
      this.sourceNode = null;
      this.processorNode = null;
      this.analyser = null;      // 供外部实时绘制波形
      this.lastSamples = null;   // 停止后保存整段采样，供绘制波形概览
      this.chunks = [];
      this.recording = false;
    }

    async start() {
      if (this.recording) return;
      this.stream = await navigator.mediaDevices.getUserMedia({
        audio: {
          channelCount: 1,
          echoCancellation: true,
          noiseSuppression: true,
        },
      });
      this.audioContext = new (window.AudioContext || window.webkitAudioContext)();
      this.sourceNode = this.audioContext.createMediaStreamSource(this.stream);
      // ScriptProcessorNode 已标记废弃但兼容性最好，足够本应用使用
      this.processorNode = this.audioContext.createScriptProcessor(4096, 1, 1);
      this.chunks = [];
      this.processorNode.onaudioprocess = (e) => {
        if (!this.recording) return;
        this.chunks.push(new Float32Array(e.inputBuffer.getChannelData(0)));
      };
      this.analyser = this.audioContext.createAnalyser();
      this.analyser.fftSize = 2048;
      this.sourceNode.connect(this.analyser);
      this.sourceNode.connect(this.processorNode);
      this.processorNode.connect(this.audioContext.destination);
      this.recording = true;
    }

    /** 停止录音，返回按配置规格编码的 WAV Blob。 */
    async stop() {
      if (!this.recording) return null;
      this.recording = false;

      const inputSampleRate = this.audioContext.sampleRate;

      this.sourceNode.disconnect();
      this.processorNode.disconnect();
      this.stream.getTracks().forEach((t) => t.stop());
      await this.audioContext.close();

      let total = 0;
      this.chunks.forEach((c) => { total += c.length; });
      const pcm = new Float32Array(total);
      let offset = 0;
      this.chunks.forEach((c) => { pcm.set(c, offset); offset += c.length; });
      this.chunks = [];

      const resampled = resample(pcm, inputSampleRate, this.targetSampleRate);
      this.lastSamples = resampled;
      return encodeWav(resampled, this.targetSampleRate, this.bitDepth);
    }
  }

  /** 线性插值重采样 */
  function resample(samples, fromRate, toRate) {
    if (fromRate === toRate) return samples;
    const ratio = fromRate / toRate;
    const newLength = Math.floor(samples.length / ratio);
    const result = new Float32Array(newLength);
    for (let i = 0; i < newLength; i++) {
      const pos = i * ratio;
      const left = Math.floor(pos);
      const right = Math.min(left + 1, samples.length - 1);
      const frac = pos - left;
      result[i] = samples[left] * (1 - frac) + samples[right] * frac;
    }
    return result;
  }

  /** Float32 PCM -> 指定位宽的单声道 WAV Blob */
  function encodeWav(samples, sampleRate, bitDepth) {
    const bytesPerSample = bitDepth / 8;
    const dataSize = samples.length * bytesPerSample;
    const buffer = new ArrayBuffer(44 + dataSize);
    const view = new DataView(buffer);

    const writeString = (off, str) => {
      for (let i = 0; i < str.length; i++) view.setUint8(off + i, str.charCodeAt(i));
    };

    writeString(0, 'RIFF');
    view.setUint32(4, 36 + dataSize, true);
    writeString(8, 'WAVE');
    writeString(12, 'fmt ');
    view.setUint32(16, 16, true);                          // fmt chunk size
    view.setUint16(20, 1, true);                           // PCM
    view.setUint16(22, 1, true);                           // 单声道
    view.setUint32(24, sampleRate, true);
    view.setUint32(28, sampleRate * bytesPerSample, true); // byte rate
    view.setUint16(32, bytesPerSample, true);              // block align
    view.setUint16(34, bitDepth, true);                    // 位宽
    writeString(36, 'data');
    view.setUint32(40, dataSize, true);

    let offset = 44;
    for (let i = 0; i < samples.length; i++, offset += bytesPerSample) {
      const s = Math.max(-1, Math.min(1, samples[i]));
      if (bitDepth === 8) {
        view.setUint8(offset, Math.round((s + 1) * 127.5));
      } else if (bitDepth === 16) {
        view.setInt16(offset, s < 0 ? s * 0x8000 : s * 0x7fff, true);
      } else {
        view.setInt32(offset, s < 0 ? s * 0x80000000 : s * 0x7fffffff, true);
      }
    }
    return new Blob([view], { type: 'audio/wav' });
  }

  global.WavRecorder = WavRecorder;
})(window);
