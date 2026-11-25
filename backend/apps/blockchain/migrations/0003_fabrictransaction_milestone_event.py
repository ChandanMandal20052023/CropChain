from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [
        ("blockchain", "0002_remove_fabrictransaction_blockchain__tx_id_f8491c_idx_and_more"),
        ("traceability", "0003_milestone_ledger_statuses"),
    ]

    operations = [
        migrations.AddField(
            model_name="fabrictransaction",
            name="milestone_event",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="blockchain_transactions",
                to="traceability.milestoneevent",
            ),
        )
    ]
