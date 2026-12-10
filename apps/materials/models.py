from django.db import models

class Module(models.Model):
    title = models.CharField(max_length=200)
    description = models.TextField(blank=True)

    course = models.ForeignKey(
        'courses.Course',
        on_delete= models.PROTECT,
        related_name='modules'
    )

    order = models.PositiveIntegerField(default=1)
    is_published = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['order', 'id']

    def __str__(self):
        return self.title


class Lesson(models.Model):
    title = models.CharField(max_length=200)
    description = models.TextField(blank=True)

    module = models.ForeignKey(
        Module,
        on_delete=models.PROTECT,
        related_name='lessons'
    )

    order = models.PositiveIntegerField(default=1)
    is_published = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['order', 'id']

    def __str__(self):
        return self.title



class Material(models.Model):
    title = models.CharField(max_length=200)

    lesson = models.ForeignKey(
        Lesson,
        on_delete=models.PROTECT,
        related_name='materials'
    )

    content = models.TextField(blank=True)
    external_url = models.URLField(blank=True)
    order = models.PositiveIntegerField(default=1)
    is_published = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['order', 'id']

    def __str__(self):
        return self.title