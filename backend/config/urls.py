from django.contrib import admin
from django.urls import include, path
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView

from accounts.mother_login import CodeLoginView, MotherLogoutView, MotherMeView, RequestCodeView
from accounts.staff import SetPasswordView, StaffCodeView
from accounts.views import AdminLoginForm, LoginView, LogoutView, admin_login
from antenatal.api.mother_book import MotherBookView

admin.site.site_header = admin.site.site_title = "Digital Antenatal System"
admin.site.login_form = AdminLoginForm
# It shows the patients of every facility, so it is for administrators only
admin.site.has_permission = lambda request: request.user.is_active and request.user.is_staff and request.user.is_superuser

urlpatterns = [
    path("admin/login/", admin_login),  # before admin/, so it replaces the login page there
    path("admin/", admin.site.urls),
    path("api/login/", LoginView.as_view(), name="login"),
    path("api/login/request-code/", StaffCodeView.as_view(), name="staff-request-code"),
    path("api/login/set-password/", SetPasswordView.as_view(), name="staff-set-password"),
    path("api/logout/", LogoutView.as_view(), name="logout"),
    path("api/mother/request-code/", RequestCodeView.as_view(), name="mother-request-code"),
    path("api/mother/login/", CodeLoginView.as_view(), name="mother-login"),
    path("api/mother/logout/", MotherLogoutView.as_view(), name="mother-logout"),
    path("api/mother/me/", MotherMeView.as_view(), name="mother-me"),
    path("api/mother/book/", MotherBookView.as_view(), name="mother-book"),
    path("api/schema/", SpectacularAPIView.as_view(), name="schema"),
    path("api/docs/", SpectacularSwaggerView.as_view(url_name="schema"), name="docs"),
    path("api/", include("antenatal.api.urls")),
]
