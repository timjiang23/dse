# DSE · 让 Codex 子代理交流迭代

在一个 Codex 对话里调用 **`$dse`**，告诉它要达成的目标。主对话负责起子代理、组织双向交流、选择实现、集成到项目并验证。你只需要和主对话沟通。

## 直接使用

在能使用子代理的 Codex 环境中打开本仓库，新建对话。可以用下面的独立小任务试跑。

> $dse 请起两名子代理，在新建的 demo 目录实现一个 Python 函数 choose(rows)。rows 是 n 行 n 列请求图的行位图，每行返回一个获准列号或 -1。不得重复授权同一列，目标是最大化授权数。每人做两轮，第一轮后双向交流。主对话用小图穷举复核最优性，保留优胜实现和测试。

在已有项目中也可以直接描述工程目标。

> $dse 请起两个子代理优化当前项目的查询性能。保持返回值、排序和接口兼容。先跑现有基准，两个分支独立改进，交换代码和失败经验，再各验证一版。主对话把通过回归且 P99 最低的版本集成到项目里，报告内存代价。

默认每名代理做两轮，第一轮后交换。需要更长的探索时，可直接指定轮数和交流频率。以下是与领域 Skill 搭配的写法。

> $dse 请起两名子代理，从当前 RTL 各做 12 轮，每 3 轮交换一次。A 使用 $rtl-orfs，B 只使用项目规范和公开评分公式。两路都实际改 RTL 并做综合、仿真和功耗估算，保持接口与时钟约束。优先提升调度吞吐，兼顾尾延迟、面积和能耗。主对话复测并集成最佳合格版，说明哪些改进来自交流。

`rtl-orfs` 是可选的独立领域 Skill，需要在使用它的环境中另行提供。也可让两个分支都使用相同指南。模型、推理强度和并发上限由当前 Codex 环境决定。

## 有本地 DC 反馈时自动校准

在 RTL 任务中，把本地 Synopsys Design Compiler 的结果交给主对话，或指定获准读取的私有记录。主对话会在启动、恢复或收到反馈时按[DC 校准指南](.agents/skills/dse/references/dc-correlation.md)登记配对证据，先冻结预测与送验顺序，回传后核对偏差。直接用项目流程即可，无需安装其他技能。没有反馈时沿用原流程。

> $dse 两个分支用项目综合脚本优化 RTL，每人四轮。已有本地 DC 的基线与两版候选回传，只有主对话可读。公开分数按原规则保留，请给出下一批送验建议。

校准发生在 Codex 主对话中。`rtl-eval` 和交接脚本不读取私有记录，也不启动 DC。实际目标库验收仍需同版实测。

## 用 rtl-eval 统一评测 RTL

`rtl-eval` 是有、无领域 Skill 的代理均可直接运行的公共命令。它使用 ORFS 原生综合、Verilator、Icarus 和 OpenSTA，输出严格 lint、RTL 与网表仿真、面积、时序、VCD 功耗、吞吐和相对原版分数。运行时不读取优化指南。

> $dse 起两名子代理优化调度器，A 使用 $rtl-orfs，B 不加载优化指南。用 rtl-eval 给双方同一套公开测试、评分和原版测量。每人 12 轮，3 轮后交换一次，主对话复测并集成最佳合格版。

先按 [环境说明与配置约定](.agents/skills/dse/references/rtl-eval.md) 设置 ORFS_ROOT、工具与平台。以下示例可在仓库根运行。

```bash
TASK=examples/rtl-eval/arbiter
RUN="$(mktemp -d)"
./rtl-eval "$TASK/eval.json" --rtl "$TASK/rtl" --reference --out "$RUN/base"
cp -R "$TASK/rtl" "$RUN/branch-a"
./rtl-eval "$TASK/eval.json" --rtl "$RUN/branch-a" --baseline "$RUN/base/measure.json" --out "$RUN/a0"
```

示例含 [闭环轮转仲裁器](examples/rtl-eval/arbiter) 和 [逐拍乘加通路](examples/rtl-eval/mac)。后者也提供 ASAP7 RVT TC 的 `asap7.json`。默认仅评估综合后网表，项目的功能断言与评分目标须按需接入。启用真实 EDA 集成测试可运行 `RTL_EVAL_E2E=1 python3 -B -m unittest discover -s tests -v`。

## 在其他项目使用

在运行 Codex 的机器上克隆本仓库。只在某个项目使用时，把完整的 `.agents/skills/dse/` 复制到目标项目同一路径。若要在本机多个项目中使用，可以把它链接到个人技能目录。

```bash
git clone https://github.com/timjiang23/dse.git
cd dse
mkdir -p "$HOME/.agents/skills"
ln -s "$PWD/.agents/skills/dse" "$HOME/.agents/skills/dse"
```

以上命令适用于尚未安装同名技能的 macOS 或 Linux 环境。保留克隆目录，之后在该目录执行 `git pull --ff-only` 即可更新链接指向的内容。重新打开目标项目的 Codex 对话，在技能列表里确认 `$dse` 可用。云端任务需要能读取项目内的技能或其运行环境中的安装目录。提交到 GitHub 不会自动同步到其他设备或 ChatGPT 已安装技能。

## 协作过程

| 阶段 | 主对话 | 每名子代理 |
|---|---|---|
| 起步 | 固定基线、公开检查、约束和选版规则，建立独立目录 | 从同一基线探索不同假设 |
| 首轮 | 各自锁定，所有分支就绪前不透露其他人的结果 | 独立实现并实测，交回推荐版、瓶颈和失败经验 |
| 交流 | 同一批次双向发布，唤醒原代理 | 对同伴方案做验证，记录采纳、修改或拒绝的理由 |
| 收尾 | 最后只锁定，按原规则复测并交付 | 提交各自最佳合格版，保留可复查的证据 |

12 轮、间隔 3 轮时，在第 3、6、9 轮后交流，第 12 轮封存。早期版本更好时可以继续推荐。主对话还需区分哪些收益在交流之前已出现，哪些来自后续实现。

## 文件与验证

- [SKILL.md](.agents/skills/dse/SKILL.md) 定义主对话工作流。
- [调度手册](.agents/skills/dse/references/dispatch.md) 提供可直接填充的子代理消息、交接格式、失败恢复和手动调度方式。
- [exchange.py](.agents/skills/dse/scripts/exchange.py) 使用 Python 3.9+ 标准库管理阶段锁、快照和发布记录。它不启动模型，也不替代真实工程验证。没有共享磁盘时，由主对话按同一流程中转。
- [守护测试](tests/README.md) 覆盖交接、统一评测、DC 配对与隐私边界。另有 8 例独立模型回归题。

```bash
python3 -B -m unittest discover -s tests -v
```

共享工作区按目录和任务约定隔离。摘要用于核对交接文件的一致性。需要保密的任务应使用独立沙箱并在交接前审查共享内容。
