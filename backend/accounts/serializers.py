from rest_framework import serializers

from .models import User, username_validator

USERNAME_TAKEN = "This name is already taken."


class UserSerializer(serializers.ModelSerializer):
    role = serializers.CharField(source="role.name", read_only=True)
    # Organization name; null for everyone who is not an organizer.
    # allow_null is required, otherwise the key is left out when there is no organization.
    organization = serializers.CharField(source="organization.name", read_only=True, allow_null=True)

    class Meta:
        model = User
        fields = ["id", "username", "email", "role", "organization"]
        # F-007: username is the only field a user can edit. The email comes from Google, and the
        # organization is shared by all of its organizers, so one of them cannot change it here.
        read_only_fields = ["email"]

    def validate_username(self, value):
        value = User.normalize_username(value)
        # The database treats "Ana" and "ana" as the same name, but DRF's own unique check
        # is case-sensitive. Without this query such a name would end in a 500, not a 400.
        others = User.objects.exclude(pk=self.instance.pk) if self.instance else User.objects.all()
        if others.filter(username__iexact=value).exists():
            raise serializers.ValidationError(USERNAME_TAKEN)
        return value


class OrganizationRegisterSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=150, validators=[username_validator])
