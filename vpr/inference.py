"""声纹推理模块。

当前为 mock 实现，接口约定：

    infer(audio_dir: str) -> list[float]

输入为一个包含若干 WAV 文件（单通道 / 16bit / 16000Hz）的目录，
输出为声纹特征（float 列表）。

替换为真实模型时，只需保持该函数签名不变，重写内部实现即可。
"""

import wave
from pathlib import Path

import numpy as np

# mock 特征维度
FEATURE_DIM = 192


def _read_wav_samples(wav_path: Path) -> np.ndarray:
    """读取 WAV 文件的 PCM 采样点（按实际位宽），返回归一化到 [-1, 1] 的 float32 数组。"""
    with wave.open(str(wav_path), 'rb') as wf:
        sampwidth = wf.getsampwidth()
        n_channels = wf.getnchannels()
        raw = wf.readframes(wf.getnframes())

    if sampwidth == 1:
        samples = np.frombuffer(raw, dtype=np.uint8).astype(np.float32)
        samples = (samples - 128.0) / 128.0
    elif sampwidth == 2:
        samples = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    elif sampwidth == 4:
        samples = np.frombuffer(raw, dtype=np.int32).astype(np.float32) / 2147483648.0
    else:
        raise ValueError(f'不支持的位宽: {sampwidth * 8} bit ({wav_path})')

    if n_channels > 1:
        samples = samples.reshape(-1, n_channels).mean(axis=1)
    return samples


def infer(audio_dir: str) -> list:
    """Mock 声纹推理：基于目录下全部 WAV 的平均对数频谱生成确定性特征向量。

    同一批音频输入始终得到相同输出；频谱分布不同的音频输出差异明显，
    便于在没有真实模型时验证注册 / 匹配全流程。
    """
    wav_files = sorted(Path(audio_dir).glob('*.wav'))
    if not wav_files:
        raise ValueError(f'目录中没有 WAV 文件: {audio_dir}')

    all_samples = np.concatenate([_read_wav_samples(p) for p in wav_files])

    # 分帧计算平均功率谱（帧长 512，帧移 256）
    frame_len, hop = 512, 256
    if len(all_samples) < frame_len:
        all_samples = np.pad(all_samples, (0, frame_len - len(all_samples)))
    n_frames = 1 + (len(all_samples) - frame_len) // hop
    window = np.hanning(frame_len)
    spectrum = np.zeros(frame_len // 2 + 1, dtype=np.float64)
    for i in range(n_frames):
        frame = all_samples[i * hop:i * hop + frame_len] * window
        spectrum += np.abs(np.fft.rfft(frame)) ** 2
    spectrum /= max(n_frames, 1)

    # 频谱聚合到 FEATURE_DIM 个频带，取对数并去均值，使余弦相似度有区分度
    bands = np.array_split(spectrum, FEATURE_DIM)
    feature = np.array([np.log(np.mean(b) + 1e-10) for b in bands])
    feature -= feature.mean()

    norm = np.linalg.norm(feature)
    if norm < 1e-10:
        feature = np.ones(FEATURE_DIM, dtype=np.float64)
        norm = np.linalg.norm(feature)
    feature = feature / norm

    return feature.tolist()
