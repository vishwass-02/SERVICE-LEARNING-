"""Side-by-side table of evaluated runs (roadmap: model comparison).

    python -m evaluation.compare runs/cnn_v1 runs/mnv3s_v1 runs/effb0_v1 > model_comparison.md
"""
import json
import sys
from pathlib import Path


def pct(v):
    return "—" if v is None or v != v else f"{v * 100:.1f}%"


def main(paths: list[str]) -> str:
    lines = ["| Run | Arch | Params | Train time | Controlled macro-F1 | Field macro-F1 | Unsupported rejected | ECE | Threshold |",
             "|---|---|---|---|---|---|---|---|---|"]
    for p in paths:
        run = Path(p)
        info = json.loads((run / "train_info.json").read_text())
        m = json.loads((run / "eval" / "metrics.json").read_text())
        lines.append(f"| {run.name} | {info['arch']} | {info['params'] / 1e6:.2f} M | {info['train_seconds'] / 60:.0f} min | "
                     f"{pct(m['test_controlled'].get('macro_f1'))} | {pct(m['test_field'].get('macro_f1'))} | "
                     f"{pct(m['unsupported']['rejected_at_threshold'])} | {m['ece_val_after']} | {m['confidence_threshold']} |")
    out = "\n".join(lines)
    print(out)
    return out


if __name__ == "__main__":
    main(sys.argv[1:])
