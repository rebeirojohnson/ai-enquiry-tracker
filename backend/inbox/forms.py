import re

from django import forms


class EnquiryForm(forms.Form):
    name = forms.CharField(max_length=100)
    email = forms.EmailField(max_length=254, required=False)
    phone = forms.CharField(max_length=30, required=False)
    message = forms.CharField(max_length=4000)

    def clean_phone(self):
        phone = self.cleaned_data['phone']
        if phone and (not re.fullmatch(r'\+?[0-9(). -]+', phone)
                      or not 7 <= len(re.findall(r'[0-9]', phone)) <= 15):
            raise forms.ValidationError('Enter a phone number with 7 to 15 digits.')
        return phone

    def clean(self):
        cleaned = super().clean()
        if ('email' in cleaned and 'phone' in cleaned
                and not (cleaned['email'] or cleaned['phone'])):
            self.add_error('email', 'Enter an email address or a phone number.')
        return cleaned
