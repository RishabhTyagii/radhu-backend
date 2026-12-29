from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('hrms', '0004_salary_incentive_amount'),
    ]

    operations = [
        migrations.AddField(
            model_name='employee',
            name='salary_type',
            field=models.CharField(
                choices=[
                    ('Monthly', 'Monthly (Salary / 26 x Paid Days)'),
                    ('Dihari', 'Dihari / Daily Wages (Salary / 30 x Active Days)'),
                ],
                default='Monthly',
                max_length=20,
            ),
        ),
    ]
