from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.forms import UserCreationForm
from django.utils import timezone
from django.utils.text import slugify

from .models import Lock, Meeting, NFCCard

User = get_user_model()


class SignUpForm(UserCreationForm):
    email = forms.EmailField(label="Email")
    first_name = forms.CharField(label="Ім'я", max_length=150)
    last_name = forms.CharField(label="Прізвище", max_length=150, required=False)

    class Meta(UserCreationForm.Meta):
        model = User
        fields = ("username", "email", "first_name", "last_name", "password1", "password2")
        labels = {
            "username": "Логін",
        }

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError("Користувач із таким email уже існує.")
        return email

    def save(self, commit=True):
        user = super().save(commit=False)
        user.email = self.cleaned_data["email"].strip().lower()
        user.first_name = self.cleaned_data["first_name"].strip()
        user.last_name = self.cleaned_data["last_name"].strip()
        if commit:
            user.save()
        return user


class VisitorForm(forms.Form):
    full_name = forms.CharField(label="Ім'я та прізвище", max_length=150)
    email = forms.EmailField(label="Email")

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError("Користувач із таким email уже існує.")
        return email

    def save(self):
        full_name = self.cleaned_data["full_name"].strip()
        email = self.cleaned_data["email"].strip().lower()
        parts = full_name.split(maxsplit=1)
        first_name = parts[0]
        last_name = parts[1] if len(parts) > 1 else ""

        base_username = slugify(email.split("@")[0]) or "user"
        username = base_username
        suffix = 1
        while User.objects.filter(username=username).exists():
            suffix += 1
            username = f"{base_username}{suffix}"

        user = User.objects.create(
            username=username,
            email=email,
            first_name=first_name,
            last_name=last_name,
        )
        user.set_unusable_password()
        user.save(update_fields=["password"])
        return user


class NFCCardForm(forms.ModelForm):
    class Meta:
        model = NFCCard
        fields = ["uid", "owner", "comment", "is_active"]
        labels = {
            "uid": "UID картки",
            "owner": "Власник",
            "comment": "Коментар",
            "is_active": "Активна",
        }


class LockForm(forms.ModelForm):
    class Meta:
        model = Lock
        fields = ["name", "device_id", "location", "is_active"]
        labels = {
            "name": "Назва кабінету",
            "device_id": "ID замка",
            "location": "Локація",
            "is_active": "Активний",
        }


class MeetingForm(forms.ModelForm):
    starts_at = forms.DateTimeField(
        label="Початок",
        widget=forms.DateTimeInput(attrs={"type": "datetime-local"}),
        input_formats=["%Y-%m-%dT%H:%M"],
    )
    ends_at = forms.DateTimeField(
        label="Кінець",
        widget=forms.DateTimeInput(attrs={"type": "datetime-local"}),
        input_formats=["%Y-%m-%dT%H:%M"],
    )

    class Meta:
        model = Meeting
        fields = [
            "title",
            "attendee",
            "card",
            "lock",
            "starts_at",
            "ends_at",
            "notes",
        ]
        labels = {
            "title": "Назва зустрічі",
            "attendee": "Користувач",
            "card": "NFC-картка",
            "lock": "Кабінет",
            "notes": "Примітки",
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["attendee"].queryset = User.objects.order_by("email", "username")
        self.fields["card"].queryset = NFCCard.objects.select_related("owner").order_by("uid")
        self.fields["lock"].queryset = Lock.objects.order_by("name")

        for field_name in ("starts_at", "ends_at"):
            value = self.initial.get(field_name)
            if value:
                local_value = timezone.localtime(value)
                self.initial[field_name] = local_value.strftime("%Y-%m-%dT%H:%M")

    def clean(self):
        cleaned_data = super().clean()
        attendee = cleaned_data.get("attendee")
        card = cleaned_data.get("card")
        starts_at = cleaned_data.get("starts_at")
        ends_at = cleaned_data.get("ends_at")

        if attendee and card and card.owner_id != attendee.id:
            self.add_error("card", "Картка має належати вибраному користувачу.")

        if starts_at and ends_at and starts_at >= ends_at:
            self.add_error("ends_at", "Час завершення має бути пізніше за час початку.")

        return cleaned_data


class AccessCheckForm(forms.Form):
    uid = forms.CharField(label="UID картки", max_length=32)
    device_id = forms.CharField(label="ID замка", max_length=100)
    requested_at = forms.DateTimeField(
        label="Час перевірки",
        required=False,
        widget=forms.DateTimeInput(attrs={"type": "datetime-local"}),
        input_formats=["%Y-%m-%dT%H:%M"],
    )
