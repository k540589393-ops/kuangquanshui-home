# 开发指南与模块地图

每轮先读[项目圣经](BIBLE.md)与最新验收记录。交付时更新圣经的最近交接，并追加当日验收。所有路径以项目根目录为起点。

## 一次决定如何进入房间

```text
run_home.sh → project.godot → scenes/Main.tscn → scripts/main.gd
  ├─ Godot 显示、寻路、碰撞、活动特写与桌面模式
  └─ RoomHTTPBridge → DataBridge.tick_life → life_engine.py --once --automatic
       ├─ room_memory / home_life  生活建议、经历和愿望
       └─ autonomous_studio.step
            读取现场 → 组装模型输入 → 模型选择一个动作 → 调用对应工具
            → 工具回执和实际作品 → 记录决策、核对愿望
```

[心跳](brain/life_engine.py)给模型选择机会。主入口 [autonomous_studio.py](brain/autonomous_studio.py) 保留 `step()`、项目读写接口与命令行，**当前 `HANDLERS` 共注册 31 个动作名**（分为 7 个模块），角色可以任意选用或停止：

| 改动范围 | 文件和职责 |
| --- | --- |
| 模型看到的资料 | [planning.py](brain/studio/planning.py) 生成提示词、布局、空位、愿望、画布、工作区、近期工具结果和未解决问题 |
| 单轮调用边界 | [context.py](brain/studio/context.py) 传入目录、隔离状态、决定 ID 与房间请求，返回工具结果、目标物件 ID 和作品 ID |
| 日常与绘画 · 6 | [activity.py](brain/studio/activity.py) 处理 `do_nothing`、`keep_current`、`rest`、`daily_activity`、`respond_owner`、`paint_canvas`。画布读写由 [canvas_studio.py](brain/canvas_studio.py) 负责 |
| 造物与草稿 · 6 | [projects.py](brain/studio/projects.py) 处理 `propose_project`、`write_scene_code`、`install_project`、`evaluate_project`、`abandon_project`、`scene_draft_tool`。草稿保存在 `active_project.json` 与 `data/works/scene_drafts/` |
| Mac 工作区 · 5 | [workspace.py](brain/studio/workspace.py) 处理 `web_search`、`web_read`、`read_workspace`、`code_workspace`、`save_reusable_tool`。[mac_workspace.py](brain/mac_workspace.py) 管路径、子进程、Seatbelt、工具库与学习记录 |
| 房间与扩建 · 4 | [world.py](brain/studio/world.py) 处理 `move_furniture`、`remove_furniture`、`workspace_to_room`、`world_expand`。[room_sandbox.py](brain/room_sandbox.py) 经 `resolve_room_target()` 统一按 `world_index.json`（或兼容单房 `room_layout.json`）定位目标房间，校验几何、碰撞、交互格、路径、版本与锁；[world_graph.py](brain/world_graph.py) 管多房间/多楼层拓扑、跨房寻路与整组回滚 |
| 实验室与视觉 · 5 | [lab.py](brain/studio/lab.py) 处理 `lab_git`、`preview_world`、`deploy_preview`、`blender_model`、`inspect_visual`。[dev_lab.py](brain/dev_lab.py) 管隔离预览世界、Blender 导出与多视角渲染 |
| 对话与项目 · 2 | [dialogue.py](brain/studio/dialogue.py) 处理 `chat_owner`、`update_long_project`。[dialogue_projects.py](brain/dialogue_projects.py) 管长期项目登记册与多轮沟通 |
| Mac 软件与 QQ · 3 | [mac_apps.py](brain/studio/mac_apps.py) 处理 `qq_check_messages`、`qq_send_owner`、`mac_app_operate`。[qq_bridge.py](brain/qq_bridge.py) 管 QQ 私聊感知、身份核验与发送回读 |
| 保存与追溯 | [state.py](brain/studio/state.py) 管草稿和工作室 JSONL。[home_storage.py](brain/home_storage.py) 供草稿、画布、愿望关联、Mac 工作区共用，原子替换单个 JSON 文件 |

### 房间读写与数据所有权约定
- **单房兼容与多房间隔离**：有 `data/world_index.json` 时，所有编辑、重载（`/reload_layout`、`/sync_world`）、撤销与快照均经 `resolve_room_target(base, room_id)` 定位当前/目标房间的实际 `layout_file`；无 `world_index.json` 时 100% 回退单房 `data/room_layout.json`。两屋同名物件互不影响。
- **五类数据边界**：开发工程（Git 仓库） / 正式小屋（`data/` 下布局、世界索引、房间、快照、撤销栈） / 角色创作（`~/Documents/Kuangquanshui/` 与 `data/works/`） / 项目与经历（`data/projects/`、愿望、学习与决策日志、NAS Mem0） / 私密与公开展示（登录配置、私聊与可公开 `audience_live.json` 严格隔离）。

新增动作时在对应模块写处理函数，在 `HANDLERS`、`audience_feed.py`、`audience_panel.gd`、模型说明和本指南中同步登记，并补成功、拒绝、重试或中断样例。保持旧动作名、文件位置和已保存 ID 兼容。禁止把开发者的测试目标写入自然运行的愿望。

## 其他模块

| 范围 | 入口 |
| --- | --- |
| 桌面和视角 | [主场景组装](scripts/main.gd)、[macOS 窗口模式](scripts/desktop/macos_desktop_mode.gd)、[原生桥](native/src/mac_wallpaper_bridge.mm)。native/src/gdextension_interface.h 为接口头文件，native/bin 为构建产物 |
| 房间与角色 | [房间](scripts/voxel/room_builder.gd)、[家具](scripts/voxel/voxel_furniture_library.gd)、[体素网格](scripts/voxel/voxel_mesh_builder.gd)、[着色器](shaders/)、[角色](scripts/character/voxel_character.gd)、[寻路](scripts/character/room_grid_pathfinder.gd) |
| 行动与可见反馈 | [控制器](scripts/character/autonomy_controller.gd) 负责走动、打断和抵达记录，仍有本地随机日常活动。[特写](scripts/ui/activity_view.gd) 展示实际画布、项目文件或最近快照。[HUD](scripts/ui/room_hud.gd) 提供检查器和时间轴 |
| 控制入口 | [本地 HTTP 桥](scripts/integrations/room_http_bridge.gd)、[数据桥](scripts/integrations/data_bridge.gd)、[MCP](mcp_server/room_mcp_server.py)。外部工具名见 TOOLS，与角色动作表分别维护 |
| 模型和访客 | [日常模型](brain/room_choice.mjs)、[工作室和访客模型](brain/llm_call.mjs)、[访客建议](brain/visitor_agency.py)。建议、采纳、执行分开留证 |
| 长期记录 | [检索与候选](brain/room_memory.py)、[生活经历写回与愿望](brain/home_life.py)、[作品和愿望关联](brain/work_linker.py)。NAS 共享盘挂载、Mem0 读写和本地保存分别确认 |

## 验证边界

- [常规检查](tests/run_checks.py) 使用合成房间、临时 HOME，覆盖 Python 测试与[独立 Godot 往返测试](tests/check_room_roundtrip.py)。后者只复制源码、场景和着色器等必要资源，通过临时端口及进程 ID 确认测试对象，不加载正式存档、NAS 配置和桌面原生扩展。
- [动作回归](tests/test_studio_dispatch.py) 注入测试决定，覆盖全部 17 个动作名和日志关联，包含超时、过期回执和存档失败。手工的 [test_core_e2e.py](tests/test_core_e2e.py) 会操作 17890 上的房间并触发生命心跳，不能对正式实例运行。[记忆对照实验](tests/run_memory_ab_experiment.py) 会请求模型，单独评估。
- [自然运行日志](data/studio_history.jsonl) 先按 scheduled_heartbeat、decided_by 与 degraded 筛选，再用 decision_id 关联 [Godot 回执](data/decision_trace.jsonl)。检查目标来源、脚本、画布或布局。到达电脑前只证明位置发生变化。
- 布局操作的 disk_verified 表示磁盘内容一致。实时同步要求 /reload_layout 成功，且 /state 的 room_layout 与预期一致后才有 verified。超时后磁盘可能已改变，先查两端和撤销点再试。隔离目录只核对本地副本。
- 正式房间、测试房间与手动演示分开统计。无窗口测试不能证明桌面画面、角色自发立项或 NAS 写回成功。

## 后续整理顺序

1. 核对模型选择与本地活动的冲突，特别是沉默、暂时搁置、访客建议与随机走动，验证低优先级动作不会覆盖已选择的行为。
2. 按目标关联源码、测试、工具版本和实际作品。用未给题的常驻记录分别验收自主移动与自写代码安装新物件。观察期间不注入任务。
3. 再按职责拆分 Mac 工作区和场景编译器，优先保留工具调用与存档兼容。原生桥退出时的注销警告另列在桌面工程中处理。

## 工具学习与复用

- 工作区保留原来的三种入口。可用 `read_workspace` 的 `op=tool_card` 和 `tool_id` 查当前工具卡。查卡不执行代码。规划视图 `mac_workspace.reusable_tools` 提供库文件是否可用、源稿是否变化和函数提示。源码中提取的函数名只作提示。
- `save_reusable_tool` 直接验证候选脚本。可选 `cases` 保存由她定义的 JSON 用例，每项含 `function`、`args`、`expect`。同名已验证工具换版还要给当前 `expected_sha256` 和新用例。沙箱对候选版运行累计用例，旧工具文件和登记表核对一致后再替换。失败保留旧版。可另取编号，或用原有的 `restore_version` 恢复指定快照。
- `code_workspace` 的 `op=use_tool` 只接受这次选定的工具编号、当前版本、公开函数名及 JSON 位置参数数组，可加 `expect` 核对返回值。未给预期只报告调用完成。保留原有脚本调用入口。Python 与 Node 都在原工作区沙箱中执行。不能通过桌面卡片代她调用。
- `tool_reuse_summary` 按登记版本与决策回执核对。两种输入得到相同输出也可能正确。隔离与开发者来源不计入自然里程碑。同次专注中的多步属于一个自然时段。学习日志须与原决策逐项一致才标成本地回读，无法确认的记忆保持未知。
