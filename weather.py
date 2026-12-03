import os
import sys
import re
import random
import requests
import cnlunar

from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime
from zoneinfo import ZoneInfo
from chinese_calendar import is_workday


API_KEY = os.environ.get("QWEATHER_KEY")

API_HOST = "pj6x8antvu.re.qweatherapi.com"

FEISHU_WEBHOOK = (
    "https://open.feishu.cn/open-apis/bot/v2/hook/"
    "96ab3d4f-7ddd-4d43-8002-3ef94ca2659d"
)

HISTORY_URL = "https://60s.viki.moe/v2/today-in-history"

# 经度在前，纬度在后。
CITIES = [
    {"name": "上海", "country": "中国", "location": "121.47,31.23"},
    {"name": "深圳", "country": "中国", "location": "114.06,22.54"},
    {"name": "纽约", "country": "美国", "location": "-74.01,40.71"},
    {"name": "伦敦", "country": "英国", "location": "-0.13,51.51"},
    {"name": "柏林", "country": "德国", "location": "13.40,52.52"},
    {"name": "巴黎", "country": "法国", "location": "2.35,48.86"},
    {"name": "马德里", "country": "西班牙", "location": "-3.70,40.42"},
    {"name": "罗马", "country": "意大利", "location": "12.50,41.90"},
]

FLAGS = {
    "中国": "🇨🇳",
    "美国": "🇺🇸",
    "英国": "🇬🇧",
    "德国": "🇩🇪",
    "法国": "🇫🇷",
    "西班牙": "🇪🇸",
    "意大利": "🇮🇹",
}

TITLES = [
    "早上好，今天也慢慢来",
    "新的一天，愿你诸事顺意",
    "带着好心情，开启今天",
    "早安，给今天一个好开头",
    "今天也要照顾好自己",
    "愿今天的忙碌都有回响",
    "新的一天，记得先吃早餐",
    "愿你今天从容又顺利",
    "早安，把日子过得有声有色",
    "今天，也有值得期待的小事",
    "咖啡就位，准备开工",
    "今日营业，快乐随行",
    "上班打卡，生活继续",
    "早安，开工啦",
    "新的一天，正式上线",
    "今日开工指南已送达",
    "准备就绪，开启今日份工作",
    "开工之前，先接收一份早安",
    "今天的故事，从这里开始",
    "今日份状态，正在加载",
    "人已到岗，灵魂加载中",
    "今日份打工模式已开启",
    "开工啦，先把状态调成在线",
    "电脑开机，快乐别关机",
    "今日目标：顺利开工，准点收工",
    "先喝口水，再面对待办",
    "今天的待办，咱们一件件来",
    "上班归上班，早餐不能省",
    "脑袋开机中，请稍候",
    "今日已上线，元气缓冲中",
    "开工大吉，今天少点波折",
    "愿今天的任务都顺利收尾",
    "今日好运正在派送",
    "早安，愿今天惊喜多一点",
    "把好运带上，一起开工",
    "愿今天的消息都是好消息",
    "新的一天，顺顺利利",
    "开工接好运，平安又顺心",
    "今天，也给自己一点掌声",
    "愿今天有进展，也有好心情",
    "不急不慌，开始今天",
    "先做好一件小事",
    "带着一点期待，开始新一天",
    "一步一步，今天也算数",
    "保持节奏，把今天过踏实",
    "给今天一点耐心和热情",
    "元气不必满格，开始就很好",
    "把心情放晴，准备出发",
    "早安，愿努力与快乐同行",
    "今日开工，记得劳逸结合",
]

TITLE_EMOJIS = [
    "☀️", "🌤️", "🌅", "🌈", "☕", "🍵", "🥐", "🍞",
    "🍀", "🌱", "🌿", "🌻", "🌼", "✨", "💫", "🚀",
    "💼", "🧋", "🎯", "🔋", "🧭", "🎈", "🪄", "🐣",
]


def daily_title(now):
    """
    按日期随机轮换：
    1. 每个周期包含全部50条标题。
    2. 避开最近14个自然日的标题。
    3. 同一天重跑保持一致。
    4. 不依赖本地记录，适合GitHub Actions。
    """
    day_index = (now.date() - date(2000, 1, 1)).days
    block, offset = divmod(day_index, len(TITLES))

    previous_tail = set()
    order = []

    for index in range(block + 1):
        order = list(TITLES)
        random.Random(
            f"morning-title-v1:{index}"
        ).shuffle(order)

        # 新周期前14天，避开上一周期最后14天的标题。
        prefix = [
            title for title in order
            if title not in previous_tail
        ][:14]

        prefix_set = set(prefix)

        order = prefix + [
            title for title in order
            if title not in prefix_set
        ]

        previous_tail = set(order[-14:])

    emoji = random.Random(
        f"morning-emoji-v1:{now.date().isoformat()}"
    ).choice(TITLE_EMOJIS)

    return f"{emoji} {order[offset]}"


def short_text(value, limit):
    text = re.sub(r"<[^>]*>", "", str(value or ""))
    text = " ".join(text.split()).replace("**", "")

    if len(text) <= limit:
        return text

    return text[:limit - 1] + "…"


def get_history_today(today):
    """获取当天历史事件，最多两条，只展示年份与事件标题。"""
    try:
        response = requests.get(
            HISTORY_URL,
            timeout=(5, 10),
        )
        response.raise_for_status()
        payload = response.json()

        if (
            not isinstance(payload, dict)
            or payload.get("code") != 200
        ):
            print("历史事件接口返回异常，跳过历史内容")
            return []

        data = payload.get("data")
        if not isinstance(data, dict):
            return []

        api_date = (
            int(data.get("month", 0)),
            int(data.get("day", 0)),
        )

        if api_date != (today.month, today.day):
            print("历史事件日期与北京时间不一致，跳过历史内容")
            return []

        items = data.get("items")
        if not isinstance(items, list):
            return []

        events = []
        seen = set()

        for item in items:
            if not isinstance(item, dict):
                continue

            year = short_text(item.get("year"), 12)
            title = short_text(item.get("title"), 70)

            if not year or not title:
                continue

            if (year, title) in seen:
                continue

            seen.add((year, title))

            events.append({
                "year": year,
                "title": title,
            })

            if len(events) == 2:
                break

        return events

    except (requests.RequestException, ValueError, TypeError):
        print("历史事件获取失败，继续推送天气")
        return []


def get_almanac(today):
    try:
        lunar = cnlunar.Lunar(
            datetime(
                today.year,
                today.month,
                today.day,
            )
        )

        month = lunar.lunarMonthCn.rstrip("大小")

        lunar_str = (
            f"{lunar.year8Char}年"
            f"{month}{lunar.lunarDayCn}"
        )

        solar_term = (
            lunar.todaySolarTerms
            if lunar.todaySolarTerms != "无"
            else ""
        )

        return {
            "lunarStr": lunar_str,
            "yi": "、".join(lunar.goodThing[:5]),
            "ji": "、".join(lunar.badThing[:5]),
            "solarTerm": solar_term,
        }

    except Exception as error:
        print(f"黄历计算失败：{type(error).__name__}")
        return None


def get_weather(city):
    weather = None

    try:
        response = requests.get(
            f"https://{API_HOST}/v7/weather/now",
            params={
                "location": city["location"],
                "key": API_KEY,
                "lang": "zh",
                "unit": "m",
            },
            timeout=(5, 10),
        )
        response.raise_for_status()
        payload = response.json()

        if (
            isinstance(payload, dict)
            and str(payload.get("code")) == "200"
            and isinstance(payload.get("now"), dict)
        ):
            weather = payload["now"]

        else:
            code = (
                payload.get("code")
                if isinstance(payload, dict)
                else "格式异常"
            )
            print(f"{city['name']}天气暂缺：{code}")

    except (requests.RequestException, ValueError, TypeError):
        print(f"{city['name']}天气获取失败")

    return {
        **city,
        "weather": weather,
    }


def weather_emoji(condition):
    if "雷" in condition:
        return "⛈️"

    if "雪" in condition or "冰粒" in condition:
        return "🌨️"

    if "雨" in condition:
        return "🌧️"

    if "雾" in condition or "霾" in condition:
        return "🌫️"

    if any(word in condition for word in ("沙", "尘")):
        return "🌪️"

    if "阴" in condition:
        return "☁️"

    if "云" in condition:
        if "晴" in condition or "少云" in condition:
            return "🌤️"
        return "⛅"

    if "晴" in condition:
        return "☀️"

    return "🌡️"


def weather_line(city):
    flag = FLAGS.get(city["country"], "🌍")

    label = (
        f"{flag} "
        f"**{city['name']} / {city['country']}**"
    )

    weather = city.get("weather")

    if not weather:
        return f"{label}　🌡️ 暂缺　—°C"

    condition = (
        short_text(weather.get("text"), 16)
        or "未知"
    )

    temperature = weather.get("temp")

    if temperature in (None, ""):
        temperature = "—"

    emoji = weather_emoji(condition)

    # 一座城市一行，温度不加粗。
    return (
        f"{label}　{emoji} {condition}"
        f"　{temperature}°C"
    )


def build_card(cities_data, almanac, history_events, now):
    date_text = now.strftime("%Y年%m月%d日")
    lines = [f"**📅 {date_text}**"]

    if almanac:
        solar_str = (
            f"　🌿 {almanac['solarTerm']}"
            if almanac.get("solarTerm")
            else ""
        )

        lines[0] += (
            f"　农历 {almanac['lunarStr']}"
            f"{solar_str}"
        )

        lines.extend([
            f"✅ **宜**　{almanac['yi']}",
            f"❌ **忌**　{almanac['ji']}",
        ])

    intro = "\n".join(lines)

    history_lines = []

    for event in history_events[:2]:
        year = str(event["year"])

        year_text = (
            year
            if year.endswith("年")
            else year + "年"
        )

        history_lines.append(
            f"**{year_text}｜{event['title']}**"
        )

    if history_lines:
        # 宜忌下方空一行，两条历史之间不空行。
        intro += "\n\n" + "\n".join(history_lines)

    weather_text = "\n".join(
        weather_line(city)
        for city in cities_data
    )

    return {
        "msg_type": "interactive",
        "card": {
            "config": {
                "wide_screen_mode": True,
            },
            "header": {
                "title": {
                    "tag": "plain_text",
                    "content": daily_title(now),
                },
                "template": "blue",
            },
            "elements": [
                {
                    "tag": "div",
                    "text": {
                        "tag": "lark_md",
                        "content": intro,
                    },
                },
                {
                    "tag": "hr",
                },
                {
                    "tag": "div",
                    "text": {
                        "tag": "lark_md",
                        "content": weather_text,
                    },
                },
            ],
        },
    }


def send_to_feishu(card):
    try:
        response = requests.post(
            FEISHU_WEBHOOK,
            json=card,
            timeout=10,
        )
        response.raise_for_status()
        result = response.json()

        if not isinstance(result, dict):
            raise ValueError("飞书响应格式异常")

        code = result.get(
            "code",
            result.get("StatusCode", -1),
        )

        if code != 0:
            print(f"飞书返回错误：{result}")
            sys.exit(1)

        print("飞书早间播报推送成功")

    except (requests.RequestException, ValueError):
        print(
            "飞书推送失败，请检查网络、"
            "Webhook或机器人设置"
        )
        sys.exit(1)


def main():
    now = datetime.now(
        ZoneInfo("Asia/Shanghai")
    )

    if not is_workday(now.date()):
        print("今日非工作日，跳过推送")
        return

    if not API_KEY:
        print("错误：未找到 QWEATHER_KEY")
        sys.exit(1)

    # 并发查询，最终按 CITIES 的顺序展示。
    with ThreadPoolExecutor(max_workers=4) as pool:
        cities_data = list(
            pool.map(get_weather, CITIES)
        )

    almanac = get_almanac(now)
    history_events = get_history_today(now.date())

    card = build_card(
        cities_data,
        almanac,
        history_events,
        now,
    )

    send_to_feishu(card)
    print("完成")


if __name__ == "__main__":
    main()
