# 来源与发布边界

论文为 Jintao Li 等，*AnalogGym-Opt: An LLM-Oriented Optimization Infrastructure for Analog Circuit Sizing with GRPO*，IEEE Transactions on Computer-Aided Design of Integrated Circuits and Systems，2026。[DOI 10.1109/TCAD.2026.3733612](https://doi.org/10.1109/TCAD.2026.3733612)。

- [AnalogGym-Opt 固定版本](https://github.com/Computing-Intelligent-Decision-Team/AnalogGym-Opt/tree/10093e3496ef2c7d06494d91d131b0cc5de6c25b) 提供策略、代理模型、奖励、环境、配置与电路接口。
- [AnalogGym](https://github.com/CODA-Team/AnalogGym)、[SkyWater PDK](https://github.com/google/skywater-pdk) 和 [ngspice](https://ngspice.sourceforge.io/) 是电路、模型与仿真工具的相关来源。各依赖遵循各自条款。
- 本仓库整理团队实验中编写的自动化脚本、独立审计逻辑、实测数据和新增的配对分析工具。为适配固定版本，启动器包含少量接口名称和匹配表达式。未打包上游项目、器件库、模型权重、原论文或译文。
- 当前版本未指定团队代码和数据的开源许可证。由团队确认授权范围后再添加 LICENSE。引用论文不能代替对第三方材料许可的核对。

## 贡献说明

团队负责实验选题、配置、运行与结果审阅。OpenAI Codex 辅助脚本开发、数据核对、测试及文档整理。研究结论由团队审核。
