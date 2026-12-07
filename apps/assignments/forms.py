from django import forms

from .models import Assignment, Submission

class AssignmentForm(forms.ModelForm):
    class Meta:
        model = Assignment
        fields = ['task_name', 'description', 'deadline']
        widgets = {
            'deadline': forms.DateTimeInput(attrs={'type': 'datetime-local'}, format = '%Y-%m-%dT%H:%M')
        }


class SubmissionForm(forms.ModelForm):
    class Meta:
        model = Submission
        fields = ['description']

    def clean_description(self):
        text = self.cleaned_data['description'].strip()
        if not text:
            raise forms.ValidationError('Ответ не может быть пустым')    
        return text


class ReviewForm(forms.ModelForm):
    class Meta:
        model = Submission
        fields = ['status', 'teacher_comment']