"""Groqの描写を直接叩いて、所要時間・実トークン数・コストを実測する。
.env を読み込んだ状態で実行すること（GROQ_API_KEY 等）。APIキーは出力しない。"""
import os
import sys
import time
import base64
import io
import httpx
from PIL import Image

sys.path.insert(0, "/home/ebuchi/roastbot")
import app  # prepare_image / DESCRIBE_SYSTEM / GROQ_* を再利用

KEY = os.environ["GROQ_API_KEY"]
MODEL = os.environ.get("GROQ_DESCRIBE_MODEL", "meta-llama/llama-4-scout-17b-16e-instruct")
URL = os.environ.get("GROQ_URL", "https://api.groq.com/openai/v1/chat/completions")
IN_PRICE, OUT_PRICE = 0.11, 0.34  # $/100万tok (Llama4 Scout)


def img_b64(path):
    im = Image.open(path).convert("RGB")
    im.thumbnail((app.MAX_IMAGE_SIDE, app.MAX_IMAGE_SIDE))
    buf = io.BytesIO()
    im.save(buf, format="JPEG", quality=88)
    return base64.b64encode(buf.getvalue()).decode()


def run(path):
    b64 = img_b64(path)
    payload = {
        "model": MODEL, "temperature": 0.3,
        "messages": [
            {"role": "system", "content": app.DESCRIBE_SYSTEM},
            {"role": "user", "content": [
                {"type": "text", "text": "この画像に何が写っているか説明して。"},
                {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64}"}},
            ]},
        ],
    }
    t0 = time.time()
    r = httpx.post(URL, json=payload, headers={"Authorization": f"Bearer {KEY}"}, timeout=120)
    dt = time.time() - t0
    r.raise_for_status()
    j = r.json()
    u = j.get("usage", {})
    pin, pout = u.get("prompt_tokens", 0), u.get("completion_tokens", 0)
    cost = pin * IN_PRICE / 1e6 + pout * OUT_PRICE / 1e6
    print(f"■ {os.path.basename(path)}")
    print(f"   時間       : {dt:.2f} 秒")
    print(f"   入力tok    : {pin}  (画像込み)")
    print(f"   出力tok    : {pout}")
    print(f"   コスト/枚  : ${cost:.6f}  (≒ {cost*150:.4f}円)")
    print(f"   描写       : {j['choices'][0]['message']['content'].strip()[:160]}")
    print()


for p in ["/home/ebuchi/roastbot/real_beer.jpg",
          "/home/ebuchi/roastbot/real_ramen.jpg",
          "/home/ebuchi/roastbot/real_salad.jpg"]:
    run(p)
