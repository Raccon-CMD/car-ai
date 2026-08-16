#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""生成完整的流程说明文档 + 演示脚本"""

from docx import Document
from docx.shared import Pt, Inches, RGBColor, Cm
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.oxml.ns import qn
import os

def create_document():
    doc = Document()

    # 设置默认字体
    style = doc.styles['Normal']
    font = style.font
    font.name = 'Microsoft YaHei'
    style.element.rPr.rFonts.set(qn('w:eastAsia'), 'Microsoft YaHei')
    font.size = Pt(11)

    # ========================================================================
    # 标题
    # ========================================================================
    title = doc.add_heading('小智押运 AI 系统 — 功能流程说明', 0)
    title.alignment = WD_ALIGN_PARAGRAPH.CENTER

    # ========================================================================
    # 1. 应急知识库查询
    # ========================================================================
    doc.add_heading('1. 应急知识库查询', 2)

    doc.add_paragraph(
        '司机在作业现场遇到危化品突发情况时，直接通过语音提问，系统自动识别 UN 编号与事件类型'
        '（着火、泄漏、人员应急），从应急处置卡知识库检索对应处置措施并语音播报。'
    )

    doc.add_heading('流程说明', 3)
    doc.add_paragraph(
        '司机提问"UN1203 泄漏了怎么办"，语音经 ASR 转写后由 LLM 识别意图并调用 '
        'escort_emergency_knowledge_query 工具，提取 UN 编号 1203 与事件类型"泄漏"，'
        '调用知识库 API 获取处置卡数据，LLM 将其整合为语音播报文本，最后经 TTS 合成播报：'
        '"UN1203 是汽油，泄漏处置：立即疏散人员，切断火源……"。'
    )

    # 插入流程图
    img_path = '应急知识库查询流程图.png'
    if os.path.exists(img_path):
        doc.add_picture(img_path, width=Inches(5.5))
        last_paragraph = doc.paragraphs[-1]
        last_paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER

    # ========================================================================
    # 2. 运输作业任务查询
    # ========================================================================
    doc.add_heading('2. 运输作业任务查询', 2)

    doc.add_paragraph(
        '司机可随时语音询问"我有什么任务"，系统返回当前待办或进行中的押运任务；'
        '在作业过程中，司机对各运输节点进行语音确认，系统实时更新任务进度，便于调度全程跟进。'
    )

    doc.add_heading('流程说明', 3)
    doc.add_paragraph(
        '司机提问后，LLM 识别意图并调用 escort_get_current_task 工具，向运输系统发起 '
        'GET /apis/task/GetAppTaskList 请求（参数：device_id，type=1 表示待办/type=2 表示作业中），'
        '获取任务列表后由 LLM 整合回复并 TTS 播报："你有 1 个待办任务：从盛东码头到芦危堆场，'
        '箱号 BGBU4706816"。'
    )

    # 插入流程图
    img_path = '任务查询流程图.png'
    if os.path.exists(img_path):
        doc.add_picture(img_path, width=Inches(5.5))
        last_paragraph = doc.paragraphs[-1]
        last_paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER

    # ========================================================================
    # 3. 运输过程中的节点确认
    # ========================================================================
    doc.add_heading('3. 运输过程中的节点确认', 2)

    doc.add_paragraph(
        '已知有九个节点与任务相关（接收任务，出车，到码头，装箱，出码头，进堆场，卸箱，出堆场和完成），'
        '司机每完成一步即可对相关节点进行确认，流程如下：'
    )

    doc.add_heading('流程说明', 3)
    doc.add_paragraph(
        '系统采用二次确认机制防止误操作。司机说"我出车了"，LLM 识别意图并调用 '
        'escort_prepare_task_status_update 工具，创建待确认状态暂存到 ConfirmationStore，'
        '系统回复"确认要更新为出车吗？"；司机回复"确认"后，LLM 调用 '
        'escort_confirm_pending_action 向运输系统发起 POST /apis/task/UpdateTaskStatus 请求，'
        '业务系统更新任务状态后，TTS 播报"已确认，状态已更新"。若司机回复"取消"，则清除暂存状态。'
        '此机制确保每个节点变更都经过司机明确确认。'
    )

    # 插入流程图
    img_path = '节点确认流程图.png'
    if os.path.exists(img_path):
        doc.add_picture(img_path, width=Inches(5.5))
        last_paragraph = doc.paragraphs[-1]
        last_paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER

    # ========================================================================
    # 4. 异常上报
    # ========================================================================
    doc.add_heading('4. 异常上报', 2)

    doc.add_paragraph(
        '司机在遇到车辆故障、车辆无法启动、交通事故、货物异常、燃油泄漏、人员受伤等异常情况时，'
        '可通过语音立即上报。系统识别异常类型与关键信息，写入异常系统，并可根据指挥端配置联动企微通知，'
        '确保异常情况第一时间触达调度团队。'
    )

    doc.add_heading('流程说明', 3)
    doc.add_paragraph(
        '司机上报"车坏了"，LLM 识别为异常上报并调用 escort_report_exception 工具，'
        '提取异常类型为"车辆故障"、描述为"车坏了"，向运输系统发起 '
        'POST /apis/task/AddCargoDamaged 请求提交异常工单，TTS 播报'
        '"异常已上报后台，请保持安全位置等待调度联系"。'
        '异常类型支持：车辆故障、无法启动、交通事故、货物异常、燃油泄漏、人员受伤等。'
    )

    # 插入流程图
    img_path = '异常上报流程图.png'
    if os.path.exists(img_path):
        doc.add_picture(img_path, width=Inches(5.5))
        last_paragraph = doc.paragraphs[-1]
        last_paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER

    # ========================================================================
    # 5. 指挥端下发命令
    # ========================================================================
    doc.add_heading('5. 指挥端下发命令', 2)

    doc.add_paragraph(
        '调度员对指定车辆语音下发指令。为防止误发，系统会先复述指令内容请调度员确认；'
        '确认后，指令同时推送到企业微信工作群和对应车辆的车载终端，司机即时收听。'
        '例如：调度员说"给 574 车下发指令：立即返回基地"，系统复述并请其确认；'
        '调度员回复"确认"后，指令即刻同步下发，系统回复"指令已下发，企微和车载终端已同步通知"。'
    )

    doc.add_heading('流程说明', 3)
    doc.add_paragraph(
        '系统采用两步确认机制。第一步：调度员语音下发指令，LLM 调用 '
        'command_send_driver_command（confirm=false），将指令暂存到 session 并复述请求确认'
        '"确认下发指令给 574 车吗？指令内容：立即返回基地"。'
        '第二步：调度员回复"确认"后，LLM 再次调用 command_send_driver_command（confirm=true），'
        '系统执行双通道推送：① 推送到企微群 Webhook，② 通过 POST /agent_speak 广播到 574 车车载机器人，'
        '最终回复"指令已下发给 574 车，企微和车载机器人已同步通知"。'
    )

    # 插入流程图
    img_path = '指令下发流程图.png'
    if os.path.exists(img_path):
        doc.add_picture(img_path, width=Inches(5.5))
        last_paragraph = doc.paragraphs[-1]
        last_paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER

    # ========================================================================
    # 6. 作业进度查询
    # ========================================================================
    doc.add_heading('6. 作业进度查询', 2)

    doc.add_paragraph(
        '调度员可随时语音查询任意车辆的作业进度，系统按运输节点逐项汇报完成情况，'
        '哪些环节已完成、哪些待执行一目了然。'
        '示例：调度员问"574 车装货完了吗"，系统回复："574 车作业进度：接受任务——已完成，'
        '出车——已完成，装箱——待执行……"。'
    )

    doc.add_heading('流程说明', 3)
    doc.add_paragraph(
        '调度员通过指挥端语音提问，ASR 转写后 LLM 识别意图并调用 command_query_loading_status 工具，'
        '向运输系统发起 GET /apis/task/GetAppTaskNode 请求获取该任务的节点状态数据，'
        'LLM 整合为语音播报文本，TTS 播报："任务 574 车装货状态：接受任务 - 已完成，'
        '出车 - 已完成，进堆场 - 待执行"。系统会逐节点汇报，方便调度员全面掌握作业进度。'
    )

    # 插入流程图
    img_path = '装货状态查询流程图.png'
    if os.path.exists(img_path):
        doc.add_picture(img_path, width=Inches(5.5))
        last_paragraph = doc.paragraphs[-1]
        last_paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER

    # ========================================================================
    # 7. 团队协作通知
    # ========================================================================
    doc.add_heading('7. 团队协作通知', 2)

    doc.add_paragraph(
        '押运过程中发现的问题以及后续安排，调度员可通过指挥端一键下发到企业微信工作群，'
        '相关管理人员和司机即时收到。'
        '使用示例：调度员说"装货出问题，先发 7 箱，后续补发，通知相关人员"，'
        '系统将该安排发布到工作群。'
    )

    doc.add_heading('流程说明', 3)
    doc.add_paragraph(
        '调度员通过指挥端语音描述问题和安排，ASR 转写后 LLM 识别意图并调用 command_sync_to_wecom 工具，'
        '系统将信息构建为 Markdown 格式通知内容，通过 POST 企微群 Webhook 发送到企业微信工作群，'
        '相关管理人员和司机即时在企微群中收到通知，TTS 播报"已将信息同步到企微群"确认下发完成。'
        '适用于装货问题、调度变更、异常协调等需要多方知晓的协同场景。'
    )

    # 插入流程图
    img_path = '团队协作通知流程图.png'
    if os.path.exists(img_path):
        doc.add_picture(img_path, width=Inches(5.5))
        last_paragraph = doc.paragraphs[-1]
        last_paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER

    # ========================================================================
    # 演示脚本
    # ========================================================================
    doc.add_heading('演示流程脚本', 1)

    doc.add_paragraph(
        '以下为完整演示脚本，按推荐顺序列出 7 个场景的演示台词和预期系统响应，'
        '可直接用于产品演示和客户培训。'
    )

    doc.add_heading('演示准备', 2)

    prep_table = doc.add_table(rows=5, cols=2)
    prep_table.style = 'Light Grid Accent 1'
    prep_table.alignment = WD_TABLE_ALIGNMENT.CENTER

    prep_data = [
        ('项目', '要求'),
        ('设备', 'ESP32 智能终端 + 指挥端设备（已烧录固件）'),
        ('网络', '连接 WiFi，能访问 192.168.110.69'),
        ('人员', '1 名演示者（可兼任司机和调度员角色）'),
        ('环境', '企微已配置 Webhook，运输系统 API 可用'),
    ]
    for i, (item, req) in enumerate(prep_data):
        prep_table.rows[i].cells[0].text = item
        prep_table.rows[i].cells[1].text = req

    doc.add_paragraph()

    # 演示场景
    scenarios = [
        {
            'num': '场景一',
            'title': '应急知识库查询（司机端）',
            'role': '司机',
            'script': '''演示者（司机）："UN1203 泄漏了怎么办"

预期系统响应：
[TTS 播报] "UN1203 是汽油，泄漏处置：立即疏散人员，切断火源，用沙土围堵泄漏物，禁止明火和火花。"''',
            'points': [
                'ASR 准确识别 UN 编号和事件类型',
                '知识库 API 返回专业处置措施',
                'TTS 播报清晰流畅',
            ],
        },
        {
            'num': '场景二',
            'title': '任务查询（司机端）',
            'role': '司机',
            'script': '''演示者（司机）："我有什么任务"

预期系统响应：
[TTS 播报] "你有 1 个待办任务：从盛东码头到芦危堆场，箱号 BGBU4706816。"''',
            'points': [
                '任务查询返回详细任务信息',
                '语音播报内容完整',
            ],
        },
        {
            'num': '场景三',
            'title': '节点确认（司机端）',
            'role': '司机',
            'script': '''演示者（司机）："我出车了"
预期系统响应：[TTS 播报] "确认要更新为出车吗？"

演示者（司机）："确认"
预期系统响应：[TTS 播报] "已确认，任务状态已更新为出车。"''',
            'points': [
                '二次确认机制防止误操作',
                '状态变更实时提交业务系统',
                '可演示取消操作展示安全机制',
            ],
        },
        {
            'num': '场景四',
            'title': '异常上报（司机端）',
            'role': '司机',
            'script': '''演示者（司机）："车坏了"

预期系统响应：
[TTS 播报] "异常已上报后台，请保持安全位置等待调度联系。"''',
            'points': [
                '关键词触发异常上报',
                '自动提交业务系统创建工单',
                '安全提示播报',
            ],
        },
        {
            'num': '场景五',
            'title': '指挥端下发命令（指挥端）',
            'role': '调度员',
            'script': '''演示者（调度员）："下发指令给 574 车，立即返回基地"
预期系统响应：[TTS 播报] "确认下发指令给 574 车吗？指令内容：立即返回基地"

演示者（调度员）："确认"
预期系统响应：[TTS 播报] "指令已下发给 574 车，企微和车载机器人已同步通知。"''',
            'points': [
                '两步确认防止误下发',
                '双通道推送（企微 + 车载终端）',
                '调度员可即时查看下发结果',
            ],
        },
        {
            'num': '场景六',
            'title': '作业进度查询（指挥端）',
            'role': '调度员',
            'script': '''演示者（调度员）："574 车装货完了吗"

预期系统响应：
[TTS 播报] "任务 574 车装货状态：接受任务 - 已完成，出车 - 已完成，进堆场 - 待执行。"''',
            'points': [
                '实时查询运输节点状态',
                '逐项汇报完成情况',
                '方便调度员全面掌握进度',
            ],
        },
        {
            'num': '场景七',
            'title': '团队协作通知（指挥端）',
            'role': '调度员',
            'script': '''演示者（调度员）："装货出问题，先发 7 箱，后续补发，通知相关人员"

预期系统响应：
[TTS 播报] "已将信息同步到企微群。"''',
            'points': [
                '一键下发到企微工作群',
                '相关管理和司机即时收到',
                '适用装货问题、调度变更等协同场景',
            ],
        },
    ]

    for scenario in scenarios:
        doc.add_heading(f'{scenario["num"]}：{scenario["title"]}', 3)
        doc.add_paragraph(f'演示角色：{scenario["role"]}')

        doc.add_paragraph('演示台词：')
        for line in scenario['script'].strip().split('\n'):
            if line.strip():
                p = doc.add_paragraph(line.strip(), style='List Bullet')

        doc.add_paragraph('演示要点：')
        for point in scenario['points']:
            doc.add_paragraph(point, style='List Bullet')

        doc.add_paragraph()

    # ========================================================================
    # 演示顺序建议
    # ========================================================================
    doc.add_heading('推荐演示顺序', 2)

    order = [
        '场景一：应急知识库查询 — 最直观展示 AI 能力',
        '场景二：任务查询 — 展示业务系统对接',
        '场景三：节点确认 — 展示二次确认安全机制',
        '场景四：异常上报 — 展示安全功能价值',
        '场景五：指挥端下发命令 — 展示双通道推送能力',
        '场景六：作业进度查询 — 展示实时跟踪价值',
        '场景七：团队协作通知 — 展示协同管理能力',
    ]
    for i, item in enumerate(order, 1):
        doc.add_paragraph(f'{i}. {item}')

    # ========================================================================
    # 演示注意事项
    # ========================================================================
    doc.add_heading('演示注意事项', 2)

    notes = [
        ('网络环境', '确保演示设备能正常访问服务器地址'),
        ('企微配置', '提前在企微群中配置好 Webhook 机器人'),
        ('业务系统', '确保运输系统 API 可用，否则可能查询失败'),
        ('设备隔离', '指挥端功能需要使用以 CC- 为前缀的设备'),
        ('二次确认', '演示时故意说错或取消，展示安全机制'),
        ('应急演练', '演示异常上报时可让观众体验现场氛围'),
    ]

    note_table = doc.add_table(rows=len(notes) + 1, cols=2)
    note_table.style = 'Light Grid Accent 1'
    note_table.rows[0].cells[0].text = '注意点'
    note_table.rows[0].cells[1].text = '说明'
    for i, (item, note) in enumerate(notes, 1):
        note_table.rows[i].cells[0].text = item
        note_table.rows[i].cells[1].text = note

    doc.add_paragraph()

    # 保存
    output_path = r'd:\AIagent\car-ai\docs\小智押运AI系统演示流程脚本.docx'
    doc.save(output_path)
    print(f'文档已生成：{output_path}')


if __name__ == '__main__':
    create_document()
