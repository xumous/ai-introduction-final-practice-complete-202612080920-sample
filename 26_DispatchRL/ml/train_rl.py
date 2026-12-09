# -*- coding: utf-8 -*-
# ↑ 编码声明：本脚本包含中文日志与注释，必须用 UTF-8 保存。
"""
train_rl.py —— 离线训练网格派件 Q-Learning 智能体，并与 A* 基线对比。

运行方式（在项目根目录）：
    C:\\Users\\Happy\\py312\\python.exe ml\\train_rl.py

产出：
- models/qtable_<map>.json：每张地图训练好的 Q 表（可被业务后端直接加载）；
- models/metrics.json：训练配置、成功率、平均步数、平均奖励、A* 基线与样本路径。

为什么训练放在这里而不是运行时：
1. 课程要求所有模型在交付前训练好，EXE 运行时只做加载与推理；
2. 固定随机种子可以把同一份结果复现出来，老师检查时数字可对得上；
3. 业务端在线训练只是为了演示参数变化，默认应加载这里产出的基线模型。
"""
from __future__ import annotations  # ↑ 延迟类型注解，减少导入期开销。

import json  # ↑ 读写地图、预设与指标文件。
import os  # ↑ 拼接项目路径。
import sys  # ↑ 修改模块搜索路径，保证可以 import app 包。
import time  # ↑ 统计每个地图的训练与评估耗时。

# ↓ 项目根目录：ml/ 的上一级；用 abspath 避免从任意工作目录启动时路径错位。
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# ↓ 把项目根插入 sys.path 第一位，这样 `import app` 一定能找到同目录下的包。
sys.path.insert(0, ROOT)

# ↓ 导入本项目新增的网格派件核心：环境、训练循环、A* 与评分都在这里。
from app.core import grid_dispatch as gd  # noqa: E402  （放在 sys.path 调整之后是有意为之）


def load_json(path: str, default):
    """安全读取 JSON：文件缺失或损坏时返回默认值。"""
    # ↓ try 包裹文件读取与解析。
    try:
        # ↓ 以 UTF-8 打开。
        with open(path, "r", encoding="utf-8") as fh:
            # ↓ 解析并返回。
            return json.load(fh)
    # ↓ 任何异常都退回默认值，保证训练脚本不会因一个坏文件完全失败。
    except Exception:
        # ↓ 返回默认。
        return default


def main() -> int:
    """训练全部地图并写出模型与指标；返回进程退出码。"""
    # ↓ 记录总开始时间。
    started_all = time.perf_counter()
    # ↓ 地图文件路径。
    maps_path = os.path.join(ROOT, "data_seed", "maps.json")
    # ↓ 读取地图定义。
    maps_doc = load_json(maps_path, {"maps": []})
    # ↓ 读取训练预设（只是为了让报告里写清楚默认参数来自哪里）。
    presets_doc = load_json(os.path.join(ROOT, "data_seed", "presets.json"), {"defaults": {}})
    # ↓ 默认参数：与前台“平衡训练”一致，保证界面默认值有据可查。
    defaults = presets_doc.get("defaults", {})
    # ↓ 训练回合数：默认 400，可在预设中覆盖。
    episodes = int(defaults.get("episodes", 400))
    # ↓ 学习率。
    alpha = float(defaults.get("alpha", 0.2))
    # ↓ 折扣因子。
    gamma = float(defaults.get("gamma", 0.95))
    # ↓ 初始探索率。
    epsilon = float(defaults.get("epsilon", 0.3))
    # ↓ 探索率衰减。
    decay = float(defaults.get("epsilon_decay", 0.995))
    # ↓ 每回合步数上限。
    max_steps = int(defaults.get("max_steps", 170))
    # ↓ 评估时的拥堵密度。
    eval_density = float(defaults.get("density", 0.05))
    # ↓ 评估回合数。
    eval_episodes = int(defaults.get("eval_episodes", 40))
    # ↓ 模型目录。
    model_dir = os.path.join(ROOT, "models")
    # ↓ 确保目录存在（models 通常已存在，但首次生成时可能为空）。
    os.makedirs(model_dir, exist_ok=True)
    # ↓ 指标汇总。
    metrics = {
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "algorithm": "tabular Q-Learning (off-policy TD control) + A* baseline",
        "exploration": "epsilon-greedy with exponential decay",
        "action_space": ["up", "down", "left", "right"],
        "reward_model": {
            "step": gd.STEP_COST,
            "collision": gd.COLLISION_COST,
            "waypoint": gd.WAYPOINT_REWARD,
            "finish": gd.FINISH_REWARD,
            "congestion_per_severity": gd.CONGESTION_UNIT,
            "astar_congestion_cost": gd.CONGESTION_COST_UNIT,
        },
        "training": {
            "episodes": episodes,
            "alpha": alpha,
            "gamma": gamma,
            "epsilon": epsilon,
            "epsilon_decay": decay,
            "max_steps": max_steps,
            "eval_episodes": eval_episodes,
            "eval_density": eval_density,
        },
        "maps": {},
    }
    # ↓ 打印标题，方便老师直接看终端输出。
    print("=" * 78)
    print("DispatchRL training | episodes=%d alpha=%.2f gamma=%.2f epsilon=%.2f" % (episodes, alpha, gamma, epsilon))
    print("=" * 78)
    # ↓ 逐张地图训练。
    for index, map_doc in enumerate(maps_doc.get("maps", [])):
        # ↓ 构造地图对象；非法地图会抛异常并中止训练，尽早暴露数据问题。
        game_map = gd.build_map(map_doc)
        # ↓ 拥堵课程配置。
        congestion_cfg = game_map.congestion_config or {}
        # ↓ 训练拥堵密度：取课程终点密度，保证训练难度接近评估。
        train_density = float(congestion_cfg.get("density_end", eval_density))
        # ↓ 每回合触发拥堵的概率。
        train_rate = float(congestion_cfg.get("rate", 0.7))
        # ↓ 中途重采样间隔：每张地图不同，形成“动态拥堵”。
        switch_every = int(congestion_cfg.get("switch_every", 25))
        # ↓ 最大严重度。
        max_severity = int(congestion_cfg.get("max_severity", 3))
        # ↓ 固定种子：不同地图用不同种子，避免完全相同的探索轨迹。
        seed = 2600 + index * 17
        # ↓ 构造智能体。
        agent = gd.build_agent(alpha=alpha, gamma=gamma, epsilon=epsilon, decay=decay, seed=seed)
        # ↓ 用 BFS 距离初始化 Q 表，避免未访问状态随机游走（详细原因见核心模块注释）。
        init_states = gd.initialize_heuristic(agent, game_map)
        # ↓ 构造训练环境：动态拥堵、课程密度、固定步数上限。
        env = gd.DispatchEnv(game_map, density=train_density, rate=train_rate,
                             max_severity=max_severity, max_steps=max_steps,
                             switch_every=switch_every, seed=seed + 1)
        # ↓ 开始计时。
        t0 = time.perf_counter()
        # ↓ 训练；时间预算给 25 秒，正常只需百毫秒级。
        train_stats = gd.train_agent(agent, env, episodes=episodes, max_steps=max_steps, time_budget=25.0,
                                     density_start=float(congestion_cfg.get("density_start", train_density)),
                                     density_end=train_density)
        # ↓ 训练耗时。
        train_seconds = round(time.perf_counter() - t0, 3)
        # ↓ 在同一批随机拥堵图上评估 Q 策略与 A*。
        eval_stats = gd.evaluate_policy(agent, game_map, episodes=eval_episodes,
                                        density=eval_density, max_steps=max_steps,
                                        max_severity=max_severity, seed=seed + 2)
        # ↓ Q 表保存路径。
        qtable_name = "qtable_" + game_map.key + ".json"
        # ↓ 保存 Q 表（QLearning.save 只写文件，不依赖 Flask）。
        agent.save(os.path.join(model_dir, qtable_name))
        # ↓ 组装单张地图的指标。
        metrics["maps"][game_map.key] = {
            "key": game_map.key,
            "name": game_map.name,
            "rows": game_map.rows,
            "cols": game_map.cols,
            "start": list(game_map.start),
            "targets": [list(t) for t in game_map.targets],
            "obstacles": [list(o) for o in sorted(game_map.obstacles)],
            "q_table_file": qtable_name,
            "config": {
                "episodes": episodes,
                "alpha": alpha,
                "gamma": gamma,
                "epsilon": epsilon,
                "epsilon_decay": decay,
                "max_steps": max_steps,
                "train_density": round(train_density, 4),
                "density_start": float(congestion_cfg.get("density_start", train_density)),
                "train_rate": train_rate,
                "switch_every": switch_every,
                "seed": seed,
            },
            "train": {
                "episodes_run": train_stats["episodes"],
                "seconds": train_seconds,
                "q_states": train_stats["q_states"],
                "q_table": train_stats["q_table"],
                "initial_states": init_states,
                "success_rate_last": train_stats["success_rate_last"],
                "avg_reward_last": train_stats["avg_reward_last"],
                "final_epsilon": train_stats["epsilon"][-1] if train_stats["epsilon"] else epsilon,
                "reward_tail": train_stats["rewards"][-20:],
                "success_tail": train_stats["success"][-20:],
            },
            "eval": eval_stats,
        }
        # ↓ 终端打印单张地图结果，字段与界面一致。
        print(
            "[%s] train %.2fs | q_states=%d | train_success=%.2f | eval Q success=%.2f steps=%.1f reward=%.1f | A* success=%.2f steps=%.1f reward=%.1f"
            % (game_map.key, train_seconds, train_stats["q_states"], train_stats["success_rate_last"],
               eval_stats["q"]["success_rate"], eval_stats["q"]["avg_steps"], eval_stats["q"]["avg_reward"],
               eval_stats["astar"]["success_rate"], eval_stats["astar"]["avg_steps"],
               eval_stats["astar"]["avg_reward"]))
    # ↓ 汇总统计。
    map_values = list(metrics["maps"].values())
    # ↓ 地图数量。
    metrics["summary"] = {
        "maps": len(map_values),
        "total_seconds": round(time.perf_counter() - started_all, 3),
        "avg_q_success": round(sum(m["eval"]["q"]["success_rate"] for m in map_values) / max(1, len(map_values)), 4),
        "avg_astar_success": round(
            sum(m["eval"]["astar"]["success_rate"] for m in map_values) / max(1, len(map_values)), 4),
        "avg_q_steps": round(sum(m["eval"]["q"]["avg_steps"] for m in map_values) / max(1, len(map_values)), 3),
        "avg_astar_steps": round(sum(m["eval"]["astar"]["avg_steps"] for m in map_values) / max(1, len(map_values)), 3),
        "avg_q_reward": round(sum(m["eval"]["q"]["avg_reward"] for m in map_values) / max(1, len(map_values)), 3),
        "avg_astar_reward": round(sum(m["eval"]["astar"]["avg_reward"] for m in map_values) / max(1, len(map_values)),
                                  3),
        "total_q_states": sum(m["train"]["q_states"] for m in map_values),
    }
    # ↓ 指标文件路径。
    metrics_path = os.path.join(model_dir, "metrics.json")
    # ↓ 写入 JSON：ensure_ascii=False 保留中文地图名。
    with open(metrics_path, "w", encoding="utf-8") as fh:
        # ↓ 缩进 2 空格，便于人工检查与答辩展示。
        json.dump(metrics, fh, ensure_ascii=False, indent=2)
    # ↓ 打印汇总。
    print("-" * 78)
    print(
        "summary: maps=%d total=%.2fs | Q success=%.2f steps=%.1f reward=%.1f | A* success=%.2f steps=%.1f reward=%.1f"
        % (metrics["summary"]["maps"], metrics["summary"]["total_seconds"],
           metrics["summary"]["avg_q_success"], metrics["summary"]["avg_q_steps"], metrics["summary"]["avg_q_reward"],
           metrics["summary"]["avg_astar_success"], metrics["summary"]["avg_astar_steps"],
           metrics["summary"]["avg_astar_reward"]))
    # ↓ 提示输出位置。
    print("models written to:", model_dir)
    # ↓ 正常退出。
    return 0


# ↓ 只有直接运行脚本时才执行训练。
if __name__ == "__main__":
    # ↓ 用 SystemExit 把返回值作为退出码，便于自动化脚本判断。
    raise SystemExit(main())
