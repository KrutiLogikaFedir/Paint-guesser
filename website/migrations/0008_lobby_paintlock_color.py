from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ('website', '0007_remove_void_modifier'),
    ]

    operations = [
        migrations.AddField(
            model_name='lobby',
            name='paintlock_color',
            field=models.CharField(blank=True, max_length=7),
        ),
    ]
