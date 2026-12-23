"""Generate focused article tables and monochrome plots from actual decisions."""
import argparse
from collections import Counter
from pathlib import Path
from statistics import median

from common import ROOT, read_csv, read_json, write_csv
from decision import RULES

SUMMARY_FIELDS = ["rule_frames", "known_correct", "known_total", "unknown_correct", "unknown_total", "wrong", "no_decision", "correct", "total", "accuracy_pct", "median_decision_s", "median_video_confirmation_s", "mqtt_attempted", "mqtt_ack", "mqtt_failed", "median_rtt_ms"]


def median_field(rows, field):
    values = [float(r[field]) for r in rows if r[field] != ""]
    return round(median(values), 6) if values else ""


def summarize(rows):
    lookup = {}
    for r in rows:
        key = (r["trial_id"], int(r["rule_frames"]))
        if key in lookup or key[1] not in RULES:
            raise ValueError("Duplikat / aturan tidak valid")
        if r["outcome"] not in ("correct", "wrong", "no_decision") or r["group"] not in ("known", "unknown"):
            raise ValueError("Kategori tidak valid")
        lookup[key] = r
    trials = {k[0] for k in lookup}
    if not trials or any((t,n) not in lookup for t in trials for n in RULES):
        raise ValueError("Setiap trial harus memiliki tiga aturan")
    for t in trials:
        if len({(lookup[t,n]["group"], lookup[t,n]["expected_label"]) for n in RULES}) != 1:
            raise ValueError("Ground truth antar aturan tidak konsisten")
    summary = []
    for rule in RULES:
        subset = [r for r in rows if int(r["rule_frames"]) == rule]
        counts = Counter(r["outcome"] for r in subset)
        k = [r for r in subset if r["group"] == "known"]
        u = [r for r in subset if r["group"] == "unknown"]
        if len(k) != len(u):
            raise ValueError("Data tidak seimbang")
        decided = [r for r in subset if r["outcome"] != "no_decision"]
        attempted = [r for r in decided if r["mqtt_status"] != "disabled"]
        ack = [r for r in attempted if r["mqtt_status"] == "ack"]
        summary.append(dict(rule_frames=rule, known_correct=sum(r["outcome"]=="correct" for r in k), known_total=len(k), unknown_correct=sum(r["outcome"]=="correct" for r in u), unknown_total=len(u), wrong=counts["wrong"], no_decision=counts["no_decision"], correct=counts["correct"], total=len(subset), accuracy_pct=round(100*counts["correct"]/len(subset), 4), median_decision_s=median_field(decided,"decision_time_s"), median_video_confirmation_s=median_field(decided,"video_confirmation_s"), mqtt_attempted=len(attempted), mqtt_ack=len(ack), mqtt_failed=len(attempted)-len(ack), median_rtt_ms=median_field(ack,"rtt_ms")))
    return summary


def plot(summary, folder, time_axis="cpu"):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import numpy as np
    plt.rcParams.update({"font.family":"serif", "font.size":10, "svg.fonttype":"none"})
    fig, ax = plt.subplots(1,2, figsize=(7.16,3.0), layout="constrained")
    x = np.arange(3)
    time_key, time_label = ("median_video_confirmation_s", "Median konfirmasi video (s)") if time_axis == "video" else ("median_decision_s", "Median waktu keputusan CPU (s)")
    for a, key, ylabel, limit, fmt in [(ax[0],"accuracy_pct","Keputusan benar (%)",(0,112),".1f"), (ax[1],time_key,time_label,None,".3f")]:
        vals = [float(r[key]) if r[key] != "" else float("nan") for r in summary]
        bars = a.bar(x, vals, color="#bcbcbc", edgecolor="#252525", width=.58)
        a.bar_label(bars, labels=[format(v,fmt) if np.isfinite(v) else "NA" for v in vals], padding=4, fontsize=9)
        a.set_xticks(x, ["1","3","5"])
        a.set_xlabel("Jumlah frame berturut-turut")
        a.set_ylabel(ylabel)
        a.grid(axis="y", color="0.88", linewidth=.7)
        a.set_axisbelow(True)
        a.spines[["top","right"]].set_visible(False)
        if limit:
            a.set_ylim(*limit)
        else:
            finite = [v for v in vals if np.isfinite(v)]
            a.set_ylim(0,max(finite+[.001])*1.25)
    ax[0].set_title("(a) Ketepatan keputusan", fontsize=10)
    ax[1].set_title("(b) Waktu konfirmasi" if time_axis == "video" else "(b) Waktu keputusan", fontsize=10)
    for ext in ("svg","png"):
        fig.savefig(folder / f"{'evaluation_video' if time_axis == 'video' else 'evaluation'}.{ext}", dpi=400, facecolor="white")
    plt.close(fig)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--run", type=Path, help="Folder results dari 3_evaluate.py; default run lengkap terbaru")
    parser.add_argument("--time-axis", choices=("cpu", "video"), default="cpu", help="Waktu komputasi CPU atau timeline rekaman")
    args = parser.parse_args()
    folder = args.run
    if folder is None:
        candidates = [p.parent for p in (ROOT/"results").glob("*/run.json") if read_json(p,{}).get("complete")]
        if not candidates:
            parser.error("Belum ada run evaluasi lengkap")
        folder = sorted(candidates)[-1]
    meta = read_json(folder/"run.json",{})
    if not meta.get("complete"):
        parser.error("Run belum lengkap; jangan gunakan untuk artikel")
    rows = read_csv(folder/"decisions.csv")
    if len(rows) != meta["expected_trials"]*3:
        raise RuntimeError("Jumlah hasil tidak lengkap")
    summary = summarize(rows)
    write_csv(folder/"summary.csv", SUMMARY_FIELDS, summary)
    plot(summary, folder, args.time_axis)
    print("Frame | Terdaftar | Unknown | Salah | Tanpa keputusan | Ketepatan | Median (s)")
    for r in summary:
        print(f"{r['rule_frames']:>5} | {r['known_correct']}/{r['known_total']} | {r['unknown_correct']}/{r['unknown_total']} | {r['wrong']} | {r['no_decision']} | {r['correct']}/{r['total']} ({r['accuracy_pct']:.1f}%) | {r['median_decision_s']}")
    print(f"[OK] summary.csv dan grafik SVG/PNG ({args.time_axis}): {folder}")


if __name__ == "__main__":
    main()
