# 設計例：テレワーク開始メール

## 現状のスキル（スクリプト化前）

AIが毎回、①今日の日付と曜日を調べる → ②Outlookを起動する → ③テンプレートを探す → ④新規下書きを作る → ⑤日付などを入力する → ⑥利用者に通知する、を手順書を読みながら実行している。

## 工程の判定

| 工程 | 区分 | 理由 |
|---|---|---|
| 日付・曜日の取得 | S | 標準ライブラリで決まった結果が出る |
| テンプレートの取得・差し込み | S | テンプレートをL0のテキストファイルにすれば単純な置換 |
| 宛先の決定 | S | L0の設定ファイルで固定 |
| Outlookで下書き作成 | S（難易度：中） | Windowsは COM（`Outlook.Application`）、macOSは AppleScript で操作できる。ただし新しいOutlook（New Outlook for Windows）は COM 非対応のため、利用者がクラシック版を使っているか設計時に確認する |
| 内容のチェック | S | 空欄・未置換の `{{ }}`・宛先形式・日付をルールで判定できる |
| 利用者への通知 | S | OSのデスクトップ通知 |
| 送信 | 対象外 | 既定は下書きまで。送信は利用者が確認して手で行う |

AIの工程はなし。AIは「実行して、終了コード1のときに内容を見せる」だけになる。

## 構成

```
telework-mail/
├─ config/
│   ├─ settings.json         # 宛先、CC、件名の形式、通知方法、OS
│   └─ template_start.txt    # 本文テンプレート（{{date}} {{weekday}} {{name}} を差し込む）
├─ 01_build_mail.py            # L1：日付・曜日を取得し、件名・本文・宛先を work/01_build_mail.json に出力
├─ 02_draft_outlook_win.ps1  # L1：Windows版。work/01_build_mail.json を読み、Outlookで下書きを作成して表示
├─ 02_draft_outlook_mac.applescript  # L1：macOS版
├─ 03_check_notify.py        # L2：work/01_build_mail.json をチェックし、問題なければ通知
├─ run_all.py                # L3：01 → 02 → 03 を順に実行（--dry-run / --from）
├─ scheduler/
│   ├─ register_win.ps1      # L4：平日8:30にrun_all.pyを実行するタスクを登録
│   └─ com.user.telework-mail.plist  # L4：macOSのlaunchd設定
├─ work/  logs/
```

## 部品の骨組み

以下は処理の中身を短く示したものです。実際には `scaffold_layers.py` で生成した骨組み（ファイル先頭の説明、`common.py` の利用、分かりやすいエラー表示、テスト）に、この中身を入れます。

**config/template_start.txt**
```
件名: 【テレワーク開始】{{date}}（{{weekday}}） {{name}}
本文:
お疲れさまです。{{name}}です。
本日{{date}}（{{weekday}}）はテレワークで業務を開始します。
よろしくお願いいたします。
```

**01_build_mail.py**
```python
import json, datetime, pathlib, sys
base = pathlib.Path(__file__).parent
cfg = json.loads((base / "config/settings.json").read_text(encoding="utf-8"))
today = datetime.date.today()
values = {"date": today.strftime("%m/%d"), "weekday": "月火水木金土日"[today.weekday()], "name": cfg["name"]}
text = (base / "config/template_start.txt").read_text(encoding="utf-8")
for k, v in values.items():
    text = text.replace("{{" + k + "}}", v)
subject, _, body = text.partition("\n本文:\n")
mail = {"to": cfg["to"], "cc": cfg.get("cc", []), "subject": subject.removeprefix("件名: ").strip(), "body": body.strip()}
(base / "work").mkdir(exist_ok=True)
(base / "work/01_build_mail.json").write_text(json.dumps(mail, ensure_ascii=False, indent=2), encoding="utf-8")
print("generated", mail["subject"])
```

**02_draft_outlook_win.ps1**（下書きを作って表示するだけで、送信はしない）
```powershell
param([switch]$DryRun)
$mail = Get-Content "$PSScriptRoot\work\01_build_mail.json" -Raw -Encoding UTF8 | ConvertFrom-Json
if ($DryRun) { "DRY-RUN: draft to $($mail.to -join ';')"; exit 0 }
try {
    $ol = New-Object -ComObject Outlook.Application
} catch {
    Write-Error "Outlookを操作できません。新しいOutlookではこの操作ができないため、クラシック版のOutlookに切り替えてください。"
    exit 2
}
$item = $ol.CreateItem(0)
$item.To = ($mail.to -join ";"); $item.CC = ($mail.cc -join ";")
$item.Subject = $mail.subject; $item.Body = $mail.body
$item.Save(); $item.Display()
```

**03_check_notify.py**
```python
import json, re, pathlib, sys, datetime
mail = json.loads((pathlib.Path(__file__).parent / "work/01_build_mail.json").read_text(encoding="utf-8"))
errors = []
if "{{" in mail["subject"] + mail["body"]: errors.append("未置換の差し込み項目があります")
if not all(re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", a) for a in mail["to"]): errors.append("宛先の形式が不正です")
if datetime.date.today().strftime("%m/%d") not in mail["subject"]: errors.append("件名の日付が今日ではありません")
if errors:
    print("\n".join(errors)); sys.exit(1)
# OSの通知（settings.jsonの通知方法で切り替える）
print("OK: 下書きを作成しました。確認して送信してください。")
```

2回実行したときに下書きが重複しないよう、01_build_mail.py の最初で `common.already_done("draft")` を確かめ、下書きを作ったら `common.mark_done("draft")` で記録する（規約 R9）。

**run_all.py**：`01_build_mail.py` → OSに応じた `02_draft_outlook_*` → `03_check_notify.py` の順に `subprocess.run` で呼び、終了コードが0でなければ止めてログに残す。`--dry-run` は各部品にそのまま渡す。

## スクリプト化後のSKILL.md（案）

```markdown
---
name: telework-mail
description: テレワーク開始メールの下書きを作るときに使う。
---
`python3 run_all.py` を実行する。
- 終了コード0：完了。「下書きを作成しました。確認して送信してください」と伝える
- 終了コード1：work/01_build_mail.json と出力された問題点をユーザーに見せて、直すか確認する
- 終了コード2：logs/ の当日ログを読んで原因を報告する
文面や宛先の変更は config/ のファイルを編集する。
```
