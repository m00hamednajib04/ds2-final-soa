from django.contrib.auth.password_validation import validate_password
from django.db import transaction
from rest_framework import serializers

from accounts.models import (
    SELF_REGISTRABLE_ROLES,
    EmployerProfile,
    Market,
    Role,
    StudentProfile,
    User,
)


class RegisterSerializer(serializers.Serializer):
    username = serializers.CharField(max_length=150)
    email = serializers.EmailField()
    password = serializers.CharField(
        write_only=True, min_length=8, style={"input_type": "password"}
    )
    role = serializers.ChoiceField(choices=[(r.value, r.label) for r in SELF_REGISTRABLE_ROLES])
    university = serializers.CharField(required=False, allow_blank=True, max_length=160)
    program = serializers.CharField(required=False, allow_blank=True, max_length=160)
    company_name = serializers.CharField(required=False, allow_blank=True, max_length=160)
    sector = serializers.CharField(required=False, allow_blank=True, max_length=120)
    market = serializers.ChoiceField(choices=Market.choices, required=False)

    def validate_username(self, value: str) -> str:
        if User.objects.filter(username__iexact=value).exists():
            raise serializers.ValidationError("Username already taken.")
        return value

    def validate_email(self, value: str) -> str:
        if User.objects.filter(email__iexact=value).exists():
            raise serializers.ValidationError("Email already registered.")
        return value.lower()

    def validate(self, attrs: dict) -> dict:
        if attrs["role"] == Role.EMPLOYER and not attrs.get("company_name"):
            raise serializers.ValidationError({"company_name": "Required for employers."})
        validate_password(attrs["password"], user=User(username=attrs["username"]))
        return attrs

    @transaction.atomic
    def create(self, validated: dict) -> User:
        user = User.objects.create_user(
            username=validated["username"],
            email=validated["email"],
            password=validated["password"],
            role=validated["role"],
        )
        if user.role == Role.STUDENT:
            StudentProfile.objects.create(
                user=user,
                university=validated.get("university", ""),
                program=validated.get("program", ""),
            )
        else:
            EmployerProfile.objects.create(
                user=user,
                company_name=validated["company_name"],
                sector=validated.get("sector", ""),
                market=validated.get("market", Market.TUNISIA),
            )
        return user


class StudentProfileSerializer(serializers.ModelSerializer):
    class Meta:
        model = StudentProfile
        fields = ["id", "did", "university", "program", "graduation_year"]
        read_only_fields = ["id", "did"]


class EmployerProfileSerializer(serializers.ModelSerializer):
    class Meta:
        model = EmployerProfile
        fields = ["id", "company_name", "sector", "market"]


class MeSerializer(serializers.ModelSerializer):
    student_profile = StudentProfileSerializer(read_only=True)
    employer_profile = EmployerProfileSerializer(read_only=True)

    class Meta:
        model = User
        fields = ["id", "username", "email", "role", "student_profile", "employer_profile"]
