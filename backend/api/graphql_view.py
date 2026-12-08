from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_exempt
from rest_framework.exceptions import AuthenticationFailed
from rest_framework_simplejwt.authentication import JWTAuthentication
from strawberry.django.views import GraphQLView


@method_decorator(csrf_exempt, name="dispatch")
class JWTGraphQLView(GraphQLView):
    """GraphQL endpoint authenticated with the same Bearer JWT as the REST API."""

    def dispatch(self, request, *args, **kwargs):
        try:
            result = JWTAuthentication().authenticate(request)
        except AuthenticationFailed:
            result = None
        if result is not None:
            request.user = result[0]
        return super().dispatch(request, *args, **kwargs)
