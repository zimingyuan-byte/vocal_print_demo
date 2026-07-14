"""端到端验证脚本：构造 WAV 走通注册 / 测试全部分支，验证输出文案。"""

import io
import os
import struct
import wave

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'vocal_print.settings')
django.setup()

import numpy as np
from django.conf import settings
from django.test import Client

settings.ALLOWED_HOSTS.append('testserver')


def make_wav_bytes(freq: float, seed: int, duration: float = 1.0) -> bytes:
    """生成 16k/16bit/单声道 正弦+噪声 WAV。"""
    sr = 16000
    rng = np.random.default_rng(seed)
    t = np.arange(int(sr * duration)) / sr
    sig = 0.5 * np.sin(2 * np.pi * freq * t) + 0.1 * rng.standard_normal(t.shape)
    pcm = (np.clip(sig, -1, 1) * 32767).astype(np.int16)
    buf = io.BytesIO()
    with wave.open(buf, 'wb') as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())
    return buf.getvalue()


def audio_files(base_freq: float, seed: int, n: int) -> dict:
    return {
        f'audio_{i}': io.BytesIO(make_wav_bytes(base_freq + 40 * i, seed + i))
        for i in range(n)
    }


# 音频段数与 config.json 中的文本数量一致
from vpr.storage import load_config

_cfg = load_config()
N_REG = len(_cfg['register_texts'])
N_TEST = len(_cfg['test_texts'])


results = []


def check(name, expected_msg, data):
    actual = data.get('message', '')
    ok = actual == expected_msg
    results.append((name, ok, expected_msg, actual, data.get('score')))


c = Client()

# 页面可访问
resp = c.get('/')
assert resp.status_code == 200 and '声纹注册'.encode() in resp.content, '主页渲染失败'
print('主页渲染: OK')

# 分支 1: 无任何注册数据时未指定 ID 测试
files = audio_files(300, seed=999, n=N_TEST)
files.update({'user_id': '', 'threshold': '0.7'})
check('无注册数据+未指定ID', '无声纹注册数据，无法匹配！', c.post('/api/test', files).json())

# 注册 alice / bob（用不同频率模拟不同人声）
files = audio_files(220, seed=1, n=N_REG)
files['user_id'] = 'alice'
check('注册alice', '用户 alice 注册成功！', c.post('/api/register', files).json())

files = audio_files(750, seed=100, n=N_REG)
files['user_id'] = 'bob'
check('注册bob', '用户 bob 注册成功！', c.post('/api/register', files).json())

# check_user 接口
assert c.get('/api/check_user', {'user_id': 'alice'}).json()['exists'] is True
assert c.get('/api/check_user', {'user_id': 'nobody'}).json()['exists'] is False
print('check_user: OK')

# 覆盖注册 alice
files = audio_files(220, seed=1, n=N_REG)
files['user_id'] = 'alice'
check('覆盖注册alice', '用户 alice 注册成功！', c.post('/api/register', files).json())

# 分支 2: 指定 ID + 同一说话人音频 -> 匹配
files = audio_files(220, seed=1, n=N_TEST)
files.update({'user_id': 'alice', 'threshold': '0.7'})
check('指定ID匹配', '声纹匹配！', c.post('/api/test', files).json())

# 分支 3: 指定 ID + 不同音频 -> 不匹配
files = audio_files(750, seed=100, n=N_TEST)
files.update({'user_id': 'alice', 'threshold': '0.7'})
check('指定ID不匹配', '声纹不匹配！', c.post('/api/test', files).json())

# 分支 4: 指定未注册 ID
files = audio_files(220, seed=1, n=N_TEST)
files.update({'user_id': 'nobody', 'threshold': '0.7'})
check('指定未注册ID', '该用户ID未注册', c.post('/api/test', files).json())

# 分支 5: 未指定 ID -> 匹配到最大且超阈值的用户
files = audio_files(750, seed=100, n=N_TEST)
files.update({'user_id': '', 'threshold': '0.7'})
check('未指定ID匹配', '匹配到用户-(bob)', c.post('/api/test', files).json())

# 分支 6: 未指定 ID + 全部低于阈值
files = audio_files(475, seed=555, n=N_TEST)
files.update({'user_id': '', 'threshold': '0.999'})
check('未指定ID未匹配', '未匹配到用户声纹数据！', c.post('/api/test', files).json())

# 参数校验
assert c.post('/api/test', {'user_id': '', 'threshold': '1.5'}).status_code == 400
data = audio_files(220, seed=1, n=N_REG)
data['user_id'] = ''
assert c.post('/api/register', data).status_code == 400  # 空 user_id
print('参数校验: OK')

print()
all_ok = True
for name, ok, expected, actual, score in results:
    mark = 'PASS' if ok else 'FAIL'
    extra = f' (相似度={score})' if score is not None else ''
    print(f'[{mark}] {name}: 期望="{expected}" 实际="{actual}"{extra}')
    all_ok = all_ok and ok

print()
print('全部通过' if all_ok else '存在失败项')
raise SystemExit(0 if all_ok else 1)
