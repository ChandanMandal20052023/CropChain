"""
URL configuration for config project.

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/5.2/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""
from django.contrib import admin
from django.conf import settings
from django.http import HttpResponse
from django.urls import include, path
from rest_framework.permissions import AllowAny
from rest_framework.views import APIView


class OpenAPISchemaView(APIView):
    """Serve the checked-in, versioned OpenAPI contract."""

    permission_classes = [AllowAny]
    authentication_classes = []

    def get(self, request):
        schema = (settings.BASE_DIR / "openapi.yaml").read_text(encoding="utf-8")
        return HttpResponse(schema, content_type="application/vnd.oai.openapi")

urlpatterns = [
    path('admin/', admin.site.urls),
    path("api/v1/openapi.yaml", OpenAPISchemaView.as_view(), name="openapi-schema"),

    path(
        "api/v1/",
        include(
            [
                path("", include("apps.accounts.urls")),
                path("", include("apps.farms.urls")),
                path("", include("apps.batches.urls")),
                path("", include("apps.traceability.urls")),
                path("", include("apps.quality.urls")),
                path("", include("apps.blockchain.urls")),
                path("", include("apps.public_portal.urls")),
                path("", include("apps.audit.urls")),
            ]
        ),
    ),
]
