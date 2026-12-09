# E10：Windows PowerShell起動版

完全な入力・表・試行を含む [E10_PowerShell_20261209.zip](E10_PowerShell_20261209.zip) をダウンロードして展開してください。このGitHubディレクトリーは、起動コードと確認記録の閲覧用です。

Windows PowerShell 5.1から、ファイル照合・専用環境の準備・E10の再実行をまとめて開始する版です。AIの新規生成は使いません。

## 起動

ZIP全体を展開し、Run-E10.ps1のあるフォルダーをPowerShellで開いて実行します。

~~~powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File ".\Run-E10.ps1"
~~~

ファイルのあるフォルダーが現在地でない場合は、-Fileの後ろをRun-E10.ps1のフルパスにします。スクリプトは自身の保存場所を基準にファイルを探します。

起動後は次の順に進みます。

1. インストール済みの64ビットPythonを確認。3.12を優先し、3.11〜3.14を対象にします。
2. キットに含まれるファイルのハッシュを照合。
3. このキット専用の仮想環境を作り、NumPy 2.3.5を準備。
4. 元E10の再現、3分布の独立実行、確率表・文面表の監査、試行CSVの再集計を実行。
5. 結果の保存先とログの場所を表示。

Python本体は自動インストールせず、既存のPythonを使います。NumPyの初回導入にはインターネット接続が必要です。Windows全体のPython環境にはライブラリを追加しません。

## 保存先

- 結果：キット内の runs/run_日時 フォルダー。
- 操作ログ：キット内の logs/Run-E10_日時.log。
- 最新結果の場所：キット内の LATEST_RESULT.txt。

日時ごとに別の出力先を作ります。すでにある結果フォルダーは上書きしません。

## 必要な場合の指定

既存Pythonの場所を明示：

~~~powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File ".\Run-E10.ps1" -PythonExe "C:\path\to\python.exe"
~~~

照合だけ：

~~~powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File ".\Run-E10.ps1" -VerifyOnly
~~~

保存先を明示：

~~~powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File ".\Run-E10.ps1" -OutputDirectory "runs\my_run_02"
~~~

専用環境へNumPyを導入済みで、インストール操作を省く場合は-SkipInstallを付けます。必要なバージョンがあることは起動時に確認します。

## Windows向けの変更

実験の候補抽選・攻撃・固定表・分布は変更していません。変更は起動と照合の扱いです。

- PS1をUTF-8 BOM付きで保存し、Pythonの標準入出力もUTF-8に設定します。
- Python検出は小さなPythonファイルで行い、PowerShell 5.1が埋込みコードの引用符を変える問題を避けます。
- Pythonとpipの終了コードを確認し、失敗した工程で停止してログを残します。
- 元E10がWindowsでCRLFを書き出す場合、CRLF/LFだけの違いを別項目として照合します。実際のSHA-256とバイト一致判定は残し、数値・内容・余分な空白の違いは不一致として停止します。
- 独立実行用の設定はLFに固定し、配布版と同じバイト列を生成します。

元E10の再現記録では、all_outputs_matchが今回の比較規則での一致、all_outputs_byte_identicalが改行も含めた完全なバイト一致です。改行だけを正規化した一致を、バイト一致とは表示しません。

## 確認した範囲

[POWERSHELL_VALIDATION.json](POWERSHELL_VALIDATION.json) に確認範囲を記録しました。

Python側の改行差・内容差の判定、3分布の設定一致、日本語と空白を含むパスのプローブ、PS1の保存形式について6件の検査が通っています。PowerShellスクリプトも静的に点検しました。**この環境にはWindowsやPowerShellの実行系がないため、Windows PowerShell 5.1での実機起動は未確認です。**

同梱のREPORT.md、packaged_command_check.json、および各実験結果は、前版のLinuxでの科学的検証記録です。PowerShellで実行済みであることを示すものではありません。前版の手順は [README_Verification_Original.md](README_Verification_Original.md) に保持しています。

## 技術上の参照

- [Microsoft：PowerShellの文字コード](https://learn.microsoft.com/en-us/powershell/module/microsoft.powershell.core/about/about_character_encoding?view=powershell-5.1)
- [Microsoft：PowerShell 5.1の引数解析](https://learn.microsoft.com/en-us/powershell/module/microsoft.powershell.core/about/about_parsing?view=powershell-5.1)
- [NumPy 2.3.5の対応Python](https://numpy.org/doc/stable/release/2.3.5-notes.html)
- [Python：仮想環境](https://docs.python.org/3.12/library/venv.html)
