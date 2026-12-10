from django import forms

from apps.groups.models import Group

from .models import Assignment, Submission

class AssignmentForm(forms.ModelForm):
    def __init__(self, *args, teacher=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.teacher = teacher
        self.fields['group'].queryset = Group.objects.none()
        if teacher is not None:
            self.fields['group'].queryset = Group.objects.filter(
                course__teacher=teacher,
                course__is_active=True,
                is_active=True,
            ).select_related('course')

    class Meta:
        model = Assignment
        fields = ['task_name', 'description', 'group', 'deadline']
        widgets = {
            'deadline': forms.DateTimeInput(attrs={'type': 'datetime-local'}, format = '%Y-%m-%dT%H:%M')
        }

    def clean_group(self):
        group = self.cleaned_data.get('group')
        if group is None:
            raise forms.ValidationError('Выберите активную группу своего курса.')
        if self.teacher is None or group.course.teacher_id != self.teacher.id:
            raise forms.ValidationError('Эта группа не принадлежит преподавателю.')
        if not group.is_active or not group.course.is_active:
            raise forms.ValidationError('Курс и группа должны быть активны.')
        return group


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
