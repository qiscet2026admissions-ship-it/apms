from django.db import migrations


def seed(apps, schema_editor):
    domain = apps.get_model("academics", "ProjectDomain")
    for code, name in [
        ("AIML", "AI/ML"), ("WEB", "Web"), ("MOBILE", "Mobile"), ("IOT", "IoT"),
        ("DS", "Data Science"), ("SEC", "Security"), ("CLOUD", "Cloud"), ("NET", "Networking"),
        ("ROBO", "Robotics"), ("VLSI", "VLSI"), ("POWER", "Power"), ("MECH", "Mechanical"),
        ("CIVIL", "Civil"), ("OTHER", "Other"),
    ]:
        domain.objects.using(schema_editor.connection.alias).get_or_create(code=code, defaults={"name": name})


class Migration(migrations.Migration):
    dependencies = [("academics", "0004_projectdomain")]
    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]
