#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""绘制所有功能演示流程图 - 每个框隔开，箭头连接"""

import matplotlib.pyplot as plt
import matplotlib.patches as mpatches
from matplotlib.patches import FancyBboxPatch
import numpy as np

# 设置中文字体
plt.rcParams['font.sans-serif'] = ['Microsoft YaHei', 'SimHei', 'Arial Unicode MS', 'sans-serif']
plt.rcParams['axes.unicode_minus'] = False

# 颜色定义
COLOR_START = '#E8F5E9'
COLOR_PROCESS = '#FFFFFF'
COLOR_END = '#FFEBEE'
COLOR_CONFIRM = '#E3F2FD'
COLOR_BORDER = '#9E9E9E'
COLOR_BORDER_RED = '#F44336'
COLOR_BORDER_GREEN = '#4CAF50'
COLOR_BORDER_BLUE = '#2196F3'
COLOR_TEXT = '#212121'
COLOR_LABEL = '#757575'
COLOR_ARROW = '#616161'

BOX_W = 6.0      # 框宽度
BOX_H = 0.6      # 框高度
START_X = 1.8    # 框左边距
SPACING = 1.2    # 框间距（关键：确保框之间有足够间隔）


def draw_box(ax, x, y, text, color=COLOR_PROCESS, border_color=COLOR_BORDER,
             fontsize=10, bold=False, linewidth=1.5):
    """绘制圆角矩形"""
    box = FancyBboxPatch((x, y), BOX_W, BOX_H, boxstyle="round,pad=0.15",
                        facecolor=color, edgecolor=border_color,
                        linewidth=linewidth, zorder=3)
    ax.add_patch(box)
    cx = x + BOX_W / 2
    cy = y + BOX_H / 2
    weight = 'bold' if bold else 'normal'
    ax.text(cx, cy, text, ha='center', va='center',
           fontsize=fontsize, color=COLOR_TEXT, fontweight=weight, zorder=4)
    return (cx, cy, x, y)  # 返回 (中心 x, 中心 y, 左边 x, 底部 y)


def draw_arrow(ax, x, y_top, y_bottom, color=COLOR_ARROW, width=1):
    """绘制向下箭头：简洁的细箭头，类似 WPS 风格"""
    # 使用 annotate 绘制箭头
    ax.annotate('',
               xy=(x, y_bottom),
               xytext=(x, y_top),
               arrowprops=dict(
                   arrowstyle='->',
                   color=color,
                   lw=width,
                   shrinkA=3,
                   shrinkB=3,
               ),
               zorder=5
    )


def draw_side_label(ax, x, y, text, color=COLOR_LABEL):
    """绘制右侧标签"""
    ax.text(x, y, text, ha='left', va='center',
           fontsize=9, color=color, style='italic', zorder=4)


def draw_flowchart(filename, title, steps, side_labels=None):
    """绘制流程图 - 每个框隔开，箭头连接"""
    n = len(steps)
    fig_height = n * SPACING + 3
    fig, ax = plt.subplots(figsize=(10, fig_height), dpi=150)
    ax.set_xlim(0, 10)
    ax.set_ylim(0, fig_height)
    ax.axis('off')

    center_x = START_X + BOX_W / 2
    side_label_x = 8.2

    # 标题
    title_y = n * SPACING + 1.5
    ax.text(5, title_y, title, ha='center', va='center',
           fontsize=16, fontweight='bold', color='#1A237E', zorder=4)

    box_positions = []

    # 从下往上绘制（y 坐标递减）
    for i in range(n):
        # y 坐标：从上到下递减
        y = (n - 1 - i) * SPACING + 1.0

        step_text, is_start, is_end, is_confirm = steps[i]

        if is_start:
            pos = draw_box(ax, START_X, y, step_text,
                          color=COLOR_START, border_color=COLOR_BORDER_GREEN,
                          fontsize=11, bold=True, linewidth=2.5)
        elif is_end:
            pos = draw_box(ax, START_X, y, step_text,
                          color=COLOR_END, border_color=COLOR_BORDER_RED,
                          fontsize=11, bold=True, linewidth=2.5)
        elif is_confirm:
            pos = draw_box(ax, START_X, y, step_text,
                          color=COLOR_CONFIRM, border_color=COLOR_BORDER_BLUE,
                          fontsize=10, linewidth=2)
        else:
            pos = draw_box(ax, START_X, y, step_text, fontsize=10, linewidth=1.5)

        box_positions.append(pos)

        # 绘制右侧标签
        if side_labels and i < len(side_labels):
            label, label_color = side_labels[i]
            if label:
                draw_side_label(ax, side_label_x, y + BOX_H / 2, label, color=label_color)

    # 绘制箭头：从上到下连接相邻框
    # box_positions[0] 是最上面的框，box_positions[-1] 是最下面的框
    for i in range(len(box_positions) - 1):
        curr = box_positions[i]      # 当前框（上方）
        next_box = box_positions[i + 1]  # 下一个框（下方）

        # 当前框底部 = curr[3]
        curr_bottom = curr[3]
        # 下一个框顶部 = next_box[3] + BOX_H
        next_top = next_box[3] + BOX_H

        # 箭头从当前框底部指向下一个框顶部
        draw_arrow(ax, center_x, curr_bottom, next_top)

    # 图例
    legend_y = 0.3
    legend_items = [
        ('开始', COLOR_START, COLOR_BORDER_GREEN),
        ('处理', COLOR_PROCESS, COLOR_BORDER),
        ('确认', COLOR_CONFIRM, COLOR_BORDER_BLUE),
        ('结束', COLOR_END, COLOR_BORDER_RED),
    ]

    for i, (label, color, border) in enumerate(legend_items):
        x = 1 + i * 2.2
        rect = mpatches.Rectangle((x, legend_y), 0.5, 0.3,
                                 facecolor=color, edgecolor=border, linewidth=1.5)
        ax.add_patch(rect)
        ax.text(x + 0.6, legend_y + 0.15, label, ha='left', va='center', fontsize=9)

    plt.tight_layout()
    output_path = f'd:\\AIagent\\car-ai\\docs\\{filename}.png'
    plt.savefig(output_path, bbox_inches='tight', dpi=150, facecolor='white')
    plt.close()
    print(f'{filename} 已保存')


# ============================================================================
# 生成所有流程图
# ============================================================================

# 1. 应急知识库查询流程
draw_flowchart(
    '应急知识库查询流程图',
    '应急知识库查询流程',
    [
        ('司机语音提问："UN1203 泄漏了怎么办"', True, False, False),
        ('ASR 语音识别转写文本', False, False, False),
        ('LLM 识别意图，调用 escort_emergency_knowledge_query', False, False, False),
        ('提取参数：UN 编号 1203，事件类型：泄漏', False, False, False),
        ('调用知识库 API，获取应急处置卡数据', False, False, False),
        ('LLM 整合生成语音播报文本', False, False, False),
        ('TTS 语音合成并播报处置措施', False, True, False),
    ],
    [
        ('xiaozhi-server', COLOR_LABEL),
        ('xiaozhi-server', COLOR_LABEL),
        ('escort-agent', COLOR_LABEL),
        ('', COLOR_LABEL),
        ('应急处置卡知识库', COLOR_LABEL),
        ('', COLOR_LABEL),
        ('车载喇叭播报', COLOR_BORDER_RED),
    ]
)

# 2. 任务查询流程
draw_flowchart(
    '任务查询流程图',
    '任务查询流程',
    [
        ('司机语音提问："我有什么任务"', True, False, False),
        ('ASR 语音识别转写文本', False, False, False),
        ('LLM 识别意图，调用 escort_get_current_task', False, False, False),
        ('调用业务系统 API：GetAppTaskList', False, False, False),
        ('返回任务列表数据', False, False, False),
        ('LLM 整合生成语音播报文本', False, False, False),
        ('TTS 语音合成并播报任务信息', False, True, False),
    ],
    [
        ('xiaozhi-server', COLOR_LABEL),
        ('xiaozhi-server', COLOR_LABEL),
        ('escort-agent', COLOR_LABEL),
        ('运输业务系统', COLOR_LABEL),
        ('', COLOR_LABEL),
        ('', COLOR_LABEL),
        ('车载喇叭播报', COLOR_BORDER_RED),
    ]
)

# 3. 节点确认流程（含二次确认）
draw_flowchart(
    '节点确认流程图',
    '节点确认流程（二次确认机制）',
    [
        ('司机语音提问："我出车了"', True, False, False),
        ('ASR 语音识别转写文本', False, False, False),
        ('LLM 识别意图，调用 escort_prepare_task_status_update', False, False, False),
        ('创建待确认状态，暂存到 ConfirmationStore', False, False, True),
        ('系统回复："确认要更新为出车吗？"', False, False, True),
        ('司机回复："确认"', False, False, True),
        ('调用 escort_confirm_pending_action', False, False, False),
        ('POST /apis/task/UpdateTaskStatus', False, False, False),
        ('业务系统更新任务状态', False, False, False),
        ('TTS 播报："已确认，状态已更新"', False, True, False),
    ],
    [
        ('xiaozhi-server', COLOR_LABEL),
        ('xiaozhi-server', COLOR_LABEL),
        ('escort-agent', COLOR_LABEL),
        ('ConfirmationStore', COLOR_BORDER_BLUE),
        ('', COLOR_BORDER_BLUE),
        ('', COLOR_BORDER_BLUE),
        ('escort-agent', COLOR_LABEL),
        ('运输业务系统', COLOR_LABEL),
        ('', COLOR_LABEL),
        ('车载喇叭播报', COLOR_BORDER_RED),
    ]
)

# 4. 异常上报流程
draw_flowchart(
    '异常上报流程图',
    '异常上报流程',
    [
        ('司机语音提问："车坏了"', True, False, False),
        ('ASR 语音识别转写文本', False, False, False),
        ('LLM 识别意图，调用 escort_report_exception', False, False, False),
        ('提取异常类型：车辆故障', False, False, False),
        ('POST /apis/task/AddCargoDamaged', False, False, False),
        ('业务系统创建异常工单', False, False, False),
        ('TTS 播报："异常已上报，请等待调度联系"', False, True, False),
    ],
    [
        ('xiaozhi-server', COLOR_LABEL),
        ('xiaozhi-server', COLOR_LABEL),
        ('escort-agent', COLOR_LABEL),
        ('', COLOR_LABEL),
        ('运输业务系统', COLOR_LABEL),
        ('', COLOR_LABEL),
        ('车载喇叭播报', COLOR_BORDER_RED),
    ]
)

# 5. 指挥端指令下发流程
draw_flowchart(
    '指令下发流程图',
    '指挥端指令下发流程（两步确认）',
    [
        ('调度员语音："下发指令给 574 车，立即返回基地"', True, False, False),
        ('ASR 语音识别转写文本', False, False, False),
        ('LLM 识别意图，调用 command_send_driver_command (confirm=false)', False, False, False),
        ('暂存指令到 session，回复："确认下发吗？"', False, False, True),
        ('调度员回复："确认"', False, False, True),
        ('再次调用 command_send_driver_command (confirm=true)', False, False, False),
        ('推送到企微群 Webhook', False, False, False),
        ('广播到 574 车车载机器人 (POST /agent_speak)', False, False, False),
        ('TTS 播报："指令已下发，企微和车载已同步通知"', False, True, False),
    ],
    [
        ('xiaozhi-server', COLOR_LABEL),
        ('xiaozhi-server', COLOR_LABEL),
        ('command_center', COLOR_LABEL),
        ('Session 暂存', COLOR_BORDER_BLUE),
        ('', COLOR_BORDER_BLUE),
        ('command_center', COLOR_LABEL),
        ('企微 Webhook', COLOR_LABEL),
        ('xiaozhi-server', COLOR_LABEL),
        ('车载喇叭播报', COLOR_BORDER_RED),
    ]
)

# 6. 装货状态查询流程
draw_flowchart(
    '装货状态查询流程图',
    '装货状态查询流程',
    [
        ('调度员语音："574 车装货完了吗"', True, False, False),
        ('ASR 语音识别转写文本', False, False, False),
        ('LLM 识别意图，调用 command_query_loading_status', False, False, False),
        ('GET /apis/task/GetAppTaskNode', False, False, False),
        ('返回节点状态数据', False, False, False),
        ('LLM 整合生成语音播报文本', False, False, False),
        ('TTS 播报："接受任务 - 已完成，出车 - 已完成..."', False, True, False),
    ],
    [
        ('xiaozhi-server', COLOR_LABEL),
        ('xiaozhi-server', COLOR_LABEL),
        ('command_center', COLOR_LABEL),
        ('运输业务系统', COLOR_LABEL),
        ('', COLOR_LABEL),
        ('', COLOR_LABEL),
        ('车载喇叭播报', COLOR_BORDER_RED),
    ]
)

# 7. 团队协作通知流程
draw_flowchart(
    '团队协作通知流程图',
    '团队协作通知流程',
    [
        ('调度员语音："装货出问题，先发 7 箱，后续补发，通知相关人员"', True, False, False),
        ('ASR 语音识别转写文本', False, False, False),
        ('LLM 识别意图，调用 command_sync_to_wecom', False, False, False),
        ('构建 Markdown 格式通知内容', False, False, False),
        ('POST 企微群 Webhook', False, False, False),
        ('企微工作群收到通知', False, False, False),
        ('TTS 播报："已将信息同步到企微群"', False, True, False),
    ],
    [
        ('xiaozhi-server', COLOR_LABEL),
        ('xiaozhi-server', COLOR_LABEL),
        ('command_center', COLOR_LABEL),
        ('', COLOR_LABEL),
        ('企微 Webhook', COLOR_LABEL),
        ('企业微信', COLOR_LABEL),
        ('车载喇叭播报', COLOR_BORDER_RED),
    ]
)

print('\n所有流程图生成完成！')
