#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""绘制应急知识库查询流程图 - WPS 风格"""

import matplotlib.pyplot as plt
import matplotlib.patches as mpatches
from matplotlib.patches import FancyBboxPatch
import numpy as np

# 设置中文字体
plt.rcParams['font.sans-serif'] = ['Microsoft YaHei', 'SimHei', 'Arial Unicode MS', 'sans-serif']
plt.rcParams['axes.unicode_minus'] = False

fig, ax = plt.subplots(figsize=(10, 14), dpi=150)
ax.set_xlim(0, 10)
ax.set_ylim(0, 14)
ax.axis('off')

# 颜色定义
COLOR_START = '#E8F5E9'
COLOR_PROCESS = '#FFFFFF'
COLOR_END = '#FFEBEE'
COLOR_BORDER = '#9E9E9E'
COLOR_BORDER_RED = '#F44336'
COLOR_TEXT = '#212121'
COLOR_LABEL = '#757575'

def draw_box(x, y, w, h, text, color=COLOR_PROCESS, border_color=COLOR_BORDER, fontsize=11, bold=False, is_start=False, is_end=False):
    """绘制圆角矩形"""
    if is_start:
        color = COLOR_START
        border_color = '#4CAF50'
        bold = True
    elif is_end:
        color = COLOR_END
        border_color = COLOR_BORDER_RED

    box = FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.15",
                        facecolor=color, edgecolor=border_color,
                        linewidth=2 if (is_start or is_end) else 1.5, zorder=3)
    ax.add_patch(box)
    cx, cy = x + w/2, y + h/2
    weight = 'bold' if bold else 'normal'
    ax.text(cx, cy, text, ha='center', va='center',
           fontsize=fontsize, color=COLOR_TEXT, fontweight=weight, zorder=4)
    return (cx, cy)

def draw_arrow(x, y1, y2, color='#9E9E9E', width=1.5):
    """绘制向下箭头"""
    ax.annotate('', xy=(x, y2), xytext=(x, y1),
               arrowprops=dict(arrowstyle='->', color=color, lw=width), zorder=2)

def draw_side_label(x, y, text, color=COLOR_LABEL):
    """绘制右侧标签"""
    ax.text(x, y, text, ha='left', va='center',
           fontsize=9, color=color, style='italic', zorder=4)

# ============================================================================
# 流程图节点
# ============================================================================

box_w = 6.5
box_h = 0.7
start_x = 1.5
center_x = start_x + box_w / 2
side_label_x = 8.5
spacing = 1.1

# 标题
ax.text(5, 13.5, '应急知识库查询流程', ha='center', va='center',
       fontsize=16, fontweight='bold', color='#1A237E', zorder=4)

# 1. 开始 - 司机语音提问
y = 12.3
box1 = draw_box(start_x, y, box_w, box_h, '司机语音提问："UN1203 泄漏了怎么办"',
                is_start=True, fontsize=11)
draw_side_label(side_label_x, y + box_h/2, 'xiaozhi-server')

# 2. ASR 语音识别
y -= spacing
box2 = draw_box(start_x, y, box_w, box_h, 'ASR 语音识别转写文本', fontsize=10)
draw_arrow(center_x, box1[1] - box_h/2, y + box_h/2)
draw_side_label(side_label_x, y + box_h/2, 'xiaozhi-server')

# 3. LLM 识别意图
y -= spacing
box3 = draw_box(start_x, y, box_w, box_h, 'LLM 识别意图，调用 escort_emergency_knowledge_query', fontsize=10)
draw_arrow(center_x, box2[1] - box_h/2, y + box_h/2)
draw_side_label(side_label_x, y + box_h/2, 'escort-agent')

# 4. 提取参数
y -= spacing
box4 = draw_box(start_x, y, box_w, box_h, '提取参数：UN 编号 1203，事件类型：泄漏', fontsize=10)
draw_arrow(center_x, box3[1] - box_h/2, y + box_h/2)

# 5. 调用知识库 API
y -= spacing
box5 = draw_box(start_x, y, box_w, box_h, '调用知识库 API，获取应急处置卡数据', fontsize=10)
draw_arrow(center_x, box4[1] - box_h/2, y + box_h/2)
draw_side_label(side_label_x, y + box_h/2, '应急处置卡知识库')

# 6. LLM 整合
y -= spacing
box6 = draw_box(start_x, y, box_w, box_h, 'LLM 整合生成语音播报文本', fontsize=10)
draw_arrow(center_x, box5[1] - box_h/2, y + box_h/2)

# 7. TTS 播报 (结束)
y -= spacing
box7 = draw_box(start_x, y, box_w, box_h, 'TTS 语音合成并播报处置措施',
                is_end=True, fontsize=11)
draw_arrow(center_x, box6[1] - box_h/2, y + box_h/2)
draw_side_label(side_label_x, y + box_h/2, '车载喇叭播报', color='#F44336')

# ============================================================================
# 图例
# ============================================================================
legend_y = 0.5
legend_items = [
    ('开始', COLOR_START, '#4CAF50'),
    ('处理', COLOR_PROCESS, COLOR_BORDER),
    ('结束', COLOR_END, COLOR_BORDER_RED),
]

for i, (label, color, border) in enumerate(legend_items):
    x = 1 + i * 2.5
    rect = mpatches.Rectangle((x, legend_y), 0.5, 0.3,
                             facecolor=color, edgecolor=border, linewidth=1.5)
    ax.add_patch(rect)
    ax.text(x + 0.6, legend_y + 0.15, label, ha='left', va='center', fontsize=9)

plt.tight_layout()
output_path = r'd:\AIagent\car-ai\docs\应急知识库查询流程图.png'
plt.savefig(output_path, bbox_inches='tight', dpi=150, facecolor='white')
plt.close()
print(f'流程图已保存：{output_path}')
