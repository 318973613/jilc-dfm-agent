"""Run with: python -m benchmarks.run --n 3 --repeats 5."""

import argparse
import hashlib
import json
import platform
import statistics
import sys
from collections import Counter
from pathlib import Path
from time import perf_counter

from benchmarks.mutate import (
    AUTO_RULES,
    EXAMPLE_ROOT,
    EXAMPLES,
    RULES,
    dense_synthetic_board,
    load_examples,
    mutate,
    synthetic_board,
)
from dfm_agent.fix.apply import apply_plan, board_connectivity
from dfm_agent.fix.planner import plan
from dfm_agent.rules.engine import check


def key(v):
    # Pair ordering is not semantically relevant.
    return v["rule_id"], "/".join(sorted(v["object"].split("/")))


def code_hashes():
    paths = [
        "benchmarks/mutate.py",
        "benchmarks/run.py",
        "dfm_agent/rules/engine.py",
        "dfm_agent/rules/keepout.py",
        "dfm_agent/rules/manufacturing.py",
        "dfm_agent/rules/drill.py",
        "dfm_agent/rules/jlc_default.json",
        "dfm_agent/fix/planner.py",
        "dfm_agent/fix/apply.py",
        "dfm_agent/models.py",
        "dfm_agent/parser/eprj2.py",
    ]
    root = Path(__file__).resolve().parents[1]
    return {p: hashlib.sha256((root / p).read_bytes()).hexdigest() for p in paths}


def metrics(tp, fp, fn, tn):
    precision = tp / (tp + fp) if tp + fp else None
    recall = tp / (tp + fn) if tp + fn else None
    return dict(
        tp=tp,
        fp=fp,
        fn=fn,
        tn=tn,
        precision=precision,
        recall=recall,
        f1=2 * tp / (2 * tp + fp + fn) if 2 * tp + fp + fn else None,
    )


def score(labels, violations):
    predicted = {key(v) for v in violations}
    result = {}
    for rule in RULES:
        cases = [v for v in labels if v["rule_id"] == rule]
        counts = Counter(
            ("tp" if key(v) in predicted else "fn") if v["defective"] else ("fp" if key(v) in predicted else "tn")
            for v in cases
        )
        result[rule] = metrics(**{k: counts[k] for k in ("tp", "fp", "fn", "tn")})
    return result


def timed_check(board, repeats):
    check(board)  # Untimed warmup. Parsing/mutation/fix excluded.
    times = []
    for _ in range(repeats):
        start = perf_counter()
        report = check(board)
        times.append(perf_counter() - start)
    return report, dict(repeats=repeats, seconds=times, median_seconds=statistics.median(times))


def evaluate(board, labels, repeats=5):
    report, timing = timed_check(board, repeats)
    before = report["violations"]
    annotated = {key(v) for v in labels}
    positives = [v for v in labels if v["defective"] and v["rule_id"] in AUTO_RULES]
    targets = {v["object"] for v in positives}
    fix_plan = plan(board)
    # Repair only annotated automatic cases; leave existing engineering defects alone.
    fix_plan = dict(fix_plan, actions=[a for a in fix_plan["actions"] if a["target"] in targets])
    fixed, gate_report = apply_plan(board, fix_plan)
    after = check(fixed)["violations"]
    old = {key(v): v["measured_mm"] for v in before}
    regressions = [v for v in after if key(v) not in old or v["measured_mm"] < old[key(v)] - 1e-6]
    network_unchanged = board_connectivity(board) == board_connectivity(fixed) and [
        (p.net, p.xy, p.layer, p.hole) for p in board.pads
    ] == [(p.net, p.xy, p.layer, p.hole) for p in fixed.pads]
    applied_targets = {a["target"] for a in gate_report["actions"] if a.get("status") == "applied"}
    remaining = {key(v) for v in after}
    fixes = {}
    for rule in AUTO_RULES:
        cases = [v for v in positives if v["rule_id"] == rule]
        success = sum(
            key(v) not in remaining and v["object"] in applied_targets and network_unchanged and not regressions
            for v in cases
        )
        fixes[rule] = dict(
            eligible=len(cases),
            applied=sum(v["object"] in applied_targets for v in cases),
            passed=success,
            success_rate=success / len(cases) if cases else None,
        )
    return dict(
        metrics=score(labels, before),
        timing=timing,
        labels=labels,
        ground_truth=[v for v in labels if v["defective"]],
        false_negatives=[v for v in labels if v["defective"] and key(v) not in {key(x) for x in before}],
        false_positives=[v for v in labels if not v["defective"] and key(v) in {key(x) for x in before}],
        out_of_scope_violations=[v for v in before if key(v) not in annotated],
        repair=fixes,
        gate_actions=gate_report["actions"],
        repair_regressions=regressions,
        network_unchanged=network_unchanged,
        violations_before=len(before),
        violations_after=len(after),
    )


def run(root=EXAMPLE_ROOT, seed=20261204, n=3, repeats=5, sizes=(2000, 10000)):
    if repeats < 1:
        raise ValueError("repeats must be positive")
    hashes = code_hashes()
    boards = load_examples(root)
    results = dict(
        schema_version=1,
        seed=seed,
        n_per_class_per_board=n,
        profile=dict(layers=2, copper="1oz", edge="cnc"),
        environment=dict(python=sys.version, platform=platform.platform(), processor=platform.processor()),
        sources={},
        boards={},
        synthetic={},
        aggregate={},
        code_sha256=hashes,
    )
    for offset, (name, base) in enumerate(boards.items()):
        source = Path(root) / EXAMPLES[name]
        results["sources"][name] = dict(path=str(source), sha256=hashlib.sha256(source.read_bytes()).hexdigest())
        board, labels = mutate(base, seed + offset, n)
        item = evaluate(board, labels, repeats)
        item["seed"] = seed + offset
        item["objects"] = {k: len(getattr(board, k)) for k in ("tracks", "vias", "pads", "texts")}
        results["boards"][name] = item
        print(f"{name}: median={item['timing']['median_seconds']:.6f}s", flush=True)
    for rule in RULES:
        counts = {k: sum(b["metrics"][rule][k] for b in results["boards"].values()) for k in ("tp", "fp", "fn", "tn")}
        results["aggregate"][rule] = metrics(**counts)
        if rule in AUTO_RULES:
            eligible = sum(b["repair"][rule]["eligible"] for b in results["boards"].values())
            passed = sum(b["repair"][rule]["passed"] for b in results["boards"].values())
            results["aggregate"][rule]["repair"] = dict(
                eligible=eligible, passed=passed, success_rate=passed / eligible
            )
    for size in sizes:
        print(f"synthetic {size}: measuring...", flush=True)
        report, timing = timed_check(synthetic_board(size), repeats)
        results["synthetic"][str(size)] = dict(timing=timing, violations=len(report["violations"]))
        print(f"dense synthetic {size}: measuring...", flush=True)
        report, timing = timed_check(dense_synthetic_board(size), repeats)
        results.setdefault("synthetic_dense", {})[str(size)] = dict(timing=timing, violations=len(report["violations"]))
    if hashes != code_hashes():
        raise RuntimeError("benchmark source changed during measurement; rerun on stable code")
    return results


def pct(v):
    return "N/A" if v is None else f"{v:.1%}"


def markdown(data):
    lines = [
        "# 可复现变异基准",
        "",
        (
            "此表由 `python -m benchmarks.run` 实测生成，完整计数、标签、"
            "原始计时、安全闸门动作和告警见 `benchmarks/results.json`。"
        ),
        "",
        "## 方法",
        "",
        f"固定种子 {data['seed']}；每板每类 {data['n_per_class_per_board']} 个缺陷及同数合格对照。",
        "基底是官方 quickstart、color-silkscreen、fpc-reinforcement 解析后的 Board；仅追加对象，保留原工程。",
        "独立几何放置器拼接闭合板框、用奇偶法判断板内；选择原走线较少的铜层注入走线，在该层避开原铜对象，并为新增对象保留间隔。板边用平行线，其余用板内随机位置。",
        (
            "keepout_violation：追加 0.8×0.8mm 闭合禁止区域，交替使用走线和过孔；"
            "缺陷铜位于区域内，配对对照位于区域外且铜边距至少 0.2mm。保留原区域与原生对象缓存。"
            "标签尺寸为铜到区域的有符号几何间距（负值表示重叠）；检查器对重叠告警报告 0mm。"
        ),
        (
            "solder_mask_bridge：同层异网、无孔的 0.5×0.6mm 矩形 SMD 焊盘，"
            "铜边距为 0.06mm（缺陷）/0.18mm（对照），阈值 0.10mm；"
            "此指标未计实际阻焊开窗扩展，不代表实际阻焊桥宽。"
        ),
        (
            "silk_outside_board：合格尺寸的单字符丝印完整移至板框最右侧之外至少 0.5mm，"
            "配对对照完整位于板内；标签为估算字形包围盒到板框的有符号间距，板外为负。"
        ),
        (
            "via_hole_spacing：同网圆形过孔对，孔径 0.3mm、铜直径 0.5mm，"
            "孔壁间距 0.15mm（缺陷）/0.4mm（对照），阈值 0.254mm。"
            "以中心距减两孔半径计算标签，未覆盖插件孔对及混合孔对的 pth_hole_spacing。"
        ),
        (
            "drill_to_board_edge：孔径 0.3mm、铜直径 0.5mm 的圆形过孔，"
            "孔壁到闭合板框最近线段距离为 0.2mm（缺陷）/0.5mm（对照）。"
            "阈值 0.3mm 沿用默认 CNC 铜到板边值，属于待核实近似，并非独立确认的钻孔制造限制。"
            "两类钻孔各板注入同数缺陷及对照，新增位置避开所有层既有孔；只评价圆孔。"
        ),
        "标签根据注入尺寸与默认双层/1oz/CNC阈值构造，不查询检查器。JSON 记录对象索引、规则、尺寸及阈值。",
        (
            "以规则 ID + 对象（对象对忽略顺序）精确匹配。TP/FP/FN/TN "
            "仅计算已标注缺陷及合格对照；其他告警保存在 "
            "out_of_scope_violations，不能视为已验证真阳性或误报。"
        ),
        "P=TP/(TP+FP)，R=TP/(TP+FN)，F1=2TP/(2TP+FP+FN)；零分母记 N/A。汇总采用各板计数相加。",
        "",
        "| 规则 | TP | FP | FN | TN | Precision | Recall | F1 | 自动修复复检通过率 |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for rule, m in data["aggregate"].items():
        repair = m.get("repair")
        rate = f"{repair['passed']}/{repair['eligible']} ({pct(repair['success_rate'])})" if repair else "不支持"
        lines.append(
            (
                f"| {rule} | {m['tp']} | {m['fp']} | {m['fn']} "
                f"| {m['tn']} | {pct(m['precision'])} | "
                f"{pct(m['recall'])} | {pct(m['f1'])} | {rate} "
                f"|"
            )
        )
    lines += [
        "",
        (
            "修复率分母为全部已注入的可自动修复缺陷（含未检出或被拒绝项）；分子要求规划器动作经 "
            "apply_plan 安全闸门应用、目标告警消失、连通关系不变，且全板没有新增或恶化告警。"
            "仅将注入对象的规划动作送入闸门。原板其他告警仍可能存在，因此此率不是全板零告警率。"
        ),
        "",
        "## 性能",
        "",
        "| 板 | 检查中位数（秒） | 次数 |",
        "|---|---:|---:|",
    ]
    performance_items = [*data["boards"].items()]
    performance_items.extend((f"稀疏合成 {n} 条走线", b) for n, b in data["synthetic"].items())
    performance_items.extend((f"密集合成 {n} 条走线", b) for n, b in data.get("synthetic_dense", {}).items())
    for name, item in performance_items:
        timing = item["timing"]
        lines.append(f"| {name} | {timing['median_seconds']:.6f} | {timing['repeats']} |")
    lines += [
        "",
        (
            "计时使用 perf_counter，预热一次后多次取中位数，仅计完整 check；"
            "不含解析、变异及修复。稀疏合成板为每线异网、1.2mm直线、100mm间距；密集合成板为 "
            "0.2mm 宽平行走线，横纵方向铜间距均为 0.2mm。两者都没有焊盘/过孔/铺铜，"
            "密集板只测空间索引及检查成本，不代表复杂板的完整性能。"
        ),
        (
            "网格尺寸只依据距离阈值计算，角度规则不参与；线段包围盒按铜宽和距离范围扩张，"
            "避免临近走线跨网格边界时漏掉候选。密集数据可以观察这一网格在 2000/10000 "
            "条走线、0.2mm 铜间距下的实测时间；实际运行仍受几何分布和硬件影响。"
        ),
        (
            f"运行环境：`{data['environment']['platform']}`，"
            f"Python "
            f"`{data['environment']['python'].split()[0]}`。"
            f"性能取决于硬件及负载。"
        ),
        "",
        "修复逐板明细（通过数/全部可修复注入数）：",
        "",
        "| 板 | 线宽 | 过孔焊环 | 插件孔焊环 | 闸门动作状态计数 |",
        "|---|---:|---:|---:|---|",
    ]
    for name, b in data["boards"].items():
        rates = [f"{b['repair'][r]['passed']}/{b['repair'][r]['eligible']}" for r in AUTO_RULES]
        statuses = dict(Counter(a.get("status", "unknown") for a in b["gate_actions"]))
        lines.append(f"| {name} | {' | '.join(rates)} | {statuses} |")
    lines += [
        "",
        (
            "拒绝自动执行或回滚也计入分母，逐动作原因保存在 JSON 的 gate_actions；"
            "插件孔扩径使用规划器的保守邻铜闸门，可能转为人工建议。"
        ),
        "",
        "## 漏检与误报",
        "",
    ]
    errors = False
    for name, b in data["boards"].items():
        for field, title in [("false_negatives", "漏检"), ("false_positives", "误报")]:
            for v in b[field]:
                errors = True
                lines.append(
                    (
                        f"- {name} {title}：`{v['rule_id']}` / "
                        f"`{v['object']}`，已知尺寸 "
                        f"{v['measured_mm']:.6f}mm，阈值 "
                        f"{v['threshold_mm']:.6f}mm。"
                    )
                )
        if b["repair_regressions"]:
            lines.append(f"- {name}：修复后有 {len(b['repair_regressions'])} 条新增/恶化告警；相关修复不计成功。")
    if not errors:
        lines.append("本次标注范围内未观察到漏检或误报；这不证明真实工程上无漏检/误报。")
    for rule in ("via_hole_spacing", "drill_to_board_edge"):
        m = data["aggregate"][rule]
        lines.append(
            f"{rule}：检出 {m['tp']}/{m['tp'] + m['fn']}（{pct(m['recall'])}），"
            f"合格对照误报 {m['fp']}/{m['fp'] + m['tn']}。"
        )
    for name, b in data["boards"].items():
        counts = Counter(v["rule_id"] for v in b["out_of_scope_violations"])
        detail = "、".join(f"`{rule}` {count} 条" for rule, count in sorted(counts.items())) or "无"
        lines.append(f"- {name}：标注范围外 {len(b['out_of_scope_violations'])} 条告警（{detail}），未做人工真伪鉴定。")
    lines += [
        "",
        "禁止区域使用的 0.6mm 短走线还可能触发 isolated_short_trace；这是注入的附带交互，"
        "未纳入该规则的缺陷/对照标注，单列为范围外告警。原板丝印越界告警同样未经人工审定。",
    ]
    fpc = data["boards"].get("fpc-reinforcement")
    if fpc:
        warnings = fpc["out_of_scope_violations"]
        pth_targets = {v["object"] for v in fpc["labels"] if v["rule_id"] == "min_pth_annular_ring"}
        width_tracks = [int(v["object"].split(":")[1]) for v in fpc["labels"] if v["rule_id"] == "min_track_width"]
        base_track_count = min(width_tracks) if width_tracks else 0
        involved_pads, involved_tracks = set(), set()
        for v in warnings:
            for part in v["object"].split("/"):
                if part.startswith("pad:"):
                    involved_pads.add(part)
                elif part.startswith("track:"):
                    involved_tracks.add(int(part.split(":")[1]))
        if (
            warnings
            and all(v["rule_id"] == "pad_track_clearance" for v in warnings)
            and all(any(v["object"].startswith(f"{pad}/") for pad in pth_targets) for v in warnings)
            and all(i < base_track_count for i in involved_tracks)
        ):
            negative = sum(v["measured_mm"] < 0 for v in warnings)
            positive = sum(0 <= v["measured_mm"] < v["threshold_mm"] for v in warnings)
            pad_ids = sorted(int(p.split(":")[1]) for p in involved_pads)
            track_ids = sorted(involved_tracks)
            lines += [
                "",
                "范围外告警抽样定性：",
                "",
                (
                    f"本次 FPC 的 {len(warnings)} 条范围外告警全部是 "
                    f"`pad_track_clearance`，涉及注入的多层插件孔 "
                    f"pad:{min(pad_ids)}–{max(pad_ids)} 与原板 "
                    f"track:{min(track_ids)}–{max(track_ids)}。"
                    f"按焊盘形状和线段投影的检查近似，{negative} 条测得负间距（铜形状相交），另 "
                    f"{positive} 条为正间距但低于 0.127 mm 阈值。该 FPC "
                    f"基底的注入器选择了走线较少的层 2，而这些既有走线在层 1；插件孔跨层，"
                    f"所以注入位置仍与它们发生间距交互。这些告警由新增 PTH 测例引起，"
                    f"不代表对原板告警的完整人工审定。"
                ),
                "",
            ]
    lines += [
        "",
        "## 复现与局限",
        "",
        "在仓库根目录执行：",
        "",
        "```sh",
        (
            f"python -m benchmarks.run --seed "
            f"{data['seed']} --n "
            f"{data['n_per_class_per_board']} --repeats "
            f"{next(iter(data['boards'].values()))['timing']['repeats']}"
        ),
        "python -m pytest -q",
        "```",
        "",
        (
            "可用 `--examples-root` 指定官方示例目录，`--output` 和 "
            "`--doc` 改变输出路径。缺失示例时命令报错，不伪造数据；相应 pytest "
            "测试跳过。种子和输入相同时几何与标签一致，计时不保证一致。输入 SHA256 "
            "及规则/修复代码 SHA256 见 JSON。"
        ),
        (
            f"变异基准≠真实工程缺陷分布。这里评价的是 {len(RULES)} 类明确几何条件及配对对照上的条件 P/R，"
            "不能代表全板准确率或真实部署召回率。对照数量有限，且没有盲审真实工程；"
            "板内空闲位置的缺陷通常比密集布线容易修复。"
        ),
        (
            "新增通孔跨层可能与另一层原铜产生附带间距告警，这些未标注交互单列在范围外，"
            "不能据此计算全板 precision。未覆盖旋转焊盘、槽孔、完整丝印字形、铺铜实体、"
            "复杂走线与所有规则；原解析器和检查器的近似仍然存在。合成性能不代表有大量焊盘/过孔、"
            "密集交叉或长线段时的性能；没有对官方示例原始缺陷进行完整标注。"
        ),
        "",
    ]
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--examples-root", type=Path, default=EXAMPLE_ROOT)
    parser.add_argument("--seed", type=int, default=20261204)
    parser.add_argument("--n", type=int, default=3)
    parser.add_argument("--repeats", type=int, default=5)
    parser.add_argument("--output", type=Path, default=Path("benchmarks/results.json"))
    parser.add_argument("--doc", type=Path, default=Path("docs/benchmark.md"))
    args = parser.parse_args()
    data = run(args.examples_root, args.seed, args.n, args.repeats)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.doc.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    args.doc.write_text(markdown(data), encoding="utf-8")
    for rule, item in data["aggregate"].items():
        print(
            f"{rule}: P={pct(item['precision'])} R={pct(item['recall'])}"
            + (f" repair={pct(item['repair']['success_rate'])}" if "repair" in item else "")
        )


if __name__ == "__main__":
    main()
