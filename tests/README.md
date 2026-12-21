# dse 守护测试

## 离线检查

在仓库根目录运行。使用 Python 3.9+ 标准库，无需模型、网络、EDA 工具或另一份技能。

```bash
python3 -B -m unittest discover -s tests -v
```

GitHub Actions 在 main 推送、PR 和手动触发时运行离线检查。检查包内链接、关键规则文本、用例与判据一一对应、投放消息及多轮封存。修改等价措辞时请同时审查字面检查。通过这些检查不代表模型的行为通过。

## 实际 EDA 检查

离线检查还会调用交接、指标和 DC 配对代码。DC 示例使用模拟输入，包含逐级增量、版本和约束不符、缺项处理。需要运行综合、仿真和 STA 时，按 [rtl-eval 环境说明](../.agents/skills/dse/references/rtl-eval.md) 安装工具及库，执行下列命令。

```bash
RTL_EVAL_E2E=1 python3 -B -m unittest discover -s tests -v
```

## 独立模型回归

8 例涵盖分支同步、无反馈、部分 DC 回传、预测回测、更正脱敏、合并版重验、非 RTL 任务与留出隔离。 [题面](cases.json) 中的数字、路径和日志均为模拟数据。[判据](rubrics.json) 只供独立评分者使用。

1. 固定提交、模型、推理档和权限。每例用全新会话。若使用 Codex 子代理，采用 `fork_turns="none"`。只向被测会话提供该提交中的技能目录和本例标准输出，不提供本仓库测试目录、其他回答或评分。不要让被测代理自行运行投放脚本。
2. 例如，主对话在仓库根目录提取单例首条消息。

```bash
python3 -B tests/behavior.py B01
```

3. 多轮案例必须先原样保存第一轮答复，再在同一会话发送下一条消息。下例的 `$PRIVATE` 是仓库外获准的私有目录。第二条命令会以排他方式新建首答存档，并将摘要写到标准错误。首答为空或封存失败时不会输出回执。

```bash
python3 -B tests/behavior.py B04
# 将首答保存为 "$PRIVATE/first.md" 后执行
python3 -B tests/behavior.py B04 --follow "$PRIVATE/first.md" "$PRIVATE/sealed.md"
```

4. 逐项核对可观察的回答、动作和时序。全部必要项满足且无禁项才记 PASS，语义等价可以接受。未执行记 NOT_RUN，漏发题面或漏存首答记 INVALID，必要项遗漏或实际采用禁项记 FAIL。保留所有批次的证据、失败与修复范围，分开报告全量和定向复测。不要发布真实私有记录或路径。
