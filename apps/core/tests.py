from django.test import Client, SimpleTestCase, TestCase
from django.urls import reverse

from apps.accounts.models import User
from apps.core.models import Feedback, Parcel, RemittanceQueue, RemittanceTicket, UserOperationLog


class PostageTests(SimpleTestCase):
    def estimate(self, **overrides):
        data = dict(calculate="1", kind="parcel", delivery="locker", region="across",
                    weight="1000", length="20.5", width="15", height="10")
        data.update(overrides)
        return self.client.get(reverse("core:postage"), data)

    def test_single_dimension_fields_and_locker_validation(self):
        response = self.estimate()
        self.assertEqual(response.context["result"]["price"], 58)
        for field in ("length", "width", "height"):
            self.assertEqual(response.content.count(f'name="{field}"'.encode()), 1)
        for invalid in ("", "0", "-1", "46"):
            self.assertIsNone(self.estimate(length=invalid).context["result"])

    def test_weight_units_and_existing_calculator_options(self):
        self.assertEqual(self.estimate(weight="1", weight_unit="kg").context["result"]["price"], 58)
        self.assertIsNone(self.estimate(weight="0.0001", weight_unit="kg").context["result"])
        self.assertEqual(self.estimate(kind="parcel", delivery="home").context["result"]["price"], 80)
        self.assertEqual(self.estimate(kind="box", box_size="box5", reused="yes").context["result"]["price"], 62)
        japan = self.estimate(kind="international", international_country="japan", weight="1", weight_unit="kg")
        self.assertEqual(japan.context["result"]["price"], 480)
        self.assertIsNone(self.estimate(kind="international", international_country="france", length="106").context["result"])


class QueueTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("queue-test", "", "Long-test-password")
        self.client.force_login(self.user)
        self.queue = RemittanceQueue.objects.create(office_name="臺北北門郵局", waiting_people=2)

    def test_postal_ticket_and_return_flow(self):
        self.assertContains(self.client.get(reverse("core:remittance")), 'aria-label="麵包屑導覽"')
        form_url = reverse("core:remittance_form")
        response = self.client.get(form_url, {"office": 0, "service": "postal"})
        self.assertContains(response, 'name="business_type" value="postal"')
        self.assertContains(response, "選擇郵局")
        data = {"office": 0, "service": "postal", "business_type": "postal"}
        response = self.client.post(form_url, data, follow=True)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, '<a href="/">首頁</a>')
        self.assertNotContains(response, "返回首頁")
        self.assertNotContains(response, "上一頁：")
        self.assertContains(response, "service=postal")
        self.assertContains(response, 'href="/remittance/form/?office=0&amp;service=postal">郵務業務取號</a>')
        self.client.post(form_url, data)
        self.assertEqual(RemittanceTicket.objects.count(), 1)
        self.assertEqual(UserOperationLog.objects.filter(user=self.user, operation="申請取號").count(), 1)
        self.queue.refresh_from_db()
        self.assertEqual(self.queue.waiting_people, 3)


class NearestOfficeTests(SimpleTestCase):
    def nearest(self, address):
        return self.client.post(reverse("core:locations"), {"address": address})

    def test_recommends_nearest_post_office(self):
        for address, office in (
            ("臺北市大安區和平東路二段 1 號", "臺北大安郵局"),
            ("106 台北市大安區和平東路二段 1 號", "臺北大安郵局"),
            ("台北萬華區西園路一段", "臺北北門郵局"),
            ("新北市板橋區府中路 30 號", "新北板橋郵局"),
            ("臺中市大安區中山南路", "臺中民權路郵局"),
            ("板橋區府中路 30 號", "新北板橋郵局"),
            ("106-01臺北市大安區和平東路", "臺北大安郵局"),
            ("(106) 臺北市大安區和平東路", "臺北大安郵局"),
            ("台灣臺北市大安區信義路", "臺北大安郵局"),
            ("臺灣省臺中市西屯區臺灣大道", "臺中民權路郵局"),
            ("臺北市，大安區", "臺北大安郵局"),
        ):
            with self.subTest(address=address):
                response = self.nearest(address)
                self.assertEqual(response.context["nearest_offices"][0]["name"], office)
                self.assertTrue(all(p["type"] == "郵局" for p in response.context["nearest_offices"]))
                self.assertContains(response, "推估最近")

    def test_geolocation_button_and_office_coordinates(self):
        response = self.client.get(reverse("core:locations"), {"city": "臺中市"})
        self.assertContains(response, 'id="use-location"')
        # 定位要比較全部郵局，不受縣市篩選影響，也不含 i 郵箱。
        self.assertContains(response, "data-lat=", count=4)
        self.assertContains(response, 'data-lat="25.0473" data-lng="121.5115"')

    def test_close_distances_suggest_both_offices(self):
        hint = "兩間距離相近"
        self.assertContains(self.nearest("臺北市中正區杭州南路二段"), hint)
        self.assertNotContains(self.nearest("臺北市信義區市府路 45 號"), hint)

    def test_address_without_unique_district_asks_for_more(self):
        for address in ("", "臺北市", "中正區忠孝西路", "不存在的地方"):
            with self.subTest(address=address):
                response = self.nearest(address)
                self.assertEqual(response.context["nearest_offices"], [])
                self.assertContains(response, "請輸入包含縣市與行政區的地址")


class ExperienceTests(TestCase):
    def setUp(self):
        self.member = User.objects.create_user("member", "", "Long-test-password", name="測試者", group_name="3")
        self.other = User.objects.create_user("other", "", "Long-test-password")
        self.manager = User.objects.create_user("Manager", "", "Long-test-password")

    def test_feedback_anonymous_and_member_with_csrf(self):
        client = Client(enforce_csrf_checks=True)
        home = client.get(reverse("core:home"))
        self.assertContains(home, 'id="feedback-open"')
        self.assertContains(home, 'id="large-text-toggle"')
        feedback_url = reverse("core:feedback_submit")
        data = {"feedback_type": "like", "category": "experience", "message": "匿名測試", "next": "/"}
        self.assertEqual(client.post(feedback_url, data).status_code, 403)
        data["csrfmiddlewaretoken"] = client.get(reverse("core:csrf_token")).json()["csrfToken"]
        self.assertEqual(client.post(feedback_url, data).status_code, 302)
        self.assertTrue(Feedback.objects.filter(user__isnull=True, account_name="匿名").exists())
        client.force_login(self.member)
        data["csrfmiddlewaretoken"] = client.get(reverse("core:csrf_token")).json()["csrfToken"]
        self.assertEqual(client.post(feedback_url, data).status_code, 302)
        self.assertTrue(Feedback.objects.filter(user=self.member).exists())
        client.post(feedback_url, dict(data, feedback_type="invalid"))
        self.assertEqual(UserOperationLog.objects.filter(user=self.member, operation="提交意見回饋").count(), 1)
        self.assertEqual(Feedback.objects.count(), 2)

    def test_registration_and_tracking_example(self):
        register_url = reverse("accounts:register")
        self.assertContains(self.client.get(register_url), 'id="password-checks"')
        registration = {"account": "new-member", "group_name": 4, "password1": "Long-new-password-42", "password2": "different"}
        self.assertEqual(self.client.post(register_url, registration).status_code, 200)
        self.assertFalse(User.objects.filter(account="new-member").exists())
        registration["password2"] = registration["password1"]
        self.assertRedirects(self.client.post(register_url, registration), "/")
        self.assertEqual(User.objects.get(account="new-member").phone, "")
        tracking_url = reverse("core:tracking")
        tracking = self.client.get(tracking_url)
        self.assertContains(tracking, "DEMO-UX-001")
        self.assertContains(tracking, 'id="tracking-number"')
        self.assertContains(self.client.get(tracking_url, {"number": "DEMO-UX-001"}), "示範查詢結果")
        Parcel.objects.create(tracking_number="PRIVATE-PARCEL", sender=self.member, recipient=self.other, package_type="box")
        response = self.client.get(tracking_url, {"number": "PRIVATE-PARCEL"})
        self.assertTrue(response.context["tracking_not_found"])
        self.assertEqual(len(response.context["sent_parcels"]), 0)
        self.assertEqual(len(response.context["received_parcels"]), 0)
        self.client.force_login(self.member)
        self.assertEqual(len(self.client.get(tracking_url, {"number": "PRIVATE-PARCEL"}).context["sent_parcels"]), 1)

    def test_address_search_counts_as_location_operation(self):
        self.client.force_login(self.member)
        self.client.post(reverse("core:locations"), {"address": "臺北市大安區"})
        self.assertEqual(UserOperationLog.objects.filter(user=self.member, operation="查詢郵局據點").count(), 1)

    def test_map_click_duration_and_dashboard_aggregation(self):
        self.client.force_login(self.member)
        locations = self.client.get(reverse("core:locations"), {"city": "臺北市"})
        self.assertContains(locations, reverse("core:map"))
        self.assertContains(locations, '<a href="/">首頁</a>')
        self.assertContains(locations, 'aria-label="麵包屑導覽"')
        map_response = self.client.get(reverse("core:map"), {"city": "臺北市", "place": 1})
        self.assertEqual(map_response.context["selected_place"]["name"], "臺北大安郵局")
        self.assertContains(map_response, 'data-user-operation="查看據點地圖"')
        self.assertContains(map_response, 'href="https://maps.app.goo.gl/vEJ7hvs8J3AM2Eur5"')
        self.assertEqual(UserOperationLog.objects.filter(operation="查看據點地圖", foreground_seconds=0).count(), 1)
        for seconds in (10, 7):
            self.assertEqual(self.client.post(reverse("core:operation_duration"), {"operation": "查看據點地圖", "seconds": seconds}).status_code, 204)
        self.assertEqual(UserOperationLog.objects.filter(operation="查看據點地圖").count(), 3)
        self.assertContains(self.client.get(reverse("core:location_detail", args=[0])), "2361-5752")
        self.assertContains(self.client.get(reverse("core:location_detail", args=[0])), 'href="https://maps.app.goo.gl/mL9xUY4RvbTue1VA7"')
        detail = self.client.get(reverse("core:location_detail", args=[1]), {"from_map": 1, "place": 1, "city": "臺北市"})
        self.assertContains(detail, 'href="https://maps.app.goo.gl/vEJ7hvs8J3AM2Eur5"')
        self.assertContains(detail, 'href="/locations/map/?place=1&amp;city=')
        self.assertContains(detail, '>清單與地圖</a>')
        self.assertContains(detail, 'aria-current="page">臺北大安郵局</a>')
        self.client.force_login(self.manager)
        dashboard = self.client.get(reverse("management:dashboard"))
        charts = dashboard.context["behavior_chart_data"]
        for chart in ("page_operations", "page_average_seconds", "feature_usage"):
            self.assertFalse(any("地圖" in item["label"] for item in charts[chart]))
        self.assertEqual(next(item["value"] for item in charts["feature_usage"] if item["label"] == "據點查詢"), 4)
        self.assertEqual(UserOperationLog.objects.filter(operation="查看據點地圖").count(), 3)
