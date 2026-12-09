# Examples

- テレワーク開始メール（L0〜L4の多層構成の例）: [skills/designing-layered-scripts/references/example-telework-mail.md](../skills/designing-layered-scripts/references/example-telework-mail.md)

`scaffold_layers.py` で同じ骨組みを生成できます。

```bash
python3 skills/building-layered-scripts/scripts/scaffold_layers.py \
  --name telework-mail --steps build_mail,draft_outlook:os,check_notify --os win,mac --out ./telework-mail
```

生成後の規約チェック:

```bash
python3 skills/building-layered-scripts/scripts/check_conventions.py ./telework-mail
```
