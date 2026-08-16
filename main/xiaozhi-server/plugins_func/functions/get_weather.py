import requests
from config.logger import setup_logging
from plugins_func.register import register_function, ToolType, ActionResponse, Action
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from core.connection import ConnectionHandler

TAG = __name__
logger = setup_logging()

GET_WEATHER_FUNCTION_DESC = {
    "type": "function",
    "function": {
        "name": "get_weather",
        "description": (
            "获取某个地点的天气，用户应提供一个位置，比如用户说杭州天气，参数为：杭州。"
            "如果用户说的是省份，默认用省会城市。如果用户说的不是省份或城市而是一个地名，默认用该地所在省份的省会城市。"
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "location": {
                    "type": "string",
                    "description": "地点名（英文拼音），例如 Shanghai, Hangzhou, Beijing。可选参数。",
                },
                "lang": {
                    "type": "string",
                    "description": "返回用户使用的语言code，例如zh_CN/zh_HK/en_US/ja_JP等，默认zh_CN",
                },
            },
            "required": ["lang"],
        },
    },
}

# 常用城市拼音映射
CITY_MAP = {
    "上海": "Shanghai", "北京": "Beijing", "广州": "Guangzhou",
    "深圳": "Shenzhen", "杭州": "Hangzhou", "南京": "Nanjing",
    "成都": "Chengdu", "武汉": "Wuhan", "西安": "Xian",
    "重庆": "Chongqing", "天津": "Tianjin", "苏州": "Suzhou",
    "长沙": "Changsha", "郑州": "Zhengzhou", "济南": "Jinan",
    "青岛": "Qingdao", "大连": "Dalian", "厦门": "Xiamen",
    "合肥": "Hefei", "福州": "Fuzhou", "昆明": "Kunming",
    "南昌": "Nanchang", "贵阳": "Guiyang", "南宁": "Nanning",
    "哈尔滨": "Harbin", "长春": "Changchun", "沈阳": "Shenyang",
    "石家庄": "Shijiazhuang", "太原": "Taiyuan", "兰州": "Lanzhou",
    "呼和浩特": "Hohhot", "乌鲁木齐": "Urumqi", "拉萨": "Lhasa",
    "银川": "Yinchuan", "西宁": "Xining", "海口": "Haikou",
    "三亚": "Sanya", "珠海": "Zhuhai", "东莞": "Dongguan",
    "佛山": "Foshan", "宁波": "Ningbo", "无锡": "Wuxi",
    "温州": "Wenzhou", "烟台": "Yantai", "常州": "Changzhou",
    "徐州": "Xuzhou", "南通": "Nantong", "嘉兴": "Jiaxing",
}


def pinyin_to_english(name):
    """简单处理中文城市名转英文"""
    # 先查映射表
    if name in CITY_MAP:
        return CITY_MAP[name]
    # 去掉常见后缀
    for suffix in ["市", "县", "区", "自治县", "族自治州"]:
        name = name.replace(suffix, "")
    if name in CITY_MAP:
        return CITY_MAP[name]
    # 默认返回原名（wttr.in 支持部分中文）
    return name


@register_function("get_weather", GET_WEATHER_FUNCTION_DESC, ToolType.SYSTEM_CTL)
def get_weather(conn: "ConnectionHandler", location: str = None, lang: str = "zh_CN"):
    from core.utils.cache.manager import cache_manager, CacheType
    from core.utils.util import get_ip_info

    weather_config = conn.config.get("plugins", {}).get("get_weather", {})
    default_location = weather_config.get("default_location", "上海")
    client_ip = conn.client_ip

    # 确定查询城市
    if not location:
        if client_ip:
            cached_ip_info = cache_manager.get(CacheType.IP_INFO, client_ip)
            if cached_ip_info:
                location = cached_ip_info.get("city")
            else:
                ip_info = get_ip_info(client_ip, logger)
                if ip_info:
                    cache_manager.set(CacheType.IP_INFO, client_ip, ip_info)
                    location = ip_info.get("city")
        if not location:
            location = default_location

    # 缓存 key
    weather_cache_key = f"full_weather_{location}_{lang}"
    cached_weather_report = cache_manager.get(CacheType.WEATHER, weather_cache_key)
    if cached_weather_report:
        return ActionResponse(Action.REQLLM, cached_weather_report, None)

    # 使用 wttr.in 免费天气 API（无需 API Key）
    city_en = pinyin_to_english(location)
    lang_code = lang.split("_")[0] if "_" in lang else lang  # zh_CN -> zh
    url = f"https://wttr.in/{city_en}?format=j1&lang={lang_code}"

    logger.bind(tag=TAG).info(f"查询天气 | 城市: {location}({city_en}) | URL: {url}")

    try:
        resp = requests.get(url, timeout=10)
        resp.raise_for_status()
        data = resp.json()
    except Exception as e:
        logger.bind(tag=TAG).error(f"获取天气失败: {e}")
        return ActionResponse(Action.REQLLM, f"抱歉，获取{location}的天气失败了，请稍后再试。", None)

    if not data.get("current_condition"):
        return ActionResponse(Action.REQLLM, f"未找到{location}的天气数据。", None)

    current = data["current_condition"][0]
    weather_report = f"【{location}天气】\n"
    weather_report += f"温度：{current.get('temp_C', '未知')}°C\n"
    weather_report += f"体感：{current.get('FeelsLikeC', '未知')}°C\n"
    weather_report += f"天气：{current.get('lang_zh', [{}])[0].get('value', current.get('weatherDesc', [{}])[0].get('value', '未知'))}\n"
    weather_report += f"湿度：{current.get('humidity', '未知')}%\n"
    weather_report += f"风速：{current.get('windspeedKmph', '未知')} km/h\n"

    # 未来预报
    if data.get("weather"):
        weather_report += "\n未来预报：\n"
        for day in data["weather"][:3]:
            date = day.get("date", "")
            avg_temp = day.get("avgtempC", "")
            desc = day.get("lang_zh", [{}])[0].get("value",
                     day.get("weatherDesc", [{}])[0].get("value", ""))
            weather_report += f"  {date}：{desc}，均温{avg_temp}°C\n"

    weather_report += "\n（如需某一天的具体天气，请告诉我日期）"

    # 缓存
    cache_manager.set(CacheType.WEATHER, weather_cache_key, weather_report)
    logger.bind(tag=TAG).info(f"天气查询成功: {location}")

    return ActionResponse(Action.REQLLM, weather_report, None)
