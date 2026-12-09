#!/usr/bin/env python3
"""Render the shipped, validated uniform625 baseline report and optional plot."""
import argparse
from pathlib import Path
import json


def percent(x, places=3):
    return f"{100*x:.{places}f}"


def render_report(s):
    lines = [
        "# E10 独立実装・実行結果",
        "",
        "## 実行した範囲",
        "",
        "625種類を一様に抽選する理想候補表モデルを実装し、各鍵長20,000試行を実行した。"
        "元E10のコード・確率分布・文面表を取得して再実行した結果ではない。",
        "",
        f"実行ID：{s['experiment_id']}  ",
        f"実行終了（UTC）：{s['finished_at_utc']}  ",
        f"seed：{s['randomness']['seed']}  ",
        f"候補個数モデルの実行時間：{s['elapsed_seconds']:.3f}秒",
        "",
        "この時間は多項分布による個数生成と記録の時間であり、実暗号の鍵を総当たりする時間ではない。",
        "",
        "## 内容を当てる成績",
        "",
        "| 鍵長 | 候補数 | 成功数／試行数 | 観測成功率 | Wilson 95%区間 | 最適成功率の推定 |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for r in s["results"]:
        lines.append(
            f"| {r['key_bits']} bit | {r['candidate_count']:,} | "
            f"{r['content_successes']:,}／{r['trials']:,} | "
            f"{percent(r['content_rate'])}% | "
            f"{percent(r['content_wilson95_low'])}〜{percent(r['content_wilson95_high'])}% | "
            f"{percent(r['conditional_optimum_mean'])}% |"
        )
    last = s["results"][-1]
    lines += [
        "",
        "「最適成功率の推定」は、各候補集合での最大個数／候補数を全試行で平均した値。"
        "観測成功率は、実際に一つ答えた結果の的中数から求めた値である。"
        "前者も有限回のモンテカルロ推定であり、厳密な上限値ではない。",
        "",
        f"{last['key_bits']}ビットの最適成功率の推定は"
        f"{percent(last['conditional_optimum_mean'],6)}%、"
        f"近似95%モンテカルロ区間は"
        f"{percent(last['conditional_optimum_mc95_low'],6)}〜"
        f"{percent(last['conditional_optimum_mc95_high'],6)}%。",
        "",
        "一様625種類のp_maxは0.16%。候補数の増加に伴って近づく傾向は確認できるが、"
        "有限候補数でp_maxそのものを成功率の上限とはしない。",
        "",
        "## 位置を当てる成績",
        "",
        "| 鍵長 | 成功数／試行数 | 観測成功率 | Wilson 95%区間 | 理論値 1/N |",
        "|---|---:|---:|---:|---:|",
    ]
    for r in s["results"]:
        lines.append(
            f"| {r['key_bits']} bit | {r['position_successes']:,}／{r['trials']:,} | "
            f"{percent(r['position_rate'],5)}% | "
            f"{percent(r['position_wilson95_low'],5)}〜{percent(r['position_wilson95_high'],5)}% | "
            f"{percent(r['position_theory'],5)}% |"
        )
    lines += [
        "",
        "12ビットの位置推測では0件、16ビットでは1件の成功が観測された。"
        "候補数を増やしても有限回の観測値が単調になるとは限らず、0件は不可能という意味ではない。"
        "区間は各セルの点ごとの95%区間で、全セル同時の保証ではない。"
        "今回の12ビットの位置理論値はWilson区間の上側にある。"
        "この観測を理由にseedや出力を選び直していない。",
        "",
        "## 元の報告に対する査読",
        "",
        "### E9",
        "",
        "共有報告のRA−RT差+1.7ポイント、区間0〜+3.7は、元の上限+10ポイント未満という基準を満たす。"
        "RAの298/300は、残存していた失敗入力が実際の本物に現れたとの報告である。"
        "固定表の全件成功率と、新300通での復元成績を分けて記録する。"
        "今回、E9の原データとの対応は独立照合していない。",
        "",
        "### p_maxと量子計算",
        "",
        "本物の位置が観測後も一様で、候補が同じ分布から独立に抽選される理想モデルでは、"
        "最適な内容推測の平均成功率は E[max_m n_m/N]。"
        "p_maxはその下限かつ候補数を大きくしたときの極限であり、有限Nでの上限ではない。",
        "",
        "同じ古典的観測だけを使う識別問題では、計算能力を増やしても事後確率の最大値を超えられない。"
        "ただし、全候補を列挙したという実験事実だけでは、実装全体の量子耐性は確認できない。"
        "Groverの探索は条件を満たす候補を判定する処理を前提とする[2]。"
        "今回のモデルと前提の関係はTHEORY.mdに記載した。",
        "",
        "### AI表現と通常暗号の対照",
        "",
        "公開文面表を通した場合の元E10の±3ポイントは、共有された観測差として保存する。"
        "今回のキットでは実RA/RM表と元の7攻撃を使ったQ3は未実行である。"
        "文面表の単射性監査は実装したが、四欄の意味保存や元攻撃成績の再現とは別の確認である。",
        "",
        "AES-GCMの100%は、報告された短い鍵空間の対照実験の成績として扱う。"
        "通常の暗号一般が総当たりで必ず一意に特定されるという主張には広げない。"
        "総当たり後にも内容の曖昧さを残す原理にはHoney Encryptionの先行研究がある[1]。",
        "",
        "## 未実行の条件",
        "",
        "- 元の4欄分布：完全な確率表が未共有。",
        "- 仮の6欄分布：完全な確率表が未共有。",
        "- E8 v2のRA/RM表と元Q3：表・攻撃実装・条件別出力が未共有。",
        "- 元E10の再集計・同一条件再実行：元コード、試行数、乱数等が未共有。",
        "",
        "元の報告値はreported/user_report_20261209.jsonに保存し、今回の実行結果と区別した。",
        "",
        "## 再現と検証",
        "",
        "9件のテストを通過した。同じ設定で再実行し、試行CSV・集計CSV・設定ファイルが"
        "バイト単位で一致することを確認した。確認記録はVALIDATION.json。",
        "",
        f"- 実行コード SHA-256：{s['source_code']['sha256']}",
        f"- 設定 SHA-256：{s['config']['sha256']}",
        f"- 試行CSV SHA-256：{s['output_artifacts']['per_trial.csv']['sha256']}",
        "",
        "実行環境はPython 3.12.16、NumPy 2.3.5、Linux。Windows実機では未確認。",
        "",
        "## 一次資料",
        "",
        "- [1] Juels・Ristenpart, Honey Encryption: Security Beyond the Brute-Force Bound, "
        "[著者公開論文](https://pages.cs.wisc.edu/~rist/papers/HoneyEncryptionpre.pdf), §5。",
        "- [2] Grover, A fast quantum mechanical algorithm for database search, "
        "[原論文](https://arxiv.org/abs/quant-ph/9605043)。",
        "",
    ]
    return "\n".join(lines)


def plot(s, path):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import numpy as np
    rows = s["results"]
    x = np.array([r["key_bits"] for r in rows])
    y = np.array([100*r["content_rate"] for r in rows])
    lo = np.array([100*r["content_wilson95_low"] for r in rows])
    hi = np.array([100*r["content_wilson95_high"] for r in rows])
    optimum = np.array([100*r["conditional_optimum_mean"] for r in rows])
    plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 11})
    fig, ax = plt.subplots(figsize=(9.6, 5.6), constrained_layout=True)
    ax.errorbar(x, y, yerr=np.vstack([y-lo, hi-y]), fmt="o", color="#24639e",
                capsize=4, label="Observed content success (95% Wilson interval)")
    ax.plot(x, optimum, color="#176b53", linewidth=2, label="Estimated optimal mean in the declared model")
    ax.axhline(100*rows[0]["pmax"], color="#b4474d", linestyle="--", linewidth=1.6,
               label="p_max = 0.16% (asymptotic limit)")
    ax.set_yscale("log")
    ax.set_xticks(x)
    ax.set_yticks([0.1, 0.16, 0.3, 1, 3, 10, 30, 100],
                  labels=["0.1", "0.16", "0.3", "1", "3", "10", "30", "100"])
    ax.set_ylim(0.10, 130)
    ax.set_xlabel("Key index length (bits); candidate count = 2^bits")
    ax.set_ylabel("Content-guessing success (%) — logarithmic scale")
    ax.set_title("E10 independent run: uniform distribution over 625 messages", loc="left", pad=15)
    ax.grid(axis="y", which="major", color="#dddddd", alpha=0.8)
    ax.spines[["top", "right"]].set_visible(False)
    ax.legend(loc="upper right", frameon=False, fontsize=9)
    fig.text(0.01, -0.02, "20,000 trials per key length  |  seed 20261209  |  ideal iid candidate-list model",
             fontsize=9, color="#555555")
    fig.savefig(path, dpi=170, bbox_inches="tight")
    plt.close(fig)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--summary", required=True, type=Path)
    p.add_argument("--out", required=True, type=Path)
    p.add_argument("--figure", type=Path)
    args = p.parse_args()
    if args.out.exists() or (args.figure and args.figure.exists()):
        p.error("Output already exists; choose a new file")
    s = json.loads(args.summary.read_text(encoding="utf-8"))
    if s.get("status") != "completed" or s.get("mode") != "ideal_candidate_list":
        p.error("A completed ideal_candidate_list result is required")
    validation = json.loads((Path(__file__).parent / "VALIDATION.json").read_text(encoding="utf-8"))
    expected_hash = next(x["sha256_first"] for x in validation["repeat"]["files"] if x["file"] == "per_trial.csv")
    if (validation.get("status") != "passed"
            or s.get("experiment_id") != "E10-independent-uniform625-20261209"
            or s["output_artifacts"]["per_trial.csv"]["sha256"] != expected_hash):
        p.error("This report template is limited to the shipped, validated baseline")
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(render_report(s), encoding="utf-8")
    if args.figure:
        args.figure.parent.mkdir(parents=True, exist_ok=True)
        plot(s, args.figure)
    print(json.dumps({"report": str(args.out), "figure": str(args.figure) if args.figure else None}))


if __name__ == "__main__":
    main()
