from django import forms
from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.db.models import Count, Q, Sum
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse, reverse_lazy
from django.utils.decorators import method_decorator
from django.views import View
from django.views.decorators.http import require_POST
from django.views.generic import TemplateView, UpdateView

from apps.core.models import Feedback, UserOperationLog
from .forms import validate_phone_number
from .models import User


class ManagerRequiredMixin:
    def dispatch(self, request, *args, **kwargs):
        if request.user.account != "Manager":
            messages.error(request, "此頁面僅限管理帳號使用。")
            return redirect("core:home")
        return super().dispatch(request, *args, **kwargs)


class ManagerDashboardView(LoginRequiredMixin, ManagerRequiredMixin, TemplateView):
    template_name = "management/dashboard.html"

    PAGE_OPERATION_DEFINITIONS = (
        ("首頁", "查看首頁"),
        ("包裹查詢", "查詢包裹"),
        ("郵資試算", "使用郵資試算"),
        ("寄件方案比較", "比較寄件方案"),
        ("郵局據點", "查詢郵局據點"),
        ("據點地圖", "查看據點地圖"),
        ("據點詳情", "查看據點詳情"),
        ("取號服務", "查看取號服務"),
        ("取號業務表單", "選擇取號業務"),
        ("號碼牌", "查看號碼牌"),
    )
    FEATURE_OPERATION_DEFINITIONS = (
        ("包裹追蹤", ("查詢包裹",)),
        ("郵資試算", ("使用郵資試算",)),
        ("寄件方案比較", ("比較寄件方案",)),
        ("據點查詢與地圖", ("查詢郵局據點", "查看據點地圖", "查看據點詳情")),
        (
            "一般與郵務取號",
            ("查看取號服務", "選擇取號業務", "申請取號", "申請數位號碼牌", "查看號碼牌"),
        ),
        ("提交意見回饋", ("提交意見回饋",)),
    )

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["members"] = User.objects.exclude(account="Manager").order_by("account")
        context["feedback_entries"] = Feedback.objects.select_related("user").all()
        active_user_logs = UserOperationLog.objects.filter(user__isnull=False)
        context["operation_logs"] = active_user_logs.select_related("user")[:200]
        context["operation_log_count"] = active_user_logs.count()
        operation_totals = {
            row["operation"]: row
            for row in active_user_logs.values("operation").annotate(
                operation_count=Count("id", filter=Q(foreground_seconds=0)),
                duration_count=Count("id", filter=Q(foreground_seconds__gt=0)),
                total_foreground_seconds=Sum("foreground_seconds"),
            )
        }
        context["behavior_chart_data"] = {
            "page_operations": [
                {
                    "label": label,
                    "value": operation_totals.get(operation, {}).get("operation_count") or 0,
                }
                for label, operation in self.PAGE_OPERATION_DEFINITIONS
            ],
            "feature_usage": [
                {
                    "label": label,
                    "value": sum(
                        operation_totals.get(operation, {}).get("operation_count") or 0
                        for operation in operations
                    ),
                }
                for label, operations in self.FEATURE_OPERATION_DEFINITIONS
            ],
            "page_average_seconds": [
                {
                    "label": label,
                    "value": round(
                        (
                            operation_totals.get(operation, {}).get("total_foreground_seconds")
                            or 0
                        )
                        / (operation_totals.get(operation, {}).get("duration_count") or 1),
                        1,
                    ),
                }
                for label, operation in self.PAGE_OPERATION_DEFINITIONS
            ],
            "feedback": self.get_feedback_chart_data(),
        }
        return context

    @staticmethod
    def get_feedback_chart_data():
        counts = {
            row["feedback_type"]: row["count"]
            for row in Feedback.objects.values("feedback_type").annotate(count=Count("id"))
        }
        return [
            {"label": "按讚", "value": counts.get(Feedback.FeedbackType.LIKE, 0)},
            {"label": "倒讚", "value": counts.get(Feedback.FeedbackType.DISLIKE, 0)},
            {"label": "意見表單", "value": counts.get(Feedback.FeedbackType.FORM, 0)},
        ]


class ManagedUserForm(forms.ModelForm):
    new_password = forms.CharField(
        label="重設密碼（選填）",
        required=False,
        strip=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
        help_text="留空即可保留原密碼。",
    )

    class Meta:
        model = User
        fields = ("account", "name", "group_name", "phone")
        help_texts = {
            "phone": "請輸入有效電話號碼（例如：0912345678 或 02-12345678），不可包含英文字母。",
        }
        widgets = {
            "account": forms.TextInput(attrs={"autocomplete": "username"}),
            "phone": forms.TelInput(
                attrs={
                    "autocomplete": "tel",
                    "placeholder": "請輸入聯絡電話（例如：0912345678）",
                    "pattern": r"(\+?886-?|0)(9[0-9]{2}-?[0-9]{3}-?[0-9]{3}|9[0-9]{8}|[2-8][0-9]{0,2}-?[0-9]{6,8})",
                    "title": "請輸入有效的電話號碼（例如：0912345678 或 02-12345678），不可包含英文字母",
                }
            ),
        }

    def clean_phone(self):
        return validate_phone_number(self.cleaned_data.get("phone", ""))

    def save(self, commit=True):
        user = super().save(commit=False)
        new_password = self.cleaned_data.get("new_password")
        if new_password:
            user.set_password(new_password)
        if commit:
            user.save()
        return user


class ManagedUserUpdateView(LoginRequiredMixin, ManagerRequiredMixin, UpdateView):
    model = User
    form_class = ManagedUserForm
    template_name = "management/user_form.html"
    pk_url_kwarg = "user_id"
    success_url = reverse_lazy("management:dashboard")

    def get_queryset(self):
        return User.objects.exclude(account="Manager")

    def form_valid(self, form):
        messages.success(self.request, "使用者資料已更新。")
        return super().form_valid(form)


class ManagedUserDeleteView(LoginRequiredMixin, ManagerRequiredMixin, View):
    http_method_names = ["post"]

    @method_decorator(require_POST)
    def dispatch(self, request, *args, **kwargs):
        return super().dispatch(request, *args, **kwargs)

    def post(self, request, user_id):
        member = get_object_or_404(User.objects.exclude(account="Manager"), pk=user_id)
        member.delete()
        messages.success(request, "使用者及其相關資料已刪除。")
        return redirect(reverse("management:dashboard"))
