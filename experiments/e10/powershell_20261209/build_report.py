"""Build the E10 verification report and figure from saved execution outputs."""
from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path


NAMES = {"D4": "現在の4欄", "D4u": "625種類を均等に", "D6": "仮の6欄"}


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def pct(value, digits=5):
    return f"{100 * value:.{digits}f}%"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    args = parser.parse_args()
    root = args.root
    summaries = {name: read(root / "independent" / name / "summary.json") for name in NAMES}
    reproduction = read(root / "original_reproduction" / "reproduction.json")
    original = read(root / "original_reproduction" / "results" / "summary.json")
    probabilities = read(root / "table_audit" / "probability_audit.json")
    renderer = read(root / "table_audit" / "renderer_summary.json")
    assert reproduction.get("all_outputs_match", reproduction["all_outputs_byte_identical"])
    comparison_label = ("バイト単位で一致" if reproduction["all_outputs_byte_identical"]
                        else "CRLF/LFだけを正規化した内容が一致")
    assert probabilities["all_pass"]
    rows = []
    for name, summary in summaries.items():
        rows.extend({"distribution": name, **row} for row in summary["results"])
    with (root / "combined_summary.csv").open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)

    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib import font_manager
    from matplotlib.lines import Line2D
    if "Noto Sans CJK JP" in {font.name for font in font_manager.fontManager.ttflist}:
        plt.rcParams["font.family"] = "Noto Sans CJK JP"
    plt.rcParams.update({"font.size": 10, "axes.spines.top": False, "axes.spines.right": False})
    fig, axes = plt.subplots(1, 3, figsize=(12.6, 5.2), sharey=True)
    for ax, (name, summary), color in zip(axes, summaries.items(), ["#176F9B", "#AF6221", "#26735B"]):
        result = summary["results"]
        bits = [r["key_bits"] for r in result]
        means = [100 * r["conditional_optimum_mean"] for r in result]
        errors = [[100 * (r["conditional_optimum_mean"] - r["conditional_optimum_mc95_low"]) for r in result],
                  [100 * (r["conditional_optimum_mc95_high"] - r["conditional_optimum_mean"]) for r in result]]
        floor = probabilities["distributions"][name]["expected_pmax"]
        ax.errorbar(bits, means, yerr=errors, color=color, marker="o", ms=4, lw=2, capsize=2)
        ax.axhline(100 * floor, color="#687079", ls="--", lw=1.4)
        ax.set_yscale("log")
        ax.set_ylim(0.11, 130)
        ax.set_xlim(-0.5, 16.6)
        ax.set_xticks([0, 4, 8, 12, 16])
        ax.set_xlabel("鍵長 k（候補数 = 2^k）")
        ax.set_title(f"{name}：{NAMES[name]}\n{summary['distribution']['size']:,}種類・p_max = {pct(floor)}",
                     fontsize=11, pad=11)
        ax.grid(True, which="major", color="#DDE3E8", lw=0.7)
        ax.set_yticks([0.2, 0.5, 1, 2, 5, 10, 20, 50, 100])
        ax.set_yticklabels(["0.2", "0.5", "1", "2", "5", "10", "20", "50", "100"])
    axes[0].set_ylabel("平均最適成功率 S_N（%・対数目盛）")
    fig.suptitle("候補が増えると内容の推測率は下がるが、有限候補数の影響が残る", fontsize=14, y=0.99)
    fig.legend(handles=[
        Line2D([0], [0], color="#176F9B", marker="o", label="最大個数 / 候補数の平均（各点20,000試行）"),
        Line2D([0], [0], color="#687079", ls="--", label="分布の p_max（下限・極限）"),
    ], loc="lower center", ncol=2, frameon=False, bbox_to_anchor=(0.5, 0.03))
    fig.text(0.5, 0.006, "誤差線はモンテカルロ平均の95%区間。実暗号の解読・量子計算の測定ではありません。",
             ha="center", fontsize=9, color="#58616B")
    fig.subplots_adjust(left=0.075, right=0.985, top=0.77, bottom=0.22, wspace=0.16)
    (root / "figures").mkdir(exist_ok=True)
    fig.savefig(root / "figures" / "content_curve.png", dpi=180, facecolor="white")
    fig.savefig(root / "figures" / "content_curve.pdf", facecolor="white")
    plt.close(fig)

    lines = [
        "# E10：元コード再現・3分布の独立実行・AI文面表の全件照合",
        "",
        "実施日：2026-12-09（日本時間）／実施・記録：ChatGPT",
        "",
        f"**添付された元E10は、コードを変更せずに再現できた。4条件×11鍵長、計35,600試行の集計JSONと結果文書は、添付版と{comparison_label}した。** さらに完全な確率CSVを用い、別実装で3分布×11鍵長×20,000試行＝660,000試行を実行した。RA・RMの固定表も各1,875項目を全件照合した。",
        "",
        "元の数値が再現したことと、元の自動判定文の解釈が正しいことは分ける。有限候補数の平均最適成功率は p_max より高く、候補数を増やすと p_max へ近づく。AIの表現層は今回の公開表で完全に逆引きでき、内容識別の難しさを増やさない。受信者の直接読取に残る2項目の不成功は別の測定である。",
        "",
        "## 1. 受領資料と元E10の再現",
        "",
        "受領した §manchor_e10_bundle.zip§ は238,219バイト。SHA-256は次のとおり。",
        "",
        "§5ef03f2e4ffd0699c6dae2d597e4eb605aab6543087efd6803b995ea82fce4c2§",
        "",
        "MANIFESTに記載された17ファイルのサイズ・SHA-256はすべて一致した。設定から独立に再計算した3分布の全確率もCSVと丸め誤差の範囲で一致した。元コード・設定・固定表・添付結果は変更せず、別の出力先を指定して実行した。",
        "",
        "| 項目 | 確認結果 |",
        "|---|---|",
        "| 元の乱数 | Python §random.Random(20261212)§。条件・鍵長・候補・攻撃が同じ乱数系列を順次使用 |",
        "| 鍵長 | 0, 1, 2, 3, 4, 6, 8, 10, 12, 14, 16 bit |",
        "| 分母 | k≤10は各1,000試行、k≥12は各300試行 |",
        "| 条件 | D4-RT、D4-RA、D4u-RT、D6-RT |",
        "| 比較した攻撃 | 最多内容を選ぶmode、事前頻度を使うprior。E8/E9の7攻撃ではない |",
        "| 表現の変種 | E10では候補ごとの一様抽選。E8の鍵から決める方式とは区別する |",
        f"| 再現 | §summary.json§ と §results.md§ は添付版と{comparison_label} |",
        "",
        "主要な元出力の照合値：",
        "",
        "| ファイル | 添付版のSHA-256 | 再実行版のSHA-256 |",
        "|---|---|---|",
    ]
    for item in reproduction["comparisons"]:
        lines.append(f"| §{item['file']}§ | §{item['expected_sha256']}§ | §{item['actual_sha256']}§ |")
    lines += [
        "",
        "### 元の16ビット条件もそのまま再現した",
        "",
        "| 条件 | 内容的中数 | 率 | 元実装のWilson 95%区間 |",
        "|---|---:|---:|---:|",
    ]
    for row in original["rows"]:
        if row["k"] == 16:
            metric = row["content_mode"]
            lines.append(f"| {row['condition']} | {metric['hits']}/{row['n']} | {pct(metric['hits']/row['n'],3)} | {pct(metric['ci95'][0],2)}〜{pct(metric['ci95'][1],2)} |")
    lines += [
        "",
        "元Q1〜Q3の判定文も同じになった。ただしQ1・Q2の「p_maxと一致」は主に区間への包含を指す。等しいことの証明にはしない。Q3は各鍵長の点推定差が±3ポイント以内かの判定で、最大差は2.6ポイント（k=4）だった。RTとRAは別標本であり、対応比較の区間や同等性検定は使われていない。",
        "",
        "## 2. 完全な分布を使った独立実行",
        "",
        "以前作成した独立実装 §run10.py§ は変更せず、受領CSVから設定を作成した。seedは20261209、PCG64、各11鍵長で20,000試行。候補個数を多項分布から直接生成し、順序を積分消去した理想モデルである。元コードの乱数と一致させる実行ではない。",
        "",
        "| 分布 | 内容数 | 設定上の厳密な p_max | 百分率 |",
        "|---|---:|---:|---:|",
    ]
    for name, data in probabilities["distributions"].items():
        lines.append(f"| {name}：{NAMES[name]} | {data['row_count']:,} | {data['expected_pmax_fraction']} | {pct(data['expected_pmax'],6)} |")
    lines += [
        "",
        "D6で追加した金額・件名の分布は元E10の仮定をそのまま使った。実際の業務統計と検証した値ではない。CSVの確率和はD4・D6で浮動小数の丸め分だけ1と異なり、独立実装は記録した総和で正規化している。",
        "",
        "### 16ビット・20,000試行の結果",
        "",
        "| 分布 | 実際の的中数 | 観測的中率 | 観測率のWilson 95%区間 | 平均最適成功率 S_N の推定 | 推定平均のMC 95%区間 |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for name, summary in summaries.items():
        row = next(r for r in summary["results"] if r["key_bits"] == 16)
        lines.append(f"| {name} | {row['content_successes']}/20,000 | {pct(row['content_rate'],3)} | {pct(row['content_wilson95_low'],4)}〜{pct(row['content_wilson95_high'],4)} | {pct(row['conditional_optimum_mean'],6)} | {pct(row['conditional_optimum_mc95_low'],6)}〜{pct(row['conditional_optimum_mc95_high'],6)} |")
    lines += [
        "",
        "「観測的中率」は実際に選んだ答えが正解だった割合。「平均最適成功率の推定」は各候補集合で §最大出現個数 / 候補数§ を計算して平均した値である。後者の区間はモンテカルロ標本誤差の正規近似であり、暗号学的保証の区間ではない。",
        "",
        "**D4とD6の16ビット推定平均は p_max をごくわずかに下回ったが、どちらもMC区間に p_max を含む。これは推定誤差の範囲である。** 理論上の下限を破ったとは解釈せず、この試行精度で微小な上乗せを確定したとも扱わない。",
        "",
        "均等625種類では、16ビットでも推定平均0.210650%が p_max=0.16%を上回る。以前の39/20,000＝0.195%は観測率であり、最適平均の推定値とは分ける。元E10の0/300も再現したが、0/300から成功確率ゼロとは言えない。",
        "",
        "### 鍵長と平均最適成功率の推定",
        "",
        "以下は実際の的中率ではなく、最大出現割合の平均。すべて百分率。",
        "",
        "| k | D4 | D4u | D6 |",
        "|---:|---:|---:|---:|",
    ]
    for bit in [0, 2, 4, 6, 8, 10, 12, 14, 16]:
        values = [next(r for r in summary["results"] if r["key_bits"] == bit)["conditional_optimum_mean"] for summary in summaries.values()]
        lines.append(f"| {bit} | " + " | ".join(pct(v,5) for v in values) + " |")
    lines += [
        "",
        "![3分布の平均最適成功率とp_max](figures/content_curve.png)",
        "",
        "全11鍵長の観測率・区間・推定平均・位置成功率は §combined_summary.csv§ と各条件の §summary.json§ に収録した。660,000行の試行CSVから成功数・最大個数の平均・標準誤差を再集計し、全条件で一致を確認した。均等625種類の既存8鍵長に対応する160,000行は、以前の独立実行とバイト単位で一致した。同一標本の再現であり、追加の独立標本として合算しない。",
        "",
        "## 3. なぜ有限候補数では p_max が上限にならないか",
        "",
        "このモデルでは、N個の候補は同じ公開分布から独立に抽選され、本物の位置は候補列と独立な一様分布である。全候補を見た後も位置jが正解である確率は1/N。内容mがn_m回現れていれば、その内容が本物である条件付き確率はn_m/Nとなる。",
        "",
        r"\[ S_N=\mathbb E\!\left[\max_m\frac{n_m}{N}\right],\qquad p_{\max}\le S_N,\qquad \lim_{N\to\infty}S_N=p_{\max}. \]",
        "",
        "最大頻度の内容を選ぶ攻撃が、この観測条件における最適な内容推測になる。今回のように複数の内容に正の確率がある分布では、有限Nの真のS_Nは p_max より大きい。個々の候補集合では最大割合が p_max より小さいこともあり、有限回の平均推定は標本誤差を持つ。",
        "",
        "位置の最適成功率は1/Nで、内容を当てる率とは異なる。16ビットの理論位置成功率は1/65,536＝約0.001526%。独立実装では各分布とも位置成功は1/20,000だったが、位置用乱数系列を分布間で共用しているため、3回の独立な裏付けとは数えない。",
        "",
        "## 4. AI文面表：逆引き可能性と直接読取を分けた",
        "",
        "| 全件検査 | RA | RM |",
        "|---|---:|---:|",
    ]
    ra, rm = (renderer["tables"][name] for name in ("RA", "RM"))
    lines += [
        f"| 4欄×3変種の被覆 | {ra['distinct_pair_count']}/1,875 | {rm['distinct_pair_count']}/1,875 |",
        f"| 異なる4欄が同じ文になる衝突（変種をまたいで検査） | {ra['public_inverse']['across_variants']['different_fields_collision_group_count']} | {rm['public_inverse']['across_variants']['different_fields_collision_group_count']} |",
        f"| 文面だけから公開表で元4欄を逆引き | {ra['public_inverse']['recoverable_rows_without_variant']}/1,875 | {rm['public_inverse']['recoverable_rows_without_variant']}/1,875 |",
        f"| 元のread_fieldsで4欄を直接読み戻す | {ra['lexical_readback']['correct_rows']}/1,875 | {rm['lexical_readback']['correct_rows']}/1,875 |",
        "",
        "RAの文面は1,769種類、RMは1,802種類だった。同じ4欄の複数変種が同じ文になる例はあるが、異なる4欄どうしの衝突はない。このため変種番号が不明でも元内容を完全に逆引きできる。",
        "",
        "**今回の候補モデルでは、RTとAI文面化を経たRAで、攻撃者が利用できる内容情報は同じになる。** これは原E10の±3ポイント判定に加え、有限表の全件照合とモデルの対称性から言えること。候補ごとの表現処理が本物位置と独立である前提を置く。RMも表の逆引きについて同じ性質を持つが、元E10の攻撃曲線にはRM条件がなく、RMの曲線を実測したとはしない。",
        "",
        "### 受信者の実処理と説明のずれ",
        "",
        "元configと関数の説明は「攻撃者・受信者とも表の逆引き」としていたが、実コードの §receiver_fields_ok§ は §run8.read_fields§ による語句読取だけだった。したがって、元結果の「受信者4欄」は直接読取検査の成績として読む。RA全8,900試行では8,897成功・3不成功で、k=2,4,8に1件ずつだった。公開表の逆引きに失敗したという数値ではない。",
        "",
        "### 最終RA表に残る2項目",
        "",
        "| 入力・変種 | 実際に保存された文 | 最終表での不足 |",
        "|---|---|---|",
    ]
    for row, missing in zip(ra["lexical_readback"]["mismatches"], ["動作「承認する」", "場所「倉庫」"]):
        lines.append("| " + "／".join(row["fields"]) + f"、v={row['variant']} | {row['text']} | {missing} |")
    lines += [
        "",
        "最終表の2件を両方「倉庫の欠落」と説明するのは正確ではない。ただし、元の修正処理は再生成がすべて不合格だった場合、最後の生成文ではなく元の文を保持している。各再生成試行の全文は添付ログにないため、「5回とも倉庫が落ちた」という試行経過そのものの真偽は、この資料からは判断しない。",
        "",
        "表全体を均等に数えた成功率はRA 1,873/1,875＝99.8933%。元E10のD4抽選と変種一様抽選で重み付けすると、直接読取の不成功確率は1/1,890＝0.0529101%、成功確率は99.9470899%である。全表の均等率と実際の抽選下の率を混同しない。固定表を修正する追加実験は行わず、受領版を保持した。",
        "",
        "## 5. 確認範囲",
        "",
        f"- **確認済み：** 元E10の35,600試行の再現、添付2出力の{comparison_label}、確率CSV全16,875行の設定照合、独立モデル660,000試行、RA/RM全3,750項目の表監査。",
        "- **今回実行していないもの：** AIの新規生成、E8/E9の7攻撃の再実行、E9の300通の原データ照合、読みやすさの採点、実通信・実暗号での鍵探索、量子計算。",
        "- **元コードの探索回数欄：** §classical_trials=2**k§ と §grover_calls=ceil(pi/4*sqrt(2**k))§ を計算した参考値。鍵列挙や量子探索の実測値ではない。",
        "- **安全性の範囲：** 同じ観測情報からの最適識別率というモデル内の結論。分布のずれ、補助情報、鍵の再利用、通信全体の量子耐性までは確定しない。",
        "",
        "AIに候補の中身を作らせず、公開分布からの抽選と共通の表現処理へ役割を分ける構成について、今回は実装と実行結果の裏付けが得られた。識別の難しさは候補分布と候補数で説明できる。AIを残す実用上の理由となる読みやすさの価値は、まだ評価されていない。",
        "",
        "## 6. 再実行と証拠",
        "",
        "再実行手順は §README.md§。元bundle、元コード再現、独立実装の設定・全試行、表全件監査、集計CSV、グラフ、SHA-256一覧を同梱した。Python 3.12.16、NumPy 2.3.5、matplotlib 3.10.8、Linuxで実行した。元E10は約86.9秒、独立D4は約10.1秒、D4uは約13.2秒、D6は約109.9秒だった。これらは今回の環境での処理時間で、PCの速度の推定ではない。",
        "",
        "### 出所",
        "",
        "- [元コード再現の照合記録](original_reproduction/reproduction.json)",
        "- [元E10の再実行集計](original_reproduction/results/summary.json)",
        "- [3分布・全鍵長の独立集計](combined_summary.csv)",
        "- [確率CSV監査](table_audit/probability_audit.json)",
        "- [文面表監査の要約](table_audit/renderer_summary.json)（全行結果は §renderer_audit.json§）",
        "- [試行CSVからの再集計検査](trial_validation.json)",
        "- [原コードの査読記録](code_audit.json)",
        "",
        "この文書の数値は上記のローカル実行と添付資料の照合に基づく。元の報告値、元コードの再現、独立実装の推定を別々に保存した。",
        "",
    ]
    (root / "REPORT.md").write_text("\n".join(lines).replace("§", chr(96)), encoding="utf-8")
    print(json.dumps({"report": str(root / "REPORT.md"), "summary_rows": len(rows),
                      "figure": str(root / "figures" / "content_curve.png")}, ensure_ascii=False))


if __name__ == "__main__":
    main()
