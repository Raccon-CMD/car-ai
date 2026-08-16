#!/usr/bin/env python3
"""生成研发过程记录文档"""
from docx import Document
from docx.shared import Inches, Pt, Cm, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml.ns import qn

doc = Document()

style = doc.styles['Normal']
font = style.font
font.name = 'Arial'
font.size = Pt(11)
style.element.rPr.rFonts.set(qn('w:eastAsia'), '宋体')

# ===== 标题 =====
title = doc.add_heading('小智机器人押运AI系统研发过程记录', level=0)
title.alignment = WD_ALIGN_PARAGRAPH.CENTER

doc.add_paragraph()

# ===== 项目信息表 =====
info_table = doc.add_table(rows=5, cols=4, style='Table Grid')
info_data = [
    ['项目名称', '小智机器人押运AI系统', '项目周期', '2026年6月至今'],
    ['所属单位', 'XX运输公司（实习）', '团队规模', '4人'],
    ['个人角色', 'AI Agent工程师', '负责模块', '指挥端AI Agent全栈开发'],
    ['技术栈', 'Python, Docker, ESP32, LangGraph', '大模型', '通义千问(qwen-plus)'],
    ['部署环境', 'Docker + 内网服务器', '硬件平台', 'ESP32-S3 + 车载喇叭'],
]
for i, row_data in enumerate(info_data):
    for j, text in enumerate(row_data):
        info_table.rows[i].cells[j].text = text

doc.add_paragraph()

# ===== 1. 项目背景 =====
doc.add_heading('1. 项目背景', level=1)
doc.add_paragraph(
    '运输公司在押运作业过程中面临调度员与驾驶员之间沟通效率低、信息不同步的问题。'
    '传统对讲机或电话方式存在以下痛点：'
)
pain_points = [
    '调度员需逐一打电话通知司机任务变更，效率低下；',
    '司机在驾驶中接打电话存在安全隐患；',
    '任务状态更新依赖司机手动上报，信息滞后；',
    '异常情况（车辆故障、货物异常等）无法第一时间传达至调度团队；',
    '统计报表需人工汇总，缺乏实时数据支撑决策。',
]
for p in pain_points:
    doc.add_paragraph(p, style='List Bullet')

doc.add_paragraph(
    '为此，项目基于开源语音助手平台 xiaozhi-esp32 构建押运 AI 系统，'
    '包括司机端车载机器人和指挥端调度面板，通过 LLM 语音交互实现'
    '调度指令下发、任务追踪、异常上报、统计分析、双向呼叫等核心功能，'
    '打通调度员→司机→企微群的完整信息闭环。'
)

# ===== 2. 技术架构 =====
doc.add_heading('2. 技术架构', level=1)

doc.add_heading('2.1 系统总体架构', level=2)
doc.add_paragraph(
    '系统采用两层架构：指挥端和司机端通过同一个 WebSocket 服务器连接，共享设备注册表和业务 API 接入层。'
)

arch_items = [
    ('指挥端（调度台）', 'MAC: 10:20:ba:6c:d6:f0，搭载 9 个 AI 工具，调度员语音输入经 ASR 识别后由 LLM 进行意图路由和工具调用。'),
    ('司机端（车载机器人）', 'ESP32-S3 + 车载喇叭，每车一台，通过 device_mapping 与车号绑定。司机语音经 ASR 识别后由 LLM 调用 6 个押运工具。'),
    ('服务端（Docker容器）', 'Python + WebSocket，统一管理设备连接、工具注册、业务 API 调用。'),
    ('业务API', '运输公司内部系统，提供任务、签到、空放、港区等 12 个统计接口。'),
    ('企微Webhook', '推送日报和通知到企业微信工作群。'),
]
for title_text, desc in arch_items:
    p = doc.add_paragraph()
    runner = p.add_run(title_text + '：')
    runner.bold = True
    p.add_run(desc)

doc.add_heading('2.2 技术选型', level=2)
tech_table = doc.add_table(rows=7, cols=4, style='Table Grid')
tech_data = [
    ['层次', '技术', '选型理由', '备选/对比'],
    ['硬件', 'ESP32-S3+xiaozhi-esp32', '开源成熟方案，OTA升级便利', '树莓派（成本高）、专用模组（不开源）'],
    ['ASR', 'FunASR(SenseVoice)', '本地离线识别，低延迟，中文效果好', '云ASR（延迟高、需联网）'],
    ['TTS', 'EdgeTTS', '免费，中文音色自然', '豆包TTS（付费）'],
    ['LLM', '通义千问qwen-plus', 'function calling能力强，可返回严格JSON，中文效果好', '小米MiMo（不支持function calling）'],
    ['Agent框架', 'Prompt工程+function_call', '比LangGraph响应更快，工具数量可控时够用', 'LangGraph（早期使用，后因延迟高简化）'],
    ['部署', 'Docker+docker-compose', '环境一致，配置热更新，文件挂载', '-'],
]
for i, row_data in enumerate(tech_data):
    for j, text in enumerate(row_data):
        tech_table.rows[i].cells[j].text = text

doc.add_heading('2.3 核心数据流', level=2)
doc.add_paragraph(
    'ASR语音转写 → LLM意图识别 → function_call工具调度 → 业务API/WebSocket → TTS语音播报。'
    '指挥端和司机端通过同一服务器的 active_connections 字典查找对方连接，实现跨设备消息路由。'
)

# ===== 3. 研发历程 =====
doc.add_heading('3. 研发历程', level=1)

doc.add_heading('3.1 阶段划分', level=2)
phase_table = doc.add_table(rows=6, cols=4, style='Table Grid')
phase_data = [
    ['阶段', '时间', '持续', '主要工作'],
    ['需求调研', '6月初', '约1周', '调研运输公司业务流程，梳理调度员/司机痛点，确定功能范围'],
    ['技术预研', '6月上旬', '约3天', '评估xiaozhi-esp32平台，测试qwen function calling能力，验证ASR/TTS链路'],
    ['核心开发', '6月中-7月中', '约3-4周', '开发9个指挥端工具、司机端押运工具、日报推送、双向呼叫、会话管理'],
    ['硬件联调', '7月中旬', '约1周', 'ESP32烧录固件，对接OTA接口，车载喇叭适配，WebSocket连接调试'],
    ['集成测试', '7月中-8月', '约3-4周', '全功能测试，排查IP变更、Docker配置覆盖、API超时等，编写测试用例'],
]
for i, row_data in enumerate(phase_data):
    for j, text in enumerate(row_data):
        phase_table.rows[i].cells[j].text = text

doc.add_heading('3.2 关键里程碑', level=2)
milestones = [
    '7月1日：应急处置卡知识库 LLM tool-calling 集成（commit 52715454）',
    '7月17日：押运助手完整功能实现（commit 7e0730d9）',
    '7月21日：堆场意图识别路由 + 播报接口修复（commit e95cea80）',
    '7月下旬：日报定时推送功能上线（DailyReportScheduler）',
    '8月初：双向呼叫功能上线（command_call_driver + CallSessionManager）',
]
for m in milestones:
    doc.add_paragraph(m, style='List Bullet')

# ===== 4. 核心技术实现 =====
doc.add_heading('4. 核心技术实现', level=1)

doc.add_heading('4.1 指挥端AI Agent工具体系', level=2)
doc.add_paragraph(
    '指挥端共开发 9 个 AI 工具，分为数据查询、指令下发、企微同步、双向呼叫四大类，'
    '全部注册为 function_call 工具，由 LLM 根据用户自然语言输入自动路由选择。'
)

tool_table = doc.add_table(rows=10, cols=4, style='Table Grid')
tool_data = [
    ['工具名', '类别', '功能', '触发示例'],
    ['command_query_stats', '数据查询', '17种维度运输统计', '"今天整体情况怎么样"'],
    ['command_daily_report', '数据查询', '生成当日6项指标日报', '"查看今日日报"'],
    ['command_query_task_detail', '数据查询', '查询任务详细信息', '"帮我查T202608001"'],
    ['command_query_loading_status', '数据查询', '查询装货节点进度', '"574车装完了吗"'],
    ['command_send_driver_command', '指令下发', '向驾驶员下发消息(第一步)', '"给574下发：返回基地"'],
    ['command_confirm_pending_command', '指令下发', '确认并执行下发(第二步)', '"确认"'],
    ['command_sync_to_wecom', '企微同步', '同步消息到企微群', '"同步到企微"'],
    ['command_call_driver', '双向呼叫', '呼叫驾驶员建立语音对话', '"问574车司机到哪了"'],
    ['command_end_call', '双向呼叫', '结束通话', '"挂断"'],
]
for i, row_data in enumerate(tool_data):
    for j, text in enumerate(row_data):
        tool_table.rows[i].cells[j].text = text

doc.add_heading('4.2 二次确认机制', level=2)
doc.add_paragraph(
    '指令下发采用两步确认流程防止误操作：第一步LLM调用 command_send_driver_command 将指令暂存到 '
    '_PENDING_COMMANDS 字典；系统复述指令内容请求用户确认；第二步用户说"确认"后 LLM 调用 '
    'command_confirm_pending_command，通过 WebSocket 向目标车辆的 ConnectionHandler 推送 '
    'agent_speak JSON 并驱动 TTS 播报。5分钟超时自动清除，支持取消操作。'
)

doc.add_heading('4.3 双向语音交互通道', level=2)
doc.add_paragraph(
    '设计 CallSessionManager 会话管理器，在 ASR→LLM 链路中植入通话拦截逻辑：'
    '当指挥端发起呼叫后，CallSessionManager 记录双向绑定关系；'
    '司机端后续语音输入在 connection.py 的消息路由层被拦截，'
    '不经过司机端 LLM 处理，直接通过 route_driver_reply_to_command 转发到指挥端播报。'
    '支持3分钟超时自动挂断、指挥端主动挂断、挂断后恢复常态等完整生命周期。'
)

doc.add_heading('4.4 日报自动推送', level=2)
doc.add_paragraph(
    '开发 DailyReportScheduler 异步调度器，每日18:00自动触发：'
    '调用 TaskStatisticsCount 和 SignStatisticsCount 两个业务 API 获取车辆、任务、司机数据，'
    '客户端计算单车日均任务量，整合6项核心指标构建 Markdown 日报，'
    '通过 POST 企微群 Webhook 推送到企业微信工作群。'
    '同时支持指挥端语音查询当日日报（command_daily_report），实时播报。'
)

# ===== 5. 关键挑战与解决方案 =====
doc.add_heading('5. 关键挑战与解决方案', level=1)

challenges = [
    ('5.1 全国护网期业务系统维护',
     '全国护网行动期间，运输公司内部业务 API 不可用，只能调用本地系统进行测试。'
     '搭建本地 API 模拟环境，配置 base_url 指向本地测试系统，确保护网期间开发进度不受影响。'),
    ('5.2 IP地址变更导致设备断连',
     '开发期间服务器 IP 从 .101 变为 .69 再变为 .109，每次变更导致 ESP32 无法通过 OTA 获取 WebSocket 地址。'
     '排查出根因是 data/.config.yaml 覆盖了 config.yaml 的 websocket 配置。修改全部5个配置文件中的 IP 引用，'
     '并建议在路由器配置静态 DHCP 绑定 MAC 地址从根本上解决 IP 漂移。'),
    ('5.3 Docker配置覆盖问题',
     '系统优先读取 data/.config.yaml 而非 config.yaml，修改 config.yaml 后发现配置未生效。'
     '确认配置加载优先级后，在 .config.yaml 中同步修改；'
     '新增 Python 文件需同步添加 docker-compose.yml 的 volume 挂载。'),
    ('5.4 LLM function calling能力要求',
     '部分模型（如小米MiMo）不支持严格的 function calling JSON 格式返回，导致工具调用失败。'
     '最终确定通义千问（qwen-plus）作为主力模型，function calling 能力稳定，中文效果好，API 兼容 OpenAI 格式。'),
    ('5.5 LangGraph架构简化',
     '早期采用 LangGraph StateGraph + Router 多节点路由架构，但串行 LLM 调用导致响应延迟高。'
     '简化为直接 prompt 工程 + function_call 模式，消除 Router 节点的额外 LLM 调用，'
     '首字延迟明显降低，在工具数量可控的场景下更高效。'),
    ('5.6 车载喇叭音量不足',
     'ESP32 连接的车载喇叭在嘈杂车内环境音量不够大。'
     '测试不同音频参数（采样率、码率），调整喇叭供电和放大电路，最终通过硬件端音量增益配置达到可用水平。'),
    ('5.7 API超时问题',
     '业务统计 API 首次调用超时 8秒。将 timeout 从 8s 增加到 30s，'
     '并在 Apifox 中用 curl 直接测试接口可用性排除网络连接问题。'),
]

for title_text, solution in challenges:
    doc.add_heading(title_text, level=2)
    doc.add_paragraph(solution)

# ===== 6. 项目成果 =====
doc.add_heading('6. 项目成果', level=1)

results = [
    '指挥端AI Agent系统：开发 9 个 function_call 工具，覆盖运输调度全场景，支持 17 种统计维度语音查询；',
    '双向语音交互：通过 CallSessionManager + WebSocket 直连实现指挥端与司机端实时语音对话；',
    '日报自动推送：每日 18:00 自动生成 6 项核心指标日报并推送企业微信工作群；',
    '司机端押运助手：6 个工具覆盖应急处置卡检索、任务查询、节点确认、异常上报等场景；',
    'Docker 容器化部署：完整 docker-compose 配置，支持多文件挂载与热更新；',
    '完整测试用例：覆盖全部 9 个工具的测试问题集与预期响应，支持冒烟测试；',
    '技术文档：API接口文档、演示流程脚本、配置指南等。',
]
for r in results:
    doc.add_paragraph(r, style='List Bullet')

# ===== 7. 经验总结 =====
doc.add_heading('7. 经验总结', level=1)

doc.add_heading('7.1 技术收获', level=2)
tech_learnings = [
    '掌握 AI Agent 系统全链路开发：Prompt设计→意图路由→Tool Calling→确认机制→执行反馈闭环；',
    '实践 function_call 工具调度模式，理解 LLM 在结构化输出与自然语言之间的桥梁作用；',
    '深入理解 WebSocket 多设备消息路由机制，实现跨设备语音对话通道；',
    '积累 Docker 生产部署经验，包括配置优先级、volume 挂载、热更新等实践要点；',
    '熟悉 ESP32 固件开发和 OTA 升级流程，建立硬件→固件→服务器→AI 全链路调试能力。',
]
for t in tech_learnings:
    doc.add_paragraph(t, style='List Bullet')

doc.add_heading('7.2 改进方向', level=2)
improvements = [
    '架构选型：早期不应引入 LangGraph 复杂度，工具数量可控时 prompt工程+function_call 更高效；',
    '配置管理：应建立统一配置中心或环境变量管理，避免 .config.yaml 和 config.yaml 覆盖混乱；',
    '日志标准化：所有工具调用应输出统一格式日志（已后期完善），便于排查全链路问题；',
    '网络稳定性：应提前配置静态 DHCP 避免 IP 变更，或使用域名代替 IP 地址；',
    '超时策略：API 超时应根据接口特性差异化配置，而非统一默认值。',
]
for imp in improvements:
    doc.add_paragraph(imp, style='List Bullet')

doc.add_heading('7.3 个人成长', level=2)
doc.add_paragraph(
    '通过本项目，从最初的 LLM API 调用者成长为能够独立设计 Agent 体系架构的工程师。'
    '最大的认知转变是：AI Agent 不是调一个模型就完事，真正的价值在于将用户模糊的自然语言意图'
    '精准路由到正确的工具，在关键环节引入人工确认防止误操作，在异常情况有兜底策略，'
    '最终形成稳定可控的生产级系统。这段经历形成了"AI能力×业务逻辑×用户体验"三位一体的 Agent 产品思维。'
)

output_path = 'd:/AIagent/car-ai/docs/小智机器人押运AI系统研发过程记录.docx'
doc.save(output_path)
print(f'Saved to: {output_path}')
