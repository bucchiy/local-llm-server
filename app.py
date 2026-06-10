"""
Spark Roast API — LAN内向けのLLM推論オーケストレーションAPI。

  POST /roast      multipart form  field "image" に画像ファイル（テスト・webhook両用）
  POST /roast_b64  JSON {"image_b64": "..."}（base64・webhook用）
  GET  /health     稼働確認

処理は2段:
  Stage1: 画像 → 客観描写（低温で事実ベース）
  Stage2: 描写 → なんJ毒舌コメント（高温でカオス）
両ステージとも Ollama 上の1モデル（既定: huihui_ai/qwen3.5-abliterated:35b）を使用。

環境変数:
  OLLAMA_URL        既定 http://127.0.0.1:11434
  ROAST_MODEL       既定 huihui_ai/qwen3.5-abliterated:35b
  ROAST_API_TOKEN   設定すると Authorization: Bearer <token> を要求
  ROAST_TIMEOUT     Ollama呼び出しのタイムアウト秒（既定300）
"""
import os
import re
import io
import base64
import asyncio

import httpx
from PIL import Image
from fastapi import FastAPI, File, UploadFile, Header, HTTPException
from pydantic import BaseModel

OLLAMA_URL = os.environ.get("OLLAMA_URL", "http://127.0.0.1:11434")
DESCRIBE_MODEL = os.environ.get("DESCRIBE_MODEL", "huihui_ai/qwen3.5-abliterated:35b")
ROAST_MODEL = os.environ.get("ROAST_MODEL", "hf.co/Aratako/calm3-22b-RP-v3-GGUF:Q6_K")
API_TOKEN = os.environ.get("ROAST_API_TOKEN", "")
REQUEST_TIMEOUT = float(os.environ.get("ROAST_TIMEOUT", "600"))
MAX_IMAGE_SIDE = int(os.environ.get("ROAST_MAX_IMAGE_SIDE", "1024"))

# モデルをメモリに常駐させ続ける値（-1=無期限）。初回以降のコールドロードを消す。
_KA = os.environ.get("OLLAMA_KEEP_ALIVE_REQ", "-1")
try:
    KEEP_ALIVE = int(_KA)
except ValueError:
    KEEP_ALIVE = _KA  # 例: "30m"

# Stage1(描写)のバックエンド。"ollama"=ローカルqwen / "groq"=クラウド高速ビジョン
DESCRIBE_BACKEND = os.environ.get("DESCRIBE_BACKEND", "ollama").lower()
GROQ_API_KEY = os.environ.get("GROQ_API_KEY", "")
GROQ_URL = os.environ.get("GROQ_URL", "https://api.groq.com/openai/v1/chat/completions")
GROQ_DESCRIBE_MODEL = os.environ.get(
    "GROQ_DESCRIBE_MODEL", "meta-llama/llama-4-scout-17b-16e-instruct")
# キー未設定なら自動でローカルにフォールバック（壊れない）
USE_GROQ_DESCRIBE = DESCRIBE_BACKEND == "groq" and bool(GROQ_API_KEY)

# システムプロンプトは外部ファイル(prompts/)から読み込む。
#   prompts/<name>.txt があればそれを使い、無ければ <name>.example.txt にフォールバック。
#   個人用にカスタムした <name>.txt は .gitignore で除外される（git履歴に残らない）。
PROMPT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "prompts")


def load_prompt(name: str) -> str:
    for fn in (f"{name}.txt", f"{name}.example.txt"):
        path = os.path.join(PROMPT_DIR, fn)
        if os.path.exists(path):
            with open(path, encoding="utf-8") as f:
                return f.read().strip()
    raise FileNotFoundError(f"prompt file not found for: {name}")


DESCRIBE_SYSTEM = load_prompt("describe_system")  # Stage1: 画像→客観描写
ROAST_SYSTEM = load_prompt("roast_system")        # Stage2: 描写→なんJ毒舌

# 思考モデルが <think>...</think> を吐いた場合に除去する
THINK_RE = re.compile(r"<think>.*?</think>", re.DOTALL | re.IGNORECASE)
# 出力先頭に「コメント:」「Comment:」等のラベルが漏れた場合に除去
LABEL_RE = re.compile(r"^\s*(コメント|comment)\s*[:：]\s*", re.IGNORECASE)


def strip_think(text: str) -> str:
    return THINK_RE.sub("", text).strip()


def clean_comment(text: str) -> str:
    text = strip_think(text)
    # 「説明:…コメント: xxx」のようにラベルごと返ってきたら最後の「コメント:」以降を採用
    labels = list(re.finditer(r"(コメント|comment)\s*[:：]\s*", text, re.IGNORECASE))
    if labels:
        text = text[labels[-1].end():]
    # 「説明:」「タグ:」をそのまま返した行は丸写しなので除去
    text = re.sub(r"^\s*(説明|タグ|description)\s*[:：].*?(\n|$)", "", text,
                  flags=re.IGNORECASE)
    return text.strip()


def prepare_image(raw: bytes) -> str:
    """大きい画像をVLM向けに縮小・JPEG化してbase64で返す（処理高速化）。"""
    img = Image.open(io.BytesIO(raw)).convert("RGB")
    img.thumbnail((MAX_IMAGE_SIDE, MAX_IMAGE_SIDE))
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=88)
    return base64.b64encode(buf.getvalue()).decode()


app = FastAPI(title="Spark Roast API")


async def _warmup() -> None:
    """起動時に両モデルを先読みしてメモリ常駐させ、ユーザー初回のコールドロードを消す。"""
    models = {ROAST_MODEL}
    if not USE_GROQ_DESCRIBE:
        models.add(DESCRIBE_MODEL)  # Groq描写ならローカルqwenは常駐不要（29GB節約）
    async with httpx.AsyncClient(timeout=600) as client:
        for model in models:
            try:
                await client.post(f"{OLLAMA_URL}/api/chat", json={
                    "model": model,
                    "messages": [{"role": "user", "content": "hi"}],
                    "stream": False,
                    "keep_alive": KEEP_ALIVE,
                    "options": {"num_predict": 1},
                })
            except Exception:
                pass


@app.on_event("startup")
async def _on_startup() -> None:
    asyncio.create_task(_warmup())  # 非ブロッキングで裏読み込み


def check_auth(authorization: str) -> None:
    if API_TOKEN and authorization != f"Bearer {API_TOKEN}":
        raise HTTPException(status_code=401, detail="unauthorized")


async def ollama_chat(client, model, system, user_text, images=None,
                      temperature=0.8, top_p=0.95, repeat_penalty=1.15):
    user_msg = {"role": "user", "content": user_text}
    if images:
        user_msg["images"] = images  # Ollamaは生のbase64文字列リストを受け取る
    payload = {
        "model": model,
        "messages": [{"role": "system", "content": system}, user_msg],
        "stream": False,
        "keep_alive": KEEP_ALIVE,
        "options": {
            "temperature": temperature,
            "top_p": top_p,
            "repeat_penalty": repeat_penalty,
        },
    }
    r = await client.post(f"{OLLAMA_URL}/api/chat", json=payload)
    r.raise_for_status()
    return strip_think(r.json()["message"]["content"])


async def groq_describe(client, image_b64):
    """Stage1(描写)をGroqの高速ビジョンに投げる。OpenAI互換・画像はdata URLで送る。"""
    payload = {
        "model": GROQ_DESCRIBE_MODEL,
        "temperature": 0.3,
        "messages": [
            {"role": "system", "content": DESCRIBE_SYSTEM},
            {"role": "user", "content": [
                {"type": "text", "text": "この画像に何が写っているか説明して。"},
                {"type": "image_url",
                 "image_url": {"url": f"data:image/jpeg;base64,{image_b64}"}},
            ]},
        ],
    }
    r = await client.post(
        GROQ_URL, json=payload,
        headers={"Authorization": f"Bearer {GROQ_API_KEY}"})
    r.raise_for_status()
    return strip_think(r.json()["choices"][0]["message"]["content"])


async def run_pipeline(image_b64: str):
    async with httpx.AsyncClient(timeout=REQUEST_TIMEOUT) as client:
        if USE_GROQ_DESCRIBE:
            description = await groq_describe(client, image_b64)
        else:
            description = await ollama_chat(
                client,
                DESCRIBE_MODEL,
                DESCRIBE_SYSTEM,
                "この画像に何が写っているか説明して。",
                images=[image_b64],
                temperature=0.3,
            )
        raw = await ollama_chat(
            client,
            ROAST_MODEL,
            ROAST_SYSTEM,
            f"説明: {description}",
            temperature=0.85,
            top_p=0.9,
            repeat_penalty=1.1,
        )
        comment = clean_comment(raw)
        if not comment:  # 説明の丸写し等で空になったら一度だけ振り直す
            raw = await ollama_chat(
                client,
                ROAST_MODEL,
                ROAST_SYSTEM,
                f"説明: {description}\n↑これに一言ツッコミだけ。説明は繰り返すな。",
                temperature=1.0,
                top_p=0.92,
                repeat_penalty=1.1,
            )
            comment = clean_comment(raw) or "ノーコメントで草"
    return description, comment


class B64In(BaseModel):
    image_b64: str


@app.get("/health")
async def health():
    return {
        "ok": True,
        "describe_backend": "groq" if USE_GROQ_DESCRIBE else "ollama",
        "describe_model": GROQ_DESCRIBE_MODEL if USE_GROQ_DESCRIBE else DESCRIBE_MODEL,
        "roast_model": ROAST_MODEL,
    }


@app.post("/roast")
async def roast(image: UploadFile = File(...), authorization: str = Header("")):
    check_auth(authorization)
    raw = await image.read()
    description, comment = await run_pipeline(prepare_image(raw))
    return {"description": description, "comment": comment}


@app.post("/roast_b64")
async def roast_b64(body: B64In, authorization: str = Header("")):
    check_auth(authorization)
    raw = base64.b64decode(body.image_b64)
    description, comment = await run_pipeline(prepare_image(raw))
    return {"description": description, "comment": comment}
