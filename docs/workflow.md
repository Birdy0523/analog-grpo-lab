# 从输入到独立复测

## 只看历史结果

在仓库根目录按 README 的四条命令执行。结果与 data 目录对比即可。离线分析只使用 Python 标准库。测试针对随仓库发布的冻结数据。

## 准备新的实验

以下是未来在具备授权的 Linux 环境手动执行的操作，不会在打开仓库时自动运行。需要 Python 3.11 或 3.12、Git、Bash 5、ngspice 和可写的独立工作目录。历史环境使用 Python 3.12.3、ngspice 42、CPU，最多 6 个仿真工作进程。requirements.txt 给出兼容范围，未锁定全部历史依赖。

```bash
git clone https://github.com/Computing-Intelligent-Decision-Team/AnalogGym-Opt.git ../AnalogGym-Opt
git -C ../AnalogGym-Opt checkout --detach 10093e3496ef2c7d06494d91d131b0cc5de6c25b
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
ngspice -v
python pipeline/lab.py plan
```

使用干净的完整上游检出，包含 simulation_files/sky130_pdk。plan 只打印 80 个任务编号。编号从 0 开始，每 8 个任务换一个种子。42 至 51 是本实验选择的重复编号。索引 0 和 8 分别为 NMCF 的种子 42 和 43。用 prepare 单独检查代码转换时另指定输出目录，例如 `python pipeline/lab.py prepare --index 8 --out work/preflight`。正式运行使用新目录。

## 三种入口

```bash
# 八个电路的两种 TT 基线
python pipeline/lab.py baseline --out work

# 仅复测已发布的 NMCF 种子 43 设计，跳过训练
python pipeline/lab.py replay --index 8 --out work --workers 2

# 新训练一轮并复测。按集群分配的 CPU 资源选择并发量
python pipeline/lab.py train --index 0 --out work --workers 2
```

每个任务复制必要运行文件到独立目录，PDK 使用只读用途的符号链接。原工程会清理自身的 simulation_output，切勿把已有实验目录指作临时项目。实验程序检查上游提交号，并对临时副本进行三处定点转换：让四个非标称 TT 工况正确应用电压及温度、让 VAE 使用任务种子、让显式恢复从已保存步骤之后继续。定位失败时终止。原项目不被修改。

新训练沿用外部 GRPO、RGCN 与 VAE 代理的 proxy 模式。每步 8 个候选，同组比较产生策略更新信号。部分候选做多工况验证，最终评估再检查候选设计。审计器优先取已验证 PVT 推荐中的首个可重放设计，其次使用同类历史和最终集合，PVT 无候选时退回 TT。以实际参数去重。独立复测 21 个工况，每个工况执行一次 AC/DC 和一次瞬态分析。原始证据保存在本地 audit 文件夹，不应随公开仓库上传。

## 恢复及汇总

仅在确认原任务已退出、保留原目录备份并信任本机生成的检查点时使用 resume。PyTorch 完整快照能执行反序列化代码，禁止加载外部下载的快照。该入口适用于新版生成的工作目录。历史 WSL 的旧断点保留在原机，不能直接交给新版入口。

```bash
python pipeline/lab.py resume --index 0 --out work --workers 2
```

恢复时校验运行标识、代码摘要、优化器状态及随机状态，重用上次快照中的智能体和环境。快照在第 1 步及后续每 10 步完成后、下一步开始前保存。断点之后重算的步骤按新日志覆盖。并行调度和依赖差异仍会影响数值，不能保证逐位相同。

若训练已完成但独立复测中断，单独执行 `python pipeline/lab.py audit --index 0 --out work`。复测器核对输入签名，继续缺少的工况。若重复调用或损坏的日志导致计数偏离预期，分析程序会要求核对，保留原日志。

```bash
python tools/collect.py work exported
python tools/report.py --data exported --out exported/summary.csv
# 仅在两个种子都已完成且复测可读时执行
python tools/paired.py --input exported/corners.csv --out exported/paired.csv
```

每个实验批次使用新输出根目录。多任务并发时各任务分配不同 index，单轮的仿真线程数由 workers 限制。学校 GPU 调度、CUDA 随机状态和分布式训练尚未接入。当前 ngspice 仍在 CPU 上运行。
