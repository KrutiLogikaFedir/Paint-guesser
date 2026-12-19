from django import forms
from django.core.validators import RegexValidator


class JoinLobbyForm(forms.Form):
    name = forms.CharField(
        label='Your name',
        max_length=32,
        strip=True,
        widget=forms.TextInput(attrs={
            'autocomplete': 'nickname',
            'placeholder': 'Your name',
            'aria-label': 'Your name',
            'class': 'player-name-input',
        }),
    )
    code = forms.CharField(
        label='Lobby password',
        min_length=6,
        max_length=6,
        strip=True,
        validators=[
            RegexValidator(
                regex=r'^[A-Za-z0-9]{6}$',
                message='Enter a 6-character password using letters and numbers.',
            ),
        ],
        widget=forms.TextInput(attrs={
            'autocomplete': 'off',
            'autocapitalize': 'characters',
            'placeholder': 'e.g. A1B2C3',
            'aria-label': 'Lobby password',
            'class': 'lobby-code-input',
        }),
    )

    def clean_code(self):
        return self.cleaned_data['code'].upper()


class CreateLobbyForm(forms.Form):
    TURN_CHOICES = (
        (2, '2 turns each'),
        (3, '3 turns each'),
        (4, '4 turns each'),
    )

    name = forms.CharField(
        label='Your name',
        max_length=32,
        strip=True,
        widget=forms.TextInput(attrs={
            'autocomplete': 'nickname',
            'placeholder': 'Your name',
            'aria-label': 'Your name',
            'class': 'player-name-input',
        }),
    )
    turns_each = forms.TypedChoiceField(
        choices=TURN_CHOICES,
        coerce=int,
        initial=2,
        widget=forms.RadioSelect,
    )
