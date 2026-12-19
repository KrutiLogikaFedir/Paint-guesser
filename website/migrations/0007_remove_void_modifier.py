from django.db import migrations


def remove_void_modifier(apps, schema_editor):
    Lobby = apps.get_model('website', 'Lobby')
    ModifierVote = apps.get_model('website', 'ModifierVote')

    Lobby.objects.filter(active_modifier=4).update(active_modifier=1)
    ModifierVote.objects.filter(modifier=4).update(modifier=1)


class Migration(migrations.Migration):
    dependencies = [
        ('website', '0006_lobbymember_is_host'),
    ]

    operations = [
        migrations.RunPython(remove_void_modifier, migrations.RunPython.noop),
    ]
