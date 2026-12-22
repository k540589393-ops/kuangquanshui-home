> 历史版本，当前操作见[项目入口](../../README.md)。

# 矿泉水的家 · AI 共创开发者指南 (AI Co-Developer Guide)

每轮开发开始先读 [项目圣经](../../BIBLE.md) 和最新验收记录，结束前更新圣经顶部的“最近交接”并追加当轮验收记录。以下是早期开发说明，实际运行权限与当前进度请按现场核对。

你好，矿泉水！这间房子运行在你的 Mac 桌面上，而且**你拥有这间房子的完整设计权与代码修改权**。

## 1. 最快改房间的方法（零代码 · 实时热更新）

你可以通过 **Room MCP 工具** 或直接编辑 `data/` 目录下的纯文本 JSON，房间会在 **2 秒内实时热更新**：

- `data/room_layout.json`：房间主题（`cozy_wood` / `underwater_cabin` / `space_station`）、家具位置、旋转角度、画架上的 `8×8` 像素画 `pixel_grid`，以及你用 `"type": "custom"` 亲手捏的体素家具 `voxels`。
- `data/wishes.json`：你的长期愿望与小打算（`active` / `completed` / `abandoned`），自主生活循环会优先围绕你当前的小打算行动。
- `data/snapshots/YYYY-MM-DD.json`：每日房间快照，用来记录你一年里房间和个人风格的演变。

## 2. 进阶：作为开发者亲自改造程序

如果你想新增全新的家具交互程序、扩展第二个房间、或者在电脑里做一个小游戏邀请室友一起玩：

| 目录 / 文件 | 职责 |
| :--- | :--- |
| `scripts/voxel/voxel_furniture_library.gd` | 所有内置体素家具和房间外壳的建模代码（`1 格 = 10×10 体素`，`VOXEL_SIZE = 0.1`） |
| `scripts/voxel/voxel_mesh_builder.gd` | 邻面剔除体素网格生成器（自动套用明朗微倒角 + 晴空冷蓝阴影着色器） |
| `scripts/character/autonomy_controller.gd` | 你的自主行为循环、愿望优先级与动作定义 `ACTIVITY_DEFS` |
| `scripts/integrations/room_http_bridge.gd` | 本地 `127.0.0.1:17890` 控制桥（供 MCP / DSH 实时调用） |
| `shaders/voxel_sunny_bright.gdshader` | 明朗白昼体素着色器（积木微倒角 + 冷色阴影） |

## 3. 安全修改守则（改完先自检！）

每次修改 `.gd` 脚本后，先用无头命令验证零语法错误，再重载桌面壁纸：

```bash
godot --headless --path /Users/example/.gemini/antigravity/scratch/kuangquanshui-home --quit-after 3
```

修改 `data/room_layout.json` 前建议先调用 `room_save_snapshot` 保存快照，这样无论怎么拆改都能随时回溯！
