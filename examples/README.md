# 单独存放的教学实验

SMC 为前期练习，不在八电路统计之内。先看 smc/tt_designs.csv、grpo_steps.csv 和 4 张图，随后对照 pvt_original.csv 与 pvt_ac_pair.csv。练习把 M_C0 加倍，GBW 从约 1.921 MHz 降至 0.960 MHz。复测发现 fs_1v62_125C 对测试夹具电容选择敏感，不能直接选较好的读数作为结论。

smc/01.txt 和 06.txt 为原 Ubuntu 环境分段操作记录，路径与本仓库不同。06.txt 涉及旧环境的 ngspice 初始化文件，勿整段执行。三个 Python 脚本依赖上游 SMC 工程和当时生成的运行目录，独立运行前需要准备相应输入。图片是历史实测数据绘图。

pilot 目录保留前期参数核对、候选表及正式队列的第 10 步独立检查。候选表中的 training_reward 与复测 env_reward 分开解读。只有 check_step10 的 42 次调用计入正式总账。
