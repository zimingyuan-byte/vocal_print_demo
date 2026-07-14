import logging
import shutil
import tempfile
from urllib.parse import quote

import numpy as np
from django.conf import settings
from django.http import JsonResponse
from django.shortcuts import render
from django.views.decorators.http import require_GET, require_POST

from . import storage
from .inference import infer

logger = logging.getLogger('vpr')


def _user_dir_name(user_id: str) -> str:
    """用户ID可以是任意字符串，转成文件系统安全的目录名（百分号编码）。"""
    return quote(user_id, safe='')


def _cosine_similarity(a, b) -> float:
    va = np.asarray(a, dtype=np.float64)
    vb = np.asarray(b, dtype=np.float64)
    denom = np.linalg.norm(va) * np.linalg.norm(vb)
    if denom < 1e-10:
        return 0.0
    return float(np.dot(va, vb) / denom)


def _save_uploaded_wavs(request, target_dir) -> int:
    """把请求中的 audio_* 文件按序号保存为 text_XX.wav，返回保存数量。"""
    files = [(name, f) for name, f in request.FILES.items() if name.startswith('audio_')]
    files.sort(key=lambda item: int(item[0].split('_')[1]))
    for name, f in files:
        idx = int(name.split('_')[1])
        dest = target_dir / f'text_{idx + 1:02d}.wav'
        with open(dest, 'wb') as out:
            for chunk in f.chunks():
                out.write(chunk)
    return len(files)


def index(request):
    config = storage.load_config()
    return render(request, 'vpr/index.html', {
        'register_texts': config['register_texts'],
        'test_texts': config['test_texts'],
        'audio': config['audio'],
        'default_threshold': settings.VPR_DEFAULT_THRESHOLD,
    })


@require_GET
def check_user(request):
    user_id = request.GET.get('user_id', '').strip()
    if not user_id:
        return JsonResponse({'ok': False, 'message': '用户ID不能为空'}, status=400)
    return JsonResponse({'ok': True, 'exists': storage.user_exists(user_id)})


@require_POST
def register(request):
    user_id = request.POST.get('user_id', '').strip()
    if not user_id:
        return JsonResponse({'ok': False, 'message': '用户ID不能为空'}, status=400)

    expected = len(storage.load_config()['register_texts'])

    user_dir = settings.VPR_REGISTERED_DIR / _user_dir_name(user_id)
    try:
        # 覆盖式注册：先清空旧音频
        if user_dir.exists():
            shutil.rmtree(user_dir)
        user_dir.mkdir(parents=True, exist_ok=True)

        saved = _save_uploaded_wavs(request, user_dir)
        if saved == 0 or (expected and saved != expected):
            shutil.rmtree(user_dir, ignore_errors=True)
            return JsonResponse(
                {'ok': False, 'message': f'音频数量不正确，应为 {expected} 段，实际收到 {saved} 段'},
                status=400)

        feature = infer(str(user_dir))
        storage.save_feature(user_id, feature)
    except Exception:
        logger.exception('注册失败 | 用户ID=%s', user_id)
        return JsonResponse({'ok': False, 'message': '注册失败，请查看后台日志'}, status=500)

    logger.info('注册成功 | 用户ID=%s | 音频段数=%d | 特征维度=%d', user_id, saved, len(feature))
    return JsonResponse({'ok': True, 'message': f'用户 {user_id} 注册成功！'})


@require_POST
def test(request):
    user_id = request.POST.get('user_id', '').strip()
    try:
        threshold = float(request.POST.get('threshold', settings.VPR_DEFAULT_THRESHOLD))
    except ValueError:
        return JsonResponse({'ok': False, 'message': '阈值格式不正确'}, status=400)
    if not (0.0 <= threshold <= 1.0):
        return JsonResponse({'ok': False, 'message': '阈值必须在 0-1 之间'}, status=400)

    expected = len(storage.load_config()['test_texts'])
    tmp_dir = tempfile.mkdtemp(prefix='vpr_test_')
    try:
        from pathlib import Path
        saved = _save_uploaded_wavs(request, Path(tmp_dir))
        if saved == 0 or (expected and saved != expected):
            return JsonResponse(
                {'ok': False, 'message': f'音频数量不正确，应为 {expected} 段，实际收到 {saved} 段'},
                status=400)

        feature = infer(tmp_dir)
    except Exception:
        logger.exception('测试推理失败 | 输入用户ID=%s', user_id or '(未指定)')
        return JsonResponse({'ok': False, 'message': '测试失败，请查看后台日志'}, status=500)
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)

    registered = storage.load_features()

    if user_id:
        # 指定 ID：仅与该 ID 的注册特征比较
        if user_id not in registered:
            logger.info('测试 | 指定用户ID=%s | 阈值=%.4f | 结果=该用户ID未注册', user_id, threshold)
            return JsonResponse({'ok': True, 'matched': False, 'message': '该用户ID未注册'})
        score = _cosine_similarity(feature, registered[user_id])
        matched = score >= threshold
        message = '声纹匹配！' if matched else '声纹不匹配！'
        logger.info('测试 | 指定用户ID=%s | 阈值=%.4f | 相似度=%.6f | 结果=%s',
                    user_id, threshold, score, message)
        return JsonResponse({'ok': True, 'matched': matched, 'score': round(score, 6),
                             'message': message})

    # 未指定 ID：与全部注册特征比较
    if not registered:
        logger.info('测试 | 未指定用户ID | 阈值=%.4f | 结果=无声纹注册数据，无法匹配！', threshold)
        return JsonResponse({'ok': True, 'matched': False, 'message': '无声纹注册数据，无法匹配！'})

    scores = {uid: _cosine_similarity(feature, feat) for uid, feat in registered.items()}
    scores_text = ', '.join(f'{uid}={s:.6f}' for uid, s in
                            sorted(scores.items(), key=lambda kv: kv[1], reverse=True))
    best_id, best_score = max(scores.items(), key=lambda kv: kv[1])

    if best_score >= threshold:
        message = f'匹配到用户-({best_id})'
        logger.info('测试 | 未指定用户ID | 阈值=%.4f | 各用户相似度: %s | 结果=%s',
                    threshold, scores_text, message)
        return JsonResponse({'ok': True, 'matched': True, 'user_id': best_id,
                             'score': round(best_score, 6), 'message': message})

    logger.info('测试 | 未指定用户ID | 阈值=%.4f | 各用户相似度: %s | 结果=未匹配到用户声纹数据！',
                threshold, scores_text)
    return JsonResponse({'ok': True, 'matched': False, 'message': '未匹配到用户声纹数据！'})
