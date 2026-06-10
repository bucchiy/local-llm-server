#!/home/ebuchi/roastbot/.venv/bin/python
"""
Stage2(毒舌LLM = calm3)のシステムプロンプト調整専用ツール。
画像・VLM・Groqは一切通さず、"VLMが出しそうな説明文サンプル" を直接LLMに食わせて、
どんなツッコミが返るかだけを高速に確認する。

使い方:
  1) app.py の ROAST_SYSTEM を編集する
  2) ./tune_roast.py            # 全パターンを各2回 流す
     ./tune_roast.py 3          # 各3回（回数は引数で変えられる）
  3) 気に入るまで 1-2 を繰り返す
  4) 反映: ./roastbot.sh restart  （稼働中APIに新プロンプトを読ませる）

※ ここで使う ROAST_SYSTEM / ROAST_MODEL / clean_comment は app.py から読み込むので、
  app.py を直すだけで挙動が反映される（プロンプトの単一ソース）。
※ 試したい "説明文パターン" は下の SAMPLES を自由に追加・編集する。
"""
import sys
import asyncio

import httpx

sys.path.insert(0, "/home/ebuchi/roastbot")
import app  # ROAST_SYSTEM / ROAST_MODEL / ollama_chat / clean_comment を再利用

# run_pipeline と同じサンプリング設定（本番の挙動に合わせる）
TEMP, TOP_P, REP = 0.85, 0.9, 1.1

# ── VLMの出力（説明文）サンプル。ここを増やせば検証パターンが増える ──
SAMPLES = [
    "白いグラスに黄金色のビールが注がれ、王冠ロゴが見える。バーカウンターに瓶が並ぶ。",
    "白い皿にシーザーサラダ。チキン、レタス、パルメザンチーズ、ゆで卵が乗っている。",
    "丼に豚骨ラーメン。チャーシュー、海苔、ネギ、メンマ。野菜は少なめ。",
    "ご飯、焼き魚、ほうれん草のおひたし、味噌汁、納豆のバランスの良い定食。",
    "皿に唐揚げが山盛り。横にハイボールの缶。野菜は写っていない。",
    "コンビニのカゴにエナジードリンク3本とカップ麺とポテチが入っている。",
    "高級寿司の盛り合わせ。大トロ、ウニ、いくら。照明にこだわった映え写真。",
    "皿にサラダだけ。葉物野菜とミニトマト。肉も魚も乗っていない。",
    "焼肉。カルビとハラミが網で大量に焼かれ、ビールのジョッキもある。",
    "パンケーキにホイップクリームとフルーツ、シロップたっぷりのスイーツ。",
]


async def roast(client, desc):
    raw = await app.ollama_chat(
        client, app.ROAST_MODEL, app.ROAST_SYSTEM, f"説明: {desc}",
        temperature=TEMP, top_p=TOP_P, repeat_penalty=REP)
    return app.clean_comment(raw)


async def main(n):
    print(f"model = {app.ROAST_MODEL}   各パターン{n}回\n" + "=" * 60)
    async with httpx.AsyncClient(timeout=120) as client:
        for desc in SAMPLES:
            print(f"■ {desc}")
            for _ in range(n):
                try:
                    c = await roast(client, desc)
                    print("   →", c if c else "(空: 説明丸写し等)")
                except Exception as e:  # noqa: BLE001
                    print("   (失敗)", e)
            print()


if __name__ == "__main__":
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 2
    asyncio.run(main(n))
