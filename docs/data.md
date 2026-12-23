# 如何核对数据

## 样本单位

一轮由一个电路、一个随机种子和 500 个训练步骤定义。每步 8 个候选。9 轮共有 36,000 个训练候选。另有 NMCNR 种子 43 的 23 个已完成步骤，即 184 个候选。合计 36,184 个，重复计算不重复记进度。候选可以跨多个工况进行 AC/DC 和瞬态仿真，因此不能拿候选数代替进程调用数。

| 文件 | 含义 |
|---|---|
| baselines.csv | shipped 为发布网表，yaml 为配置默认值。warnings 包含参数被限制到有效范围的情况 |
| training.csv | circuit、seed、step 是联合键。mean_training_reward 和 pm_feasible_percent 表示该步候选平均训练奖励及 PM 满足率，百分数按 0 至 100 记录 |
| designs.json | 每轮独立复测对应的器件参数与归一化动作。器件单位、顺序和离散步长请按固定版本电路配置解析 |
| corners.csv | 每个 design_id 对应 21 行。tt_nominal 加上 5 种工艺 × 2 种电压 × 2 种温度。1v62、1v98 对应 1.62 V、1.98 V，温度为 −25°C 和 125°C |
| calls.csv | 逐轮初始化、训练、最终评估、独立复测调用。包含从中断恢复后实际执行的额外调用 |
| summary.csv | delta_reward_50 是末 50 步均值减首 50 步均值。last50_pm_pct 是末 50 步的平均 PM 满足率。review 表示有缺测，below_target 表示记录齐全但未全部通过 |
| paired_nmcf.csv | 同工况逐项计算种子 43 减种子 42。尾部均值按每个设计各自最差的 ceil(21 × 20%) 个工况算 |
| ledger.csv | 全部正式尝试的可核实调用量。下方注明和完整轮次的区别 |

## 读数

recommendations.csv 保存 102 条推荐记录。同一设计可能出现在不同集合中，不能将其视作 102 个独立样本。rank 表示该轮、该集合内的推荐顺序。action_real 与 action_normalized 是 JSON 数组，顺序遵循上游参数配置。9 个独立复测设计均与对应轮次 verified_pvt 第一名的归一化动作逐项一致。归档提取命令为 `python tools/recommendations.py /path/to/wsl_full recommendations.csv`。

gain_db 为低频增益，gbw_hz 为单位增益交越频率，pm_deg 为相位裕度，sr_v_per_us 为转换速率。psrp_db、psrn_db、cmrr_db 和 setting_time_s 保留上游符号和字段拼法。FOML、FOMS 与 active_area_author 使用上游口径。env_reward 是复测的环境得分，与训练平均奖励用途不同。six_violations 统计相位裕度、增益、正负电源抑制、共模抑制、建立时间六项中分数为负的数量。env_targets_met 表示环境奖励非负，不代表芯片签核。

inspect_raw 行的 issues 说明异常。空值不填零。PFC 种子 42 全部 21 行和 NMCNR 种子 42 的 ff_1v98_-25C 触发同一联合检查，无法仅凭该标签断定功耗和转换速率两项都出错。

## 截止记录与去重

- 完整轮次 461,564 次，已含 9 × 42 次独立复测。另加基线 32 次、早期 check_step10 的 42 次、中断后废弃的 NMCNR 种子 42 旧尝试 21,048 次、种子 43 未完成轮 2,134 次，共 484,820 次。归档按尝试目录去重，WSL 原件、备份和压缩副本只取一份。
- 种子 42 旧尝试完成过 174 步，重跑后不并入有效曲线。种子 43 的 NMCNR 在第 24 步中断。第 20 步有断点。进度表只同步到第 22 步，第 23 步依据同一工作目录的训练日志补录，平均奖励 −5.5990，PM 满足率 12.50%。最后数据时间为北京时间 2026-12-20 17:58:47。
- 该次调用日志有 2,132 个完整行和 1 个截断行，退出记录有 2,134 个不同进程号且覆盖调用日志中所有进程号。取两者并集得到 2,134 次可核实调用。未落盘的调用无法确认。退出码为 0 仍可能缺少量测。
- 工具 collect.py 导出已完成轮次。ledger.csv、partial、examples 为独立保存的历史资料，不由该工具推算。发布包不含大体积原始日志或本地检查点，无法仅用本包还原每个进程的启动时间。
