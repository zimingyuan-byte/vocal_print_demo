"""应用配置加载与特征文件读写。

配置文件 config.json：注册文本、测试文本、音频规格。
特征文件 features.tsv 格式：每行 = 用户ID + 特征值，全部用制表符连接：

    用户ID\t值1\t值2\t...\t值N
"""

import json
import threading

from django.conf import settings

_features_lock = threading.Lock()

_DEFAULT_AUDIO = {
    'channels': 1,
    'sample_width_bits': 16,
    'sample_rate': 16000,
}


def load_config() -> dict:
    """读取 JSON 配置。每次调用实时读取，改配置无需重启。

    返回 {'register_texts': [...], 'test_texts': [...], 'audio': {...}}。
    """
    config_file = settings.VPR_CONFIG_FILE
    raw = {}
    if config_file.exists():
        with open(config_file, 'r', encoding='utf-8') as f:
            raw = json.load(f)
    audio = dict(_DEFAULT_AUDIO)
    audio.update(raw.get('audio', {}))
    return {
        'register_texts': [t for t in raw.get('register_texts', []) if t and t.strip()],
        'test_texts': [t for t in raw.get('test_texts', []) if t and t.strip()],
        'audio': audio,
    }


def load_features() -> dict:
    """读取全部注册特征，返回 {用户ID: [float, ...]}。"""
    features_file = settings.VPR_FEATURES_FILE
    result = {}
    if not features_file.exists():
        return result
    with _features_lock:
        with open(features_file, 'r', encoding='utf-8') as f:
            for line in f:
                line = line.rstrip('\n')
                if not line:
                    continue
                parts = line.split('\t')
                if len(parts) < 2:
                    continue
                user_id = parts[0]
                try:
                    result[user_id] = [float(v) for v in parts[1:]]
                except ValueError:
                    continue
    return result


def save_feature(user_id: str, feature: list) -> None:
    """写入（或覆盖）某用户的特征行。"""
    features_file = settings.VPR_FEATURES_FILE
    features_file.parent.mkdir(parents=True, exist_ok=True)
    with _features_lock:
        lines = []
        if features_file.exists():
            with open(features_file, 'r', encoding='utf-8') as f:
                for line in f:
                    line = line.rstrip('\n')
                    if line and line.split('\t', 1)[0] != user_id:
                        lines.append(line)
        lines.append('\t'.join([user_id] + [repr(float(v)) for v in feature]))
        with open(features_file, 'w', encoding='utf-8') as f:
            f.write('\n'.join(lines) + '\n')


def user_exists(user_id: str) -> bool:
    return user_id in load_features()
