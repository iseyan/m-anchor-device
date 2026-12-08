# E8 v2 再現用資料

このフォルダーは、E8 v2を再集計・再実験できるように条件を固定するための準備一式です。実験本体のキットとデータはまだ収録されていません。報告値の再現に成功した状態ではありません。

## ファイル

| ファイル | 用途 |
|---|---|
| `protocol.md` | 既存結果の再集計、攻撃再実行、新標本での再実験の条件と手順 |
| `manifest.template.json` | 共有済み条件と未確認の条件、実ファイルの対応 |
| `reported-results.json` | 出所・照合待ち状態を付けたv2の先行報告値 |
| `run-log.template.json` | 実際に実行したコマンド・環境・出力・照合の記録 |
| `rating-map.template.csv` | 旧80文とv2文の版対応を管理する雛形 |
| `freeze_snapshot.py` | 指定ファイルのSHA-256・サイズの固定と照合 |
| `README_tool.md` | 補助ツールの仕様と使用方法 |
| `VALIDATION.md` | 補助ツール・雛形の検証範囲。実験本体の再現とは区別 |

## 最初に行うこと

[手順と条件](protocol.md)に沿って、E8 v2の実ファイルを受領し、manifestのnullとpathを実データから埋めます。元の条件や乱数を推測で補いません。v2に残るRAの不成功2入力も保存します。

このフォルダーを実験ルート `e8` の下の `reproducibility` に置いた例では、次のコマンドでファイルを固定・照合できます。

```text
python reproducibility/freeze_snapshot.py snapshot --manifest reproducibility/manifest.json --root . --out reproducibility/e8-v2.snapshot.json
python reproducibility/freeze_snapshot.py verify --lock reproducibility/e8-v2.snapshot.json --root .
```

これらはファイル照合のコマンドです。実験本体の実行・再集計コマンドは、実キットから確認してmanifestへ記録します。未入力の雛形のままでは、必須ファイルの不足を正常に報告して終了する設計です。

現在は、報告者側の先行集計を記録した段階です。PC側の集計・ファイル・結果の一致は未確認です。読みやすさの旧80文も、v2文との対応を確認してから使います。
