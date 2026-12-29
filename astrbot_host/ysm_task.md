# 陪伴小屋 · YSM 角色建模任务

请用 YSM AI Engine 尽可能还原这张三视图，制作一个《我的世界》YSM 模型。保留简洁的体素方块感和角色最有辨识度的外观。每做完一个大阶段就停下来，实际渲染效果图给我看，说明差异和下一步，等待我确认后再继续。若我提出修改，请先重做当前阶段并重新出图。

请在本任务解压后的独立目录使用能看图、运行 Python 和检查渲染结果的编程 Agent。请以 reference/three-view.png 为造型依据，三视图从左至右为正面、侧面、背面。中间角色面向{direction}。先看原图，核实发型、眼睛、头身比、配色、衣摆、鞋子与不对称饰物，再对照 reference/crops、ref_ruler.png 和 ref_analysis.json。自动分栏和测量只作参考，切错时请先修正。

## 环境

使用上游 https://github.com/chenx5452321/ysm-ai-engine ，本次兼容基准 51ec9f534fa2cb5a52d2dcadea39184a769bc21e。已有引擎时可复用。首次使用在独立工作目录执行以下步骤，使用独立 Python 环境。

    git clone https://github.com/chenx5452321/ysm-ai-engine.git engine
    git -C engine checkout 51ec9f534fa2cb5a52d2dcadea39184a769bc21e
    python -m pip install -e ./engine

阅读 engine/prompts/AGENT_GUIDE.md 的建模与坐标规范。在工作目录写可重复运行的 build_model.py 和 build_animations.py。图片是视觉素材。保留原始图片和原始目录，工作范围限本项目。

## 建模与返工

1. **白模与比例**。用 ysm_engine.builder.YSMModel 完成可独立运动的立体分件。依据侧视图建头发厚度、衣物层次与鞋部进深，正面保留辨识度，后脑勺、发尾、衣服背面和左右饰品分别建模。眼睛、刘海、发束和袖口单独处理。渲染正面、侧面、背面与斜视白模，对比头身比例和发型体积。发送白模图与差异说明，等我确认。

2. **纹理与还原度**。用独立逐面 UV 和像素纹理，逐面重绘材质，避免将整张参考图贴在薄片上。渲染彩色四视角、头部特写、正面等高叠图，检查脚底、发色、表情和配饰。发送对照图，等我确认。
   小屋读取 YSM spec 2 的 files.player.model.main 和首张 texture，使用 Bedrock 1.12.0 的单个 geometry、层级骨骼、cubes、pivot、rotation、inflate 和逐面整数 uv/uv_size。使用静态 RGBA PNG，建议 512 或 1024。脚底放在 y=0，人物直立，脸朝 -Z。保持标准 18 个骨骼及 Locator 的正确父子关系，头部归 AllHead，手臂归 Body，腿归 Waist。膝关节可命名为 RightShin、LeftShin。裙装可将前后裙摆分为 SkirtFront 和 SkirtRear，转轴设在腰胯处，让坐姿和行走带动裙摆。小屋按标准骨骼驱动走路、坐下、注视和挥手，常态外观要在静止姿势就能成立。
3. **动作与穿模**。保留第一人称手臂、main 与 arm 动作文件，补足 YSM 的 29 个基础动作。用 ysm_engine.renderer 分别渲染 idle、walk、sit、挥手的接触和摆动姿势，检查穿模、关节和脚底接地。发送动作图，等我确认再打包。
4. **校验与交付**。运行 ysm-validate out/resident，处理全部错误后执行 ysm-package out/resident -o delivery。解压产物到独立临时目录再验证一次，核对骨骼、UV 及 PNG 尺寸。

## 交付

- delivery/resident.zip 为导回小屋的模型包，请将角色显示名写入 metadata.name。包内含唯一的 ysm.json，允许外套一层目录，包含 models/main.json、models/arm.json、贴图与动画。用普通 ZIP 压缩，包体不超过 32 MiB。
- 将可编辑的 .bbmodel、四视角对照图、动作预览及构建脚本单独交付。说明与参考图的差异和验证结果。
- 请提示用户到「陪伴小屋 → 角色 → 导入试住」选择 delivery/resident.zip，旋转预览、试动作后确认入屋。
