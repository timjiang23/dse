# rtl-eval 使用手册

这个命令给所有分支提供相同的测量条件。它不读取优化指南，不创建代理，不替项目决定最优架构。主对话负责准备基线、验证测试平台、冻结配置、复核日志和决定是否交付。没有加载 `rtl-orfs` 的代理可以直接执行命令。

## 环境

需要 Linux、Bash、GNU Make、Python 3.9+ 和 ORFS 所需的 PyYAML、Verilator、Icarus Verilog（含 vvp）、Yosys/ABC 与支持 VCD 的 OpenSTA。使用项目固定版本的 [OpenROAD-flow-scripts](https://github.com/The-OpenROAD-Project/OpenROAD-flow-scripts)。本次实测组合如下。

| 组件 | 验证版本 |
|---|---|
| ORFS | [bf9f1d2](https://github.com/The-OpenROAD-Project/OpenROAD-flow-scripts/tree/bf9f1d2b54e0a34cd87dc9c09b47aa2719a8d15b) |
| Yosys、ABC | Yosys 0.66，配套 yosys-abc。0.52 无法执行此版 ORFS 的 stat -hierarchy |
| OpenSTA | 3.2.0 |
| Verilator、Icarus | 5.032、12.0 |
| 综合库 | Nangate45 typical、ASAP7 7.5T RVT TC 的 NLDM |

将 `ORFS_ROOT` 指向包含 flow 目录的仓库根。默认使用其 `tools/install/yosys/bin/yosys` 与 `tools/install/OpenROAD/bin/sta`。使用其他安装位置时，把 `YOSYS_EXE` 和 `OPENSTA_EXE` 设为可执行文件的绝对路径，确保其余工具和匹配的 ABC 在 PATH 中。不要把命令行选项放入这两个变量。仓库不附带 EDA 二进制或 PDK。

## 从原版到两条分支

在 dse 仓库根目录执行。以下示例要求已配置环境，使用全新的输出路径。先以原版为参照，两个分支第一次用未修改的副本做一致性检查。

```bash
DSE="$PWD"
TASK="$DSE/examples/rtl-eval/arbiter"
RUN="$(mktemp -d)"
cp -R "$TASK/rtl" "$RUN/a"
cp -R "$TASK/rtl" "$RUN/b"
"$DSE/rtl-eval" "$TASK/eval.json" --rtl "$TASK/rtl" --reference --out "$RUN/base"
"$DSE/rtl-eval" "$TASK/eval.json" --rtl "$RUN/a" --baseline "$RUN/base/measure.json" --out "$RUN/a0"
"$DSE/rtl-eval" "$TASK/eval.json" --rtl "$RUN/b" --baseline "$RUN/base/measure.json" --out "$RUN/b0"
```

只安装了 DSE 技能时，使用 `python3 -B "$SKILL_DIR/scripts/rtl_eval/cli.py"` 代替仓库根入口。也可将整个 `scripts/rtl_eval/` 复制到公共工具目录，让所有代理调用同一份 `cli.py`。示例工程位于 dse 仓库的 `examples/rtl-eval/` 下，实际项目应使用自己的公共配置和测试平台。

### 主对话派工

1. 为基线与候选使用同一套工具、配置和固定输入。把工具目录、配置、测试、基线及评分规则放在分支工作区之外。先检查原版功能、测量窗口和分项结果。若原版本身时序未过，可将完整测量作为归一化参照，保留不合格标记。
2. 给双方相同的绝对命令模板和公开合同。只让代理替换 `--rtl` 为自己的候选目录，`--out` 为新的独占目录。分别指定是否加载领域指南。不能把指南内容发给无指南分支。建议先用每个分支的原版副本验证环境一致，明确这项开销是否计入用户给出的预算。
3. 每轮将 `measure.json` 的 `eligible`、`score` 和 `metrics` 写入 DSE 台账。主对话核对 `contract`、`baseline_sha256` 与源文件摘要，检查原始日志。分数只在同一合同和基线下比较。未通过的记录写入失败原因。对方能收到的公开证据可摘录到 `evidence.txt`，完整 VCD 和日志留在分支目录。
4. 最终从锁定的候选源码重新评测。若有留出输入，先对该输入重新测原版并建立独立参照。不得向候选泄露留出数据。工具不会自动对裸 RTL 做形式等价证明或检查全部活性性质，按项目需要另行验证。

## 接入新项目

复制仓库中的 `examples/rtl-eval/mac` 或 `arbiter`，保留其 SDC 相对路径或改成项目约束。直接采用项目的 ORFS DESIGN_CONFIG，确保文件顺序、库和顶层与交付设置相同。必须来自可信的主对话或项目维护者。Make、Tcl 和仿真都能执行代码，共用路径并不保证隔离。

- 在设计的 mk 文件中用 `$(RTL_DIR)` 构造 VERILOG_FILES 和 VERILOG_INCLUDE_DIRS。顶层、平台、有效 Liberty、宏、参数和报告路径通过 ORFS Makefile 解析。支持以空白分隔的源文件列表、`-DNAME[=value]` 和简单的 VERILOG_TOP_PARAMS 名值对。RTL 仿真通过实例路径设置顶层参数，门级使用已固化的映射版本。测试平台不要重复设置参数。RTL 目录只放工程输入，保留每个候选的源文件。
- 现有 SDC 直接作为时序输入。示例的 `RTL_EVAL_PERIOD_PS` 取自 JSON，用于传递仿真和 SDC 的时钟周期。Nangate45 在 SDC 中转换到 ns，ASAP7 使用 ps。主时钟命名可以不同。请保证无未约束端点和未解释的 STA 告警。
- 每个候选单独设置 WORK_HOME。评测器调用 ORFS 原生 `1_2_yosys.v` 目标，读取 `synth_stat.txt` 面积。该版本的完整 `synth` 会继续生成 ODB。评测在映射网表停止，用同库同 SDC 的 OpenSTA 运行全局 setup/hold、TNS、关键路径与 VCD 功耗报告，不进入布局布线。所有 PPA 都是无布线寄生提取的估算。
- 自动模型由 Yosys 从有效 Liberty 导出，只展开用于门级仿真的副本。STA 始终分析原始网表。项目有特殊单元或 SRAM 时指定 `cell_models`，提供完整、能通过 Icarus 的功能模型并核实活动标注。禁止用空黑盒代替。ASAP7 官方 SIMPLE 库的 CON 到 SN 输出弧按 ORFS 的 [STA-1212 说明](https://github.com/The-OpenROAD-Project/OpenROAD-flow-scripts/blob/bf9f1d2b54e0a34cd87dc9c09b47aa2719a8d15b/flow/platforms/asap7/liberty_suppressions.tcl)保留日志并计数。
- 本版面向扁平、单时钟、单角、常规端口名称的数字设计。路径使用无空格的 ASCII 目录。测试频率、复位边界和输入窗口必须可复现。项目若依赖多时钟、外部 IP 编译器、特殊 Make 环境或四态无效数据，请保留已有验证流程并显式适配，不能直接套用示例分数。

### JSON 字段

所有相对文件路径都从配置 JSON 所在目录解析。配置、测试、约束和库由主对话管理。

| 字段 | 含义 |
|---|---|
| design_config、tb_files | ORFS 设计 mk 路径，按顺序编译的自检 testbench 文件数组 |
| scope、clock、period_ps | 仿真顶层/直接 DUT 实例，例如 tb/dut，时钟输入端口名，偶数整数 ps |
| replay | fixed 要求网表输入轨迹、窗口拍数、完成量与基线一致。closed_loop 允许反馈造成不同请求和排空时长，要求同一 workload 与完成量 |
| weights | 按指标名给出非零权重。正数鼓励更大，负数鼓励更小。被评分的指标与参照都必须大于零 |
| limits | 可选。每项可指定 min、max、min_ratio、max_ratio，后两者相对原版 |
| plusargs | 可选。传递给两次 vvp 的固定参数，如 `["+seed=4183"]`。保留 +gate 和 +period_ps |
| fixed_files | 可选。将间接引用的固定激励文件、配置片段和依赖纳入指纹。不会复制文件或自动解析全部依赖 |
| cell_models | 可选。Icarus 能读取的门级功能模型文件数组，提供后替代自动导出 |

### 测试平台约定

RTL 和门级运行都接收 `+period_ps=N`。门级编译额外定义 `POST_MAP` 并在仿真时传入 `+gate`。先复位并让状态有效，再在低电平开始统计。仅门级用 `$dumpfile("activity.vcd")` 和 `$dumpvars(0,dut)`，输出完整的整数时钟周期。结束时钟回到低电平。不能有未解释的 X/Z、零活动标注或未标注引脚。

任何功能错误用 `$fatal` 结束。两次仿真成功后各输出唯一一行，其内容必须相同。例如下面是调度示例的一次实际输出。

```text
RTL_EVAL {"pass":true,"workload":"arb-51dce711","cycles":287,"completed":260,"trace":"e2cc4f3a","metrics":{"p99_cycles":53,"max_missed":3}}
```

测试平台负责核对功能、实际进度与完整输入集。用固定的外部到达和反压流标识 workload。闭环模式应对队列守恒、非法授权、活性超时等单独断言，记录逐拍轨迹摘要。仅比较相同 workload 字符串不足以证明外部输入一致。额外数值可放入 metrics，不能覆盖 PPA 或吞吐。额外的 trace 在原版和候选之间允许变化，每版自身的 RTL 与网表摘要必须一致。

## 分数与输出

原版归一为 100。对每个权重 w 与候选/原版之比 r，分数为 `100 × exp(Σ(w × ln r) / Σ|w|)`。示例中 MAC 的周期、每笔能耗、平均功率、面积权重为 35/30/15/20。调度器另计吞吐和尾延迟，等待上限作为硬约束。此权重仅属于示例。固定窗口和完成量下功率与能耗成正比，设置权重时要考虑两者合计影响。

- `period_ns` 是目标周期减全局最坏建立裕量。`setup_ns`、`hold_ns` 为最坏裕量，负值自动拒绝。`setup_tns_ns` 和 `hold_tns_ns` 同为 ns。原始路径见 sta.log。
- `area_um2` 为映射单元面积，`power_mw` 为平均功率，另记 internal、switching 和 leakage 分量。`throughput` 为完成笔数除以实际拍数。`energy_pj` 为功率 mW 乘实际时钟周期 ns 再除以吞吐。
- 退出码 0 表示评测合格。2 表示完成测量但硬门槛未过，分数仅供诊断。命令行用法错误和已存在的输出目录也会由参数解析器拒绝，此时没有新的测量文件。1 表示评测失败。使用新目录并核对本次 `measure.json` 的 status、eligible 和 reject，失败时查看 error 与相应日志。
- 输出含逐步命令与退出码、工具和输入哈希、ORFS 原生目录、RTL 与网表测试结果、VCD、标注与 STA 报告。默认每条外部命令超时 900 秒，可通过 `--timeout` 调整。该指纹便于复查，不替代只读挂载、独立可信复测或安全隔离。
