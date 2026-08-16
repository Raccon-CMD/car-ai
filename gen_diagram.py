import matplotlib.pyplot as plt
import matplotlib.patches as mpatches

fig, ax = plt.subplots(figsize=(18, 14), dpi=150)
ax.set_xlim(-1, 19)
ax.set_ylim(-1, 15)
ax.set_aspect('equal')
ax.axis('off')

plt.rcParams['font.sans-serif'] = ['Microsoft YaHei', 'SimHei', 'Arial Unicode MS', 'sans-serif']
plt.rcParams['axes.unicode_minus'] = False

COLORS = {
    'outdoor':  {'bg': '#E8F5E9', 'border': '#2E7D32', 'text': '#1B5E20'},
    'indoor':   {'bg': '#E3F2FD', 'border': '#1565C0', 'text': '#0D47A1'},
    'fusion':   {'bg': '#FFF9C4', 'border': '#F9A825', 'text': '#F57F17'},
    'network':  {'bg': '#FFF3E0', 'border': '#E65100', 'text': '#BF360C'},
    'server':   {'bg': '#F3E5F5', 'border': '#6A1B9A', 'text': '#4A148C'},
    'app':      {'bg': '#E0F7FA', 'border': '#00838F', 'text': '#006064'},
    'title':    {'bg': '#263238', 'border': '#1B262C', 'text': '#FFFFFF'},
}

def draw_box(x, y, w, h, label, sublabel='', color_key='app', fontsize=11, bold=True):
    c = COLORS[color_key]
    box = mpatches.FancyBboxPatch(
        (x, y), w, h,
        boxstyle="round,pad=0.15",
        facecolor=c['bg'], edgecolor=c['border'], linewidth=2.5, zorder=3
    )
    ax.add_patch(box)
    cx, cy = x + w/2, y + h/2
    ax.text(cx, cy + (0.15 if sublabel else 0), label, ha='center', va='center',
            fontsize=fontsize, fontweight='bold' if bold else 'normal',
            color=c['text'], zorder=4)
    if sublabel:
        ax.text(cx, cy - 0.35, sublabel, ha='center', va='center',
                fontsize=fontsize-2, color=c['text'], alpha=0.75, zorder=4)
    return (cx, cy)

def draw_arrow(x1, y1, x2, y2, color='#607D8B', width=1.8, text=''):
    ax.annotate('', xy=(x2, y2), xytext=(x1, y1),
                arrowprops=dict(arrowstyle='->', color=color, lw=width,
                               connectionstyle='arc3,rad=0'), zorder=2)
    if text:
        mx, my = (x1+x2)/2, (y1+y2)/2
        ax.text(mx, my + 0.3, text, ha='center', va='bottom',
                fontsize=8, color=color, zorder=5,
                bbox=dict(boxstyle='round,pad=0.1', facecolor='white', edgecolor='none', alpha=0.9))

def draw_section(x, y, w, h, label, color_key):
    c = COLORS[color_key]
    rect = mpatches.FancyBboxPatch(
        (x, y), w, h, boxstyle="round,pad=0.25",
        facecolor=c['bg'], edgecolor=c['border'], linewidth=1.5,
        alpha=0.3, linestyle='--', zorder=1
    )
    ax.add_patch(rect)
    ax.text(x + 0.15, y + h - 0.2, label, ha='left', va='top',
            fontsize=10, fontweight='bold', color=c['border'], zorder=2, alpha=0.9)

# Title
draw_box(6, 13.5, 7, 1.0, '定位系统架构图', '室内 / 室外双模融合定位', 'title', fontsize=14)

# Terminal layer
draw_section(0.5, 5.5, 8.5, 7.5, '终端定位层', 'outdoor')

# Outdoor
draw_section(0.8, 8.5, 3.5, 4.3, '室外定位', 'outdoor')
rtk = draw_box(1.5, 10.5, 2.2, 1.2, 'RTK', 'GNSS + 差分基站', 'outdoor', fontsize=12)
gps = draw_box(1.5, 9.0, 2.2, 0.9, 'GPS / 北斗', '卫星信号接收', 'outdoor', fontsize=10)
draw_arrow(gps[0], gps[1]+0.45, rtk[0], rtk[1]-0.6)

# Indoor
draw_section(5.0, 7.8, 3.8, 5.0, '室内定位', 'indoor')
ble = draw_box(5.5, 10.5, 1.3, 0.9, '蓝牙', 'BLE Beacon', 'indoor', fontsize=10)
beacon = draw_box(7.0, 10.5, 1.3, 0.9, '信标', 'UWB / RFID', 'indoor', fontsize=10)
ins = draw_box(6.25, 9.0, 1.8, 0.9, '惯导', 'IMU 惯性测量', 'indoor', fontsize=10)

# Fusion
fusion = draw_box(4.5, 6.5, 3.0, 1.2, '多源融合定位引擎', '数据融合 / 坐标解算', 'fusion', fontsize=11)

draw_arrow(ble[0], ble[1]-0.45, fusion[0]-0.8, fusion[1]+0.6)
draw_arrow(beacon[0], beacon[1]-0.45, fusion[0]+0.8, fusion[1]+0.6)
draw_arrow(ins[0], ins[1]-0.45, fusion[0], fusion[1]+0.6)
draw_arrow(rtk[0]+1.1, rtk[1]-0.6, fusion[0]-1.5, fusion[1]+0.4)
draw_arrow(gps[0]+1.1, gps[1]-0.45, fusion[0]-1.5, fusion[1]+0.6)

# Internal network
draw_section(10, 7, 8, 6.0, '内部专网', 'network')
gateway = draw_box(12.5, 10.5, 2.0, 1.0, '安全网关', '数据加密传输', 'network', fontsize=11)
firewall = draw_box(12.5, 9.0, 2.0, 1.0, '防火墙', '访问控制', 'network', fontsize=11)
switch = draw_box(12.5, 7.5, 2.0, 1.0, '专网交换机', 'VLAN 隔离', 'network', fontsize=11)

draw_arrow(gateway[0], gateway[1]-0.5, firewall[0], firewall[1]+0.5)
draw_arrow(firewall[0], firewall[1]-0.5, switch[0], switch[1]+0.5)
draw_arrow(fusion[0]+1.5, fusion[1], gateway[0]-1.0, gateway[1], color='#FF6F00', width=2.5)

# Server layer
draw_section(0.5, 2.0, 8.5, 3.0, '定位服务器层', 'server')
pos_server = draw_box(1.5, 2.8, 2.5, 1.2, '定位服务器', '坐标解算 / 轨迹处理', 'server', fontsize=11)
db = draw_box(5.0, 3.8, 2.0, 1.0, '定位数据库', '历史轨迹 / 围栏', 'server', fontsize=10)
map_engine = draw_box(5.0, 2.3, 2.0, 1.0, '地图引擎', '室内CAD / 室外GIS', 'server', fontsize=10)

draw_arrow(switch[0]-0.5, switch[1]-0.5, pos_server[0]-1.25, pos_server[1], color='#6A1B9A', width=2.5)
draw_arrow(pos_server[0]+1.25, pos_server[1]+0.5, db[0]-1.0, db[1]-0.3)
draw_arrow(pos_server[0]+1.25, pos_server[1]-0.3, map_engine[0]-1.0, map_engine[1]+0.3)

# Application layer
draw_section(10, 0.5, 8, 3.0, '系统运用层', 'app')
monitor = draw_box(10.5, 2.0, 2.0, 1.0, '实时监控大屏', '人员 / 车辆位置', 'app', fontsize=10)
alert = draw_box(13.0, 2.0, 2.0, 1.0, '告警系统', '越界 / 滞留 / SOS', 'app', fontsize=10)
analytics = draw_box(10.5, 0.7, 2.0, 1.0, '轨迹分析', '热力图 / 统计', 'app', fontsize=10)
api = draw_box(13.0, 0.7, 2.0, 1.0, '开放 API', '第三方系统对接', 'app', fontsize=10)

draw_arrow(pos_server[0]+1.25, pos_server[1], monitor[0]-1.0, monitor[1]+0.5, color='#00838F', width=2.2)
draw_arrow(pos_server[0]+1.25, pos_server[1], alert[0]-1.0, alert[1]+0.5, color='#00838F', width=2.2)
draw_arrow(pos_server[0]+1.25, pos_server[1]-0.3, analytics[0]-1.0, analytics[1]+0.5, color='#00838F', width=2.2)
draw_arrow(pos_server[0]+1.25, pos_server[1]-0.3, api[0]-1.0, api[1]+0.5, color='#00838F', width=2.2)

# Legend
legend_y = 13.8
legend_x = 14.5
legend_items = [
    ('室外定位', 'outdoor'), ('室内定位', 'indoor'), ('数据融合', 'fusion'),
    ('内部专网', 'network'), ('服务器层', 'server'), ('运用层', 'app'),
]
for i, (label, key) in enumerate(legend_items):
    y = legend_y - i * 0.35
    c = COLORS[key]
    rect = mpatches.Rectangle((legend_x, y-0.12), 0.6, 0.25,
                               facecolor=c['bg'], edgecolor=c['border'], linewidth=1.5)
    ax.add_patch(rect)
    ax.text(legend_x + 0.8, y, label, ha='left', va='center', fontsize=9, color='#333')

plt.tight_layout()
output_path = r'd:\AIagent\car-ai\positioning_architecture.png'
plt.savefig(output_path, bbox_inches='tight', dpi=200, facecolor='white')
plt.close()
print(f'Saved to: {output_path}')
