---
name: adopting-third-party-skills
description: Use when a skill chosen for scriptification belongs to someone else (Anthropic, another plugin author) and cannot be edited, when the user wants their own modified copy of a third-party skill, or when checking whether the original of such a copy has changed ("他の人のスキルを自分用に", "自分用の版", "元のスキルの更新を確認").
license: MIT
---

# Adopting Third-Party Skills

## Overview

書き換えられない他の人のスキルを、ライセンスを守ったうえで「自分用の版」として別名で複製し、スクリプト化できる状態にする。あわせて、元のスキルの更新を見落とさない仕組みを残す。

**開始時に宣言する：**「adopting-third-party-skills スキルで、{{元のスキル}} の自分用の版を作ります。」

`<このスキルのフォルダ>` は、このスキルを読み込んだときに示されるスキルのフォルダ（Base directory）を指す。スクリプトはそこからの絶対パスで実行する。

## Checklist

1. **ライセンスを確かめる** — 試し実行で、見つかったライセンスを確かめる

   ```bash
   python3 "<このスキルのフォルダ>/scripts/fork_skill.py" <元のスキル> --name <新しい名前> --dry-run
   ```
   終了コード1（制限のあるライセンス、またはライセンスなし）の場合は止まり、ライセンスの本文をユーザーに見せる。ユーザーが「自分用に改変して使ってよい」と確かめたときだけ `--license-checked` を付ける。AI が代わりに判断しない
2. **名前を決める** — 元の名前と区別できる英小文字とハイフンの名前（例：`my-git-workspace`）。ユーザーに確認する
3. **複製する** — `--dry-run` を外して実行する。自分用の版のフォルダ、`UPSTREAM.json`（出どころとファイルの記録）、`ATTRIBUTION.md`（帰属の表示）、元のライセンスファイル、アップロード用の zip ができる
4. **置き場所を案内する**
   - Claude のアプリ：カスタマイズ → スキル から zip をアップロードする
   - Claude Code：既定の置き場所（`~/.claude/skills`）にそのまま置かれる
5. **元のスキルをオフにするよう伝える** — 両方がオンだと、同じ場面でどちらが使われるか分からない。オフにするのはユーザーの操作
6. **次のスキルに渡す** — 自分用の版を対象に designing-layered-scripts を使う

## 元のスキルの更新を確かめる

```bash
python3 "<このスキルのフォルダ>/scripts/check_upstream.py" <自分用の版のフォルダ> [...] --diff
```

- 終了コード0：変化なし。1：変化あり（差分をユーザーに見せ、取り込むかを決めてもらう）。2：元のスキルが見つからない
- 取り込みが済んだら `--update` で記録を更新する
- 定期的な棚卸し（auditing-skills-for-scripts）のたびに、自分用の版すべてに対して実行する

## 最後に書くこと

返答の最後に、次の1〜2行を必ず書く。

- 確かめていないこと（例：ライセンスの本文の解釈は利用者が確認した、アップロード後の動作は未確認）
- ユーザーが知っておくべきリスク（例：元のスキルの更新は自動では届かない、元のスキルをオフにし忘れると両方が呼ばれる）

## Red Flags

| こう考えたら | 実際は |
|---|---|
| 「同期された写しを直接直せば早い」 | 同期のたびに元に戻る。別名の自分用の版を作る |
| 「たぶん改変してよいライセンスだろう」 | 判断するのはユーザー。制限があれば止めて本文を見せる |
| 「帰属の表示は要らないだろう」 | 元の作者とライセンスの表示は必ず残す（ATTRIBUTION.md と元のライセンスファイル） |
| 「元と同じ名前のままでいい」 | 同じ名前だと区別できず、どちらが呼ばれるか分からない |

## 次のステップ

**REQUIRED NEXT SKILL:** 自分用の版を対象に designing-layered-scripts を使う。
