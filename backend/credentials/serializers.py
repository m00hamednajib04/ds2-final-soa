from rest_framework import serializers

from credentials.models import BlockchainReceipt, VerifiableCredential


class ReceiptSerializer(serializers.ModelSerializer):
    class Meta:
        model = BlockchainReceipt
        fields = ["tx_hash", "block_number", "chain_id", "contract_address", "gas_used", "status"]


class CredentialSerializer(serializers.ModelSerializer):
    """Public view: never includes the commitment salt."""

    receipt = ReceiptSerializer(read_only=True)
    evaluation_run = serializers.IntegerField(source="evaluation_run_id")

    class Meta:
        model = VerifiableCredential
        fields = [
            "credential_id",
            "issuer_did",
            "subject_did",
            "credential_type",
            "status",
            "issued_at",
            "commitment",
            "evaluation_run",
            "document",
            "receipt",
        ]


class HolderCredentialSerializer(CredentialSerializer):
    """Holder view: includes the salt needed to prove the commitment to a verifier."""

    class Meta(CredentialSerializer.Meta):
        fields = [*CredentialSerializer.Meta.fields, "salt"]


class VerifyRequestSerializer(serializers.Serializer):
    credential = serializers.JSONField()
    salt = serializers.RegexField(r"^0x[0-9a-fA-F]{64}$")
