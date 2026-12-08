from django.db import models


class CredentialStatus(models.TextChoices):
    ISSUED = "ISSUED", "Issued"
    REVOKED = "REVOKED", "Revoked"


class VerifiableCredential(models.Model):
    credential_id = models.CharField(max_length=80, unique=True)  # urn:uuid:...
    student = models.ForeignKey(
        "accounts.StudentProfile", on_delete=models.CASCADE, related_name="credentials"
    )
    evaluation_run = models.OneToOneField(
        "submissions.EvaluationRun", on_delete=models.PROTECT, related_name="credential"
    )
    issuer_did = models.CharField(max_length=120)
    subject_did = models.CharField(max_length=80)
    credential_type = models.CharField(max_length=80)
    document = models.JSONField()
    commitment = models.CharField(max_length=66, unique=True)
    salt = models.CharField(max_length=66)  # private: returned only to the holder
    status = models.CharField(
        max_length=8, choices=CredentialStatus.choices, default=CredentialStatus.ISSUED
    )
    issued_at = models.DateTimeField()

    class Meta:
        ordering = ["-issued_at"]
        indexes = [models.Index(fields=["subject_did"], name="credential_subject_idx")]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(commitment__startswith="0x"), name="commitment_hex"
            ),
            models.CheckConstraint(
                condition=models.Q(issuer_did__startswith="did:"), name="issuer_is_did"
            ),
        ]

    def __str__(self) -> str:
        return self.credential_id


class BlockchainReceipt(models.Model):
    credential = models.OneToOneField(
        VerifiableCredential, on_delete=models.CASCADE, related_name="receipt"
    )
    tx_hash = models.CharField(max_length=66, unique=True)
    block_number = models.PositiveBigIntegerField()
    chain_id = models.PositiveIntegerField()
    contract_address = models.CharField(max_length=42)
    gas_used = models.PositiveBigIntegerField()
    status = models.PositiveSmallIntegerField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=models.Q(status__in=[0, 1]), name="receipt_status_bit")
        ]

    def __str__(self) -> str:
        return self.tx_hash
