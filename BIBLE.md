# 《矿泉水的家》项目圣经

> **最高优先级是让矿泉水用自己写的代码建设自己的世界。** 给她可观察的环境、可组合的工具和真实反馈。她决定做什么、怎么做、何时停下来，也可以改变主意。

**完善生活互动、家具与休息恢复，复用未变化的家具节点**　进餐按正确账本恢复，休息和换装保持连贯，修正同房到达位置与异房旧目标。气泡区分满桌、递出、避用、取消和试色，猫咪可自行结束玩耍。保留邀请草稿和信箱阅读位置，重复到场不继续取信。核对家具操作、工具用例、日历与暂停的便笺。 隔离副本通过 137 项单测和 18 组集成检查。 九室布局更新仅复用同房且配置与状态均未变化的家具，修复窗景重复切换、断路及旧时区凭据，区分装饰重建与实物取回。重复到场、换房、两张床、跨年与渲染使用独立场景核验。 隔离副本通过 100 项单测和 14 组集成检查。 [小屋上手与互动反馈](docs/小屋上手与互动反馈.md)

**自主选画幅与作品保存**　新画可按题材自选宽高，各 16 至 256 像素，默认 128 × 128。旧作保留尺寸。画架、笔尖、回放、展框与圈注跟随比例。已保存和房间动作分别反馈。明确清空最后一项便笺及追求后不再保留旧值。 隔离副本通过 55 项单测和 6 组集成检查。

**最近交接 · 生活需求和自主尝试**　公开快照 `c40c19c` 包含[生活需求与自主尝试](docs/验收记录/2026-12-24.md)和[生活痕迹与记忆](docs/验收记录/2026-12-23.md)。日常记录和作品留在各自的本地环境中。

**上版记录 · 单击家具和厨房联动**　详见[操作与验证](docs/单击家具和厨房联动.md)。

**上版记录 · 自主规划与生活连续性**　已纳入九室动作、生活需求和工作室改进。详见[功能及验证](docs/自主规划与生活连续性.md)。此快照不含私人验收日志、运行配置或存档。

**上版记录 · 桌面共同生活开发计划**　12 月 22 日，[五阶段十二批计划](docs/桌面共同生活开发计划.md)已建立。下一批 P0.1 从她主动向玩家请求画室参考开始。规划与功能进度分开记录，正式代码仍为 caa13f8。[交接记录](docs/验收记录/2026-12-22.md#桌面共同生活开发计划)


历史运行情况仅保留在本机。

## 一、核心原则（不轻易改变）

| 议题 | 约定 |
| --- | --- |
| 环境与工具 | 给画笔、体素/建模工具、文件与沙箱执行器、预览与真实反馈；**绝不**把具体作品、愿望、固定作息或行动顺序写进自主逻辑。 |
| 自主性 | 定时器与事件只提供思考机会；允许不动、沉默、自定醒来时间、推迟、拒绝、放弃和改主意。访客建议保留来源，绝不自动变为命令。 |
| 真实证据 | 动作动画、气泡或停留时长不能冒充产出。写文件、测试通过、预览、入屋部署、工具复用均须以 `decision_id`、源码哈希与实机回读分别记账；**隔离实验与开发者调用绝不抵扣自然里程碑**。 |
| 记忆与隐私 | 真实生活事实、分权限 NAS 记忆与本地连续性打通；旧 5 字段记录绝不补猜结果；区分未观察、未检索、离线与未发生；严守私聊、密钥与本机资料隐私边界。 |
| 持续性与回滚 | 跨心跳、专注工作、睡眠唤醒及重启均保留项目、画布、源码、工具版本与安全撤销点。 |

---

## 五、常用入口速查

| 用途 | 路径 |
| --- | --- |
| 启动/心跳/调度 | [run_home.sh](run_home.sh) → [data_bridge.gd](scripts/integrations/data_bridge.gd) → [life_engine.py](brain/life_engine.py) → [autonomous_studio.py](brain/autonomous_studio.py) / [sleep_schedule.py](brain/sleep_schedule.py) |
| 动作与工作区 | [planning.py](brain/studio/planning.py)、[workspace.py](brain/studio/workspace.py)、[world.py](brain/studio/world.py)、[dev_lab.py](brain/dev_lab.py)、[focus_session.py](brain/focus_session.py) |
| 记忆与愿望 | [room_memory.py](brain/room_memory.py)、[home_life.py](brain/home_life.py)、[work_linker.py](brain/work_linker.py)、[dialogue_projects.py](brain/dialogue_projects.py) |
| 验收与漏斗 | [funnel_report.py](brain/funnel_report.py)、[maintenance_24h_upgrade.py](scripts/maintenance_24h_upgrade.py)、[run_checks.py](tests/run_checks.py) |
| 架构与接口说明 | [README.md](README.md)、[AI_DEV_GUIDE.md](AI_DEV_GUIDE.md)、[AGENTS.md](AGENTS.md) |
