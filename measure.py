"""各モデルの処理時間を実測する。Ollamaの応答に含まれる timing(ns) を読む。
Stage1(qwen3.5 描写, 画像入力) と Stage2(calm3-RP 毒舌, テキスト) を各2回。"""
import sys
import base64
import io
import httpx
from PIL import Image

sys.path.insert(0, "/home/ebuchi/roastbot")
import app  # DESCRIBE_SYSTEM / ROAST_SYSTEM / モデル名 / OLLAMA_URL を再利用

OLLAMA = app.OLLAMA_URL


def img_b64(path):
    im = Image.open(path).convert("RGB")
    im.thumbnail((app.MAX_IMAGE_SIDE, app.MAX_IMAGE_SIDE))
    buf = io.BytesIO()
    im.save(buf, format="JPEG", quality=88)
    return base64.b64encode(buf.getvalue()).decode()


def call(model, system, user, images=None):
    msg = {"role": "user", "content": user}
    if images:
        msg["images"] = images
    payload = {"model": model, "stream": False,
               "messages": [{"role": "system", "content": system}, msg],
               "options": {"temperature": 0.5}}
    r = httpx.post(f"{OLLAMA}/api/chat", json=payload, timeout=600)
    r.raise_for_status()
    return r.json()


def report(tag, j):
    g = lambda k: j.get(k, 0) / 1e9
    ev = j.get("eval_count", 0)
    evd = g("eval_duration")
    toks = ev / evd if evd else 0
    print(f"[{tag}]")
    print(f"   total        : {g('total_duration'):6.2f} s")
    print(f"   model load   : {g('load_duration'):6.2f} s")
    print(f"   prompt処理   : {g('prompt_eval_duration'):6.2f} s "
          f"({j.get('prompt_eval_count', 0)} tok)")
    print(f"   生成         : {evd:6.2f} s ({ev} tok, {toks:4.1f} tok/s)")


beer = img_b64("/home/ebuchi/roastbot/real_beer.jpg")
desc = "白いグラスに黄金色のラガービールが注がれ、王冠ロゴが見える。バーカウンターに瓶が並ぶ。"

print("=== Stage1: 描写  model =", app.DESCRIBE_MODEL, "===")
report("1回目(コールド)", call(app.DESCRIBE_MODEL, app.DESCRIBE_SYSTEM,
                              "この画像に何が写っているか説明して。", images=[beer]))
report("2回目(ウォーム)", call(app.DESCRIBE_MODEL, app.DESCRIBE_SYSTEM,
                              "この画像に何が写っているか説明して。", images=[beer]))

print("\n=== Stage2: 毒舌  model =", app.ROAST_MODEL, "===")
report("1回目(コールド)", call(app.ROAST_MODEL, app.ROAST_SYSTEM, f"説明: {desc}"))
report("2回目(ウォーム)", call(app.ROAST_MODEL, app.ROAST_SYSTEM, f"説明: {desc}"))
