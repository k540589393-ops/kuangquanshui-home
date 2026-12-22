# Gemini v2 的 54 个文件怎么用

2026-12-17 · Codex · 依据用户提供的 v2 原包。该表是接入建议，所有素材均未安装。后续修订包要按实际文件单独复核。

**先把工具和反馈做实。** 优先验证手持道具、可中断动作、创作进度展示与可移动物件。角色可以忽略点击、继续旧作品、放弃计划。写入经历时只认有实际回执的事件。

- [网页计划](https://gemini.google.com/scheduled) 保留五条每小时任务。独立研究成果经本机验证后再由反重力接入现有工程。[修订会话](https://gemini.google.com/app/2e4ebfcc08430d6e)
- 当前约束为 10×10 逻辑格。家具局部体素范围 x、z 为 0–19，y 为 0–24，最多 600 个体素。逻辑格和体素分开计量。原生入口见 `native/src/mac_wallpaper_bridge.mm`。
- 原包 SHA-256 为 `8f7d115e2970681cdca24a8045cbb50975c8179bba9432084f9eddbfc9111597`，CRC 完整。手册标称区间相加 70 期。原索引的 68 期、11 个着色器及 6 份原生源码需勘误。
- Godot 4.8.stable.official.6b1d9928d。将 28 份脚本单独放入空白工程并生成类缓存，用 `godot --headless --path "$TMP_PROJECT" --check-only --script res://文件名.gd` 逐项检查。同时看日志中的 SCRIPT ERROR，退出码可能为零。通过仅表示解析通过。
- `DailyHabitDeck.gd` 第 15 行无法推断 weekday 类型。临时替换为 `var weekday: int = int(Time.get_datetime_dict_from_system().get("weekday", 0))` 后单文件复测通过。固定星期偏好仍不采用。
- 原包的 `mac_wallpaper_bridge.gdextension` 声明了 `mac_wallpaper_bridge_init`，所附四个 .mm 未提供定义。未编译原生代码，未运行发布脚本，未测 Metal、性能或功耗。


## 文档

| 文件 | 检查范围或结果 | 建议 | 接入前要做的事 |
|---|---|---|---|
| `01_美术参考与配色规范_1至13期.md` | 清单核对 | 参考 | 提取配色为可选择的数据，补色盲和小尺寸辨识测试 |
| `02_Godot4_明朗体素渲染与打光手册_1至15期.md` | 清单核对 | 参考 | 按实际 12 个着色器建对照场景，单独测动态增删家具后的光照 |
| `03_体素资产管线与全屋道具规格清单_1至15期.md` | 清单核对 | 参考 | 沿用 0.1 米体素，按正式房间的格子、交互点和体素预算换算 |
| `04_AI角色自主生活与治愈动画设计_1至12期.md` | 清单核对 | 参考 | 动作表现可参考，角色决策、记忆和进度由实际事件驱动 |
| `05_macOS动态壁纸工程与低功耗常驻指南_1至15期.md` | 清单核对 | 参考 | 转为显示器、休眠、隐私、功耗的回归清单 |
| `README.md` | 清单核对 | 参考 | 更正总期数与文件清单，36×36 体素方案不覆盖现有房间 |

## GDScript

| 文件 | 检查范围或结果 | 建议 | 接入前要做的事 |
|---|---|---|---|
| `ActionChainRunner.gd` | 解析通过 | 优先试验 | 动作链只执行已选择的动作，补中断清理和失败回执 |
| `AtomicSave.gd` | 解析通过 | 适配后试验 | 检查重命名返回值，写入失败保留旧档并反馈 |
| `CameraSafeAreaCenterer.gd` | 解析通过 | 适配后试验 | 测试刘海屏与双屏切换，避免裁掉工作台 |
| `CircadianAndWeatherSync.gd` | 解析通过 | 适配后试验 | 只向角色提供时间和环境观测，标明天气来源 |
| `CoFocusController.gd` | 解析通过 | 暂缓 | 专注计时只作环境信号，移除活动加权 |
| `CozyFoleyMixer.gd` | 解析通过 | 适配后试验 | 声音绑定真实交互事件，校验静音 |
| `CozyTapReactor.gd` | 解析通过 | 适配后试验 | 点击作为观察输入，保留忽略选项，取消固定爱心回应 |
| `DailyHabitDeck.gd` | 解析失败 | 暂缓 | 星期和天气加权代替了角色偏好，类型修复仅用于复测 |
| `EmoteBubble3D.gd` | 解析通过 | 适配后试验 | 表情气泡只展示已选回应 |
| `FaceAndOutfitController.gd` | 解析通过 | 适配后试验 | 服装和表情接口接角色决定，校验骨骼挂点 |
| `GentleBreakNudge.gd` | 解析通过 | 暂缓 | 固定时长触发提醒会越过角色的沉默选择 |
| `HandPropController.gd` | 解析通过 | 优先试验 | 优先试验笔与工具挂点，切换工作时释放上一件道具 |
| `HeadLookController.gd` | 解析通过 | 适配后试验 | 视线跟随需可关闭，允许专注时不看观众 |
| `IdleFidgetScheduler.gd` | 解析通过 | 适配后试验 | 限于空闲小动作，禁止写入创作进度 |
| `JournalReflector.gd` | 解析通过 | 暂缓 | 复用现有记忆服务，检查离线回退与原事件对应关系 |
| `MiniProjectTracker.gd` | 解析通过 | 暂缓 | 随机续题和固定进度不能作为真实作品记录 |
| `OfflineLifeSimulator.gd` | 解析通过 | 暂缓 | 按离开时长虚构画作、冲茶和日记，禁止写回 Mem0 |
| `PlantPotStation.gd` | 解析通过 | 适配后试验 | 可观察植物状态，是否照料由角色决定 |
| `RoomStoryCurator.gd` | 解析通过 | 暂缓 | 照片应来自真实作品或事件，取消计数解锁布景 |
| `RoomWalker.gd` | 解析通过 | 优先试验 | 移动后复查交互点与可达性，路径失败返回原因 |
| `SeatAlignTweener.gd` | 解析通过 | 优先试验 | 座位朝向对齐后验证可打断与离座 |
| `SmartActionStep.gd` | 解析通过 | 优先试验 | 步骤数据用于执行与展示，避免固化活动顺序 |
| `SpringFloat.gd` | 解析通过 | 适配后试验 | 仅作插值，确保不同帧率收敛一致 |
| `SunnyCatAI.gd` | 解析通过 | 适配后试验 | 可单独试验橘猫碰撞与避让，勿替矿泉水决策 |
| `TelephotoIsoRig.gd` | 解析通过 | 适配后试验 | 同一机位比较正交和长焦下的笔触可见性 |
| `ToneMapGuard.gd` | 解析通过 | 适配后试验 | 校验调色前后作品颜色偏差 |
| `UtilityBrain.gd` | 解析通过 | 暂缓 | 效用打分不得覆盖模型已选行动或沉默 |
| `VoxelMultiPropBaker.gd` | 解析通过 | 适配后试验 | 仅烘焙无交互装饰，保留可移动物件身份与撤销能力 |

## macOS

| 文件 | 检查范围或结果 | 建议 | 接入前要做的事 |
|---|---|---|---|
| `MacDisplayAndShutdownGuard.mm` | 静态核对 | 适配后试验 | 与现有原生桥对照，测试拔屏和退出清理 |
| `MacHotKeyAndSingleInstance.mm` | 静态核对 | 适配后试验 | 比对已有单实例与快捷键注册，防止重复监听 |
| `MacLockAndAudioEtiquette.mm` | 静态核对 | 适配后试验 | 隔离测试锁屏隐私与音量恢复 |
| `MacPowerBridge.mm` | 静态核对 | 适配后试验 | 记录电源状态变化与帧率策略，实机测量 |
| `mac_wallpaper_bridge.gdextension` | 静态核对 | 暂缓 | 缺入口实现及匹配产物，保留正式扩展配置 |

## 着色器

| 文件 | 检查范围或结果 | 建议 | 接入前要做的事 |
|---|---|---|---|
| `cozy_hover_outline.gdshader` | 未上机 | 适配后试验 | 测小尺寸轮廓，避免穿透遮挡 |
| `cozy_water_surface.gdshader` | 未上机 | 适配后试验 | 检查水面与透明物排序 |
| `curtain_breeze.gdshader` | 未上机 | 适配后试验 | 检查窗帘是否穿墙及挡住画布 |
| `pastel_wallpaper_sky.gdshader` | 未上机 | 适配后试验 | 使用天空材质单独验证，避免与空间材质混测 |
| `sun_dapple_floor.gdshader` | 未上机 | 优先试验 | 优先测窗前树影与新家具遮挡关系 |
| `sun_light_beam.gdshader` | 未上机 | 适配后试验 | 测透明叠加开销及光束穿墙 |
| `tea_steam_ribbon.gdshader` | 未上机 | 适配后试验 | 绑定真实的热源状态，空闲时关闭 |
| `voxel_clean_ao.gdshader` | 未上机 | 优先试验 | 优先对比新家具接触阴影和色板偏差 |
| `voxel_foliage_breeze.gdshader` | 未上机 | 适配后试验 | 检测小植物顶点权重及静止功耗 |
| `voxel_micro_bevel.gdshader` | 未上机 | 适配后试验 | 确认色板纹理和材质参数齐全后再测边缘 |
| `voxel_wood_sheen.gdshader` | 未上机 | 适配后试验 | 观察木质高光在小尺寸下是否闪烁 |
| `window_rain_drops.gdshader` | 未上机 | 适配后试验 | 检查无雨时的开销和玻璃排序 |

## 处理脚本

| 文件 | 检查范围或结果 | 建议 | 接入前要做的事 |
|---|---|---|---|
| `batch_clean_voxel.py` | AST 通过 | 适配后试验 | 只在临时副本测试 Blender 单位、轴向、原点和导出 |
| `custom.py` | AST 通过 | 暂缓 | 先验证裁剪后控制桥所需模块完整 |
| `release_macos.sh` | bash -n 通过 | 暂缓 | 签名身份为占位符，库名与扩展配置不符，不执行提交 |

## v2.1 增量复核

下载文件为 `~/Downloads/KuangquanshuiHome_v2.1_Errata_Patch.zip`，SHA-256 为 `90392e33c23dc33fe3ffc2ba8e3ad1a3d54b8434f2374ceb999895a0d067c363`。11 个文件，CRC 完整。差异文件只包含 6 个现有文件的变更。新增的桥接头文件、实现和 SConstruct.template 另附。包里另有评审说明及差异文件本身。

| 复核项 | 结果与决定 |
|---|---|
| 清单 | 修订后索引中的 70 期和 v2 各类数量与文件清单吻合。 |
| 脚本 | 临时空白工程仅以补丁中的 DailyHabitDeck 和 JournalReflector 替换原脚本，其余 26 个保持原样。28/28 通过解析。 |
| 真实记忆 | JournalReflector 仅改了类型，仍会无事件补写发呆、猫打盹。无可核验事件时应允许空日记。有事件时逐条核对来源和对应作品，禁止把生成描述当作事实写回。 |
| 原生 | 对更新后的 MacDisplayAndShutdownGuard 及原包另外 3 个 .mm 分别执行 `clang++ -fsyntax-only -std=c++17 -fobjc-arc -x objective-c++`，4/4 通过。新增 MacWallpaperBridge.mm 具备入口文本，依赖 godot-cpp，未编译链接。正式项目已有同名入口，不能并装。 |
| 退出 | 新片段忽略 SIGTERM 的默认行为，再转发存档请求。需验证收到请求后保存、退出、超时兜底、取消监听和重复启停，防止进程一直留在后台。 |
| 构建 | 新模板仅检查 Python 语法，发布脚本仅做 bash -n。动态库名称已对齐配置，需实测打包路径。未签名、公证、运行或部署。 |

**接入顺序** 先在副本确认最小工具能展示真实作品变化，再试照明与道具表现。涉及记忆、退出和现有窗口层级的改动须单独验证。不得将这次外部评审计作矿泉水自己的学习经历。
