from django import forms
from django.contrib.auth import authenticate, password_validation
from django.contrib.auth.forms import PasswordChangeForm as DjangoPasswordChangeForm

from .models import User, normalize_tag, validate_tag

INPUT = {"class": "in"}
CODE_INPUT = {
    "class": "in codebox",
    "inputmode": "numeric",
    "autocomplete": "one-time-code",
    "maxlength": "6",
    "pattern": "[0-9]{6}",
    "placeholder": "000000",
}


class RegistrationForm(forms.Form):
    collector_tag = forms.CharField(
        label="Unique collector tag",
        max_length=25,
        widget=forms.TextInput(attrs={**INPUT, "placeholder": "@yourtag", "autocomplete": "username", "autocapitalize": "none", "spellcheck": "false"}),
        help_text="Your public handle and your sign-in name. 3 to 24 letters, numbers, dots or underscores.",
    )
    display_name = forms.CharField(
        label="Username",
        max_length=40,
        widget=forms.TextInput(attrs={**INPUT, "placeholder": "How other collectors see you", "autocomplete": "nickname"}),
        help_text="Shown next to your tag. It does not need to be unique.",
    )
    password1 = forms.CharField(
        label="Password",
        strip=False,
        widget=forms.PasswordInput(attrs={**INPUT, "autocomplete": "new-password", "data-meter": "pw-meter", "placeholder": "At least 12 characters"}),
    )
    password2 = forms.CharField(
        label="Confirm password",
        strip=False,
        widget=forms.PasswordInput(attrs={**INPUT, "autocomplete": "new-password"}),
    )
    recovery_email = forms.EmailField(
        label="Recovery email (optional)",
        required=False,
        widget=forms.EmailInput(attrs={**INPUT, "placeholder": "you@example.com", "autocomplete": "email"}),
        help_text="Used only to help you regain access. You will also get one-time recovery codes after 2FA setup.",
    )

    def clean_collector_tag(self):
        tag = normalize_tag(self.cleaned_data["collector_tag"])
        validate_tag(tag)
        if User.objects.filter(collector_tag=tag).exists():
            raise forms.ValidationError("That collector tag is taken.")
        return tag

    def clean_display_name(self):
        name = " ".join(self.cleaned_data["display_name"].split())
        if len(name) < 2:
            raise forms.ValidationError("Enter at least 2 characters.")
        return name

    def clean(self):
        data = super().clean()
        p1, p2 = data.get("password1"), data.get("password2")
        if p1 and p2 and p1 != p2:
            self.add_error("password2", "The two passwords do not match.")
        if p1 and not self.errors.get("password2"):
            probe = User(
                collector_tag=data.get("collector_tag", ""),
                display_name=data.get("display_name", ""),
                recovery_email=data.get("recovery_email", ""),
            )
            try:
                password_validation.validate_password(p1, probe)
            except forms.ValidationError as exc:
                self.add_error("password1", exc)
        return data

    def save(self):
        d = self.cleaned_data
        return User.objects.create_user(
            collector_tag=d["collector_tag"],
            password=d["password1"],
            display_name=d["display_name"],
            recovery_email=d.get("recovery_email", ""),
        )


class LoginForm(forms.Form):
    collector_tag = forms.CharField(
        label="Collector tag",
        max_length=25,
        widget=forms.TextInput(attrs={**INPUT, "autocomplete": "username", "autocapitalize": "none", "spellcheck": "false", "placeholder": "@yourtag", "autofocus": True}),
    )
    password = forms.CharField(
        label="Password",
        strip=False,
        widget=forms.PasswordInput(attrs={**INPUT, "autocomplete": "current-password"}),
    )

    error_messages = {
        "invalid": "That tag and password do not match an account.",
        "inactive": "This account is suspended. Contact support.",
    }

    def __init__(self, request, *args, **kwargs):
        self.request = request
        self.user = None
        super().__init__(*args, **kwargs)

    def clean(self):
        data = super().clean()
        tag = normalize_tag(data.get("collector_tag", ""))
        password = data.get("password")
        if tag and password:
            # Same message for unknown tag and wrong password.
            user = authenticate(self.request, collector_tag=tag, password=password)
            if user is None:
                inactive = User.objects.filter(collector_tag=tag, is_active=False).first()
                if inactive is not None and inactive.check_password(password):
                    raise forms.ValidationError(self.error_messages["inactive"])
                raise forms.ValidationError(self.error_messages["invalid"])
            self.user = user
        return data


class TokenForm(forms.Form):
    token = forms.CharField(label="Authenticator code", max_length=6, min_length=6, widget=forms.TextInput(attrs=CODE_INPUT))

    def clean_token(self):
        token = "".join(self.cleaned_data["token"].split())
        if not token.isdigit() or len(token) != 6:
            raise forms.ValidationError("Enter the 6-digit code from your authenticator app.")
        return token


class VerifyForm(forms.Form):
    """Second sign-in step: a TOTP code, or one recovery code."""

    token = forms.CharField(
        label="Authenticator code or recovery code",
        max_length=16,
        widget=forms.TextInput(attrs={"class": "in codebox", "autocomplete": "one-time-code", "autofocus": True, "autocapitalize": "none", "spellcheck": "false", "placeholder": "000000"}),
    )

    def clean_token(self):
        return "".join(self.cleaned_data["token"].split()).replace("-", "").lower()


class RecoveryEmailForm(forms.ModelForm):
    class Meta:
        model = User
        fields = ["recovery_email"]
        widgets = {"recovery_email": forms.EmailInput(attrs={**INPUT, "placeholder": "you@example.com", "autocomplete": "email"})}
        labels = {"recovery_email": "Recovery email"}


class PasswordChangeForm(DjangoPasswordChangeForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for name, field in self.fields.items():
            field.widget.attrs.update(INPUT)
            field.widget.attrs.pop("autofocus", None)
        self.fields["new_password1"].widget.attrs["data-meter"] = "pw-meter"
        self.fields["new_password1"].help_text = ""
