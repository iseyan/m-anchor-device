# 指定資料の固定・照合ツール

`freeze_snapshot.py` は、manifestに明示したファイルのSHA-256とバイト数を記録し、後で照合する補助ツールです。Python 3.9以上の標準ライブラリだけで動きます。E8の実験本体を実装・実行するものではありません。

## 使い方

実キットの資料が揃ったら、`manifest.template.json` を別名でコピーし、確認できた相対パスとパラメータを記入します。不明なパス・値は `null` のまま残します。`--root` には資料の共通の親ディレクトリを指定します。以下の `e8` は例です。

```text
python freeze_snapshot.py --help
python freeze_snapshot.py snapshot --help
python freeze_snapshot.py verify --help

python freeze_snapshot.py snapshot --manifest manifest.json --root e8 --out E8_v2.lock.json
python freeze_snapshot.py verify --lock E8_v2.lock.json --root e8
```

空白を含むパスは引用符で囲んでください。出力先の親ディレクトリは事前に作成します。lockはmanifestや対象ファイルとは別のファイル名にします。

## manifestの形式

```json
{
  "schema_version": "1.0",
  "experiment": "E8",
  "version": "v2",
  "parameters": {
    "model": null,
    "seed": null
  },
  "artifacts": [
    {"id": "config", "path": "config.json", "role": "configuration", "required": true},
    {"id": "responses", "path": null, "role": "raw-model-responses", "required": true},
    {"id": "ratings", "path": "rating/rating_sheet.csv", "role": "human-rating", "required": false}
  ]
}
```

- `id` は重複しない文字列です。`role` はその資料の役割です。`required` は必ず `true` または `false` で明記します。
- `path` は `--root` からの相対パスです。`/` 区切りを推奨し、`\` 区切りも受け付けます。`null` または省略は「パス未確定」として記録します。
- 絶対パス、ドライブ指定、UNC、`..`・`.`・空のパス要素、コロン、末尾の空白・ピリオドは拒否します。
- シンボリックリンク、Windowsのジャンクション等のreparse point、通常ファイル以外は拒否します。rootおよび祖先ディレクトリにもリンクを認めません。
- ディレクトリを指定しても中身を自動収集しません。必要なファイルを1件ずつ列挙してください。
- JSONの同名キー、重複ID、型の不正は入力エラーです。入力エラーでは既存lockを更新しません。

## snapshotの出力

指定した通常ファイルだけについて、`sha256` と `bytes` を記録します。資料の状態は次のとおりです。

| status | 意味 |
| --- | --- |
| `present` | 通常ファイルを読み取り、ハッシュとサイズを記録した |
| `unspecified` | パスが `null` または省略されている |
| `missing` | 指定ファイルまたは親ディレクトリが存在しない |
| `rejected` | 危険なパス、リンク、通常ファイル以外などを拒否した |
| `error` | 読み取り権限や実行中の変更などにより記録できなかった |

必須資料が未確定・欠落・拒否・エラーなら、lockを不足情報付きで保存し、`ready: false`、終了コード1を返します。任意資料のパス未確定・欠落は `unrecorded_optional` に残し、必須資料の準備完了を妨げません。ただし、任意資料でも不正なパスや読み取りエラーは非0終了にします。

`ready: true` は **manifestで必須と指定した資料が記録できた** という意味です。資料の選び方が完全であること、パラメータが確定していること、実験が再現できたことを表しません。`parameters` に残る `null` は、JSON Pointer形式の `unknown_parameter_paths` に記録します。

元manifestのUTF-8本文をそのままlockに保持し、**元のバイト列**のSHA-256とサイズを記録します。改行や空白を変えればmanifestのハッシュも変わります。`experiment`、`version`、`parameters`、その他のトップレベル情報も `metadata` に保持します。

## verifyの出力

記録時に `present` だった全ファイルについて、現在のSHA-256とサイズを照合します。必須・任意を問わず、記録したファイルがなくなった、変わった、リンクになった等の場合は非0終了です。

記録時に未確定・欠落だった任意資料は `not_recorded` と表示します。後から追加されても、このlockでは固定されていません。必須資料が不足したlockは、ファイルが後から揃っても照合成功扱いにはなりません。再度 `snapshot` を実行して新しいlockを作成します。

`verify` はlock内に保持したmanifest本文・ハッシュ・メタデータの対応も確認します。元のmanifestファイルが後から編集されたかは自動検査しません。そのファイル自体も照合したい場合は、root配下に置き、artifactとして明示してください。

| 終了コード | 意味 |
| --- | --- |
| `0` | snapshotの必須資料を記録できた、またはreadyなlockの記録ファイルが一致した |
| `1` | 不足資料、拒否・読取エラー、不一致、または不完全なlock |
| `2` | 引数・JSON・スキーマの不正、重複ID、rootの不正、出力不能等 |

標準出力はJSONです。入力等のエラーは標準エラーへJSONで出します。`--help` は通常のヘルプ表示です。

## 運用上の範囲

対象ディレクトリを変更しない状態で実行してください。読取中に検出したファイルの変更はエラーになります。POSIX環境ではディレクトリハンドルとno-followでパスをたどります。Windows等では各要素のリンク・reparse point検査と前後のファイル状態照合を行います。敵対者が同時にディレクトリを入れ替える環境のアクセス制御を、このツールだけで構成しないでください。

lockは改ざん防止署名ではありません。比較の基準として、元資料とともに版管理・保管してください。ハッシュ一致が示すのは記録したバイト列の一致であり、実験結果の正しさや独立した再実行の成功ではありません。
