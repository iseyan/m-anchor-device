# E10検証・再実行キット

元E10の再現、完全な3分布を使った独立実行、RA/RM文面表の全件照合を保存したキットです。AIの追加生成は不要です。

結果は [REPORT.md](REPORT.md)、数値一覧は [combined_summary.csv](combined_summary.csv) を開いてください。元資料と結果は分けて保存しています。

## 完了したこと

| 対象 | 実行・照合 |
|---|---|
| 添付原本 | MANIFESTの17ファイルをSHA-256とサイズで照合 |
| 元E10 | コード無変更、4条件×11鍵長、35,600試行。添付2出力とバイト一致 |
| 独立モデル | D4/D4u/D6の各11鍵長×20,000試行、計660,000試行 |
| 確率表 | 設定から独立に計算し全16,875行を照合 |
| 文面表 | RA/RM各1,875項目を全件照合。逆引きと直接読取を区別 |
| 保存試行 | 全660,000行を再集計し、成功数・平均・標準誤差・区間・ハッシュを確認 |

## 1. ファイルを照合する

ZIP全体を展開し、このREADMEと同じフォルダーを作業場所にして実行します。

~~~text
python verify_artifacts.py
~~~

all_matchがtrueなら、配布ファイルのサイズとSHA-256が記録と一致しています。ARTIFACTS.json自身と、後から作った再実行出力はこの一覧の対象外です。これは同一性の確認で、研究結論の証明ではありません。

GitHubのこのディレクトリーには閲覧用のレポート・集計・コードを置き、大きい入力と全試行は同名の完全版ZIPにまとめています。再実行には [E10_Verification_20261209.zip](https://github.com/iseyan/m-anchor-device/blob/main/experiments/e10/verification_20261209/E10_Verification_20261209.zip) をダウンロードして全体を展開してください。展開後のREADMEでは、このZIPへのリンクは不要です。

## 2. 全工程を再実行する

動作確認環境はPython 3.12.16、NumPy 2.3.5、matplotlib 3.10.8、Linuxです。再現比較には同じPython・NumPyの版を推奨します。Windows実機では今回動かしていません。

~~~text
python -m pip install -r requirements.txt
python rerun_all.py --out rerun_01
~~~

新しい出力先を指定してください。既存の出力先は上書きしません。

このコマンドは、元E10の再現、3分布の設定作成、独立実行、確率表の監査、文面表の監査、試行データの再集計を順に行います。元E10の集計は添付結果と自動照合します。結果はrerun_01以下に保存し、入力の固定表や配布結果は変更しません。今回の環境での処理時間は各工程を合わせて数分でした。

再実行時は新しい実行時刻・所要時間が記録されるため、独立実装のsummary.json全体のバイト一致は求めません。比較対象は、条件ファイル、per_trial.csv、summary.csv、およびsummary.jsonのresultsです。配布コマンドでの確認結果は [packaged_command_check.json](packaged_command_check.json) に保存しています。

## 3. 必要な工程だけ実行する

元コードだけを再現する場合は、標準ライブラリだけで動きます。

~~~text
python reproduce_original.py --bundle received/manchor_e10_bundle --out rerun_original
~~~

元E10本体を引数なしで直接実行すると、添付された結果の保存先へ書き込む実装です。このラッパーは入力を照合し、別の出力先を指定します。

確率CSVの照合：

~~~text
python table_audit/probability_audit.py --root received/manchor_e10_bundle --out new_probability_audit.json
~~~

文面表の全件照合：

~~~text
python table_audit/renderer_audit.py --bundle-root received/manchor_e10_bundle --out new_renderer_audit.json
~~~

保存済み試行の再集計：

~~~text
python validate_trials.py --root . --source independent_runner/run10.py --out new_trial_validation.json
~~~

試行CSVがある場合はそのまま読み、CSVがなくgzipだけの場合は展開して読みます。両方ある場合は展開内容の一致も検査します。

## ファイル構成

| 保存先 | 内容 |
|---|---|
| received/manchor_e10_bundle.zip | 受領したZIPをそのまま保存 |
| received/manchor_e10_bundle/ | 受領ZIPを展開した原コード・設定・表・結果 |
| original_reproduction/ | 元コード再実行の集計、出力ログ、バイト照合結果 |
| independent_runner/ | 以前の独立実装を変更せず収録 |
| configs/ | 完全なCSVから作った3分布の独立実行設定 |
| independent/D4・D4u・D6/ | 各220,000行の試行、集計、設定、実行環境 |
| table_audit/ | 確率と文面表の監査コード・全件結果・要約 |
| figures/ | 平均最適成功率のPNG・PDFグラフ |
| code_audit.json | 元E10の攻撃・乱数・判定・受信者処理の査読 |
| trial_validation.json・validation_recheck.json | 保存試行の再集計と旧uniform出力との対応 |
| packaged_command_check.json | 配布コマンドからの再実行照合 |
| ARTIFACTS.json | 配布ファイルごとの完全なSHA-256とバイト数 |

## 結論の範囲

この実験は、全候補を見た後の識別を扱う理想モデルです。実暗号の鍵列挙や量子計算は実行していません。p_maxは平均最適成功率の下限・極限で、有限候補数の上限ではありません。

公開表による逆引きと、文中の意味を読むことは分けます。RA/RMは両方すべて逆引きできますが、RAの直接読取には2項目の不成功が残ります。受領表は修正せず保存しました。読みやすさは未評価です。
