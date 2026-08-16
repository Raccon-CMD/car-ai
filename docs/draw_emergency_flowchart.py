#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""绘制应急知识库查询流程图 - WPS风格"""

import matplotlib.pyplot as plt
import matplotlib.patches as mpatches
from matplotlib.patches import FancyBboxPatch, FancyArrowPatch, Circle
import numpy as np

# 设置中文字体
plt.rcParams['font.sans-serif'] = ['Microsoft YaHei', 'SimHei', 'Arial Unicode MS', 'sans-serif']
plt.rcParams['axes.unicode_minus'] = False

# 颜色定义 - WPS风格
COLORS = {
    'start_end': {'bg': '#E8F5E9', 'border': '#4CAF50', 'text': '#1B5E20'},
    'process': {'bg': '#E3F2FD', 'border': '#2196F3', 'text': '#0D47A1'},
    'decision': {'bg': '#FFF3E0', 'border': '#FF9800', 'text': '#E65100'},
    'tool': {'bg': '#F3E5F5', 'border': '#9C27B0', 'text': '#4A148C'},
    'api': {'bg': '#FFEBEE', 'border': '#F44336', 'text': '#B71C1C'},
    'output': {'bg': '#E0F7FA', 'border': '#00BCD4', 'text': '#006064'},
}

fig, ax = plt.subplots(figsize=(12, 18), dpi=200)
ax.set_xlim(0, 12)
ax.set_ylim(0, 18)
ax.axis('off')

def draw_rounded_box(x, y, w, h, text, color_key, fontsize=10, bold=False):
    """绘制圆角矩形"""
    c = COLORS[color_key]
    box = FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.2",
                        facecolor=c['bg'], edgecolor=c['border'],
                        linewidth=2.5, zorder=3)
    ax.add_patch(box)
    cx, cy = x + w/2, y + h/2
    weight = 'bold' if bold else 'normal'
    ax.text(cx, cy, text, ha='center', va='center',
           fontsize=fontsize, color=c['text'], fontweight=weight, zorder=4)
    return (cx, cy)

def draw_diamond(x, y, w, h, text, fontsize=10):
    """绘制菱形判断框"""
    c = COLORS['decision']
    diamond = mpatches.Polygon([
        (x + w/2, y + h),
        (x + w, y + h/2),
        (x + w/2, y),
        (x, y + h/2)
    ], facecolor=c['bg'], edgecolor=c['border'], linewidth=2.5, zorder=3)
    ax.add_patch(diamond)
    cx, cy = x + w/2, y + h/2
    ax.text(cx, cy, text, ha='center', va='center',
           fontsize=fontsize, color=c['text'], fontweight='bold', zorder=4)
    return (cx, cy)

def draw_arrow(x1, y1, x2, y2, color='#607D8B', width=2, style='->'):
    """绘制箭头"""
    ax.annotate('', xy=(x2, y2), xytext=(x1, y1),
               arrowprops=dict(arrowstyle=style, color=color, lw=width), zorder=2)

def draw_label(x, y, text, color='#333'):
    """绘制标签文字"""
    ax.text(x, y, text, ha='center', va='center',
           fontsize=9, color=color, style='italic', zorder=4)

# ============================================================================
# 流程图节点
# ============================================================================

# 1. 开始
start = draw_rounded_box(4, 16.5, 4, 0.8, '开始', 'start_end', fontsize=12, bold=True)

# 2. 用户语音输入
y = 15.2
user_input = draw_rounded_box(3, y, 6, 0.8, '用户语音输入', 'process', fontsize=11)
draw_arrow(start[0], start[1] - 0.4, user_input[0], user_input[1] + 0.4)

# 3. ASR 语音识别
y = 13.9
asr = draw_rounded_box(3, y, 6, 0.8, 'ASR 语音识别', 'process', fontsize=11)
draw_arrow(user_input[0], user_input[1] - 0.4, asr[0], asr[1] + 0.4)

# 4. LLM 意图识别
y = 12.6
llm = draw_rounded_box(3, y, 6, 0.8, 'LLM 意图识别', 'process', fontsize=11)
draw_arrow(asr[0], asr[1] - 0.4, llm[0], llm[1] + 0.4)

# 5. 判断：是否匹配应急关键词
y = 10.8
decision = draw_diamond(3.5, y, 5, 1.5, '匹配应急关键词？', fontsize=10)
draw_arrow(llm[0], llm[1] - 0.4, decision[0], decision[1] + 0.75)

# 6. 否 - 返回
y_no = 10.8
no_result = draw_rounded_box(9.5, y_no - 0.3, 2, 0.6, '返回', 'start_end', fontsize=9)
draw_arrow(decision[0] + 2.5, decision[1], no_result[0] - 1, no_result[1], '#F44336', 2)
draw_label(10.5, 11.1, '否', '#F44336')

# 7. 是 - 调用工具
y = 9.3
tool_call = draw_rounded_box(2.5, y, 7, 0.8, '调用 escort_emergency_knowledge_query', 'tool', fontsize=10)
draw_arrow(decision[0], decision[1] - 0.75, tool_call[0], tool_call[1] + 0.4)
draw_label(3.5, 10.1, '是', '#4CAF50')

# 8. 提取参数
y = 8.0
extract = draw_rounded_box(2.5, y, 7, 0.8, '提取参数：UN编号、事件类型', 'process', fontsize=10)
draw_arrow(tool_call[0], tool_call[1] - 0.4, extract[0], extract[1] + 0.4)

# 9. 调用知识库 API
y = 6.7
api_call = draw_rounded_box(2.5, y, 7, 0.8, '调用知识库 API (:60114)', 'api', fontsize=10)
draw_arrow(extract[0], extract[1] - 0.4, api_call[0], api_call[1] + 0.4)

# 10. 获取处置卡数据
y = 5.4
get_data = draw_rounded_box(2.5, y, 7, 0.8, '获取处置卡数据', 'output', fontsize=10)
draw_arrow(api_call[0], api_call[1] - 0.4, get_data[0], get_data[1] + 0.4)

# 11. LLM 整合成播报文本
y = 4.1
llm_format = draw_rounded_box(2.5, y, 7, 0.8, 'LLM 整合成语音播报文本', 'process', fontsize=10)
draw_arrow(get_data[0], get_data[1] - 0.4, llm_format[0], llm_format[1] + 0.4)

# 12. TTS 语音合成
y = 2.8
tts = draw_rounded_box(2.5, y, 7, 0.8, 'TTS 语音合成', 'process', fontsize=10)
draw_arrow(llm_format[0], llm_format[1] - 0.4, tts[0], tts[1] + 0.4)

# 13. ESP32 播报
y = 1.5
broadcast = draw_rounded_box(2.5, y, 7, 0.8, 'ESP32 扬声器播报', 'output', fontsize=10)
draw_arrow(tts[0], tts[1] - 0.4, broadcast[0], broadcast[1] + 0.4)

# 14. 结束
end = draw_rounded_box(4, 0.3, 4, 0.8, '结束', 'start_end', fontsize=12, bold=True)
draw_arrow(broadcast[0], broadcast[1] - 0.4, end[0], end[1] + 0.4)

# ============================================================================
# 示例说明框
# ============================================================================
example_box = FancyBboxPatch((0.3, 0.5), 2.5, 2, boxstyle="round,pad=0.1",
                            facecolor='#FFFDE7', edgecolor='#FFC107',
                            linewidth=1.5, linestyle='--', zorder=1)
ax.add_patch(example_box)
ax.text(1.55, 2.2, '示例', ha='center', va='center',
       fontsize=10, fontweight='bold', color='#F57F17', zorder=4)
ax.text(1.55, 1.7, '用户："UN1203\n泄漏了怎么办"', ha='center', va='center',
       fontsize=8, color='#333', zorder=4)
ax.text(1.55, 1.1, '播报："UN1203是\n汽油，泄漏处置..."', ha='center', va='center',
       fontsize=8, color='#333', zorder=4)

# 标题
ax.text(6, 17.5, '应急知识库查询流程图', ha='center', va='center',
       fontsize=16, fontweight='bold', color='#1A237E', zorder=4)

# 图例
legend_y = 17.2
legend_items = [
    ('开始/结束', 'start_end'),
    ('处理过程', 'process'),
    ('判断决策', 'decision'),
    ('工具调用', 'tool'),
    ('API 调用', 'api'),
    ('输出结果', 'output'),
]

for i, (label, key) in enumerate(legend_items):
    x = 8 + (i % 3) * 1.3
    y = legend_y - (i // 3) * 0.4
    c = COLORS[key]
    rect = mpatches.Rectangle((x, y - 0.1), 0.4, 0.2,
                             facecolor=c['bg'], edgecolor=c['border'], linewidth=1.5)
    ax.add_patch(rect)
    ax.text(x + 0.5, y, label, ha='left', va='center', fontsize=8, color='#333')

plt.tight_layout()
output_path = r'd:\AIagent\car-ai\docs\应急知识库查询流程图.png'
plt.savefig(output_path, bbox_inches='tight', dpi=200, facecolor='white')
plt.close()
print(f'流程图已保存：{output_path}')
