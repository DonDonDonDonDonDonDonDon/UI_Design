import re
from decimal import Decimal, InvalidOperation, ROUND_CEILING
from math import asin, cos, radians, sin, sqrt
from urllib.parse import urlencode

from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme
from django.http import Http404, HttpResponse, JsonResponse
from django.db import transaction
from django.middleware.csrf import get_token
from django.utils.decorators import method_decorator
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import ensure_csrf_cookie
from django.views.decorators.http import require_POST
from django.views import View
from django.views.generic import TemplateView

from .districts import DISTRICTS
from .forms import FeedbackForm
from .middleware import OPERATION_LABELS
from .models import Feedback, Parcel, RemittanceQueue, RemittanceTicket, UserOperationLog


PLACES = [
    {"name": "臺北北門郵局", "area": "臺北市中正區", "type": "郵局", "address": "臺北市中正區忠孝西路一段 120 號 1 樓", "location": (25.0473, 121.5115), "hours": "平日 08:30–21:00", "services": ["郵務", "儲匯"], "postal_phone": "(02)2361-5752", "remittance_phone": "(02)2381-3135", "map_url": "https://maps.app.goo.gl/mL9xUY4RvbTue1VA7", "official_url": "https://www.post.gov.tw/post/internet/I_location/index_post.jsp?prsb_no=000100-6", "business_hours": ["週一至五 郵務、儲匯 08:30–21:00", "週六 09:00–12:00"]},
    {"name": "臺北大安郵局", "area": "臺北市大安區", "type": "郵局", "address": "臺北市大安區信義路三段 89 號", "location": (25.0338, 121.5383), "hours": "平日郵務 08:30–17:30", "services": ["郵務", "儲匯"], "postal_phone": "(02)2704-4318", "remittance_phone": "(02)2705-3234", "map_url": "https://maps.app.goo.gl/vEJ7hvs8J3AM2Eur5", "official_url": "https://www.post.gov.tw/post/internet/I_location/index_post.jsp?prsb_no=000217-1", "business_hours": ["週一至五 郵務 08:30–17:30", "週一至五 儲匯 08:30–17:00", "週六 09:00–12:00"]},
    {"name": "臺北車站 i 郵箱", "area": "臺北市中正區", "type": "i 郵箱", "address": "臺北車站大廳層東側", "hours": "24 小時", "services": ["i 郵箱", "24 小時"], "map_url": "https://www.google.com/maps/place/DHL+Express+Service+Point+Locker+(%E8%87%BA%E5%8C%97%E7%81%AB%E8%BB%8A%E7%AB%99(1)%EF%BD%89%E9%83%B5%E7%AE%B1)/@25.0474364,121.509417,16z/data=!4m10!1m2!2m1!1z6Ie65YyX54Gr6LuK56uZKDEpaemDteeusSDoh7rljJfluILkuK3mraPljYDljJflubPopb_ot68z6JmfMeaokw!3m6!1s0x3442a99bc37d8d45:0x73ace3a605c7d102!8m2!3d25.0473199!4d121.5160463!15sCkDoh7rljJfngavou4rnq5koMSlp6YO1566xIOiHuuWMl-W4guS4reato-WNgOWMl-W5s-ilv-i3rzPomZ8x5qiTkgEOcGFja2FnZV9sb2NrZXLgAQA!16s%2Fg%2F11ryr5j16m"},
    {"name": "新北板橋郵局", "official_name": "板橋文化路郵局", "area": "新北市板橋區", "type": "郵局", "address": "新北市板橋區文化路一段 395 號", "location": (25.0221, 121.4672), "hours": "平日郵務 08:30–19:30", "services": ["郵務", "儲匯"], "postal_phone": "(02)2259-8788", "remittance_phone": "(02)2259-8788", "map_url": "https://www.google.com/maps/place/%E6%9D%BF%E6%A9%8B%E6%96%87%E5%8C%96%E8%B7%AF%E9%83%B5%E5%B1%80/@25.0221159,121.4646557,17z/data=!3m1!4b1!4m6!3m5!1s0x3442a8160da2bae9:0x7097e93b6e60843c!8m2!3d25.0221159!4d121.4672253!16s%2Fg%2F11x9g9rbd", "official_url": "https://www.post.gov.tw/post/internet/I_location/post.jsp?ID=1302&prsb_no=031100-4", "business_hours": ["週一至五 郵務 08:30–19:30", "週一至五 儲匯 08:30–19:00", "週六 郵務、儲匯 09:00–12:00"]},
    {"name": "臺中民權路郵局", "area": "臺中市中區", "type": "郵局", "address": "臺中市中區民權路 86 號", "location": (24.1389, 120.6791), "hours": "平日郵務 08:30–21:00", "services": ["郵務", "儲匯"], "postal_phone": "(04)2221-5121-226", "remittance_phone": "(04)2221-5121-245", "map_url": "https://www.google.com/maps/place/%E4%B8%AD%E8%8F%AF%E9%83%B5%E6%94%BF+%E5%8F%B0%E4%B8%AD%E6%B0%91%E6%AC%8A%E8%B7%AF%E9%83%B5%E5%B1%80/@24.1390186,120.6763947,17z/data=!3m1!5s0x34693d125d694e99:0xf51218a42a94c6b0!4m6!3m5!1s0x34693d1267720a49:0xc86a3c2773c115b2!8m2!3d24.1389223!4d120.6790531!16s%2Fg%2F11xfpqmvb", "official_url": "https://www.post.gov.tw/post/internet/I_location/post.jsp?ID=1302&prsb_no=002100-9", "business_hours": ["週一至五 郵務 08:30–21:00", "週一至五 儲匯 08:30–17:30", "週六 郵務、儲匯 09:00–12:00"]},
]

# 起重 0.5 公斤 + 每續重 0.5 公斤；資料依中華郵政國際航空包裹常用資費表。
INTERNATIONAL_AIR_RATES = {
    "hong_kong": ("香港", 240, 35, 30),
    "macau": ("澳門", 260, 45, 30),
    "japan": ("日本", 425, 55, 30),
    "singapore": ("新加坡", 220, 55, 30),
    "indonesia": ("印尼", 340, 90, 30),
    "malaysia": ("馬來西亞", 170, 55, 30),
    "thailand": ("泰國", 240, 55, 30),
    "philippines": ("菲律賓", 230, 45, 20),
    "south_korea": ("大韓民國", 220, 40, 20),
    "vietnam": ("越南", 360, 100, 30),
    "india": ("印度", 290, 80, 20),
    "australia": ("澳大利亞", 310, 105, 20),
    "new_zealand": ("紐西蘭", 340, 100, 30),
    "united_states": ("美國", 500, 105, 30),
    "hawaii": ("夏威夷", 180, 120, 30),
    "canada": ("加拿大", 230, 155, 30),
    "france": ("法國", 480, 125, 30),
    "germany": ("德國", 300, 105, 30),
    "switzerland": ("瑞士", 280, 115, 30),
    "netherlands": ("荷蘭", 280, 105, 20),
    "united_kingdom": ("英國", 380, 115, 30),
    "italy": ("義大利", 480, 105, 30),
    "spain": ("西班牙", 320, 120, 30),
}

# 中華郵政航空包裹常用資費表的尺寸分類（公分）。
INTERNATIONAL_SIZE_LIMITS = {
    "india": (105, 200), "australia": (105, 200),
    "united_states": (152, 274), "hawaii": (152, 274),
    "france": (105, 200), "germany": (105, 200), "spain": (105, 200),
}


class PostageView(TemplateView):
    template_name = "core/postage.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        request = self.request
        context.update(
            weight=request.GET.get("weight", ""),
            weight_unit=request.GET.get("weight_unit", "g"),
            kind=request.GET.get("kind", "parcel"),
            international_country=request.GET.get("international_country", "japan"),
            region=request.GET.get("region", "across"),
            delivery=request.GET.get("delivery", "home"),
            box_size=request.GET.get("box_size", "box5"),
            reused=request.GET.get("reused") == "yes",
            length=request.GET.get("length", ""),
            width=request.GET.get("width", ""),
            height=request.GET.get("height", ""),
            result=None,
            error=None,
            regions=[
                ("local", "本島同縣市／北北基互寄／外島島內"),
                ("across", "臺灣本島不同縣市"),
                ("island", "臺灣本島與外島互寄"),
            ],
            delivery_options=[("home", "宅配到府"), ("locker", "i 郵箱取件／自郵領件")],
            box_options=[
                ("box1", "長型便利箱", "31 × 22.8 × 10.3 cm", 80, 7),
                ("box2", "方型便利箱", "23 × 18 × 19 cm", 80, 7),
                ("box3", "90 公分便利箱", "39.5 × 27.5 × 23 cm", 110, 12),
                ("box4", "長柱型便利箱", "10 × 10 × 62.5 cm", 80, 7),
                ("box5", "小型便利箱", "23 × 14 × 13 cm", 65, 3),
                ("bag1", "一般便利袋", "31 × 23 × 3 cm", 65, 0),
                ("bag2", "寶貝便利袋（氣泡布）", "29.5 × 22 cm", 70, 0),
            ],
            international_countries=[
                (code, data[0], data[3], *INTERNATIONAL_SIZE_LIMITS.get(code, (150, 300)))
                for code, data in INTERNATIONAL_AIR_RATES.items()
            ],
            popular_rates=[
                (INTERNATIONAL_AIR_RATES[code][0], INTERNATIONAL_AIR_RATES[code][1],
                 INTERNATIONAL_AIR_RATES[code][1] + INTERNATIONAL_AIR_RATES[code][2],
                 INTERNATIONAL_AIR_RATES[code][3])
                for code in ("japan", "south_korea", "hong_kong", "united_states", "singapore")
            ],
        )
        selected_country = INTERNATIONAL_AIR_RATES.get(context["international_country"])
        context["weight_max"] = (
            selected_country[3] * 1000
            if context["kind"] == "international" and selected_country
            else 30000 if context["kind"] == "international" else 20000
        )
        context["weight_limit_kg"] = (
            selected_country[3]
            if context["kind"] == "international" and selected_country
            else 30 if context["kind"] == "international" else 20
        )

        if "calculate" not in request.GET:
            return context

        if context["kind"] not in ("parcel", "box", "international"):
            context["error"] = "請選擇有效的寄件方式。"
            return context

        try:
            unit = context["weight_unit"]
            if unit not in ("g", "kg"):
                raise ValueError
            weight = Decimal(context["weight"]) * (1000 if unit == "kg" else 1)
            if not weight.is_finite() or weight < 1 or weight > context["weight_max"] or weight != weight.to_integral_value():
                raise ValueError
            weight = int(weight)
        except (InvalidOperation, ValueError, TypeError, OverflowError):
            context["error"] = f"請輸入 1 公克至 {context['weight_limit_kg']} 公斤的有效重量（最小單位 1 公克）。"
            return context

        if context["kind"] == "international":
            tariff = INTERNATIONAL_AIR_RATES.get(context["international_country"])
            if tariff is None:
                context["error"] = "目前尚無此目的地的線上估價，請使用官方資費查詢。"
                return context
            country, starting_price, half_kilo_price, country_limit = tariff
            if weight > country_limit * 1000:
                context["error"] = f"{country}國際航空包裹限重 {country_limit} 公斤。"
                return context
            try:
                dimensions = [Decimal(context[key]) for key in ("length", "width", "height")]
                if any(not value.is_finite() or value <= 0 for value in dimensions):
                    raise ValueError
            except (InvalidOperation, ValueError, TypeError):
                context["error"] = "國際包裹請填寫完整且大於 0 的長、寬、高。"
                return context
            longest, middle, shortest = sorted(dimensions, reverse=True)
            side_limit, girth_limit = INTERNATIONAL_SIZE_LIMITS.get(context["international_country"], (150, 300))
            if longest > side_limit or longest + 2 * (middle + shortest) > girth_limit:
                context["error"] = f"此目的地尺寸上限為最長邊 {side_limit} 公分、最長邊加兩倍寬高 {girth_limit} 公分。"
                return context
            volumetric_grams = (dimensions[0] * dimensions[1] * dimensions[2] / 6).to_integral_value(rounding=ROUND_CEILING)
            chargeable_grams = max(weight, volumetric_grams)
            billable_half_kilos = int((chargeable_grams + 499) // 500)
            chargeable_kg = billable_half_kilos / 2
            if chargeable_kg > country_limit:
                context["error"] = f"{country}計費重量上限為 {country_limit} 公斤（實重與材積重取較重者）。"
                return context
            price = starting_price + (billable_half_kilos - 1) * half_kilo_price
            context["result"] = {
                "name": "國際航空包裹",
                "price": price,
                "weight_label": f"{weight:,} 公克",
                "billing_label": f"{chargeable_kg:g} 公斤",
                "destination_label": country,
                "dimensions": " × ".join(str(value) for value in dimensions) + " 公分",
                "note": "材積重量以長 × 寬 × 高 ÷ 6,000 計算，取實重與材積重量較重者，再以每 0.5 公斤級距計價。急難航空附加費與附加服務未包含。",
            }
            return context

        if context["kind"] == "box":
            box = next(
                (item for item in context["box_options"] if item[0] == context["box_size"]),
                None,
            )
            if box is None:
                context["error"] = "請選擇有效的便利箱或便利袋款式。"
                return context
            _, name, dimensions, base_price, reuse_discount = box
            discount = reuse_discount if context["reused"] else 0
            context["result"] = {
                "name": name,
                "price": base_price - discount,
                "base_price": base_price,
                "discount": discount,
                "dimensions": dimensions,
                "note": "便利箱（袋）國內單一價格；重複使用折抵依款式計算。",
            }
            return context

        region = context["region"]
        delivery = context["delivery"]
        rates = {
            "local": {"home": [70, 90, 110, 135], "locker": [48, 68, 88, 113]},
            "across": {"home": [80, 100, 120, 145], "locker": [58, 78, 98, 123]},
            "island": {"home": [100, 125, 150, 180], "locker": [78, 103, 128, 158]},
        }
        if region not in rates or delivery not in rates[region]:
            context["error"] = "請重新選擇有效的寄送區域與投遞方式。"
            return context

        dimensions = None
        if delivery == "locker":
            try:
                dimensions = [Decimal(context[key]) for key in ("length", "width", "height")]
                if any(not value.is_finite() or value <= 0 for value in dimensions):
                    raise ValueError
            except (InvalidOperation, ValueError, TypeError):
                context["error"] = "i 郵箱取件請填寫完整且大於 0 的長、寬、高。"
                return context
            sorted_dimensions = sorted(dimensions, reverse=True)
            if (
                sorted_dimensions[0] > 45
                or sorted_dimensions[1] > 34
                or sorted_dimensions[2] > 27
                or sum(sorted_dimensions) > 105
            ):
                context["error"] = "包裹尺寸超出 i 郵箱限制，請改選宅配或縮小包裝。"
                return context

        tier = next(index for index, limit in enumerate((5000, 10000, 15000, 20000)) if weight <= limit)
        price = rates[region][delivery][tier]
        context["result"] = {
            "name": "國內普通包裹",
            "price": price,
            "weight_label": f"{weight:,} 公克",
            "tier_label": ("不逾 5 公斤", "逾 5 公斤不逾 10 公斤", "逾 10 公斤不逾 15 公斤", "逾 15 公斤不逾 20 公斤")[tier],
            "delivery_label": dict(context["delivery_options"])[delivery],
            "region_label": dict(context["regions"])[region],
            "note": "依國內包裹窗口普通資費估算。",
        }
        return context


class CompareView(TemplateView):
    template_name = "core/compare.html"


def find_district(address):
    """從地址開頭判斷鄉鎮市區，回傳（名稱, 座標）；無法唯一判斷時回傳 None。"""
    address = re.sub(r"[\W_]", "", address).replace("台", "臺")
    address = re.sub(r"^(?:\d+|臺灣省?)+", "", address)
    same_name = []
    for city, districts in DISTRICTS.items():
        for district, location in districts.items():
            if address.startswith((city + district, city[:-1] + district)):
                return city + district, location
            if address.startswith(district):
                same_name.append((city + district, location))
    return same_name[0] if len(same_name) == 1 else None


def distance_km(start, end):
    """兩組（緯度, 經度）之間的直線距離。"""
    lat1, lon1, lat2, lon2 = map(radians, (*start, *end))
    half = sin((lat2 - lat1) / 2) ** 2 + cos(lat1) * cos(lat2) * sin((lon2 - lon1) / 2) ** 2
    return 6371 * 2 * asin(sqrt(half))


class LocationsView(TemplateView):
    template_name = "core/locations.html"

    # 地址屬於個人資料，用 POST 傳送以免留在網址與伺服器紀錄。
    def post(self, request):
        address = request.POST.get("address", "").strip()
        found = find_district(address)
        offices = []
        if found:
            offices = sorted(
                (dict(place, place_id=index, distance=distance_km(found[1], place["location"]))
                 for index, place in enumerate(PLACES) if place["type"] == "郵局"),
                key=lambda place: place["distance"],
            )[:2]
        request.user_operation_succeeded = True
        return self.render_to_response(self.get_context_data(
            address=address, address_searched=True,
            address_district=found[0] if found else "", nearest_offices=offices,
            # 行政區中心與實際地址有落差，差距不到 1 公里時無法確定哪間較近。
            offices_are_close=bool(offices) and offices[1]["distance"] - offices[0]["distance"] < 1,
        ))

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        city = self.request.GET.get("city", "")
        district = self.request.GET.get("district", "")
        # Keep links using the older `area` query parameter working.
        area = self.request.GET.get("area", "")
        if area and not city:
            if area.endswith(("市", "縣")):
                city = area
            else:
                city, district = area[:3], area[3:]
        service = self.request.GET.get("service", "全部服務")
        places = [dict(place, place_id=index) for index, place in enumerate(PLACES)]
        cities = sorted({p["area"][:3] for p in PLACES})
        districts = sorted({p["area"][3:] for p in PLACES if p["area"].startswith(city)}) if city else []
        if city:
            places = [p for p in places if p["area"].startswith(city)]
        if district:
            places = [p for p in places if p["area"] == f"{city}{district}"]
        if service != "全部服務":
            places = [p for p in places if service in p["services"]]
        context["post_offices"] = [dict(place, place_id=index) for index, place in enumerate(PLACES) if place["type"] == "郵局"]
        context.update(places=places, city=city, district=district, cities=cities, districts=districts,
                       service=service, services=["全部服務", "郵務", "儲匯", "i 郵箱", "24 小時"])
        return context


class LocationMapView(LocationsView):
    template_name = "core/map.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        places = context["places"]
        selected_id = self.request.GET.get("place", "")
        context["selected_place"] = next((place for place in places if str(place["place_id"]) == selected_id), places[0] if places else None)
        context["location_back_url"] = reverse("core:locations") + "?" + urlencode({"city": context["city"], "district": context["district"], "service": context["service"]})
        return context


class LocationDetailView(TemplateView):
    template_name = "core/location_detail.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        place_id = kwargs.get("place_id")
        if place_id is None or place_id < 0 or place_id >= len(PLACES):
            raise Http404("找不到這個據點")
        context["place"] = PLACES[place_id]
        query = self.request.GET.copy()
        source = query.pop("from_map", [])
        list_query = query.copy()
        list_query.pop("place", None)
        context["location_list_url"] = reverse("core:locations")
        if list_query:
            context["location_list_url"] += "?" + list_query.urlencode()
        if source:
            context["map_breadcrumb_url"] = reverse("core:map")
            if query:
                context["map_breadcrumb_url"] += "?" + query.urlencode()
        return context


@method_decorator(never_cache, name="dispatch")
class RemittanceView(LoginRequiredMixin, TemplateView):
    template_name = "core/remittance.html"
    login_url = "/login/"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        city = self.request.GET.get("city", "")
        district = self.request.GET.get("district", "")
        offices = [dict(place, place_id=index) for index, place in enumerate(PLACES)
                   if "儲匯" in place["services"]]
        cities = sorted({place["area"][:3] for place in offices})
        districts = sorted({place["area"][3:] for place in offices
                            if place["area"].startswith(city)}) if city else []
        if city:
            offices = [place for place in offices if place["area"].startswith(city)]
        if district:
            offices = [place for place in offices if place["area"] == f"{city}{district}"]

        queue_data = {
            queue.office_name: queue
            for queue in RemittanceQueue.objects.filter(
                office_name__in=[office["name"] for office in offices]
            )
        }
        for office in offices:
            queue = queue_data.get(office["name"])
            office["waiting"] = queue.waiting_people if queue else 0
            office["minutes"] = queue.estimated_wait_minutes if queue else 0
        context.update(offices=offices, city=city, district=district,
                       cities=cities, districts=districts)
        return context


def get_remittance_office(office_id):
    try:
        place = PLACES[int(office_id)]
    except (ValueError, TypeError, IndexError):
        return PLACES[0]
    return place if "儲匯" in place["services"] else PLACES[0]


@transaction.atomic
def issue_remittance_ticket(user, office, business_type):
    queue = RemittanceQueue.objects.select_for_update().get(office_name=office["name"])
    existing_ticket = RemittanceTicket.objects.filter(
        user=user,
        office_name=office["name"],
        business_type=business_type,
    ).first()
    if existing_ticket:
        return existing_ticket, False

    queue.waiting_people += 1
    queue.last_ticket_number += 1
    queue.save(update_fields=("waiting_people", "last_ticket_number", "updated_at"))
    ticket = RemittanceTicket.objects.create(
        user=user,
        office_name=office["name"],
        business_type=business_type,
        ticket_number=f"A{queue.last_ticket_number:03d}",
        people_ahead=queue.waiting_people - 1,
    )
    return ticket, True


@method_decorator(never_cache, name="dispatch")
class RemittanceFormView(LoginRequiredMixin, TemplateView):
    template_name = "core/remittance_form.html"
    login_url = "/login/"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        office_id = self.request.GET.get("office", self.request.session.get("remittance_office", 0))
        service = self.request.GET.get("service", "general")
        if service not in {"general", "postal"}:
            service = "general"
        office = get_remittance_office(office_id)
        context["office_id"] = PLACES.index(office)
        context["office"] = office
        context["queue_back_url"] = reverse("core:remittance") + "?" + urlencode({"city": office["area"][:3], "district": office["area"][3:]})
        context["service"] = service
        context["service_label"] = "郵務業務取號" if service == "postal" else "一般業務取號"
        context["business_types"] = (
            [("postal", "郵務業務")]
            if service == "postal"
            else RemittanceTicket.GENERAL_BUSINESS_TYPES
        )
        return context

    def post(self, request, *args, **kwargs):
        office = get_remittance_office(request.POST.get("office"))
        service = request.POST.get("service", "general")
        if service not in {"general", "postal"}:
            service = "general"
        allowed_types = dict(
            [("postal", "郵務業務")]
            if service == "postal"
            else RemittanceTicket.GENERAL_BUSINESS_TYPES
        )
        business_type = request.POST.get("business_type", "")
        if business_type not in allowed_types:
            return redirect(
                f"{reverse('core:remittance_form')}?office={PLACES.index(office)}&service={service}"
            )
        request.session["remittance_office"] = PLACES.index(office)
        ticket, created = issue_remittance_ticket(request.user, office, business_type)
        request.user_operation_succeeded = created
        return redirect(f"{reverse('core:ticket')}?ticket={ticket.pk}")


@method_decorator(never_cache, name="dispatch")
class TicketView(LoginRequiredMixin, TemplateView):
    template_name = "core/ticket.html"
    login_url = "/login/"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        tickets = RemittanceTicket.objects.filter(user=self.request.user)
        ticket_id = self.request.GET.get("ticket")
        selected_ticket = (
            tickets.filter(pk=int(ticket_id)).first()
            if ticket_id and ticket_id.isdigit()
            else tickets.first()
        )
        context["my_tickets"] = tickets
        context["selected_ticket"] = selected_ticket
        if selected_ticket:
            office_id = next((index for index, office in enumerate(PLACES) if office["name"] == selected_ticket.office_name), None)
            if office_id is not None:
                service = "postal" if selected_ticket.business_type == "postal" else "general"
                context["queue_back_url"] = reverse("core:remittance_form") + "?" + urlencode({"office": office_id, "service": service})
                context["queue_breadcrumb_label"] = "郵務業務取號" if service == "postal" else "一般業務取號"
        return context

    def post(self, request, *args, **kwargs):
        office = get_remittance_office(request.POST.get("office"))
        business_type = request.POST.get("business_type", "")
        if business_type not in dict(RemittanceTicket.BUSINESS_TYPES):
            return redirect("core:remittance")
        ticket, created = issue_remittance_ticket(request.user, office, business_type)
        request.user_operation_succeeded = created
        return redirect(f"{reverse('core:ticket')}?ticket={ticket.pk}")


class TrackingView(LoginRequiredMixin, TemplateView):
    template_name = "core/tracking.html"
    login_url = "/login/"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        sent = list(Parcel.objects.filter(sender=self.request.user).select_related("recipient"))
        received = list(Parcel.objects.filter(recipient=self.request.user).select_related("sender"))
        for parcel in sent:
            parcel.route_stations = parcel.get_route_steps()
        for parcel in received:
            parcel.route_stations = parcel.get_route_steps()
        tracking_number = self.request.GET.get("number", "").strip()
        demo_number = "DEMO-UX-001"
        if tracking_number.upper() == demo_number:
            sample = Parcel(tracking_number=demo_number, package_type=Parcel.PackageType.BOX,
                            origin_office="臺北北門郵局", destination_office="板橋文化路郵局",
                            current_status=Parcel.Status.IN_TRANSIT, current_location="臺北郵件處理中心")
            sample.route_stations = sample.get_route_steps()
            context["demo_parcel"] = sample
        elif tracking_number:
            sent = [parcel for parcel in sent if parcel.tracking_number.upper() == tracking_number.upper()]
            received = [parcel for parcel in received if parcel.tracking_number.upper() == tracking_number.upper()]
            context["tracking_not_found"] = not sent and not received
        context.update(
            sent_parcels=sent,
            received_parcels=received,
            tracking_number=tracking_number,
            demo_number=demo_number,
        )
        return context


class HomeView(TemplateView):
    template_name = "home.html"


class FeedbackSubmitView(View):
    def post(self, request, *args, **kwargs):
        form = FeedbackForm(request.POST)
        next_url = request.POST.get("next", "")
        if not url_has_allowed_host_and_scheme(
            next_url,
            allowed_hosts={request.get_host()},
            require_https=request.is_secure(),
        ):
            next_url = reverse("core:home")

        if form.is_valid():
            Feedback.objects.create(
                user=request.user if request.user.is_authenticated else None,
                account_name=request.user.account if request.user.is_authenticated else "匿名",
                **form.cleaned_data,
            )
            request.user_operation_succeeded = True
            messages.success(request, "回饋已記錄，謝謝你的參與。")
        else:
            messages.error(request, "請確認回饋內容並重新送出。")
        return redirect(next_url)


@ensure_csrf_cookie
@never_cache
def refresh_csrf_token(request):
    return JsonResponse({"csrfToken": get_token(request)})


@login_required(login_url="accounts:login")
@require_POST
def record_foreground_time(request):
    if request.user.account == "Manager":
        return HttpResponse(status=204)
    operation = request.POST.get("operation", "")
    try:
        seconds = int(request.POST.get("seconds", "0"))
    except (TypeError, ValueError):
        return HttpResponse(status=400)
    if operation not in set(OPERATION_LABELS.values()):
        return HttpResponse(status=400)
    if seconds < 1 or seconds > 86_400:
        return HttpResponse(status=400)
    UserOperationLog.objects.create(
        user=request.user,
        account_name=request.user.account,
        operation=operation,
        foreground_seconds=seconds,
    )
    return HttpResponse(status=204)
