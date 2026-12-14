# Docker Desktop の更新と隔離オプションの実機確認（STEP 00-01 承認後の追加作業）

- **実施日:** 2026-12-14
- **依頼:** ユーザーの「更新してほしい」（D-8）。ダウンロードを承認済み。データは退避せず「そのまま更新」を選択。

## 1. 更新

| 項目 | 更新前 | 更新後 |
|---|---|---|
| Docker Desktop | 3.3.3 | **4.102.0** |
| Engine / CLI | 20.10.6 | **29.10.1** |
| cgroup | v1 | **v2** |
| VM の資源 | 4 CPU、約 2 GB | 8 CPU、約 7.75 GB |
| docker context | default（`/var/run/docker.sock`） | `desktop-linux`（`~/.docker/run/docker.sock`）が既定 |

手順:
1. 公式の `https://desktop.docker.com/mac/main/amd64/Docker.dmg`（632,166,381 バイト）を、セッションの一時領域の専用ディレクトリへダウンロードした。
2. 読み取り専用でマウントし、中身を検証した。`codesign --verify --deep --strict` が OK。署名者は Developer ID Application: Docker Inc（9BNSXJN65R）。`spctl` で Notarized Developer ID。必要な macOS は 14.0 以上。
3. 旧版の Docker を終了し、旧 `Docker.app` を **ゴミ箱へ移した**（`Docker-3.3.3.app`。ゴミ箱を空にするまでは戻せる）。新版を `/Applications` に `ditto` で配置した。
4. 起動して約9秒でデーモンが応答した。dmg は確認後に削除した。

**データの引き継ぎ:** イメージ 59個（22.49 GB）、コンテナ 12個、ボリューム 16個（266.4 MB）。件数とサイズは更新前と同じだった。中身が正しいかまでは確認していない。

利用規約（Subscription Service Agreement）の画面の扱いは、こちらでは確認していない。デーモンは起動している。

## 2. 隔離オプションの実機確認（設計 §10.2）

手元にあったイメージ `node:24-alpine` を `--pull never` で使った（新しいダウンロードはしていない）。

```
docker run --rm --pull never --read-only --tmpfs /tmp:rw,size=16m --cap-drop ALL \
  --security-opt no-new-privileges --network none --pids-limit 64 --memory 256m \
  --cpus 1 --user 65534:65534 node:24-alpine sh -c '...'
```

| 確認項目 | 結果 |
|---|---|
| 非 root 実行 | OK（uid=65534 gid=65534） |
| ルートファイルシステムが読み取り専用 | OK（`/` への書き込みは失敗） |
| 限定した書き込み領域 | OK（tmpfs の `/tmp` には書ける） |
| ネットワーク遮断 | OK（外部への接続は失敗） |
| capability | OK（CapEff=0） |
| no-new-privileges | OK（NoNewPrivs=1） |
| PID の上限 / メモリの上限 | OK（pids.max=64、memory.max=268435456） |
| 終了コード | 0 |

## 3. 失敗と知見（タイムアウトの確認）

- 無限ループするコンテナを `docker run` で起動し、クライアント側に8秒の alarm を設定した。しかし**コンテナは止まらず**、確認用のコマンドは90秒で打ち切られた。コンテナ `sfy-timeout-probe` は動き続けていたので、`docker rm -f` で撤去した（撤去後の残数は0）。
- **設計への影響（STEP 03-04）:** タイムアウトを、`docker` CLI のプロセスを止めることで実現してはいけない。コンテナに名前（またはID）を付け、時間切れのときは `docker kill` / `docker rm -f` で確実に止めて撤去する。異常終了したあとに残ったコンテナを掃除する処理も必要。
- `--network none` なのに、`ip link` の行数が 10 と出た（busybox で表示したトンネル系のインターフェースと思われる）。外部への接続ができないことは確認したが、各インターフェースが何かは確認していない。

## 4. 未確認

- 利用規約の同意が必要か、すでに済んでいるか。
- 既存のボリュームの中身（他プロジェクトの DB など）が正しいか。
- 古い特権ヘルパー `com.docker.vmnetd` が取り除かれたか（4.98.0 以降は自動で取り除くと公式に書かれている）。
