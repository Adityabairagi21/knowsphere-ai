from django import forms
from django.contrib.auth.forms import AuthenticationForm
from django.contrib.auth.password_validation import validate_password

from rag.config import CHUNK_STRATEGIES, RagConfig

from .models import USER_SETTINGS, User


class LoginForm(AuthenticationForm):
    username = forms.EmailField(label="Email", widget=forms.EmailInput(attrs={"autofocus": True, "autocomplete": "email"}))
    error_messages = {"invalid_login": "The email or password is not correct.", "inactive": "This account is disabled."}


class RegisterForm(forms.ModelForm):
    password = forms.CharField(widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}), strip=False,
                               help_text="At least 8 characters. Do not use only numbers or a common password.")

    class Meta:
        model = User
        fields = ["username", "email", "password"]
        labels = {"username": "Name"}
        widgets = {"username": forms.TextInput(attrs={"autofocus": True, "autocomplete": "name"}),
                   "email": forms.EmailInput(attrs={"autocomplete": "email"})}

    def clean_email(self):
        email = self.cleaned_data["email"].lower()
        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError("An account with this email already exists.")
        return email

    def clean(self):
        data = super().clean()
        if data.get("password"):
            try:
                validate_password(data["password"], User(username=data.get("username", ""), email=data.get("email", "")))
            except forms.ValidationError as error:
                self.add_error("password", error)
        return data

    def save(self, commit=True):
        user = super().save(commit=False)
        user.set_password(self.cleaned_data["password"])
        if commit:
            user.save()
        return user


class SettingsForm(forms.Form):
    llm_model = forms.ChoiceField(label="Language model")
    temperature = forms.FloatField(min_value=0, max_value=2, help_text="0 gives the most consistent answers.")
    top_k = forms.IntegerField(label="Passages per question (top K)", min_value=1, max_value=20)
    threshold = forms.FloatField(label="Similarity threshold", min_value=0, max_value=1,
                                 help_text="Passages below this score are not used.")
    hybrid = forms.BooleanField(label="Hybrid search", required=False, help_text="Combine meaning with exact keywords.")
    query_rewrite = forms.BooleanField(label="Understand follow-up questions", required=False,
                                       help_text="Rewrite “and for staff?” using the conversation.")
    query_expansion = forms.BooleanField(label="Query expansion", required=False, help_text="Also search for other wordings. Slower.")
    mmr = forms.BooleanField(label="Diverse passages (MMR)", required=False, help_text="Avoid passages that say the same thing.")
    compression = forms.BooleanField(label="Context compression", required=False,
                                     help_text="Send only the closest sentences to the model. Can lose details.")
    verify_answers = forms.BooleanField(label="Second check of every answer", required=False,
                                        help_text="Remove sentences that the sources do not support.")
    chunk_strategy = forms.ChoiceField(label="Chunking method", choices=[
        ("paragraph", "Paragraphs (recommended)"), ("overlap", "Sentences with overlap"), ("fixed", "Fixed size")])
    chunk_size = forms.IntegerField(label="Chunk size (tokens)", min_value=50, max_value=2000)
    chunk_overlap = forms.IntegerField(label="Chunk overlap (tokens)", min_value=0, max_value=1000)

    def __init__(self, *args, models=(), **kwargs):
        super().__init__(*args, **kwargs)
        current = self.initial["llm_model"]
        self.fields["llm_model"].choices = [(m, m) for m in dict.fromkeys([current, *models])]
        assert {c for c, _ in self.fields["chunk_strategy"].choices} == set(CHUNK_STRATEGIES)

    def clean(self):
        data = super().clean()
        size, overlap = data.get("chunk_size"), data.get("chunk_overlap")
        if size and overlap is not None and overlap > size // 2:
            self.add_error("chunk_overlap", "The overlap cannot be more than half of the chunk size.")
        return data

    def changed_settings(self):
        defaults = RagConfig.from_env()
        return {k: self.cleaned_data[k] for k in USER_SETTINGS if self.cleaned_data[k] != getattr(defaults, k)}
