from django.conf import settings
from rest_framework.authentication import CSRFCheck
from rest_framework.exceptions import PermissionDenied
from rest_framework_simplejwt.authentication import JWTAuthentication

class CookieJWTAuthentication(JWTAuthentication):

    def authenticate(self,request):
        raw_token=request.COOKIES.get( settings.JWT_ACCESS_COOKIE_NAME)
        if not raw_token:
            return None
        validated_token=self.get_validated_token(raw_token)
        user = self.get_user(validated_token)
        print("Received cookies:", list(request.COOKIES.keys()))

        print(
            "Access token received:",
            bool(request.COOKIES.get(settings.JWT_ACCESS_COOKIE_NAME))
        )
        self.enforce_csrf(request)
        return (user,validated_token)

    def enforce_csrf(self, request):

        check = CSRFCheck(lambda request: None)

        check.process_request(request)

        reason = check.process_view(
            request, None, (), {}
        )

        if reason:
            raise PermissionDenied(
                f"CSRF Failed: {reason}"
            )