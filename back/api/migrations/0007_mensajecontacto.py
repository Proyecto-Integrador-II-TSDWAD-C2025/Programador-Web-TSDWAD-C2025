from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ('api', '0006_NOMBRE_EXACTO_DEL_ARCHIVO_ANTERIOR'),  # <-- Reemplazá por el nombre completo sin .py
    ]

    operations = [
        migrations.CreateModel(
            name='MensajeContacto',
            fields=[
                ('id_mensaje', models.AutoField(primary_key=True, serialize=False)),
                ('nombre', models.CharField(max_length=120)),
                ('email', models.EmailField(max_length=255)),
                ('asunto', models.CharField(max_length=150)),
                ('mensaje', models.TextField()),
                ('fecha_creacion', models.DateTimeField(auto_now_add=True)),
                ('leido', models.BooleanField(default=False)),
                ('id_usuario', models.ForeignKey(
                    blank=True,
                    db_column='id_usuario',
                    null=True,
                    on_delete=django.db.models.deletion.SET_NULL,
                    related_name='mensajes_contacto',
                    to=settings.AUTH_USER_MODEL,
                )),
            ],
            options={
                'verbose_name': 'Mensaje de contacto',
                'verbose_name_plural': 'Mensajes de contacto',
                'db_table': 'MENSAJE_CONTACTO',
                'ordering': ['-fecha_creacion'],
            },
        ),
    ]
