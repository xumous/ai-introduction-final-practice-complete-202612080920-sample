# -*- coding: utf-8 -*-
# ↑ 编码声明。
"""
logic.py —— 谓词逻辑、知识图谱、贝叶斯网络与因果推理。

覆盖课程要求：
- 谓词逻辑：项、原子公式、合一（unification）、前向推理（forward chaining）；
- 知识图谱推理：图结构、邻居查询、最短路径、规则推理；
- 因果推理：结构因果模型（SCM）、do 干预、反事实；
- 概率推理：离散贝叶斯网络的精确枚举。

这些能力用于中医配伍禁忌、法律援助、罕见病诊断、医疗风险解释等题目。
"""
from __future__ import annotations  # ↑ 延迟类型注解。

import itertools  # ↑ 枚举贝叶斯网络的所有取值组合。
import math  # ↑ 概率计算。
from collections import deque  # ↑ 图遍历的双端队列。
from typing import Any, Iterable  # ↑ 类型提示。


# ============================================================
# 一、谓词逻辑：项、原子、合一、前向推理
# ============================================================

class Var:
    """逻辑变量：以 ? 开头的占位符，例如 ?x。"""

    def __init__(self, name: str):
        # ↓ 去掉开头的 ?，统一内部表示。
        self.name = name.lstrip("?")
        # ↓ 便于打印。
        self.text = "?" + self.name

    def __repr__(self):
        # ↓ 调试输出。
        return self.text

    def __eq__(self, other):
        # ↓ 两个变量相等当且仅当名字相同。
        return isinstance(other, Var) and other.name == self.name

    def __hash__(self):
        # ↓ 作为字典键需要哈希。
        return hash(("Var", self.name))


class Atom:
    """原子公式：谓词名 + 参数元组，例如 Treats(麻黄, 感冒)。"""

    def __init__(self, pred: str, args: tuple):
        # ↓ 谓词名。
        self.pred = pred
        # ↓ 参数（字符串常量或 Var）。
        self.args = tuple(args)

    def __repr__(self):
        # ↓ 打印成 Pred(a,b) 形式。
        return f"{self.pred}({','.join(str(a) for a in self.args)})"

    def __eq__(self, other):
        # ↓ 谓词与参数都相同才算相等。
        return isinstance(other, Atom) and other.pred == self.pred and other.args == self.args

    def __hash__(self):
        # ↓ 支持集合去重。
        return hash((self.pred, self.args))


def unify(a: Any, b: Any, subst: dict | None = None) -> dict | None:
    """合一两个项/原子，返回替换字典；失败返回 None。

    规则：
    - 变量可以绑定到任意项；
    - 常量必须完全相同；
    - 已绑定的变量要与绑定值再合一（递归）；
    - 原子要求谓词相同、参数逐个合一。

    知识点：合一是 Prolog 与自动定理证明的核心操作，难度中等偏高。
    """
    # ↓ 初始替换表。
    subst = dict(subst or {})
    # ↓ 如果 a 是已绑定变量，先取出其值。
    if isinstance(a, Var) and a.name in subst:
        # ↓ 递归合一绑定值。
        return unify(subst[a.name], b, subst)
    # ↓ 同理处理 b。
    if isinstance(b, Var) and b.name in subst:
        # ↓ 递归。
        return unify(a, subst[b.name], subst)
    # ↓ 两个都是变量：互相绑定（相同变量则直接成功）。
    if isinstance(a, Var) and isinstance(b, Var):
        # ↓ 相同变量无需绑定。
        if a.name == b.name:
            return subst
        # ↓ 绑定 a -> b。
        subst[a.name] = b
        # ↓ 成功。
        return subst
    # ↓ a 是变量、b 是常量/项：绑定。
    if isinstance(a, Var):
        # ↓ 绑定。
        subst[a.name] = b
        # ↓ 成功。
        return subst
    # ↓ b 是变量：绑定到 a。
    if isinstance(b, Var):
        # ↓ 绑定。
        subst[b.name] = a
        # ↓ 成功。
        return subst
    # ↓ 两个原子：谓词必须一致。
    if isinstance(a, Atom) and isinstance(b, Atom):
        # ↓ 谓词不同则失败。
        if a.pred != b.pred or len(a.args) != len(b.args):
            return None
        # ↓ 逐个参数合一。
        for x, y in zip(a.args, b.args):
            # ↓ 递归。
            subst = unify(x, y, subst)
            # ↓ 失败传播。
            if subst is None:
                return None
        # ↓ 全部成功。
        return subst
    # ↓ 常量比较。
    return subst if a == b else None


def substitute(atom: Atom, subst: dict) -> Atom:
    """把替换表应用到原子上，得到具体事实。"""
    # ↓ 参数逐个替换。
    args = []
    # ↓ 遍历。
    for arg in atom.args:
        # ↓ 变量且已绑定则替换。
        if isinstance(arg, Var) and arg.name in subst:
            # ↓ 取绑定值。
            args.append(subst[arg.name])
        else:
            # ↓ 保留原值。
            args.append(arg)
    # ↓ 返回新原子。
    return Atom(atom.pred, tuple(args))


def forward_chain(rules: list[tuple[list[Atom], Atom]], facts: Iterable[Atom], max_iter: int = 50) -> dict:
    """前向推理：从已知事实出发，反复应用规则直到不再产生新事实。

    参数 rules：[(前提列表, 结论), ...]
    返回：{"facts": [...], "steps": [{"rule": 序号, "derived": 事实, "bindings": {...}}, ...]}

    为什么用前向推理：中医禁忌、法律条款适用等场景天然是“如果满足若干条件，则得出结论”，
    前向推理可以直接生成可解释的推导链。
    """
    # ↓ 事实集合（去重）。
    fact_set = set(facts)
    # ↓ 推导步骤，便于前端展示“为什么”。
    steps = []
    # ↓ 迭代。
    for _ in range(max_iter):
        # ↓ 本轮新增事实。
        new_facts = []
        # ↓ 遍历规则。
        for rule_index, (premises, conclusion) in enumerate(rules):
            # ↓ 为每条规则寻找所有满足前提的绑定组合。
            bindings_list = [{}]
            # ↓ 逐个前提。
            for premise in premises:
                # ↓ 下一轮绑定。
                next_bindings = []
                # ↓ 与当前所有事实尝试合一。
                for binding in bindings_list:
                    # ↓ 遍历事实。
                    for fact in fact_set:
                        # ↓ 尝试合一。
                        merged = unify(premise, fact, binding)
                        # ↓ 成功则保留。
                        if merged is not None:
                            next_bindings.append(merged)
                # ↓ 更新绑定集合（去重）。
                bindings_list = next_bindings
                # ↓ 没有任何绑定则此规则不成立。
                if not bindings_list:
                    break
            # ↓ 应用结论。
            for binding in bindings_list:
                # ↓ 实例化结论。
                derived = substitute(conclusion, binding)
                # ↓ 新事实。
                if derived not in fact_set:
                    # ↓ 加入。
                    new_facts.append(derived)
                    # ↓ 记录步骤。
                    steps.append({"rule": rule_index, "derived": str(derived),
                                  "bindings": {k: str(v) for k, v in binding.items()}})
        # ↓ 没有新事实则收敛。
        if not new_facts:
            break
        # ↓ 合并。
        fact_set.update(new_facts)
    # ↓ 返回。
    return {"facts": sorted(str(f) for f in fact_set), "steps": steps}


# ============================================================
# 二、知识图谱
# ============================================================

class KnowledgeGraph:
    """轻量知识图谱：节点带属性，边带类型与权重，支持查询、子图与最短路。"""

    def __init__(self):
        # ↓ 节点表：id -> 属性字典。
        self.nodes: dict[str, dict] = {}
        # ↓ 邻接表：id -> [(邻居, 关系, 权重)]。
        self.edges: dict[str, list[tuple[str, str, float]]] = {}
        # ↓ 反向邻接表，便于双向查询。
        self.reverse: dict[str, list[tuple[str, str, float]]] = {}

    def add_node(self, node_id: str, **attrs) -> None:
        """添加/更新节点。"""
        # ↓ setdefault 保证已有属性不被清空。
        self.nodes.setdefault(node_id, {}).update(attrs)
        # ↓ 初始化邻接表。
        self.edges.setdefault(node_id, [])
        # ↓ 初始化反向邻接表。
        self.reverse.setdefault(node_id, [])

    def add_edge(self, src: str, dst: str, relation: str = "related", weight: float = 1.0) -> None:
        """添加有向边；节点不存在时自动创建。"""
        # ↓ 确保节点存在。
        self.add_node(src)
        # ↓ 目标节点。
        self.add_node(dst)
        # ↓ 去重：相同起点终点关系只保留一条。
        if not any(nb == dst and rel == relation for nb, rel, _ in self.edges[src]):
            # ↓ 正向边。
            self.edges[src].append((dst, relation, float(weight)))
            # ↓ 反向边。
            self.reverse[dst].append((src, relation, float(weight)))

    def neighbors(self, node_id: str, direction: str = "out") -> list[tuple[str, str, float]]:
        """查询邻居：out 出边、in 入边、both 双向。"""
        # ↓ 出边。
        out = self.edges.get(node_id, [])
        # ↓ 入边。
        incoming = self.reverse.get(node_id, [])
        # ↓ 按方向返回。
        if direction == "out":
            return list(out)
        if direction == "in":
            return list(incoming)
        # ↓ 双向合并。
        return list(out) + list(incoming)

    def shortest_path(self, start: str, goal: str) -> dict:
        """按边权使用 Dijkstra 求最短路。"""
        # ↓ 距离表。
        dist = {start: 0.0}
        # ↓ 父节点。
        parent: dict[str, str | None] = {start: None}
        # ↓ 优先队列（这里用简单列表实现，演示图规模很小）。
        queue = [(0.0, start)]
        # ↓ 已访问。
        visited = set()
        # ↓ 循环。
        while queue:
            # ↓ 排序取最小。
            queue.sort(key=lambda x: x[0])
            # ↓ 弹出。
            d, node = queue.pop(0)
            # ↓ 跳过已访问。
            if node in visited:
                continue
            # ↓ 标记。
            visited.add(node)
            # ↓ 到达目标。
            if node == goal:
                # ↓ 回溯。
                path = []
                # ↓ 反向。
                cur: str | None = node
                # ↓ 直到起点。
                while cur is not None:
                    # ↓ 头插。
                    path.append(cur)
                    # ↓ 父节点。
                    cur = parent[cur]
                # ↓ 反转。
                path.reverse()
                # ↓ 返回。
                return {"path": path, "cost": d}
            # ↓ 扩展。
            for nb, rel, w in self.edges.get(node, []):
                # ↓ 新距离。
                nd = d + w
                # ↓ 更优则更新。
                if nd < dist.get(nb, float("inf")):
                    # ↓ 更新。
                    dist[nb] = nd
                    parent[nb] = node
                    # ↓ 入队。
                    queue.append((nd, nb))
        # ↓ 不可达。
        return {"path": [], "cost": float("inf")}

    def subgraph(self, node_id: str, depth: int = 1) -> dict:
        """以某节点为中心提取 depth 跳以内的子图，供前端可视化。"""
        # ↓ 节点集合。
        nodes = {node_id}
        # ↓ 边集合。
        edges = []
        # ↓ 逐层扩展。
        frontier = {node_id}
        # ↓ 层数。
        for _ in range(max(0, depth)):
            # ↓ 下一层。
            nxt = set()
            # ↓ 遍历当前层。
            for n in frontier:
                # ↓ 双向邻居。
                for nb, rel, w in self.neighbors(n, "both"):
                    # ↓ 记录边（避免重复）。
                    edge = (n, nb, rel, w)
                    # ↓ 反向边也算不同展示。
                    if edge not in edges:
                        edges.append(edge)
                    # ↓ 新节点。
                    if nb not in nodes:
                        nodes.add(nb)
                        nxt.add(nb)
            # ↓ 进入下一层。
            frontier = nxt
        # ↓ 返回节点与边。
        return {
            "nodes": [{"id": n, **self.nodes.get(n, {})} for n in nodes],
            "edges": [{"source": s, "target": t, "relation": r, "weight": w} for s, t, r, w in edges if
                      s in nodes and t in nodes],
        }

    def query(self, **conditions) -> list[str]:
        """按属性查询节点，例如 kg.query(type="herb")。"""
        # ↓ 结果。
        result = []
        # ↓ 遍历节点。
        for node_id, attrs in self.nodes.items():
            # ↓ 所有条件都满足才匹配。
            if all(attrs.get(k) == v for k, v in conditions.items()):
                # ↓ 记录。
                result.append(node_id)
        # ↓ 返回。
        return result


# ============================================================
# 三、贝叶斯网络（离散、布尔节点）
# ============================================================

class BayesianNetwork:
    """离散贝叶斯网络：节点为布尔变量，CPT 以字典给出。

    用法：
        bn = BayesianNetwork()
        bn.add_node("Rain", [], {(): 0.2})
        bn.add_node("Wet", ["Rain"], {(True,): 0.9, (False,): 0.1})
        bn.probability("Wet", {"Rain": True})  # 0.9

    推理方式：枚举所有未观测变量的组合，按拓扑序累乘 CPT，再归一化。
    变量数很少（<12）时精确且直观，适合课程演示。
    """

    def __init__(self):
        # ↓ 节点名 -> 父节点列表。
        self.parents: dict[str, list[str]] = {}
        # ↓ 节点名 -> CPT：键为父节点取值元组，值为 P(True|parents)。
        self.cpt: dict[str, dict[tuple, float]] = {}

    def add_node(self, name: str, parents: list[str], cpt: dict[tuple, float]) -> None:
        """添加节点及其条件概率表。"""
        # ↓ 保存父节点。
        self.parents[name] = list(parents)
        # ↓ 保存 CPT；键统一转成元组。
        self.cpt[name] = {tuple(k): float(v) for k, v in cpt.items()}

    def _topological_order(self) -> list[str]:
        """拓扑排序：保证父节点先于子节点被赋值。"""
        # ↓ 入度。
        indeg = {n: 0 for n in self.parents}
        # ↓ 计算入度。
        for n, ps in self.parents.items():
            for p in ps:
                # ↓ 父节点必须存在。
                if p in indeg:
                    indeg[n] += 1
        # ↓ 队列。
        queue = deque([n for n, d in indeg.items() if d == 0])
        # ↓ 结果。
        order = []
        # ↓ 循环。
        while queue:
            # ↓ 取出。
            n = queue.popleft()
            # ↓ 记录。
            order.append(n)
            # ↓ 更新子节点入度。
            for m, ps in self.parents.items():
                # ↓ 若 m 依赖 n。
                if n in ps:
                    indeg[m] -= 1
                    # ↓ 入度为 0 则入队。
                    if indeg[m] == 0:
                        queue.append(m)
        # ↓ 若存在环，剩余节点追加（演示中不应出现）。
        order.extend([n for n in self.parents if n not in order])
        # ↓ 返回。
        return order

    def probability(self, query: str, evidence: dict[str, bool] | None = None) -> float:
        """计算 P(query=True | evidence)。"""
        # ↓ 证据。
        evidence = dict(evidence or {})
        # ↓ 拓扑序。
        order = self._topological_order()
        # ↓ 未观测变量。
        hidden = [n for n in order if n not in evidence]
        # ↓ 查询变量必须从隐藏列表中移除，否则会被枚举覆盖为两种取值。
        hidden = [n for n in hidden if n != query]
        # ↓ 分子：query=True 的总概率；分母：证据总概率（query 两种取值之和）。
        numerator = 0.0
        # ↓ 分母。
        denominator = 0.0
        # ↓ 枚举隐藏变量的所有布尔组合。
        for values in itertools.product([True, False], repeat=len(hidden)):
            # ↓ 组装完整赋值。
            assignment = dict(evidence)
            # ↓ 填入隐藏变量。
            assignment.update(dict(zip(hidden, values)))
            # ↓ 查询变量固定为 True。
            assignment[query] = True
            # ↓ 计算联合概率。
            p_true = self._joint_probability(assignment)
            # ↓ 累加分子。
            numerator += p_true
            # ↓ 分母先加入 True 分支。
            denominator += p_true
            # ↓ 计算 query=False 的联合概率。
            assignment[query] = False
            # ↓ 累加分母的 False 分支。
            denominator += self._joint_probability(assignment)
        # ↓ 防止除零。
        if denominator < 1e-12:
            return 0.0
        # ↓ 条件概率。
        return numerator / denominator

    def _joint_probability(self, assignment: dict[str, bool]) -> float:
        """按拓扑序累乘 CPT，得到一组完整赋值的联合概率。"""
        # ↓ 概率。
        p = 1.0
        # ↓ 遍历变量。
        for node, parents in self.parents.items():
            # ↓ 未赋值的变量跳过（不应发生）。
            if node not in assignment:
                continue
            # ↓ 父节点取值元组。
            parent_values = tuple(bool(assignment.get(par, False)) for par in parents)
            # ↓ 查 CPT。
            table = self.cpt[node]
            # ↓ 取 P(True|parents)。
            p_true = table.get(parent_values)
            # ↓ 若缺少组合，使用默认 0.5。
            if p_true is None:
                p_true = 0.5
            # ↓ 根据节点取值累乘。
            p *= p_true if assignment[node] else (1.0 - p_true)
        # ↓ 返回。
        return p


# ============================================================
# 四、因果推理（结构因果模型）
# ============================================================

class CausalModel:
    """线性结构因果模型：X_i = Σ w_ji * X_j + noise_i。

    支持：
    - do(X=x)：切断 X 的入边并固定取值，计算下游变量的期望；
    - 反事实：给定观测，推断“如果当时做了不同选择会怎样”。
    这是“医疗风险解释 / 交通诱导 / 投顾归因”等题目的因果分析基础。
    """

    def __init__(self):
        # ↓ 入边：节点 -> [(父节点, 系数)]。
        self.in_edges: dict[str, list[tuple[str, float]]] = {}
        # ↓ 节点偏置（噪声均值）。
        self.bias: dict[str, float] = {}

    def add_node(self, name: str, bias: float = 0.0, parents: list[tuple[str, float]] | None = None) -> None:
        """添加节点及其线性机制。"""
        # ↓ 初始化入边。
        self.in_edges.setdefault(name, [])
        # ↓ 偏置。
        self.bias[name] = bias
        # ↓ 父节点。
        for parent, weight in parents or []:
            # ↓ 确保父节点存在。
            self.in_edges.setdefault(parent, [])
            # ↓ 记录。
            self.in_edges[name].append((parent, float(weight)))

    def _order(self, interventions: dict[str, float]) -> list[str]:
        """拓扑序；被干预节点的入边会被忽略。"""
        # ↓ 入度。
        indeg = {n: 0 for n in self.in_edges}
        # ↓ 计算。
        for n, parents in self.in_edges.items():
            # ↓ 被干预节点不依赖父节点。
            if n in interventions:
                continue
            for p, _ in parents:
                # ↓ 只统计存在的父节点。
                if p in indeg:
                    indeg[n] += 1
        # ↓ 队列。
        queue = deque([n for n, d in indeg.items() if d == 0])
        # ↓ 顺序。
        order = []
        # ↓ 循环。
        while queue:
            n = queue.popleft()
            order.append(n)
            for m, parents in self.in_edges.items():
                # ↓ 干预节点不参与依赖。
                if m in interventions:
                    continue
                # ↓ 若 m 依赖 n。
                if any(p == n for p, _ in parents):
                    indeg[m] -= 1
                    if indeg[m] == 0:
                        queue.append(m)
        # ↓ 补全剩余（防御环）。
        order.extend([n for n in self.in_edges if n not in order])
        # ↓ 返回。
        return order

    def do(self, interventions: dict[str, float]) -> dict[str, float]:
        """执行干预，返回所有变量的期望值。"""
        # ↓ 结果字典。
        values: dict[str, float] = {}
        # ↓ 按拓扑序计算。
        for node in self._order(interventions):
            # ↓ 被干预节点直接固定。
            if node in interventions:
                values[node] = float(interventions[node])
                continue
            # ↓ 计算 Σ w * parent + bias。
            total = self.bias.get(node, 0.0)
            # ↓ 遍历父节点。
            for parent, weight in self.in_edges.get(node, []):
                # ↓ 累加。
                total += weight * values.get(parent, 0.0)
            # ↓ 保存。
            values[node] = total
        # ↓ 返回。
        return values

    def effect(self, treatment: str, outcome: str, value: float, baseline: float | None = None) -> dict:
        """计算把 treatment 设为 value 时 outcome 的期望变化。"""
        # ↓ 基线：未干预时的结果。
        base_values = self.do({})
        # ↓ 基线值。
        base = base_values.get(outcome, 0.0) if baseline is None else baseline
        # ↓ 干预后的值。
        inter_values = self.do({treatment: value})
        # ↓ 干预值。
        after = inter_values.get(outcome, 0.0)
        # ↓ 返回。
        return {
            "baseline": round(base, 4),
            "after": round(after, 4),
            "delta": round(after - base, 4),
            "all": {k: round(v, 4) for k, v in inter_values.items()},
        }

    def counterfactual(self, observed: dict[str, float], interventions: dict[str, float], targets: list[str]) -> dict:
        """反事实：在观测到的事实基础上，若当时采取不同干预，目标会怎样。

        演示实现：用观测值替换干预节点的父节点贡献，再计算目标变量。
        严格的 SCM 反事实需要推断外生噪声，这里做线性近似并明确标注。
        """
        # ↓ 先按观测计算一次，得到噪声近似。
        base = self.do({})
        # ↓ 结果为线性模型，可直接在观测值上叠加干预差异。
        #   对于目标变量，计算干预前后父节点贡献之差。
        result = {}
        # ↓ 干预后的完整取值。
        intervened = self.do(interventions)
        # ↓ 对每个目标。
        for target in targets:
            # ↓ 观测值（若未提供则用模型基线）。
            obs_value = observed.get(target, base.get(target, 0.0))
            # ↓ 目标对干预变量的直接/间接敏感度用两次 do 的差值近似。
            delta = intervened.get(target, 0.0) - base.get(target, 0.0)
            # ↓ 反事实值。
            result[target] = round(obs_value + delta, 4)
        # ↓ 返回。
        return {"counterfactual": result, "intervened": {k: round(v, 4) for k, v in intervened.items()}}
