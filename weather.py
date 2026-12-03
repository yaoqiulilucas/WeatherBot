完整替换 `weather.py` 即可，继续使用原来的 `QWEATHER_KEY`。也可以直接[下载完整代码](/Users/lucas/Codex/WeatherBot-update/weather.py)。

```python
import os
import sys
import re
import requests
import cnlunar

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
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


def short_text(value, limit):
    text = re.sub(r"<[^>]*>", "", str(value or ""))
    text = " ".join(text.split()).replace("**", "")

    if len(text) <= limit:
        return text

    return text[:limit - 1] + "…"


def get_history_today(today):
    """获取当天历史事件，最多两条；失败时不影响天气推送。"""
    try:
        response = requests.get(
            HISTORY_URL,
            timeout=(5, 10),
        )
        response.raise_for_status()
        payload = response.json()

        if not isinstance(payload, dict) or payload.get("code") != 200:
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

            if not year or not title or (year, title) in seen:
                continue

            seen.add((year, title))
            events.append({
                "year": year,
                "title": title,
                "description": short_text(
                    item.get("description"), 65
                ),
            })

            if len(events) == 2:
                break

        return events

    except (requests.RequestException, ValueError, TypeError):
        print("历史事件获取失败，跳过历史内容")
        return []


def get_almanac(today):
    try:
        lunar = cnlunar.Lunar(
            datetime(today.year, today.month, today.day)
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

    return {**city, "weather": weather}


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
    label = f"{flag} **{city['name']} / {city['country']}**"

    weather = city.get("weather")

    if not weather:
        return f"{label}　🌡️ 暂缺　**—°C**"

    condition = short_text(weather.get("text"), 16) or "未知"

    temperature = weather.get("temp")
    if temperature in (None, ""):
        temperature = "—"

    emoji = weather_emoji(condition)

    return (
        f"{label}　{emoji} {condition}"
        f"　**{temperature}°C**"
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
            f"　农历 {almanac['lunarStr']}{solar_str}"
        )

        lines.extend([
            f"✅ **宜**　{almanac['yi']}",
            f"❌ **忌**　{almanac['ji']}",
        ])

    intro = "\n".join(lines)

    # 宜忌下方空一行，直接展示两条历史事件。
    # 不添加历史栏目小标题或来源链接。
    for event in history_events[:2]:
        year = str(event["year"])
        year_text = year if year.endswith("年") else year + "年"

        block = f"**{year_text}｜{event['title']}**"

        if event.get("description"):
            block += "\n" + event["description"]

        intro += "\n\n" + block

    weather_text = "\n".join(
        weather_line(city) for city in cities_data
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
                    "content": "🌍 每日天气 & 黄历播报",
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
                {"tag": "hr"},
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
        print("飞书推送失败，请检查网络、Webhook或机器人设置")
        sys.exit(1)


def main():
    now = datetime.now(ZoneInfo("Asia/Shanghai"))

    if not is_workday(now.date()):
        print("今日非工作日，跳过推送")
        return

    if not API_KEY:
        print("错误：未找到 QWEATHER_KEY")
        sys.exit(1)

    # 并发查询，最终按 CITIES 中的顺序展示。
    with ThreadPoolExecutor(max_workers=4) as pool:
        cities_data = list(pool.map(get_weather, CITIES))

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
```
