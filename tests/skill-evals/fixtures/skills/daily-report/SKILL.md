---
name: daily-report
description: Use when making the daily sales report
---
# 日次レポート

1. 売上CSVを取得する

   ```bash
   curl -o sales.csv "$SALES_URL"
   ```
2. 集計する

   ```bash
   python3 sum.py sales.csv > summary.txt
   ```
3. グラフを作る

   ```bash
   python3 chart.py summary.txt chart.png
   ```
4. 結果を見て、気になる点を一言でまとめる
5. メールの下書きを作る

   ```bash
   python3 draft_mail.py --to team@example.com --attach chart.png
   ```
