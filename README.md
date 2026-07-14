# 声纹识别 Web 应用

基于 Python + Django 的声纹注册 / 测试系统。页面上半部分为**声纹注册**，下半部分为**声纹测试**，浏览器端直接录制 16kHz / 16bit / 单声道 WAV 音频。

## 快速开始

```bash
pip install -r requirements.txt
python manage.py runserver 0.0.0.0:8000
```

本机访问 http://127.0.0.1:8000/ ，其他主机访问 http://<本机IP>:8000/ （`ALLOWED_HOSTS` 已设为 `*`，注意放行防火墙 8000 端口）。

> 注意：浏览器录音（getUserMedia）要求安全上下文。本机 localhost 可直接使用；其他主机通过 HTTP 访问时，Chrome/Edge 需要在
> `chrome://flags/#unsafely-treat-insecure-origin-as-secure` 中添加 `http://<本机IP>:8000` 并重启浏览器，或按下节配置 HTTPS。

## 配置 HTTPS（供其他主机录音访问）

其他主机需要经 HTTPS 访问才能正常使用麦克风。开发/内网环境推荐用 `django-extensions` 的 `runserver_plus` 启动自签名 HTTPS 服务：

### 1. 安装依赖

```bash
pip install django-extensions Werkzeug pyOpenSSL
```

项目的 `settings.py` 会自动检测：装了 `django-extensions` 即启用，无需改代码。

### 2. 启动 HTTPS 服务

```bash
python manage.py runserver_plus --cert-file cert.pem --key-file key.pem 0.0.0.0:8443
```

首次启动时若 `cert.pem` / `key.pem` 不存在会自动生成自签名证书。其他主机访问：

```
https://<本机IP>:8443/
```

### 3. 浏览器信任自签名证书

自签名证书会触发浏览器安全警告，点击"高级 → 继续前往"即可；之后录音功能正常可用。

若希望消除警告，可用 [mkcert](https://github.com/FiloSottile/mkcert) 签发本地受信任证书：

```bash
mkcert -install                # 首次执行，安装本地 CA
mkcert <本机IP> localhost      # 生成证书，得到 xxx.pem / xxx-key.pem
python manage.py runserver_plus --cert-file xxx.pem --key-file xxx-key.pem 0.0.0.0:8443
```

其他主机访问时，需要把 mkcert 的根证书（`mkcert -CAROOT` 目录下的 `rootCA.pem`）导入该主机的受信任根证书列表。

### 生产部署

正式环境不要使用 runserver / runserver_plus，建议用 nginx 反向代理 + 正式证书（如 Let's Encrypt）终结 TLS，后端跑 `waitress`/`gunicorn`，并在 `settings.py` 中按需收紧 `ALLOWED_HOSTS`、设置 `CSRF_TRUSTED_ORIGINS = ["https://你的域名"]` 和 `SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")`。

## 配置文件 config.json

位于项目根目录，JSON 格式，修改后刷新页面即生效（无需重启服务）：

```json
{
    "register_texts": ["注册时朗读的文本1", "文本2", "..."],
    "test_texts": ["测试时朗读的文本1", "..."],
    "audio": {
        "channels": 1,
        "sample_width_bits": 16,
        "sample_rate": 16000
    }
}
```

- `register_texts` / `test_texts`：注册、测试各自的录音文本，数量不限。
- `audio`：录音规格。采样率任意；位宽支持 8 / 16 / 32；浏览器端录制固定为单声道。

## 功能说明

### 声纹注册
1. 输入用户ID（必填，任意字符串）。
2. 按页面给出的文本逐条录音（`config.json` 的 `register_texts`）。
3. 提交后音频保存到 `data/registered/<用户ID>/`，调用推理函数获取声纹特征，写入 `data/features.tsv`（每行：`用户ID\t特征值1\t特征值2...`，制表符连接）。
4. 若该 ID 已注册，会弹窗确认后覆盖。

### 声纹测试
1. 用户ID 可选填；阈值默认 0.7（范围 0-1）。
2. 录音提交后音频存入临时目录，推理得到特征后按余弦相似度比对：
   - 指定 ID：未注册提示"该用户ID未注册"；相似度 ≥ 阈值输出"声纹匹配！"，否则"声纹不匹配！"。
   - 未指定 ID：与全部注册用户比对，输出相似度最大且 ≥ 阈值的用户"匹配到用户-(用户ID)"；全部低于阈值输出"未匹配到用户声纹数据！"；无注册数据输出"无声纹注册数据，无法匹配！"。

### 日志
测试/注册过程记录在 `logs/vpr.log`（含每个用户的相似度得分与结论），滚动日志总量上限 50M（10M × 5 个文件）。

## 替换真实声纹模型

当前 [vpr/inference.py](vpr/inference.py) 中的 `infer(audio_dir: str) -> list[float]` 为 mock 实现（基于音频采样统计的确定性伪特征）。替换真实模型时保持函数签名不变、重写内部实现即可。

## 目录结构

```
vocal_print/
├── manage.py
├── requirements.txt
├── config.json               # 配置：注册/测试文本、音频规格
├── vocal_print/              # Django 项目配置
├── vpr/                      # 应用：接口、推理、存储、前端
├── data/
│   ├── registered/<用户ID>/  # 注册音频
│   └── features.tsv          # 声纹特征库
└── logs/vpr.log              # 运行日志
```
