# -*- coding: utf-8 -*-
"""fix_cancel.py —— 统一修复“弹窗取消按钮文案”缺陷（开发期工具）。

问题来源：多数项目在创建用户弹窗里把取消按钮写成了 `t("clear")` / `t("delete")` /
`t("close")` 等，导致按钮显示“清空/删除/关闭”，与“取消”语义不符；还有项目用了
`t("cancel")` 但字典里没有 `cancel` 键，界面会直接显示小写 “cancel”。

本脚本做三件事（幂等，可重复执行）：
1. 若字典缺少 `cancel` 键，则在 en/zh 字典开头插入 `cancel: "Cancel"` / `cancel: "取消"`；
2. 把所有 `{ id: "cancel", label: ..., kind: "ghost" }` 的 label 统一改成 `t("cancel")`；
3. 打印每个文件的修改数量，便于核对。

用法：python _shared/fix_cancel.py 01 02 ... 21
"""

import os  # 路径操作
import re  # 正则替换
import sys  # 命令行参数

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # 仓库根目录


def patch_file(path):  # 处理单个 app.js
    """返回 (是否修改, 说明)。"""
    with open(path, encoding="utf-8") as fh:  # 读取文件
        text = fh.read()  # 全部内容
    if 'id: "cancel"' not in text:  # 没有取消按钮
        return False, "no cancel action"  # 跳过
    changed = []  # 修改点记录
    if not re.search(r"\n\s*cancel:\s*\"", text):  # 字典里没有 cancel 键
        en_match = re.search(r"\n(\s*)en:\s*\{[^\n]*\n", text)  # 找到 en 字典开头
        if en_match:  # 找到了
            indent = en_match.group(1) + "  "  # 比字典键多两个空格
            insert_at = en_match.end()  # 插入位置
            text = text[:insert_at] + indent + 'cancel: "Cancel",\n' + text[insert_at:]  # 插入英文键
            changed.append("en.cancel")  # 记录
        zh_match = re.search(r"\n(\s*)zh:\s*\{[^\n]*\n", text)  # 找到 zh 字典开头
        if zh_match:  # 找到了
            indent = zh_match.group(1) + "  "  # 缩进
            insert_at = zh_match.end()  # 位置
            text = text[:insert_at] + indent + 'cancel: "取消",\n' + text[insert_at:]  # 插入中文键
            changed.append("zh.cancel")  # 记录
    pattern = re.compile(r'(\{ id: "cancel", label: )([^,]+)(, kind: "ghost" \})')  # 取消按钮模式

    def repl(match):  # 替换回调
        return match.group(1) + 't("cancel")' + match.group(3)  # 统一文案

    new_text, count = pattern.subn(repl, text)  # 执行替换
    if count:  # 有替换
        text = new_text  # 更新
        changed.append("label x%d" % count)  # 记录
    if not changed:  # 无变化
        return False, "already ok"  # 跳过
    with open(path, "w", encoding="utf-8") as fh:  # 写回
        fh.write(text)  # 保存
    return True, ", ".join(changed)  # 返回说明


def main():  # 入口
    """按项目编号批量修复。"""
    numbers = sys.argv[1:] or [str(i).zfill(2) for i in range(1, 31)]  # 默认全部
    for no in numbers:  # 遍历编号
        matches = [d for d in os.listdir(ROOT) if d.startswith(no + "_")]  # 找目录
        if not matches:  # 缺失
            print("[%s] folder not found" % no)  # 提示
            continue  # 继续
        path = os.path.join(ROOT, matches[0], "web", "app.js")  # app.js
        if not os.path.isfile(path):  # 文件不存在
            print("[%s] app.js missing" % no)  # 提示
            continue  # 继续
        changed, note = patch_file(path)  # 修复
        print("[%s] %s: %s" % (no, "patched" if changed else "skipped", note))  # 输出


if __name__ == "__main__":  # 脚本入口
    main()  # 执行
