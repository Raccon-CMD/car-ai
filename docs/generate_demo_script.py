#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""生成演示流程脚本文档"""

from docx import Document
from docx.shared import Pt, Inches, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_TABLE_ALIGNMENT

def create_demo_script():
    doc = Document()

    # 设置默认字体
    style = doc.styles['Normal']
    font = style.font
    font.name = 'Microsoft YaHei'
    font.size = Pt(11)

    # 标题
    title = doc.add_heading('小智押运 AI 系统', 0)
    title.alignment = WD_ALIGN_PARAGRAPH.CENTER

    subtitle = doc.add_heading('演示流程脚本', 1)
    subtitle.alignment = WD_ALIGN_PARAGRAPH.CENTER

    # 演示准备
    doc.add_heading('演示准备', 2)
    table = doc.add_table(rows=5, cols=2)
    table.style = 'Light Grid Accent 1'
    table.alignment = WD_TABLE_ALIGNMENT.CENTER

    prep_data = [
        ('项目', '要求'),
        ('设备', 'ESP32 智能终端（已烧录固件）'),
        ('网络', '连接 WiFi，能访问 192.168.110.69'),
        ('人员', '1 名司机 + 1 名调度员'),
        ('企微', '已配置 Webhook 群机器人'),
    ]

    for i, (item, req) in enumerate(prep_data):
        table.rows[i].cells[0].text = item
        table.rows[i].cells[1].text = req

    doc.add_paragraph()

    # 场景列表
    scenarios = [
        {
            'title': '场景一：应急知识库查询（司机端）',
            'role': '司机',
            'dialogue': '司机："UN1203 泄漏了怎么办"',
            'response': '[TTS 播报] "UN1203 是汽油，泄漏处置：立即疏散人员，切断火源，用沙土围堵泄漏物，禁止明火和火花。"',
            'points': ['ASR 准确识别 UN 编号', '自动提取事件类型（泄漏）', '知识库返回专业处置措施', 'TTS 播报清晰流畅'],
            'flow': '''[ASR 识别] UN1203 泄漏了怎么办
    ↓
[LLM 意图识别] → 应急知识库查询
    ↓
[调用工具] escort_emergency_knowledge_query
    ↓
[知识库 API] 返回 UN1203 处置卡
    ↓
[TTS 播报] "UN1203 是汽油，泄漏处置..."'''
        },
        {
            'title': '场景二：任务查询与节点确认（司机端）',
            'role': '司机',
            'dialogue': '''司机："我有什么任务"
    ↓
[TTS 播报] "你有 1 个待办任务：从盛东码头到芦危堆场，箱号 BGBU4706816。"

司机："我出车了"
    ↓
系统："确认要更新为出车吗？"
    ↓
司机："确认"
    ↓
系统："已确认，任务状态已更新为出车。"''',
            'response': '',
            'points': ['任务查询返回详细信息', '节点确认有二次确认机制', '防止误操作'],
            'flow': ''
        },
        {
            'title': '场景三：异常上报（司机端）',
            'role': '司机',
            'dialogue': '司机："车坏了"',
            'response': '[TTS 播报] "异常已上报后台，请保持安全位置等待调度联系。"',
            'points': ['关键词触发异常上报', '自动提交业务系统', '安全提示播报'],
            'flow': '''[ASR 识别] 车坏了
    ↓
[LLM 意图识别] → 异常上报
    ↓
[调用工具] escort_report_exception
    ↓
[业务系统] POST /apis/task/AddCargoDamaged
    ↓
[TTS 播报] "异常已上报后台..."'''
        },
        {
            'title': '场景四：指挥部下发指令（指挥端）',
            'role': '调度员',
            'dialogue': '''调度员："下发指令给 574 车，立即返回基地"
    ↓
系统："确认下发指令给 574 车吗？指令内容：立即返回基地"
    ↓
调度员："确认"
    ↓
系统："指令已下发给 574 车，企微和车载机器人已同步通知。"''',
            'response': '',
            'points': ['两步确认防止误下发', '双通道推送（企微 + 车载）', '设备隔离（仅指挥端可用）'],
            'flow': '''1. 推送到企微群 Webhook
2. 广播到 574 车车载机器人（POST /agent_speak）'''
        },
        {
            'title': '场景五：装货状态查询（指挥端）',
            'role': '调度员',
            'dialogue': '调度员："574 车装货完了吗"',
            'response': '[TTS 播报] "任务 574 车装货状态：接受任务 - 已完成，出车 - 已完成，进堆场 - 待执行。"',
            'points': ['实时查询运输节点状态', '逐项汇报完成情况'],
            'flow': ''
        },
        {
            'title': '场景六：综合统计查询（指挥端）',
            'role': '调度员',
            'dialogue': '调度员："今天有多少任务"',
            'response': '[TTS 播报] "今日共有 12 个任务。"',
            'points': ['可用车辆数', '待命司机数', '在途运单', '今日任务总数'],
            'flow': ''
        },
        {
            'title': '场景七：团队协作通知（指挥端）',
            'role': '调度员',
            'dialogue': '调度员："装货出问题，先发 7 箱，后续补发，通知相关人员"',
            'response': '[TTS 播报] "已将信息同步到企微群。"',
            'points': ['推送 Markdown 消息到企微群 Webhook', '实现指挥团队内部信息同步'],
            'flow': ''
        },
    ]

    for scenario in scenarios:
        doc.add_heading(scenario['title'], 2)

        # 演示人
        doc.add_paragraph(f'**演示人**：{scenario["role"]}')

        # 台词
        doc.add_paragraph('**台词**：')
        doc.add_paragraph(scenario['dialogue'])

        # 系统响应
        if scenario['response']:
            doc.add_paragraph('**系统响应**：')
            doc.add_paragraph(scenario['response'])

        # 流程说明
        if scenario['flow']:
            doc.add_paragraph('**系统动作**：')
            doc.add_paragraph(scenario['flow'])

        # 演示要点
        doc.add_paragraph('**演示要点**：')
        for point in scenario['points']:
            doc.add_paragraph(f'✅ {point}', style='List Bullet')

        doc.add_paragraph()

    # 演示顺序建议
    doc.add_heading('演示顺序建议', 2)
    order = [
        '司机端 - 应急知识库查询（最直观，展示 AI 能力）',
        '司机端 - 任务查询（展示业务对接）',
        '司机端 - 节点确认（展示二次确认机制）',
        '司机端 - 异常上报（展示安全功能）',
        '指挥端 - 下发指令（展示双通道推送）',
        '指挥端 - 装货状态查询（展示实时跟踪）',
        '指挥端 - 综合统计（展示管理价值）',
        '指挥端 - 团队通知（展示协同能力）',
    ]
    for i, item in enumerate(order, 1):
        doc.add_paragraph(f'{i}. {item}')

    doc.add_paragraph()

    # 演示注意事项
    doc.add_heading('演示注意事项', 2)
    notes = [
        ('网络环境', '确保设备能访问服务器'),
        ('企微配置', '提前配置好 Webhook'),
        ('业务系统', '确保运输系统 API 可用'),
        ('设备隔离', '指挥端功能需要 CC- 前缀设备'),
        ('二次确认', '演示时故意说错，展示安全机制'),
    ]

    table = doc.add_table(rows=len(notes), cols=2)
    table.style = 'Light Grid Accent 1'
    for i, (item, note) in enumerate(notes):
        table.rows[i].cells[0].text = item
        table.rows[i].cells[1].text = note

    # 保存
    output_path = r'd:\AIagent\car-ai\docs\小智押运AI系统演示流程脚本.docx'
    doc.save(output_path)
    print(f'文档已生成：{output_path}')


if __name__ == '__main__':
    create_demo_script()
