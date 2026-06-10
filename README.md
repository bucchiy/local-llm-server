# Spark Roast API

LAN内向けのLLM推論API。LINEから来た画像を「客観描写 → なんJ毒舌コメント」の2段で処理する。

```
[別サーバー: LINE webhook] --画像--> [Spark: POST /roast_b64] --コメント--> LINEへ返信
```

## 構成
- 推論: Ollama (rootless, `~/.local/bin/ollama`) + `huihui_ai/qwen3.5-abliterated:35b`
  （ガードレール解除版・マルチモーダル。画像を見て、毒舌も渋らない）
- API: FastAPI + uvicorn（`app.py`）。`0.0.0.0:8080` で待受、Bearerトークン認証。
- モデルは1個で Stage1(描写) と Stage2(毒舌) の両方を担当。

## 起動
```bash
# 1) Ollama serve（未起動なら）
OLLAMA_HOST=127.0.0.1:11434 nohup ~/.local/bin/ollama serve > ~/.ollama-serve.log 2>&1 &

# 2) API
/home/ebuchi/roastbot/run.sh
```

## エンドポイント
| メソッド/パス | 入力 | 用途 |
|---|---|---|
| `GET /health` | なし | 稼働確認 |
| `POST /roast` | multipart `image`=ファイル | 動作テスト・webhook |
| `POST /roast_b64` | JSON `{"image_b64": "..."}` | webhook用 |

認証: `Authorization: Bearer <ROAST_API_TOKEN>`（`.env`に格納）

### テスト例
```bash
TOKEN=$(grep ROAST_API_TOKEN /home/ebuchi/roastbot/.env | cut -d= -f2)
curl -s -X POST http://127.0.0.1:8080/roast \
  -H "Authorization: Bearer $TOKEN" \
  -F image=@/path/to/photo.jpg | python3 -m json.tool
```

## 別サーバー側（LINE webhook）
`webhook_reference.py` を公開HTTPSサーバーに置いて動かす。詳細はファイル冒頭のコメント参照。

## セキュリティ（LAN公開時）
- APIは `0.0.0.0:8080`。`.env` のBearerトークンで保護。
- ファイアウォールでLANサブネットに限定する例:
  `sudo ufw allow from 192.168.0.0/24 to any port 8080`
- Ollama本体(11434)は `127.0.0.1` のまま（外部非公開）。APIからのみ叩く。
- このポートをインターネットに公開しない（ルータのポート開放はしない）。

## チューニング
- 毒のキレ: `app.py` の `ROAST_SYSTEM` を編集。
- カオス度: Stage2の `temperature`(既定1.1) を上げ下げ。
- モデル差し替え: `.env` の `ROAST_MODEL` を変更（例 `:27b` で高速化、`calm3-22b-rp` 等）。
